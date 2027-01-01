"""Read-only host identity, strict protocol, configuration and process boundaries."""
import asyncio
import copy
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest

import hosts
import host_snapshot

ROOT = Path(__file__).resolve().parents[1]


def entry(tmp_path, host_id='alpha'):
    known = tmp_path / 'known hosts'
    known.touch()
    return dict(host_id=host_id, name='测试 ' + host_id, address='127.0.0.1', port=2222,
                user='pimux', node_id='a' * 32, known_hosts=str(known), identity_file=None,
                socket='pimux', timeout=3)


def snapshot(host, nonce='f' * 32):
    return dict(protocol='pimux.snapshot', version=1, request_id=nonce,
                host_id=host['host_id'], node_id=host['node_id'], hostname='fixture',
                platform='linux', socket=host['socket'],
                account={'name': 'fixture', 'uid': 1000},
                capabilities={name: dict(status='available', reason='', data=data) for name, data in {
                    'sessions': [{'id': '$0', 'name': 'shared\nname', 'windows': 1}],
                    'resources': {'load': [0., 0., 0.], 'memory_total_kib': 10, 'memory_available_kib': 5},
                    'network': [{'name': 'lo', 'addresses': ['127.0.0.1/8']}],
                    'gpu': []}.items()})


def test_round_trip_keeps_host_identity_and_literal_session_names(tmp_path):
    host = entry(tmp_path)
    data = snapshot(host)
    assert hosts.decode_snapshot(host_snapshot.frame(data), host, 'f' * 32) == data


@pytest.mark.parametrize('mutation', ['prefix', 'suffix', 'version', 'request', 'host', 'node', 'socket',
                                      'capability', 'wrong_type', 'duplicate', 'nan', 'oversize'])
def test_untrusted_output_is_rejected_as_a_whole(tmp_path, mutation):
    host = entry(tmp_path)
    data = snapshot(host)
    if mutation in {'version', 'request', 'host', 'node', 'socket'}:
        key = {'request': 'request_id', 'host': 'host_id', 'node': 'node_id'}.get(mutation, mutation)
        data[key] = 99 if key == 'version' else 'incorrect'
    if mutation == 'capability':
        data['capabilities']['gpu']['status'] = 'probably okay'
    if mutation == 'wrong_type':
        data['capabilities']['sessions']['data'][0]['windows'] = True
    wire = host_snapshot.frame(data)
    if mutation == 'prefix': wire = b'welcome\n' + wire
    if mutation == 'suffix': wire += b'logout\n'
    if mutation == 'oversize': wire = b'x' * (hosts.MAX_OUTPUT + 1)
    if mutation in {'duplicate', 'nan'}:
        body = json.dumps(data).encode()
        body = body.replace(b'"version": 1', b'"version": 1, "version": 1') if mutation == 'duplicate' else body.replace(b'0.0', b'NaN', 1)
        wire = b'PIMUX-SNAPSHOT/1 ' + str(len(body)).encode() + b'\n' + body + b'\n'
    with pytest.raises(hosts.ProtocolError):
        hosts.decode_snapshot(wire, host, 'f' * 32)


def test_configuration_is_explicit_atomic_and_preserves_unrelated_files(tmp_path):
    path = tmp_path / 'config/hosts.json'
    host = entry(tmp_path)
    hosts.add_host(path, host)
    assert hosts.read_config(path) == [host]
    assert path.stat().st_mode & 0o777 == 0o600
    original = path.read_bytes()
    with pytest.raises(ValueError): hosts.add_host(path, host)
    assert path.read_bytes() == original
    unrelated = tmp_path / 'unrelated'
    unrelated.write_text('personal content')
    path.unlink()
    path.symlink_to(unrelated)
    with pytest.raises(ValueError): hosts.add_host(path, host)
    assert unrelated.read_text() == 'personal content'


@pytest.mark.parametrize('field,value', [('host_id', '../alpha'), ('address', '-oProxyCommand=bad'),
    ('address', 'host; touch x'), ('user', 'x@host'), ('socket', '../default'), ('port', True),
    ('timeout', float('nan')), ('timeout', 10**400), ('node_id', 'unverified'), ('name', '\x1b[2J'), ('known_hosts', '/tmp/%h')])
def test_configuration_rejects_ambiguous_or_executable_values(tmp_path, field, value):
    host = entry(tmp_path)
    host[field] = value
    with pytest.raises(ValueError): hosts.validate_host(host)


def test_ssh_boundary_does_not_import_user_configuration_or_disable_host_keys(tmp_path):
    host = entry(tmp_path)
    host['socket'] = 'explicit_fixture_socket'
    argv = hosts.ssh_command(host)
    assert argv[:4] == ['/usr/bin/ssh', '-F', '/dev/null', '-T']
    for option in ['StrictHostKeyChecking=yes', 'UpdateHostKeys=no', 'ForwardAgent=no',
                   'ClearAllForwardings=yes', 'PermitLocalCommand=no', 'ControlPath=none',
                   'ProxyCommand=none', 'ProxyJump=none', 'IdentityFile=none']:
        assert option in argv
    assert argv[-1] == hosts.REMOTE_COMMAND
    assert host['host_id'] not in argv[-1] and host['socket'] not in argv[-1]
    assert 'GlobalKnownHostsFile=/dev/null' in argv


def test_workspace_uses_less_aggressive_keepalives_without_changing_snapshot_deadlines(tmp_path):
    from access_transport import connection
    host = entry(tmp_path)
    for live, interval, misses in ((False, 1, 1), (True, 5, 3)):
        with connection(host, workspace=live) as (argv, env, _):
            result = subprocess.run([argv[0], '-G', *argv[1:]], env=env, timeout=5,
                                    capture_output=True, text=True, check=True)
        options = dict(line.split(' ', 1) for line in result.stdout.splitlines() if ' ' in line)
        assert options['serveraliveinterval'] == str(interval)
        assert options['serveralivecountmax'] == str(misses)
        assert options['connecttimeout'] == str(host['timeout'])


def test_collector_reports_capabilities_separately_and_does_not_mask_permission_errors(monkeypatch):
    def query(args):
        if args[0] == 'tmux': raise host_snapshot.CapabilityError('permission_denied', 'permission_denied')
        if args[0] == 'nvidia-smi': raise host_snapshot.CapabilityError('unavailable', 'tool_missing')
        return b'[{"ifname":"lo","addr_info":[{"local":"127.0.0.1","prefixlen":8}]}]'
    monkeypatch.setattr(host_snapshot, 'query', query)
    monkeypatch.setattr(host_snapshot, 'resources', lambda: {'load': [0., 0., 0.], 'memory_total_kib': 10, 'memory_available_kib': 5})
    caps = host_snapshot.collect('pimux')
    assert caps['sessions']['status'] == 'permission_denied'
    assert caps['gpu']['status'] == 'unavailable'
    assert caps['network']['status'] == 'available'
    assert caps['resources']['status'] == 'available'


def test_cli_never_connects_without_an_explicit_selection(tmp_path):
    config = tmp_path / 'hosts.json'
    hosts.add_host(config, entry(tmp_path))
    result = subprocess.run([sys.executable, str(ROOT / 'lib/hosts.py'), '--config', str(config), 'inspect'],
                            capture_output=True, text=True, timeout=2)
    assert result.returncode == 2 and 'select' in result.stderr.lower()
    listed = subprocess.run([sys.executable, str(ROOT / 'lib/hosts.py'), '--config', str(config), 'list'],
                            capture_output=True, text=True, timeout=2)
    assert listed.returncode == 0 and 'alpha' in listed.stdout


def test_transport_is_bounded_and_cancellation_reaps_only_its_own_group(tmp_path):
    executable = tmp_path / 'fake-ssh'
    pid_file = tmp_path / 'pid'
    executable.write_text('#!' + sys.executable + '\nimport os,time\nopen(' + repr(str(pid_file)) + ',"w").write(str(os.getpid()))\ntime.sleep(30)\n')
    executable.chmod(0o755)
    async def run():
        task = asyncio.create_task(hosts.exchange([str(executable)], b'request', 10))
        for _ in range(100):
            if pid_file.exists(): break
            await asyncio.sleep(.01)
        assert pid_file.exists()
        pid = int(pid_file.read_text())
        task.cancel()
        with pytest.raises(asyncio.CancelledError): await task
        with pytest.raises(ProcessLookupError): os.kill(pid, 0)
        start = time.monotonic()
        with pytest.raises(TimeoutError): await hosts.exchange([str(executable)], b'', .1)
        assert time.monotonic() - start < 2
    asyncio.run(run())


def test_oversized_output_and_blocked_stdin_do_not_deadlock_cleanup(tmp_path):
    executable = tmp_path / 'flood-ssh'
    executable.write_text('#!' + sys.executable + '\nimport os,time\nos.write(1,b"x"*(2*1024*1024))\ntime.sleep(30)\n')
    executable.chmod(0o755)
    async def run():
        with pytest.raises(hosts.ProtocolError, match='output limit'):
            await asyncio.wait_for(hosts.exchange([str(executable)], b'y' * (1024 * 1024), 5), 3)
    asyncio.run(run())


@pytest.mark.parametrize('metric', ['load', 'gpu'])
def test_huge_numeric_frame_is_isolated_from_a_healthy_host(tmp_path, monkeypatch, metric):
    good, bad = entry(tmp_path, 'good'), entry(tmp_path, 'bad')
    async def exchange(_argv, payload, _timeout, **_kwargs):
        length, rest = payload.split(b'\n', 1)
        request = json.loads(rest[int(length):])
        host = good if request['host_id'] == 'good' else bad
        data = snapshot(host, request['request_id'])
        if host is bad:
            if metric == 'load': data['capabilities']['resources']['data']['load'][0] = 10**400
            else: data['capabilities']['gpu']['data'] = [{'index':0, 'name':'GPU', 'memory_used_mib':10**400, 'memory_total_mib':1}]
        return 0, host_snapshot.frame(data), b''
    monkeypatch.setattr(hosts, 'exchange', exchange)
    result = asyncio.run(hosts.aggregate([good, bad]))
    assert [row['status'] for row in result] == ['connected', 'protocol_error']
    assert result[1]['snapshot'] is None and result[0]['snapshot']['host_id'] == 'good'


@pytest.mark.parametrize('stream', [1, 2])
def test_stdout_and_stderr_flood_reap_descendants_without_touching_sentinel(tmp_path, stream):
    pid_file = tmp_path / 'pids'
    executable = tmp_path / 'flood-tree'
    executable.write_text('#!' + sys.executable + '\nimport os,time\npid=os.fork()\nif pid==0: time.sleep(30); raise SystemExit\n'
        'open(' + repr(str(pid_file)) + ',"w").write(str(os.getpid())+" "+str(pid))\nos.write(' + str(stream) + ', b"x"*(2*1024*1024))\ntime.sleep(30)\n')
    executable.chmod(0o755)
    sentinel = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
    async def run():
        with pytest.raises(hosts.ProtocolError):
            await asyncio.wait_for(hosts.exchange([str(executable)], b'y' * 1024 * 1024, 5), 3)
    try:
        asyncio.run(run())
        assert sentinel.poll() is None
        for pid in map(int, pid_file.read_text().split()):
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                try: os.kill(pid, 0)
                except ProcessLookupError: break
                time.sleep(.01)
            with pytest.raises(ProcessLookupError): os.kill(pid, 0)
    finally:
        sentinel.terminate(); sentinel.wait(timeout=3)


def test_exited_leader_with_descendant_holding_pipes_has_a_deadline(tmp_path):
    executable = tmp_path / 'held-pipes'
    executable.write_text('#!' + sys.executable + '\nimport os,time\nif os.fork()==0: time.sleep(30)\n')
    executable.chmod(0o755)
    async def run():
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(hosts.exchange([str(executable)], b'', .15), 3)
    asyncio.run(run())


def test_dashboard_preserves_host_selection_and_binds_confirmation_to_original_server():
    from concurrent.futures import Future
    from workspaces_ui import Dashboard
    hosts = [{'host_id': name, 'name': name, 'address': 'localhost', 'socket': 'pimux'}
             for name in ('alpha', 'beta')]
    view = Dashboard(hosts, [])
    session = {'id': '$0', 'name': 'shared', 'panes': [['@0', '%0', 0, 0]]}
    old = {'instance': ['boot', 100, 1000], 'sessions': [session]}
    replacement = {'instance': ['boot', 200, 2000], 'sessions': [session]}
    try:
        view.trees.update(alpha=old, beta=old)
        view.selected = ('beta', '$0', '', '')
        view.on_key('KEY_RIGHT')
        view.on_key('KEY_DOWN')
        assert view.selected == ('beta', '$0', '@0', '%0')
        assert view.on_key('-')
        assert view.pending == ('vertical', view.selected, old['instance'])
        view.pending = None
        view.on_key('KEY_LEFT')
        view.on_key('x')
        result = Future()
        result.set_result(replacement)
        view.jobs['beta'] = result
        view.refresh()
        assert view.selected == ('beta', '', '', '')
        assert view.on_key('y')
        assert view.pending == ('close', ('beta', '$0', '', ''), old['instance'])
    finally:
        view.close()


def test_dashboard_empty_inventory_does_not_connect_or_create(tmp_path, monkeypatch):
    from workspaces_ui import manage
    import workspaces_ui
    def screen(render, on_key, refresh, **kwargs):
        refresh()
        assert not on_key('n')
        assert not on_key('KEY_ENTER')
        dashboard = render.__self__
        assert dashboard.editor and not dashboard.pending
        assert not on_key('KEY_ESCAPE')
        assert on_key('q')
    monkeypatch.setattr(workspaces_ui, 'run_screen', screen)
    assert manage([], [tmp_path / 'missing-ssh-config']) == 0


def test_reload_aliases_finds_new_hosts_without_replacing_live_connections(tmp_path, monkeypatch):
    from workspaces_ui import Dashboard, server_list
    from workspace_connection import Workspace
    from ssh_discovery import profile
    config = tmp_path / 'ssh config'

    def load():
        return server_list([], [config])

    def refresh():
        assert not view.on_key('r')
        if view.reload_job:
            view.reload_job.result(timeout=2)
            view.refresh()
        assert not view.reload_job and not view.pending and not view.probe_job

    monkeypatch.setattr(Workspace, 'open', lambda *args: pytest.fail('unexpected connection'))
    view = Dashboard(*load(), reload_servers=load)
    try:
        assert not view.links and 'reload aliases' in display_picker(view)
        config.write_text('Host alpha beta\n  HostName example.invalid\n')
        refresh()
        alpha, beta = (profile(name, config)['host_id'] for name in ('alpha', 'beta'))
        assert view.selected == (alpha, '', '', '') and list(view.links) == [alpha, beta]
        live = view.links[alpha]
        tree = dict(instance=None, sessions=[], identity=['a' * 32, 'user', 1000])
        view.deliver_tree(alpha, tree)
        view.select_server(beta)
        view.snapshots[beta] = time.monotonic(), {}
        view.latencies[beta] = 'ok', 1, time.time()
        config.write_text('Host gamma\n  HostName other.invalid\n')
        refresh()
        assert view.links[alpha] is live and view.trees[alpha] == tree
        assert beta not in view.links and not view.latencies and not view.snapshots
        assert view.links[view.selected[0]].host['alias'] == 'gamma'
        view.forget_tree(alpha)
        config.write_text('')
        refresh()
        assert not view.links and view.selected is None and not view.on_key('KEY_ENTER')
    finally:
        view.close()


def test_workspace_snapshot_uses_only_verified_master_and_bound_account(tmp_path, monkeypatch):
    import workspace_connection
    host = entry(tmp_path)
    link = workspace_connection.Workspace(host)
    link.identity = [host['node_id'], 'fixture', 1000]
    link.root = tmp_path
    link.socket = str(tmp_path / 'test.sock')
    (tmp_path / 'hop-0.log').touch()
    link.process = type('Master', (), {'poll': lambda self: None})()
    uid = 1000

    async def request(args, payload, timeout, *, cancel):
        assert args[args.index('-S') + 1] == link.socket
        assert 'ProxyCommand=/usr/bin/false' in args and 'BatchMode=yes' in args
        assert args[-1] == hosts.REMOTE_COMMAND and '-T' in args
        length, frame = payload.split(b'\n', 1)
        query = json.loads(frame[int(length):])
        assert query['resources_only'] and query['socket'] == 'pimux'
        data = snapshot(host, query['request_id'])
        data['account']['uid'] = uid
        return 0, host_snapshot.frame(data), b''

    monkeypatch.setattr(workspace_connection, 'exchange', request)
    assert link.resources()['resources']['data']['memory_total_kib'] == 10
    uid = 2000
    with pytest.raises(ValueError, match='login changed'):
        link.resources()


def test_resources_skip_unneeded_tmux_and_network_reads(monkeypatch):
    def unexpected(*args):
        pytest.fail('resource-only snapshot queried unrelated data')
    monkeypatch.setattr(host_snapshot, 'sessions', unexpected)
    monkeypatch.setattr(host_snapshot, 'network', unexpected)
    monkeypatch.setattr(host_snapshot, 'resources', lambda: {'load': [.1, .2, .3]})
    monkeypatch.setattr(host_snapshot, 'gpu', lambda: [])
    caps = host_snapshot.collect('pimux', resources_only=True)
    assert caps['sessions']['reason'] == caps['network']['reason'] == 'not_requested'
    assert caps['resources']['data']['load'] == [.1, .2, .3]


def test_cancelling_background_request_reaps_lingering_child(tmp_path):
    import threading
    pidfile = tmp_path / 'pid'
    cancel = threading.Event()
    child = 'import os,sys,time; open(sys.argv[1],"w").write(str(os.getpid())); time.sleep(30)'

    async def run():
        task = asyncio.create_task(hosts.exchange([sys.executable, '-c', child, str(pidfile)],
                                                  b'', 30, cancel=cancel))

        async def interrupt():
            while not pidfile.exists() or not pidfile.read_text():
                await asyncio.sleep(.01)
            cancel.set()
            with pytest.raises(ConnectionAbortedError):
                await task
        await asyncio.wait_for(interrupt(), 5)
    asyncio.run(run())
    with pytest.raises(ProcessLookupError):
        os.kill(int(pidfile.read_text()), 0)


def test_first_create_ignores_unmanaged_files_and_custom_runtimes(tmp_path, monkeypatch):
    from remote_workspace import installed_workspace

    monkeypatch.setenv('HOME', str(tmp_path))
    cfg = tmp_path / '.config/pimux'
    cfg.mkdir(parents=True)
    exe = tmp_path / '.local/bin/pimux'
    exe.parent.mkdir(parents=True)
    for path, source in ((exe, 'bin/pimux'), (cfg / 'shell.bash', 'lib/shell.bash'),
                         (cfg / 'tmux.conf', 'config/tmux.conf')):
        path.write_bytes((ROOT / source).read_bytes())
        path.chmod(0o755 if path == exe else 0o644)
    assert installed_workspace('pimux') == (cfg / 'tmux.conf', 'en')
    assert installed_workspace('default') == installed_workspace('other') == (None, None)
    (cfg / 'runtime.conf').write_text('/usr/bin/tmux\ndefault\n/usr/bin/tmux\n')
    assert installed_workspace('pimux') == (None, None)
    (cfg / 'runtime.conf').unlink()
    (cfg / 'tmux.conf').chmod(0o666)
    assert installed_workspace('pimux') == (None, None)
    (cfg / 'tmux.conf').chmod(0o644)
    (cfg / 'tmux.conf').write_text('set -g prefix C-b\n')
    assert installed_workspace('pimux') == (None, None)
    (cfg / 'tmux.conf').unlink()
    (cfg / 'tmux.conf').symlink_to(ROOT / 'config/tmux.conf')
    assert installed_workspace('pimux') == (None, None)


def test_remote_session_tree_is_one_read_and_checks_metadata(monkeypatch):
    import remote_workspace
    from workspace_connection import read_tree
    records = []
    for index in range(50):
        records.append(f'${index}\t@{index}\t%{index}\t0\t0\t0\t实验 {index}\ttrain\tpython\t/data/set {index}\t0\t1\tC-b')
    calls = []

    def fake_tmux(socket, *args):
        calls.append((socket, *args))
        return '\n'.join(records)

    monkeypatch.setattr(remote_workspace, 'tmux', fake_tmux)
    rows = remote_workspace.session_tree('pimux')
    assert len(rows) == 50 and len(calls) == 1 and calls[0][:3] == ('pimux', 'list-panes', '-a')
    data = dict(identity=['a' * 32, 'me', 10], instance=['a' * 36, 123, 456], sessions=rows)
    assert read_tree(data)['sessions'][-1]['panes'][0][4:] == ['train', 'python', '/data/set 49', False, True]
    for index, invalid in [(0, '1'), (4, '\0'), (6, []), (7, 1)]:
        malformed = copy.deepcopy(data)
        malformed['sessions'][0]['panes'][0][index] = invalid
        with pytest.raises(ValueError):
            read_tree(malformed)


def display_picker(view, width=108, height=20):
    from rich.console import Console
    console = Console(width=width, height=height, color_system=None, highlight=False)
    with console.capture() as output:
        console.print(view.render(width, height))
    return output.get()


def picker(tmp_path):
    from workspaces_ui import Dashboard
    rows = [entry(tmp_path, hid) for hid in ('alpha', 'beta', 'gamma')]
    view = Dashboard(rows, [])
    sessions = [
        dict(id='$0', name='common', panes=[['@0', '%0', 0, 0, 'run', 'bash', '/tmp', False, True]]),
        dict(id='$1', name='实验', panes=[
            ['@4', '%3', 0, 0, 'train', 'python', '/work/model v2', False, True],
            ['@4', '%4', 0, 1, 'train', 'tail', '/work/monitor/logs', False, False],
        ]),
    ]
    for hid in ('alpha', 'beta'):
        tree = dict(instance=['a' * 36, 123, 456], identity=['a' * 32, hid, 1000], sessions=sessions)
        view.deliver_tree(hid, tree)
    return view


def test_dashboard_search_scope_restoration_and_pane_targets(tmp_path):
    view = picker(tmp_path)
    try:
        assert view.selected == ('alpha', '', '', '')
        for key in '/BETA 127.0':
            view.on_key(key)
        assert [row.key[0] for row in view.rows()] == ['beta']
        assert not view.on_key('KEY_ENTER')
        origin = ('beta', '$0', '', '')
        assert view.selected == origin and view.query == ''
        for key in '/实验 LOGS tail':
            view.on_key(key)
        assert view.selected == ('beta', '$1', '@4', '%4')
        assert 'monitor/logs' in display_picker(view)
        assert view.on_key('KEY_ENTER')
        assert view.pending == ('attach', view.selected, view.trees['beta']['instance'])
        view.pending = None
        view.on_key('KEY_ESCAPE')
        assert view.selected == origin
        for key in '/nothing':
            view.on_key(key)
        assert not view.on_key('KEY_ENTER') and view.pending is None
        assert 'No match' in display_picker(view)
        view.on_key('KEY_ESCAPE')
        view.on_key('KEY_DOWN')
        view.on_key('KEY_LEFT')
        assert view.selected == ('beta', '', '', '')
        view.on_key('KEY_UP')
        view.on_key('KEY_ENTER')
        assert view.selected == ('alpha', '$0', '', '')
        for key in ('KEY_LEFT', 'KEY_DOWN', 'KEY_ENTER'):
            view.on_key(key)
        assert view.selected == ('beta', '$1', '', '')
    finally:
        view.close()


def test_detach_redraws_selection_without_waiting_for_a_network_read(tmp_path, monkeypatch):
    from threading import Event

    view = picker(tmp_path)
    gate = Event()
    try:
        view.on_key('KEY_ENTER')
        selected = view.selected
        link = view.links[selected[0]]
        tree = view.trees[selected[0]]
        calls = []

        def refresh(cancel):
            assert gate.wait(timeout=5)
            return tree

        monkeypatch.setattr(link, 'run', lambda action, **kw: calls.append(action))
        monkeypatch.setattr(link, 'refresh', refresh)
        assert view.on_key('KEY_ENTER')
        view.execute(None)
        assert calls == ['attach'] and view.selected == selected
        view.refresh()
        assert selected[0] in view.jobs and not view.jobs[selected[0]].done()
        assert 'Sessions' in display_picker(view) and view.selected == selected
        assert view.on_key('KEY_LEFT') is False and not view.in_sessions
        gate.set()
        view.jobs[selected[0]].result(timeout=5)
        view.refresh()
        assert not view.in_sessions and not view.manual_refresh
    finally:
        gate.set()
        view.close()


def test_pinned_servers_survive_multiple_open_pickers_and_remain_local(tmp_path):
    first, second = picker(tmp_path), picker(tmp_path)
    try:
        first.on_key('j')
        first.on_key('p')
        assert first.rows()[0].key == first.selected == ('beta', '', '', '')
        second.on_key('KEY_END')
        second.on_key('p')
        assert second.preferences.pinned == ['gamma', 'beta']
        assert second.preferences.pins.stat().st_mode & 0o777 == 0o600
        first.on_key('p')
        assert first.preferences.pinned == ['gamma']
        assert not first.preferences.last.exists()
        assert not first.jobs and not second.jobs
    finally:
        first.close()
        second.close()


@pytest.mark.parametrize('width', [43, 80, 84, 122])
def test_dashboard_mouse_keyboard_and_confirmation_fit_both_layouts(tmp_path, width):
    from rich.cells import cell_len
    view = picker(tmp_path)

    def mouse(x, y):
        return type('Mouse', (), {'name': 'MOUSE_LEFT', 'mouse_xy': (x, y)})()

    try:
        assert 'Remote servers' in display_picker(view, width, 13)
        assert not view.on_key(mouse(7, 4))
        assert view.selected == ('beta', '$0', '', '')
        display_picker(view, width, 13)
        # The first four cells open the selected session's pane list at any width.
        assert not view.on_key(mouse(2, 4))
        assert view.in_panes and view.selected == ('beta', '$1', '@4', '%3')
        text = display_picker(view, width, 13)
        assert 'Pane 1' in text and 'common' not in text and text.count('▌') == 1
        assert view.on_key(mouse(7, 4))
        assert view.pending[1] == ('beta', '$1', '@4', '%4')
        view.pending = None
        view.on_key('KEY_LEFT')
        view.on_key('x')
        lines = display_picker(view, width, 9).splitlines()
        assert len(lines) == 9 and all(cell_len(line) <= width for line in lines)
        assert '$1' in lines[-2] and 'beta / pimux' in lines[-2] and '实验' in lines[-2]
        assert 'confirm close' in lines[-1]
        assert not view.on_key(mouse(0, 0)) and not view.prompt
        assert view.pending is None
    finally:
        view.close()


@pytest.mark.parametrize('lang,shortcut,direction', [('zh', '-', 'vertical'), ('en', 'v', 'horizontal')])
def test_picker_splits_a_single_pane_from_the_footer_and_selects_the_new_id(
        tmp_path, monkeypatch, lang, shortcut, direction):
    from rich.cells import cell_len
    monkeypatch.setenv('PIMUX_LANGUAGE', lang)
    view = picker(tmp_path)
    try:
        view.on_key('KEY_ENTER')
        old = view.trees['alpha']
        view.links['alpha'].identity = old['identity']
        tree = copy.deepcopy(old)
        for session in tree['sessions']:
            session['prefix'] = 'C-a'
        tree['sessions'][0]['panes'].append(['@0', '%8', 0, 1, 'run', 'bash', '/tmp', False, False])
        calls = []

        def run(operation, **kwargs):
            calls.append((operation, kwargs))
            return dict(result='%8', tree=tree)

        monkeypatch.setattr(view.links['alpha'], 'run', run)
        monkeypatch.setattr(view.links['alpha'], 'refresh', lambda: pytest.fail('unnecessary second read'))
        line = display_picker(view, 80, 24).splitlines()[-1]
        label = '上下分屏' if lang == 'zh' else 'Split →'
        col = cell_len(line[:line.index(shortcut + ' ' + label)])
        assert not view.click((col - 1, 23)) and not view.pending
        assert view.click((col + 3, 23))
        assert view.pending == (direction, ('alpha', '$0', '@0', '%0'), old['instance'])
        view.execute(None)
        assert len(calls) == 1 and calls[0][0] == 'split'
        assert calls[0][1]['single'] and calls[0][1]['target'] == ['$0', '@0', '%0']
        assert calls[0][1]['direction'] == direction and calls[0][1]['with_tree']
        assert view.in_panes and view.selected == ('alpha', '$0', '@0', '%8')
        assert display_picker(view, 80, 24).count('▌') == 1
        assert view.on_key('KEY_ENTER')
        assert view.pending == ('attach', view.selected, tree['instance'])
    finally:
        view.close()


def test_lost_split_reply_recovers_by_listing_only(tmp_path, monkeypatch):
    view = picker(tmp_path)
    try:
        view.on_key('KEY_ENTER')
        link = view.links['alpha']
        changed = copy.deepcopy(view.trees['alpha'])
        link.identity = changed['identity']
        for session in changed['sessions']:
            session['prefix'] = 'C-a'
        changed['sessions'][0]['panes'].append(['@0', '%8', 0, 1, 'run', 'bash', '/tmp', False, False])
        calls = []

        def run(operation, **kwargs):
            calls.append(operation)
            if operation == 'split':
                assert kwargs['with_tree']
                raise ConnectionError('Reply lost after split')
            assert operation == 'list'
            return changed

        with monkeypatch.context() as patch:
            patch.setattr(link, 'process', object())
            patch.setattr(link, 'run', run)
            assert view.on_key('v')
            view.execute(None)
            assert calls == ['split', 'list']
            assert view.trees['alpha'] == changed
            assert view.selected == ('alpha', '', '', '') and not view.pending
            assert view.on_key('v') is False and not view.pending
    finally:
        view.close()


def test_workspace_edits_require_a_bound_host_and_a_matching_snapshot(tmp_path, monkeypatch):
    from workspace_connection import Workspace
    link = Workspace(entry(tmp_path))
    instance = ['a' * 36, 123, 456]
    account = ['b' * 32, 'me', 1000]
    tree = dict(identity=account, instance=instance, sessions=[])
    calls = []

    def run(operation, **kwargs):
        calls.append(operation)
        return response

    def request():
        return link.change('split', instance=instance, target=['$0', '@1', '%2'], direction='vertical')

    monkeypatch.setattr(link, 'run', run)
    with pytest.raises(ValueError, match='open workspace'):
        request()
    assert not calls
    link.identity = account
    for response in (
            None, dict(result='%3'), dict(result='%3', tree=tree, extra=True),
            dict(result=['%3'], tree=tree), dict(result='$3', tree=tree),
            dict(result='%3', tree=dict(tree, identity=[account[0], 'other', 1001])),
            dict(result='%3', tree=dict(tree, instance=['a' * 36, 123, 789])),
            dict(result='%3', tree=dict(tree, instance=None)),
            dict(result='%3', tree=dict(tree, sessions=[{}]))):
        calls.clear()
        with pytest.raises(ValueError):
            request()
        assert calls == ['split'] and link.identity == account


def test_session_split_does_not_guess_or_follow_a_stale_click(tmp_path):
    view = picker(tmp_path)
    try:
        view.on_key('KEY_ENTER')
        original = display_picker(view, 80, 12).splitlines()[-1]
        x = original.index('v Split')
        # A background update can replace the only pane under the session.
        tree = copy.deepcopy(view.trees['alpha'])
        tree['sessions'][0]['panes'][0][1] = '%77'
        view.deliver_tree('alpha', tree)
        assert not view.click((x, 11)) and not view.pending
        assert 'changed' in view.message
        assert view.on_key('v')
        assert view.pending[1] == ('alpha', '$0', '@0', '%77')
        view.pending = None
        view.on_key('KEY_DOWN')
        assert 'Split' not in display_picker(view, 80, 12).splitlines()[-1]
        assert not view.on_key('-') and not view.pending and view.in_panes
        assert 'Choose a pane' in view.message
        view.on_key('KEY_DOWN')
        assert view.on_key('-') and view.pending[1] == ('alpha', '$1', '@4', '%4')
        view.pending = None
        view.on_key('KEY_LEFT')
        for key in '/v-':
            assert not view.on_key(key) and not view.pending
        assert view.query == 'v-'
    finally:
        view.close()


def test_picker_is_silent_until_an_explicit_timing_request(tmp_path, monkeypatch):
    import workspaces_ui
    measured = []

    def measure(host, cancel):
        measured.append(host['host_id'])
        return 'ok', 5, time.time()

    monkeypatch.setattr(workspaces_ui, 'probe', measure)
    view = picker(tmp_path)
    view.trees.clear()
    try:
        display_picker(view)
        for key in ('j', 'k', 'KEY_END', '?', 'q'):
            view.on_key(key)
            display_picker(view)
            assert view.refresh() is False
        assert not view.probe_job and not measured
        view.on_key('t')
        view.probe_job[1].result(timeout=2)
        assert view.refresh() and measured == ['gamma']
        assert '5 ms' in display_picker(view)
        assert view.refresh() is False
        view.latencies['gamma'] = 'ok', 5, time.time() - 301
        assert view.refresh() and '5 ms' not in display_picker(view)
        assert not view.refresh() and measured == ['gamma'] and not view.probe_job
    finally:
        view.close()


def test_opt_in_timing_reuses_cache_and_skips_proxyjump(tmp_path, monkeypatch):
    import host_latency
    from ssh_discovery import profile
    cfg = tmp_path / 'ssh config'
    cfg.write_text('Host gpu\n  HostName example.invalid\n  ProxyJump gateway\n')
    host = profile('gpu', cfg)
    assert host_latency.probe(host)[:2] == ('proxy', None)
    monkeypatch.setattr(host_latency, 'measure', lambda *args: pytest.fail('measured again'))
    assert host_latency.probe(host)[:2] == ('proxy', None)
    assert host_latency.probe(entry(tmp_path))[:2] == ('pending', None)


def test_changed_ssh_include_invalidates_old_tcp_timing(tmp_path, monkeypatch):
    import host_latency
    from ssh_discovery import profile
    config, child = tmp_path / 'config', tmp_path / 'lab.conf'
    config.write_text(f'Include "{child}"\n')
    child.write_text('Host lab\n  HostName original.invalid\n')
    host = profile('lab', config)
    clock = time.time()
    calls = []

    def fake_timing(host, cancel, frozen):
        assert frozen != str(config)
        calls.append(host['host_id'])
        return 'ok', len(calls)

    monkeypatch.setattr(host_latency, 'measure', fake_timing)
    monkeypatch.setattr(host_latency.time, 'time', lambda: clock)
    assert host_latency.probe(host)[:2] == ('ok', 1)
    assert host_latency.probe(host)[:2] == ('ok', 1)
    child.write_text('Host lab\n  HostName replacement.invalid\n')
    assert host_latency.probe(host)[:2] == ('pending', None)
    clock += 3
    assert host_latency.probe(host)[:2] == ('ok', 2)


@pytest.mark.parametrize('change', ['none', 'user', 'instance', 'socket', 'pane', 'deliberate'])
def test_reconnect_restores_only_the_verified_cursor_without_replaying_actions(tmp_path, monkeypatch, change):
    view = picker(tmp_path)
    try:
        for key in ('KEY_ENTER', 'KEY_DOWN', 'KEY_RIGHT', 'KEY_DOWN', 'KEY_DOWN'):
            view.on_key(key)
        focus = ('alpha', '$1', '@4', '%4')
        assert view.selected == focus
        tree = copy.deepcopy(view.trees['alpha'])
        if change == 'user':
            tree['identity'][1] = 'other'
        if change == 'instance':
            tree['instance'][2] += 100
        if change == 'socket':
            view.links['alpha'].tmux_socket = 'default'
        if change == 'pane':
            tree['sessions'][1]['panes'].pop()
        view.forget_tree('alpha', None if change == 'deliberate' else 'connection lost')
        assert view.selected == ('alpha', '', '', '') and not view.pending
        monkeypatch.setattr(view.links['alpha'], 'open', lambda: tree)
        monkeypatch.setattr(view.links['alpha'], 'run', lambda *a, **k: pytest.fail('No automatic action'))
        assert view.on_key('KEY_ENTER')
        view.execute(None)
        assert not view.interrupted and not view.pending
        if change == 'none':
            assert view.selected == focus and focus in [row.key for row in view.rows()]
            assert 'Reconnected' in display_picker(view)
        elif change == 'deliberate':
            assert view.selected == ('alpha', '$0', '', '')
        else:
            assert view.selected == ('alpha', '', '', '')
            assert 'Previous target changed' in display_picker(view)
    finally:
        view.close()


def test_open_resource_panels_mark_expiry_once_without_background_gpu_requests(tmp_path):
    view = picker(tmp_path)
    try:
        caps = snapshot(entry(tmp_path))['capabilities']
        caps['gpu']['data'] = [dict(index=0, name='card', memory_total_mib=8192, memory_used_mib=1024)]
        for hid in view.trees:
            view.snapshots[hid] = time.monotonic(), caps
        assert not view.on_key('G')
        assert display_picker(view).count('7.0 GiB') == 2
        view.snapshots['alpha'] = time.monotonic() - 61, caps
        assert view.refresh() and not view.refresh()
        body = display_picker(view)
        assert body.count('7.0 GiB') == 1 and 'Stale · r to refresh' in body
        assert not view.on_key('q')
        view.snapshots['alpha'] = time.monotonic(), caps
        assert not view.on_key('g')
        view.refresh()
        view.snapshots['alpha'] = time.monotonic() - 61, caps
        assert view.refresh() and not view.refresh()
        assert 'Stale snapshot' in display_picker(view) and not view.resource_jobs
    finally:
        view.close()


def test_dashboard_cached_resources_keep_exact_pane_and_do_not_show_zero_for_unknown(tmp_path):
    view = picker(tmp_path)
    try:
        for key in ('KEY_ENTER', 'KEY_DOWN', 'KEY_RIGHT', 'KEY_DOWN', 'KEY_DOWN'):
            view.on_key(key)
        key = view.selected
        assert key == ('alpha', '$1', '@4', '%4')
        caps = snapshot(entry(tmp_path))['capabilities']
        caps['gpu']['data'] = [dict(index=2, name='GPU-X', memory_used_mib=None, memory_total_mib=12000)]
        view.snapshots['alpha'] = time.monotonic(), caps
        assert not view.on_key('g')
        rendered = display_picker(view)
        assert 'Memory unavailable' in rendered and 'GPU-X' in rendered and '0 / 12000' not in rendered
        for width in (43, 84, 115):
            view.on_key('KEY_END')
            header = display_picker(view, width, 9).splitlines()[1]
            assert all(word in header for word in ('实验', '$1', '@4', '%4', 'tail'))
            assert 'python' not in header
        assert not view.resource_jobs
        assert not view.on_key('KEY_ESCAPE') and view.selected == key
        view.on_key('g')
        assert view.on_key('KEY_ENTER') and view.pending[1] == key
    finally:
        view.close()


def test_connected_overview_skips_closed_servers_keeps_results_separate(tmp_path, monkeypatch):
    view = picker(tmp_path)
    calls = []

    def read(hid, cancel):
        calls.append(hid)
        caps = snapshot(entry(tmp_path, hid))['capabilities']
        caps['gpu']['data'] = [dict(index=0, name='x', memory_total_mib=80000, memory_used_mib=None),
                               dict(index=1, name='y', memory_total_mib=8192, memory_used_mib=2048)]
        if hid == 'beta':
            caps['gpu']['data'] = []
        return caps

    for hid, link in view.links.items():
        monkeypatch.setattr(link, 'resources', lambda cancel, key=hid: read(key, cancel))
    try:
        assert not view.on_key('G')
        for job in view.resource_jobs.values():
            job.result(timeout=3)
        assert view.refresh()
        assert sorted(calls) == ['alpha', 'beta']
        text = display_picker(view)
        assert '#1  6.0 GiB' in text and 'gamma' not in text
        assert '—' in next(line for line in text.splitlines() if 'beta' in line)
        view.on_key('KEY_DOWN')
        view.on_key('KEY_ENTER')
        assert view.selected == ('beta', '$0', '', '') and not view.panel
        view.on_key('G')
        assert not view.resource_jobs and len(calls) == 2
        view.on_key('q')
        assert view.selected == ('beta', '$0', '', '')
    finally:
        view.close()


@pytest.mark.parametrize('peer, state', [
    ({'Active': True, 'CurAddr': 'internal:1', 'Relay': 'sea'}, 'direct'),
    ({'Active': True, 'PeerRelay': 'private:123:vni:2', 'Relay': 'sea'}, 'peer_relay'),
    ({'Active': True, 'Relay': 'sea'}, 'derp'),
    ({'Active': False, 'Relay': 'sea'}, 'idle'),
    ({'Active': False, 'Online': False, 'Relay': 'sea'}, 'offline'),
    ({'Relay': 'sea'}, 'unknown'),
    ({'Active': True, 'Relay': 123}, 'unknown'),
])
def test_tailscale_state_is_scoped_to_one_active_peer(peer, state):
    from ssh_route import tail_peer
    target = dict(peer, TailscaleIPs=['100.64.0.8', 'fd7a:115c:a1e0::a'], DNSName='node.example.ts.net.')
    status = {'BackendState': 'Running', 'Peer': {'key': target}}
    for name in ('100.64.0.8', 'node.example.ts.net', 'NODE', 'fd7a:115c:a1e0:0:0:0:0:a'):
        assert tail_peer(status, name) == state
    assert tail_peer(status, 'other') == 'unmatched'
    status['Peer']['other'] = {'DNSName': 'node.different.ts.net.'}
    assert tail_peer(status, 'node') == 'ambiguous'
    assert tail_peer({'BackendState': 'Stopped'}, 'node') == 'stopped'
    assert tail_peer([], 'node') == 'unavailable'


def test_route_preview_resolves_jump_chain_without_login_or_tunnel(tmp_path, monkeypatch, capsys):
    import ssh_route
    from ssh_discovery import profile
    from workspaces_ui import Dashboard
    cfg = tmp_path / 'lab config'
    marker = tmp_path / 'unwanted-command'
    cfg.write_text(f'''Host gpu
    User remote
    HostName gpu.internal
    ProxyJump student@edge:2200,gate
    RemoteForward 6001 127.0.0.1:8000
    LocalForward 7001 127.0.0.1:9000
    DynamicForward 5001
    LocalCommand touch {marker}
    PermitLocalCommand yes
    IdentityFile ~/.ssh/private-key
Host edge
    HostName edge.example.test
Host gate
    User scientist
    HostName gate.internal
    Port 2222
''')
    requested = []
    monkeypatch.setattr(ssh_route, 'tailscale_status', lambda name, cancel: requested.append(name) or 'direct')
    original = hosts.exchange

    async def local_only(args, *rest, **kwargs):
        assert args[:2] == ['/usr/bin/ssh', '-G']
        assert 'CanonicalizeHostname=no' in args and 'PermitLocalCommand=no' in args
        return await original(args, *rest, **kwargs)

    monkeypatch.setattr(hosts, 'exchange', local_only)
    assert hosts.main(['--ssh-config', str(cfg), 'route', 'gpu', '--json']) == 0
    response = capsys.readouterr().out
    data = json.loads(response)
    assert requested == ['edge.example.test'] and not marker.exists()
    assert [hop['alias'] for hop in data['route']] == ['edge', 'gate', 'gpu']
    assert data['route'][0]['user'] == 'student' and data['route'][0]['port'] == 2200
    assert data['route'][1]['user'] == 'scientist' and data['route'][1]['port'] == 2222
    assert data['forwards'] == {'localforward': 1, 'remoteforward': 1, 'dynamicforward': 1}
    assert '127.0.0.1' not in response and 'private-key' not in response and str(cfg) not in response

    view = Dashboard([profile('gpu', cfg)], [])
    try:
        assert not view.on_key('i')
        view.route_job[1].result(timeout=5)
        assert view.refresh()
        body = display_picker(view)
        assert 'Jump 1' in body and 'Jump 2' in body and 'Tailscale · first hop' in body
        assert 'forwards off' in body
        assert not view.trees and not view.jobs and not view.probe_job
        view.on_key('KEY_ESCAPE')
        assert not view.panel
    finally:
        view.close()


def test_route_nested_jump_and_invalid_configuration_fail_closed(tmp_path, monkeypatch):
    import ssh_route
    from ssh_discovery import profile
    path = tmp_path / 'config'
    path.write_text('Host gpu\n  ProxyJump inner\nHost inner\n  ProxyJump edge\nHost edge\n  HostName edge.example.test\n')
    host = profile('gpu', path)
    hops, _ = ssh_route.ssh_path(host)
    assert [hop['alias'] for hop in hops] == ['edge', 'inner', 'gpu']
    path.write_text('Host gpu\n ProxyJump inner\nHost inner\n ProxyJump gpu\n')
    with pytest.raises(ValueError, match='loop'):
        ssh_route.ssh_path(host)
    path.write_text('Host gpu\n Match exec "exit 0"\n')
    monkeypatch.setattr(ssh_route, 'settings', lambda *a, **k: pytest.fail('uninspected settings'))
    with pytest.raises(ValueError, match='execution directives'):
        ssh_route.ssh_path(host)
    assert ssh_route.parse_jump('ssh://user@[fd7a:115c:a1e0::a]:2233') == ('fd7a:115c:a1e0::a', 'user', 2233)


def test_jump_diagnostics_never_copy_private_logs(tmp_path):
    from ssh_route import ssh_failure
    (tmp_path / 'hop-0.log').write_text('Connection closed by UNKNOWN port 65535\n')
    (tmp_path / 'hop-1.log').write_text('unrelated detail\n')
    (tmp_path / 'hop-2.log').write_text('sensitive content\nHost key verification failed.\n')
    (tmp_path / 'hop-2.alias').write_text('edge')
    assert ssh_failure(tmp_path) == ('host_key_error', 'Jump 1 (edge) · SSH host key verification failed')
    (tmp_path / 'hop-2.alias').write_text('\x1b[2J')
    assert ssh_failure(tmp_path) == ('host_key_error', 'Jump 1 · SSH host key verification failed')


def test_picker_tab_keeps_a_filtered_pane_for_resource_review(tmp_path):
    view = picker(tmp_path)
    try:
        for key in '/beta':
            view.on_key(key)
        assert not view.on_key('KEY_TAB')
        assert view.selected == ('beta', '', '', '') and not view.query and not view.pending
        assert not view.on_key('KEY_ENTER')
        for key in '/0.1 tail':
            view.on_key(key)
        assert not view.on_key('\t')
        selected = ('beta', '$1', '@4', '%4')
        assert view.selected == selected and not view.editing and view.search_origin is None
        assert selected in [row.key for row in view.rows()]
        assert 'monitor/logs' in display_picker(view)
        caps = snapshot(entry(tmp_path))['capabilities']
        caps['gpu']['data'] = [dict(index=3, name='GPU', memory_used_mib=512, memory_total_mib=8192)]
        view.snapshots['beta'] = time.monotonic(), caps
        assert not view.on_key('g')
        assert '7.5 GiB free' in display_picker(view)
        view.resource_errors['beta'] = 'read failed'
        assert 'Last successful snapshot' in display_picker(view)
        assert view.on_key('KEY_ENTER') and view.pending[1] == selected
        view.pending = None
        for key in '/nothing':
            view.on_key(key)
        assert not view.on_key('KEY_TAB') and view.editing and not view.pending
        view.on_key('KEY_ESCAPE')
        assert view.selected == selected
    finally:
        view.close()


@pytest.mark.parametrize('lang', ['en', 'zh'])
def test_picker_names_one_machine_and_distinguishes_pane_programs(tmp_path, monkeypatch, lang):
    monkeypatch.setenv('PIMUX_LANGUAGE', lang)
    view = picker(tmp_path)
    try:
        for key in ('KEY_ENTER', 'KEY_DOWN', 'KEY_RIGHT', 'KEY_DOWN', 'KEY_DOWN'):
            view.on_key(key)
        for width in (43, 62, 83, 84, 105):
            rendered = display_picker(view, width, 16)
            assert 'SSH' in rendered.splitlines()[0] and '测试 alpha' in rendered.splitlines()[0]
            assert not any(label in rendered for label in ('beta', 'gamma', 'common', '2/3', '│'))
            assert rendered.count('▌') == 1 and '实验' in rendered.splitlines()[2]
            assert 'python' in rendered and 'tail' in rendered
            assert view.selected == ('alpha', '$1', '@4', '%4')
    finally:
        view.close()


def test_server_actions_are_contextual_bilingual_and_keep_the_selected_target(tmp_path, monkeypatch):
    from types import SimpleNamespace
    view = picker(tmp_path)
    monkeypatch.setenv('PIMUX_LANGUAGE', 'en')
    try:
        assert not view.on_key(':')
        assert 'Find an action' in display_picker(view)
        assert not {'split-horizontal', 'attach', 'close'} & {node.identity for node in view.palette.choices()}
        for key in '切换会话 套接字':
            assert not view.on_key(key)
        assert view.palette.selected == 'socket'
        assert not view.on_key('KEY_ESCAPE') and not view.pending
        assert view.selected == ('alpha', '', '', '')
        view.on_key('KEY_ENTER')
        assert not view.on_key('\x10')
        for key in '关闭':
            view.on_key(key)
        assert not view.on_key('KEY_ENTER')
        assert view.prompt[0] == 'close' and view.prompt[1] == ('alpha', '$0', '', '')
        view.on_key('KEY_ESCAPE')
        assert not view.pending
        for key in '/logs':
            view.on_key(key)
        view.on_key('KEY_TAB')
        monkeypatch.setenv('PIMUX_LANGUAGE', 'zh')
        view.on_key(':')
        for key in 'split left':
            view.on_key(key)
        assert '左右分屏' in display_picker(view, 58, 9)
        view.deliver_tree('alpha', {**view.trees['alpha'], 'instance': ['b' * 36, 999, 10]})
        assert not view.on_key('KEY_ENTER')
        assert '已变更' in display_picker(view)
        assert not view.pending
        assert not view.on_key(':')
        for key in 'gpu':
            view.on_key(key)
        view.snapshots['alpha'] = time.monotonic(), snapshot(entry(tmp_path))['capabilities']
        display_picker(view)
        assert not view.on_key(SimpleNamespace(name='MOUSE_LEFT', mouse_xy=(3, 2)))
        assert view.panel == 'resources' and not view.pending
    finally:
        view.close()


def test_action_search_without_servers_cannot_trigger_a_connection(tmp_path):
    from workspaces_ui import Dashboard
    view = Dashboard([], [])
    try:
        view.on_key(':')
        assert not {'connect', 'route', 'close', 'gpu'} & {node.identity for node in view.palette.choices()}
        for key in 'local sessions':
            view.on_key(key)
        assert view.on_key('KEY_ENTER') and view.pending[0] == 'local'
    finally:
        view.close()


def test_list_channel_only_reads_and_binds_every_reply(monkeypatch):
    import io
    import remote_workspace
    calls = []

    def fake(request):
        calls.append(request)
        if request['socket'] == 'default':
            raise ValueError('tmux restarted')
        return dict(sessions=['one\ntwo'])

    monkeypatch.setattr(remote_workspace, 'perform', fake)
    requests = [['a' * 32, 'pimux', None], ['b' * 32, 'default', ['host', 'user', 12]]]
    stream = io.BytesIO(b''.join(json.dumps(r).encode() + b'\n' for r in requests))
    output = io.StringIO()
    remote_workspace.list_requests(stream, output)
    assert [json.loads(s) for s in output.getvalue().splitlines()] == [
        ['a' * 32, {'sessions': ['one\ntwo']}, None], ['b' * 32, None, 'tmux restarted']]
    assert calls == [dict(operation='list', socket=s, identity=i) for _, s, i in requests]
    for invalid in (b'{"operation":"create"}\n', b'[]', b'a' * 4096 + b'\n', b'["bad","foo",null]\n'):
        with pytest.raises(ValueError):
            remote_workspace.list_requests(io.BytesIO(invalid), output)
    assert len(calls) == 2


def test_cancelled_read_cannot_supply_a_new_socket_or_a_new_refresh():
    from threading import Event
    from workspace_connection import ListStream
    # Hold half a response across a cancellation, including an escaped newline.
    script = r"""
import json, os, sys
nonce, sock, _ = json.loads(sys.stdin.readline())
line = json.dumps([nonce, {'old': 'one\ntwo'}, None]) + '\n'
os.write(1, line[:16].encode())
sys.stdin.readline()
os.write(1, line[16:].encode())
nonce, sock, _ = json.loads(sys.stdin.readline())
print(json.dumps([nonce, {'socket': sock}, None]), flush=True)
"""
    with subprocess.Popen([sys.executable, '-I', '-S', '-c', script],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        try:
            stream = ListStream(process)
            cancel = Event()

            def tick():
                if stream.buffer:
                    cancel.set()

            with pytest.raises(ConnectionAbortedError):
                stream.read('pimux', None, 2, cancel, tick)
            assert len(stream.buffer) == 16 and stream.pending
            os.write(process.stdin.fileno(), b'\n')
            assert stream.read('default', None, 2, None, None) == {'socket': 'default'}
            assert not stream.buffer and stream.pending is None
        finally:
            process.terminate()


@pytest.mark.parametrize('fault,expected', [
    ("print('[1,2,3]')", ValueError),
    ("print('[]\\n[]')", ValueError),
    ("print('x'*1100000)", ValueError),
    ("print('['*3000+']'*3000)", ValueError),
    ("print('partial',end='')", ConnectionError),
    ("import time;time.sleep(5)", TimeoutError),
])
def test_verified_list_stream_rejects_unbound_oversize_or_missing_frames(fault, expected):
    from workspace_connection import ListStream
    script = 'import sys; sys.stdin.readline(); ' + fault
    with subprocess.Popen([sys.executable, '-I', '-S', '-c', script], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        try:
            with pytest.raises(expected):
                ListStream(process).read('pimux', None, .5 if expected == TimeoutError else 3, None, None)
        finally:
            process.terminate()


def test_interrupted_reader_startup_sends_the_remaining_bytes_once(monkeypatch):
    from threading import Event
    from workspace_connection import ListStream
    script = r"""
import json, sys
assert sys.stdin.buffer.read(8192) == b'a' * 4096 + b'b' * 4096
nonce, sock, _ = json.loads(sys.stdin.buffer.readline())
print(json.dumps([nonce, {'socket': sock}, None]), flush=True)
"""
    with subprocess.Popen([sys.executable, '-I', '-S', '-c', script],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        try:
            stream = ListStream(process, b'a' * 4096 + b'b' * 4096)
            cancel = Event()
            write = os.write

            def partial(fd, data):
                if fd == process.stdin.fileno():
                    cancel.set()
                    return write(fd, data[:4096])
                return write(fd, data)

            with monkeypatch.context() as patch:
                patch.setattr(os, 'write', partial)
                with pytest.raises(ConnectionAbortedError):
                    stream.read('pimux', None, 2, cancel, None)
            assert stream.source == b'b' * 4096 and stream.pending is None
            assert stream.read('default', None, 2, None, None) == {'socket': 'default'}
            assert not stream.source
        finally:
            process.terminate()
