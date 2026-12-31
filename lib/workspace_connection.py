# pimux-managed: a private SSH connection to one explicitly opened workspace.
import asyncio
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import time

import access_identity
from access_transport import accepted_public_key, connection, terminal_state, verified_host_key
from hosts import REMOTE_COMMAND, decode_snapshot, exchange, literal, safe_text, snapshot_request, strict_json

REMOTE = Path(__file__).with_name('remote_workspace.py')


def read_tree(data):
    if not isinstance(data, dict) or set(data) != {'identity', 'instance', 'sessions'}:
        raise ValueError('Invalid workspace response')
    node, user, uid = data['identity']
    if not re.fullmatch('[0-9a-f]{32}', node) or not literal(user, 256) or type(uid) != int or uid < 0:
        raise ValueError('Invalid server identity')
    instance = data['instance']
    if instance is not None:
        boot, pid, ticks = instance
        if (not re.fullmatch('[a-f0-9-]{36}', boot) or type(pid) != int or pid <= 0
                or type(ticks) != int or ticks < 0):
            raise ValueError('Invalid tmux server identity')
    rows = data['sessions']
    if not isinstance(rows, list) or len(rows) > 1024 or (not instance and rows):
        raise ValueError('Invalid session list')
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'id', 'name', 'panes', 'prefix'}:
            raise ValueError('Invalid session fields')
        sid = row['id']
        if (not literal(row['prefix'], 128) or not re.fullmatch(r'\$[0-9]+', sid) or sid in seen or not literal(row['name'])
                or not isinstance(row['panes'], list)):
            raise ValueError('Invalid session')
        seen.add(sid)
        panes = set()
        for item in row['panes']:
            if not isinstance(item, list) or len(item) != 9:
                raise ValueError('Invalid pane fields')
            wid, pane, window_index, pane_index, window, program, path, dead, active = item
            if (not re.fullmatch('@[0-9]+', wid) or not re.fullmatch('%[0-9]+', pane) or pane in panes
                    or not all(literal(text) for text in (window, program, path))
                    or type(dead) != bool or type(active) != bool
                    or any(type(index) != int or index < 0 for index in (window_index, pane_index))):
                raise ValueError('Invalid pane')
            panes.add(pane)
    return data


class Workspace:
    def __init__(self, host):
        self.host = host
        self.tmux_socket = host['socket']
        self.stack = ExitStack()
        self.process = None
        self.identity = None
        self.peer_key = None

    def open(self, tty=None, *, progress=None):
        self.close()
        try:
            with terminal_state(tty):
                self._connect(tty, progress)
                if progress:
                    progress(self.root, connected=True)
                tree = self.refresh(progress=progress)
                node, user, uid = tree['identity']
                if self.host['node_id'] not in (None, node):
                    raise ValueError('Machine ID differs from inventory')
                if self.identity is not None and self.identity != tree['identity']:
                    raise ValueError('Remote machine or account changed')
                if self.choice and not access_identity.matches(
                        self.choice, {'node_id': node, 'account': {'name': user, 'uid': uid}}, self.key):
                    raise ValueError('Remote machine or account differs from the saved identity')
                self.identity, self.peer_key = tree['identity'], self.key
                return tree
        except BaseException:
            self.close()
            raise

    def _connect(self, tty, progress):
        self.choice = access_identity.load(self.host)
        key = access_identity.identity(self.choice['key']) if self.choice else None
        argv, env, self.root = self.stack.enter_context(
            connection(self.host, tty, key, restore_terminal=False, workspace=True))
        if progress:
            env['PIMUX_AUTH_SCREEN'] = '1'
        self.socket = str(self.root / 'workspace.sock')
        start = time.monotonic()
        end = start + (120 if tty else self.host['timeout'])
        # The pipe closes on parent exit, so even an abruptly closed dashboard
        # releases the master. This transport never acquires a remote terminal.
        args = [argv[0], '-M', '-S', self.socket, *argv[1:-1], 'cat >/dev/null']
        self.process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, env=env, start_new_session=True)
        while not os.path.exists(self.socket):
            if self.process.poll() is not None:
                from ssh_route import ssh_failure
                failure = ssh_failure(self.root)
                if failure:
                    raise ValueError(failure[1])
                raise ValueError('SSH connection failed')
            now = time.monotonic()
            if now >= end:
                raise TimeoutError('SSH connection timed out')
            if progress:
                progress(self.root)
            # Notice a fast local or tailnet handshake promptly. Back off
            # while waiting for interactive authentication or a slow hop.
            time.sleep(.006 if now - start < .6 else .025)
        self.key = verified_host_key(self.root)
        if self.peer_key is not None and self.peer_key != self.key:
            raise ValueError('Destination host key changed since the first connection')
        if self.choice and (not accepted_public_key(self.root, self.choice['key']['fingerprint'])
                            or access_identity.load(self.host) != self.choice):
            raise ValueError('The selected SSH identity changed')

    def close(self):
        self.tmux_socket = self.host['socket']
        if self.process is not None:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=.5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(self.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                self.process.wait(timeout=2)
            self.process = None
        self.stack.close()

    def _command(self, remote, *, interactive=False):
        if not self.process or self.process.poll() is not None:
            raise ConnectionError('Disconnected. Reconnect and check the session list.')
        # A multiplex client normally opens a fresh connection if its socket
        # disappears. Explicitly disable that fallback for every operation.
        return ['/usr/bin/ssh', '-F', '/dev/null', '-S', self.socket, '-o', 'ProxyCommand=/usr/bin/false',
                '-o', 'BatchMode=yes', '-o', 'EscapeChar=none', '-tt' if interactive else '-T',
                '--', 'pimux-workspace', remote]

    def _read(self, args, payload, cancel, progress=None):
        # Only the initial handshake is needed after the host has been bound.
        # Long-lived masters still log channel opens; keep their private log bounded.
        log = self.root / 'hop-0.log'
        if log.stat().st_size > 32768:
            with log.open('wb'):
                pass
        try:
            options = {'progress': lambda: progress(self.root)} if progress else {}
            code, out, err = asyncio.run(exchange(args, payload, self.host['timeout'] + 5, cancel=cancel, **options))
        except (TimeoutError, OSError) as error:
            raise ConnectionError('Remote request interrupted. Refresh before repeating an action.') from error
        if code:
            raise ValueError(safe_text(err.decode(errors='replace').strip()[-500:])
                             or 'Remote request failed. Refresh to check its outcome.')
        return out

    def resources(self, cancel=None):
        """A read-only channel on the already verified master, never a second login."""
        if not self.identity:
            raise ConnectionError('Connect to the workspace first')
        selected = dict(self.host, socket=self.tmux_socket)
        nonce, payload = snapshot_request(selected, resources_only=True)
        out = self._read(self._command(REMOTE_COMMAND), payload, cancel)
        data = decode_snapshot(out, selected, nonce)
        if [data['node_id'], data['account']['name'], data['account']['uid']] != self.identity:
            raise ValueError('Remote machine or login changed')
        return data['capabilities']

    def run(self, operation, *, instance=None, target=None, cancel=None, progress=None, **values):
        request = dict(operation=operation, socket=self.tmux_socket, identity=self.identity,
                       instance=instance, target=target, **values)
        remote = shlex.join(['python3', '-I', '-S', '-B', '-c', REMOTE.read_text(), json.dumps(request)])
        interactive = operation == 'attach'
        args = self._command(remote, interactive=interactive)
        if interactive:
            if not sys.stdin.isatty() or not sys.stdout.isatty():
                raise ValueError('Interactive attachment requires a terminal')
            code = subprocess.call(args)
            if code:
                raise ConnectionError('Attachment ended with SSH/tmux status ' + str(code))
            return
        try:
            return strict_json(self._read(args, b'', cancel, progress))
        except RecursionError as error:
            raise ValueError('Invalid remote workspace response') from error

    def switch_socket(self):
        # Keep the saved identity bound to its original immutable inventory.
        # Changing views never starts a tmux server or a new SSH connection.
        old = self.tmux_socket
        default = self.host['socket']
        alternate = 'pimux' if default == 'default' else 'default'
        self.tmux_socket = default if old == alternate else alternate
        try:
            return self.refresh()
        except BaseException:
            self.tmux_socket = old
            raise

    def change(self, operation, *, instance, **values):
        """Apply at most once. A missing edit reply must never trigger a replay."""
        if operation not in ('create', 'split', 'close') or self.identity is None:
            raise ValueError('Select an open workspace before editing')
        reply = self.run(operation, instance=instance, with_tree=True, **values)
        if not isinstance(reply, dict) or set(reply) != {'result', 'tree'}:
            raise ValueError('Invalid workspace edit response')
        tree = self._checked_tree(reply['tree'])
        if instance != tree['instance'] and not (
                (operation == 'create' and instance is None and tree['instance'] is not None)
                or (operation == 'close' and tree['instance'] is None)):
            raise ValueError('tmux restarted during refresh')
        result = reply['result']
        if operation == 'close':
            if result is not None:
                raise ValueError('Invalid close response')
        elif not isinstance(result, str) or not re.fullmatch(r'%[0-9]+' if operation == 'split' else r'\$[0-9]+', result):
            raise ValueError('Invalid created target')
        return result, tree

    def _checked_tree(self, data):
        try:
            tree = read_tree(data)
            if self.identity is not None and tree['identity'] != self.identity:
                raise ValueError('Remote machine or login changed')
            return tree
        except (KeyError, TypeError, UnicodeError, RecursionError) as error:
            raise ValueError('Invalid remote workspace response') from error

    def refresh(self, cancel=None, *, progress=None):
        return self._checked_tree(self.run('list', cancel=cancel, progress=progress))
