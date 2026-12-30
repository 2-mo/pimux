# pimux-managed: fixed tmux operations on the Linux account selected by the user.
"""Runs via the system SSH client. The target needs Python and tmux only."""
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shlex
import signal
import subprocess
import sys


def tmux(socket, *args, allow_absent=False, cleanup=False):
    result = subprocess.run(['tmux', '-u', '-L', socket, *args], capture_output=True,
                            stdin=subprocess.DEVNULL if cleanup else None, start_new_session=cleanup,
                            timeout=5, env={**os.environ, 'LC_ALL': 'C'} if allow_absent else None)
    if result.returncode:
        error = result.stderr.decode(errors='replace').strip()
        if allow_absent and ('no server running' in error or 'No such file or directory' in error):
            return None
        raise ValueError(error or 'tmux operation failed')
    if len(result.stdout) > 1024 * 1024:
        raise ValueError('tmux response too large')
    return result.stdout.decode().removesuffix('\n')


def server_instance(socket):
    pid = tmux(socket, 'display-message', '-p', '#{pid}', allow_absent=True)
    if pid is None:
        return None
    if not pid.isdigit():
        raise ValueError('Invalid tmux server PID')
    # tmux IDs restart at zero. Bind selections to this process and boot, too.
    ticks = Path('/proc', pid, 'stat').read_text().rsplit(')', 1)[1].split()[19]
    return [Path('/proc/sys/kernel/random/boot_id').read_text().strip(), int(pid), int(ticks)]


def field(socket, session, fmt):
    return tmux(socket, 'display-message', '-p', '-t', session + ':', fmt)


def dependent_views(socket, sid):
    group = field(socket, sid, '#{session_group}')
    if not group:
        return
    root_name = field(socket, sid, '#{session_name}')
    ids = tmux(socket, 'list-sessions', '-f', '#{?@pimux_view,1,0}', '-F', '#{session_id}')
    for view in ids.splitlines():
        if view == sid or not re.fullmatch(r'\$[0-9]+', view) or field(socket, view, '#{session_group}') != group:
            continue
        origin = field(socket, view, '#{@pimux_origin}')
        if origin == sid or (not origin and field(socket, view, '#{@pimux_view}') == root_name):
            yield view


# Preserve a last surviving grouped client if somebody removed its root.
VIEW = '#{&&:#{?@pimux_view,1,0},#{>:#{session_group_size},1}}'


def session_tree(socket):
    # One tmux read regardless of session count. Replace record delimiters
    # before parsing. No shell arguments, scrollback or environment values.
    def label(field_name):
        return "#{s/[\001-\037\177]/ /:" + field_name + "}"

    fmt = '\t'.join((
        '#{session_id}', '#{window_id}', '#{pane_id}', '#{window_index}', '#{pane_index}',
        VIEW, label('session_name'), label('window_name'),
        label('pane_current_command'), label('pane_current_path'), '#{pane_dead}',
        '#{&&:#{window_active},#{pane_active}}', label('prefix'),
    ))
    layout = tmux(socket, 'list-panes', '-a', '-F', fmt)
    sessions = {}
    for line in layout.split('\n'):
        if not line:
            continue
        sid, wid, pane, wi, pi, view, name, window, program, path, dead, active, prefix = line.split('\t')
        if view == '1':
            continue
        if sid not in sessions:
            sessions[sid] = dict(id=sid, name=name, prefix=prefix, panes=[])
        sessions[sid]['panes'].append([wid, pane, int(wi), int(pi), window, program,
                                       path, dead == '1', active == '1'])
    return list(sessions.values())


def session_name(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 100
            or value.startswith('-') or not all(c.isalnum() or c in ' _-' for c in value)):
        raise ValueError('Use letters, numbers, spaces, underscores or hyphens for the session name')
    return value


def attach_action(socket, sid, target, view):
    """Give concurrent clients separate current windows over shared programs.

    tmux evaluates session_attached in its command queue, after the PID and
    ID checks. A single client still attaches directly to the original session.
    """
    current, prefix = field(socket, sid, '#{window_id} #{prefix}').split(' ', 1)
    if not re.fullmatch(r'@[0-9]+', current):
        raise ValueError('Invalid active window')
    suffix = target[len(sid):] if target != sid + ':' else ':' + current
    commands = [
        ['new-session', '-d', '-s', view, '-t', sid],
        ['set-option', '-t', view, '@pimux_origin', sid],
        ['set-option', '-t', view, '@pimux_view', view],
        ['set-option', '-t', view, 'destroy-unattached', 'off'],
        ['set-option', '-t', view, 'detach-on-destroy', 'on'],
    ]
    if re.fullmatch(r'[a-zA-Z0-9+-]+', prefix):
        commands.append(['set-option', '-t', view, 'prefix', prefix])
    commands.append(['attach-session', '-t', view + suffix])
    grouped = ' ; '.join(shlex.join(command) for command in commands)
    single = shlex.join(['attach-session', '-t', target])
    return (shlex.join(['if-shell', '-F', '-t', target, '#{session_attached}'])
            + ' { ' + grouped + ' } { ' + single + ' }')


def release_view(socket, pid, sid, view):
    """Collect only this client's temporary view, never its last surviving windows."""
    guard = '#{&&:#{==:#{session_attached},0},#{>:#{session_group_size},1}}'
    for key, value in [('pid', pid), ('session_name', view), ('@pimux_view', view), ('@pimux_origin', sid)]:
        guard = '#{&&:' + guard + ',#{==:#{' + key + '},' + str(value) + '}}'
    # sshd may hang up the foreground group again between fork and setsid.
    # Inherit a blocked HUP across that gap, only for this bounded command.
    mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGHUP})
    try:
        tmux(socket, 'if-shell', '-F', '-t', '=' + view + ':', guard,
             'kill-session -t =' + view, allow_absent=True, cleanup=True)
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, mask)


def perform(request):
    socket, operation = request['socket'], request['operation']
    if not re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}', socket):
        raise ValueError('Invalid tmux socket')
    identity = [Path('/etc/machine-id').read_text().strip(), pwd.getpwuid(os.getuid()).pw_name, os.getuid()]
    if request.get('identity') is not None and request['identity'] != identity:
        raise ValueError('Remote machine or login changed')
    instance = server_instance(socket)
    if operation == 'list':
        tree = session_tree(socket) if instance else []
        if instance != server_instance(socket):
            raise ValueError('tmux restarted during refresh')
        return dict(identity=identity, instance=instance, sessions=tree)
    if instance != request['instance']:
        raise ValueError('tmux server changed. Refresh and select the target again.')
    if operation == 'create':
        command = ['new-session', '-d', '-P', '-F', '#{session_id}', '-s', session_name(request['name'])]
        if instance is None:
            return tmux(socket, *command)
        target = None
    else:
        if not instance:
            raise ValueError('No running tmux server')
        sid, wid, pane = request['target']
        if not re.fullmatch(r'\$[0-9]+', sid):
            raise ValueError('Invalid session ID')
        target = sid + ':'
        if operation == 'split' or (operation == 'attach' and (wid or pane)):
            if not re.fullmatch('@[0-9]+', wid) or not re.fullmatch('%[0-9]+', pane):
                raise ValueError('Select a window and pane to split')
            target += wid + '.' + pane
        if operation == 'split':
            direction = {'horizontal': '-h', 'vertical': '-v'}[request['direction']]
            command = ['split-window', '-d', direction, '-t', target, '-c', '#{pane_current_path}']
        elif operation == 'attach':
            command = ['attach-session', '-t', target]
        elif operation == 'close':
            command = ['kill-session', '-t', sid]
        else:
            raise ValueError('Unknown workspace operation')

    # Test the target in the same tmux command queue that performs the action.
    # A moved pane or a restarted server must not redirect an old selection.
    guard = '#{==:#{pid},' + str(instance[1]) + '}'
    if target:
        fields = [('session_id', sid)]
        guard = '#{&&:' + guard + ',#{==:' + VIEW + ',0}}'
        if wid and pane and operation in {'attach', 'split'}:
            fields.extend([('window_id', wid), ('pane_id', pane)])
        for fmt, expected in fields:
            guard = '#{&&:' + guard + ',#{==:#{' + fmt + '},' + expected + '}}'
    action = shlex.join(command)
    if operation == 'close':
        # PiMux attaches local clients through grouped views. Close those
        # belonging to this root, just as the local manager does.
        for view in dependent_views(socket, sid):
            action = shlex.join(['kill-session', '-t', view]) + ' ; ' + action
    stale = 'display-message -p PIMUX_TARGET_CHANGED'
    if operation == 'attach':
        view = 'pimux-ssh-' + secrets.token_hex(8)
        action = attach_action(socket, sid, target, view)
        # Report a failed attachment to the dashboard, too.
        stale = "display-message -p 'The selected target changed' ; run-shell 'exit 1'"
    args = ['if-shell', '-F', *(['-t', target] if target else []), guard, action, stale]
    if operation == 'attach':
        if not os.isatty(0) or not os.isatty(1):
            raise ValueError('Interactive attachment requires a terminal')
        os.environ.pop('TMUX', None)
        # Wait for the PTY client to leave before checking its attachment
        # count. A client-detached hook can run too early on simultaneous
        # disconnects. Catch hangup here; exec restores the child's handler.
        signal.signal(signal.SIGHUP, lambda *_: None)
        try:
            status = subprocess.call(['tmux', '-u', '-L', socket, *args])
        finally:
            release_view(socket, instance[1], sid, view)
        raise SystemExit(status if status >= 0 else 128 - status)
    output = tmux(socket, *args)
    if output == 'PIMUX_TARGET_CHANGED':
        raise ValueError('The selected target changed. Refresh and select it again.')
    return output if operation == 'create' else None


if __name__ == '__main__':
    try:
        print(json.dumps(perform(json.loads(sys.argv[1])), ensure_ascii=True))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
