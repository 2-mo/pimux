"""Real OpenSSH/container acceptance; a supplied fixture manifest is mandatory."""
import asyncio
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest
import hosts
import access_preview
import ssh_discovery
from workspace_connection import Workspace

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def endpoints():
    path = os.environ.get('PIMUX_SSH_FIXTURE_MANIFEST')
    if not path:
        pytest.skip('requires two explicitly started disposable SSH fixtures')
    manifest = json.loads(Path(path).read_text())
    assert len(manifest['hosts']) == 2
    assert all(row['address'] == '127.0.0.1' for row in manifest['hosts'])
    assert all(name.startswith('pimux-ssh-fixture-') for name in manifest['containers'].values())
    def docker(*args):
        binary = os.environ.get('PIMUX_FIXTURE_DOCKER', 'docker')
        result = subprocess.run([binary, *args], capture_output=True, text=True, timeout=10)
        assert result.returncode == 0, result.stderr
        return result.stdout
    def mode(value):
        docker('exec', manifest['containers']['beta'], 'python3', '-c',
               'from pathlib import Path; import sys; Path("/tmp/fixture-mode").write_text(sys.argv[1])', value)
    def panes():
        return {(name, socket): docker('exec', name, 'runuser', '-u', 'fixture', '--', 'tmux', '-L', socket,
                             'list-panes', '-a', '-F', '#{session_name}|#{window_id}|#{pane_id}|#{pane_pid}')
                for name in manifest['containers'].values() for socket in ('pimux', 'untouched')}
    before = panes()
    mode('normal')
    try:
        yield manifest, mode, docker
    finally:
        mode('normal')
        assert panes() == before


def fetch(rows): return asyncio.run(hosts.aggregate(rows))


def test_two_real_servers_keep_duplicate_sessions_and_resources_separate(endpoints, tmp_path):
    manifest, _, _ = endpoints
    rows = fetch(manifest['hosts'])
    assert [row['status'] for row in rows] == ['connected', 'connected'], rows
    assert len({row['snapshot']['node_id'] for row in rows}) == 2
    for row in rows:
        caps = row['snapshot']['capabilities']
        assert caps['sessions']['data'] == [{'id': '$0', 'name': 'shared', 'windows': 1}]
        assert caps['resources']['status'] == caps['network']['status'] == 'available'
        assert caps['gpu']['status'] == 'unavailable'
    rendered = hosts.render(rows)
    assert 'alpha/pimux/$0 shared' in rendered and 'beta/pimux/$0 shared' in rendered
    config = tmp_path / 'hosts.json'
    config.write_text(json.dumps({'version': 1, 'hosts': manifest['hosts']}))
    result = subprocess.run([sys.executable, str(ROOT / 'lib/hosts.py'), '--config', str(config),
                             'inspect', 'alpha', 'beta', '--json'], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr + result.stdout
    assert [row['host_id'] for row in json.loads(result.stdout)['hosts']] == ['alpha', 'beta']


@pytest.mark.parametrize('fault', ['version', 'bad_data', 'pollution', 'flood', 'stderr_flood', 'huge_number'])
def test_real_ssh_rejects_protocol_faults_without_losing_the_healthy_host(endpoints, fault):
    manifest, mode, _ = endpoints
    mode(fault)
    rows = fetch(manifest['hosts'])
    assert rows[0]['status'] == 'connected', rows
    assert rows[1]['status'] == 'protocol_error' and rows[1]['snapshot'] is None, rows


def test_real_timeout_isolated_from_other_host_and_permission_is_explicit(endpoints):
    manifest, mode, _ = endpoints
    mode('timeout')
    start = time.monotonic()
    rows = fetch([manifest['hosts'][0], {**manifest['hosts'][1], 'timeout': 1}])
    assert time.monotonic() - start < 4
    assert [row['status'] for row in rows] == ['connected', 'timeout'], rows
    mode('denied')
    rows = fetch(manifest['hosts'])
    assert [row['status'] for row in rows] == ['connected', 'connected'], rows
    assert rows[1]['snapshot']['capabilities']['sessions']['status'] == 'permission_denied'
    assert rows[1]['snapshot']['capabilities']['network']['status'] == 'available'


def test_real_host_key_and_node_identity_mismatch_are_rejected_without_writes(endpoints, tmp_path):
    manifest, _, _ = endpoints
    empty = tmp_path / 'unknown_hosts'
    empty.write_text('')
    bad = {**manifest['hosts'][1], 'known_hosts': str(empty)}
    rows = fetch([manifest['hosts'][0], bad])
    assert [row['status'] for row in rows] == ['connected', 'host_key_error'], rows
    assert empty.read_bytes() == b'' and list(tmp_path.iterdir()) == [empty]
    first_key = Path(manifest['hosts'][0]['known_hosts']).read_text().splitlines()[0].split(' ', 1)[1]
    wrong = f'[127.0.0.1]:{manifest["hosts"][1]["port"]} {first_key}\n'
    empty.write_text(wrong)
    rows = fetch([manifest['hosts'][0], bad])
    assert [row['status'] for row in rows] == ['connected', 'host_key_error'], rows
    assert empty.read_text() == wrong
    bad = {**manifest['hosts'][1], 'node_id': '0' * 32}
    rows = fetch([manifest['hosts'][0], bad])
    assert [row['status'] for row in rows] == ['connected', 'identity_mismatch'], rows


def test_real_cancellation_reaps_client_and_bounded_remote_query(endpoints, tmp_path):
    manifest, mode, docker = endpoints
    mode('slow_query')
    name = manifest['containers']['beta']
    docker('exec', name, 'rm', '-f', '/tmp/slow-query-pid')
    config = tmp_path / 'hosts.json'
    config.write_text(json.dumps({'version': 1, 'hosts': manifest['hosts']}))
    process = subprocess.Popen([sys.executable, str(ROOT / 'lib/hosts.py'), '--config', str(config),
                                'inspect', 'beta'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 5
        pid = ''
        while time.monotonic() < deadline:
            pid = docker('exec', name, 'python3', '-c',
                         'from pathlib import Path; p=Path("/tmp/slow-query-pid"); print(p.read_text() if p.exists() else "")').strip()
            if pid: break
            time.sleep(.05)
        assert pid.isdigit(), process.communicate(timeout=2)
        children = subprocess.run(['pgrep', '-P', str(process.pid)], capture_output=True, text=True).stdout.split()
        assert children
        process.send_signal(signal.SIGTERM)
        _, error = process.communicate(timeout=3)
        assert process.returncode == 143, error
        for child in children:
            with pytest.raises(ProcessLookupError): os.kill(int(child), 0)
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            alive = docker('exec', name, 'python3', '-c',
                           'from pathlib import Path; import sys; print(Path("/proc", sys.argv[1]).exists())', pid).strip()
            if alive == 'False': break
            time.sleep(.1)
        assert alive == 'False'
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=3)


def test_disconnected_endpoint_does_not_hide_the_other_server(endpoints):
    manifest, mode, _ = endpoints
    # A real SSH channel closes without a snapshot. Unlike an unlistened local
    # socket, this has the same deterministic meaning on macOS and Linux.
    mode('disconnect')
    rows = fetch(manifest['hosts'])
    assert rows[0]['status'] == 'connected' and rows[1]['status'] == 'ssh_error', rows


def test_existing_ssh_aliases_and_include_work_without_reentering_connection_details(endpoints, tmp_path):
    manifest, _, _ = endpoints
    include = tmp_path / 'hosts included.conf'
    include.write_text(''.join(f'Host {row["host_id"]}_alias\n HostName 127.0.0.1\n Port {row["port"]}\n'
                              for row in manifest['hosts']))
    original = (f'Include {json.dumps(str(include))}\nHost *\n User fixture\n'
                f' IdentityFile {json.dumps(manifest["hosts"][0]["identity_file"])}\n'
                f' UserKnownHostsFile {json.dumps(manifest["hosts"][0]["known_hosts"])}\n'
                ' GlobalKnownHostsFile /dev/null\n StrictHostKeyChecking yes\n BatchMode yes\n IdentitiesOnly yes\n IdentityAgent none\n')
    config = tmp_path / 'ssh config'
    config.write_text(original)
    rows = [ssh_discovery.resolve_alias(alias, [config]) for alias in ('alpha_alias', 'beta_alias')]
    result = fetch(rows)
    assert [row['status'] for row in result] == ['connected', 'connected'], result
    assert len({row['snapshot']['node_id'] for row in result}) == 2
    assert all(row['host_key'] and row['snapshot']['account']['name'] == 'fixture' for row in result)
    assert config.read_text() == original
    command = subprocess.run([sys.executable, str(ROOT / 'lib/hosts.py'), '--ssh-config', str(config),
                              'inspect', 'alpha_alias', 'beta_alias', '--json'], capture_output=True, text=True, timeout=15)
    assert command.returncode == 0, command.stderr + command.stdout


@pytest.mark.parametrize('gateway_key', ['known', 'unknown', 'wrong', 'two_jumps', 'cancel'])
def test_real_proxyjump_uses_openssh_configuration_and_verified_keys(endpoints, tmp_path, monkeypatch, gateway_key):
    manifest, mode, docker = endpoints
    alpha, beta = manifest['containers']['alpha'], manifest['containers']['beta']
    beta_ip = docker('inspect', '-f', '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}', beta).strip()
    alpha_ip = docker('inspect', '-f', '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}', alpha).strip()
    public = ' '.join(docker('exec', beta, 'cat', '/fixture/host_key.pub').split()[:2])
    known = tmp_path / 'jump known_hosts'
    gateway_entries = Path(manifest['hosts'][0]['known_hosts']).read_text()
    if gateway_key == 'unknown': gateway_entries = ''
    elif gateway_key == 'wrong': gateway_entries = f'[127.0.0.1]:{manifest["hosts"][0]["port"]} {public}\n'
    known.write_text(gateway_entries + f'[{beta_ip}]:2222 {public}\n')
    if gateway_key == 'two_jumps':
        alpha_public = ' '.join(docker('exec', alpha, 'cat', '/fixture/host_key.pub').split()[:2])
        with known.open('a') as stream: stream.write(f'[{alpha_ip}]:2222 {alpha_public}\n')
    known_before = known.read_bytes()
    marker, control = tmp_path / 'local-command-fired', tmp_path / 'persistent-control'
    config = tmp_path / 'jump config'
    config.write_text(f'Host gateway\n HostName 127.0.0.1\n Port {manifest["hosts"][0]["port"]}\n'
        f' StrictHostKeyChecking no\n UpdateHostKeys yes\n PermitLocalCommand yes\n LocalCommand touch {marker}\n'
        f' ControlMaster auto\n ControlPersist 600\n ControlPath {control}\n'
        f'Host target\n HostName {beta_ip}\n Port 2222\n ProxyJump gateway\n'
        f'Host *\n User fixture\n IdentityFile {json.dumps(manifest["hosts"][0]["identity_file"])}\n'
        f' UserKnownHostsFile {json.dumps(str(known))}\n GlobalKnownHostsFile /dev/null\n'
        ' StrictHostKeyChecking yes\n BatchMode yes\n IdentitiesOnly yes\n IdentityAgent none\n')
    if gateway_key == 'two_jumps':
        config.write_text(config.read_text().replace('ProxyJump gateway\n', 'ProxyJump gateway,second_gateway\n') +
                          f'Host second_gateway\n HostName {alpha_ip}\n Port 2222\n StrictHostKeyChecking no\n')
    change = ('from pathlib import Path; import os,signal,sys; p=Path("/etc/ssh/sshd_config"); '
              's=p.read_text(); p.write_text(s.replace("AllowTcpForwarding no", "AllowTcpForwarding local") + "\\nPermitOpen " + sys.argv[1] + ":2222\\n"); '
              'os.kill(int(Path("/run/sshd/fixture.pid").read_text()), signal.SIGHUP)')
    original = docker('exec', alpha, 'cat', '/etc/ssh/sshd_config')
    traces = []
    exchange = hosts.exchange
    async def capture(*args, **kwargs):
        result = await exchange(*args, **kwargs)
        traces.append(result[2].decode(errors='replace'))
        return result
    monkeypatch.setattr(hosts, 'exchange', capture)
    try:
        permits = beta_ip if gateway_key != 'two_jumps' else beta_ip + ':2222 ' + alpha_ip
        docker('exec', alpha, 'python3', '-c', change, permits)
        host = ssh_discovery.resolve_alias('target', [config])
        if gateway_key == 'cancel':
            mode('slow_query')
            docker('exec', beta, 'rm', '-f', '/tmp/slow-query-pid')
            process = subprocess.Popen([sys.executable, str(ROOT / 'lib/hosts.py'), '--ssh-config', str(config),
                                        'inspect', 'target'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    pid = docker('exec', beta, 'python3', '-c',
                        'from pathlib import Path; p=Path("/tmp/slow-query-pid"); print(p.read_text() if p.exists() else "")').strip()
                    if pid: break
                    time.sleep(.05)
                assert pid.isdigit()
                table = subprocess.run(['ps', '-axo', 'pid=,ppid='], capture_output=True, text=True, check=True).stdout
                edges = [tuple(map(int, line.split())) for line in table.splitlines()]
                descendants = {process.pid}
                for _ in range(8): descendants |= {child for child, parent in edges if parent in descendants}
                descendants.remove(process.pid)
                assert len(descendants) >= 2
                process.terminate()
                _, error = process.communicate(timeout=3)
                assert process.returncode == 143, error
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    alive = []
                    for child in descendants:
                        try: os.kill(child, 0); alive.append(child)
                        except ProcessLookupError: pass
                    if not alive: break
                    time.sleep(.05)
                assert not alive
            finally:
                if process.poll() is None: process.kill(); process.communicate(timeout=3)
            return
        row = asyncio.run(hosts.fetch_host(host))
        if gateway_key in {'known', 'two_jumps'}:
            assert row['status'] == 'connected', (row, '\n'.join(traces))
            assert row['snapshot']['node_id'] == manifest['hosts'][1]['node_id']
            assert row['host_key']['fingerprint'] == asyncio.run(hosts.fetch_host(manifest['hosts'][1]))['host_key']['fingerprint']
            workspace = Workspace(host)
            try:
                assert workspace.open()['identity'][0] == row['snapshot']['node_id']
                assert workspace.peer_key == row['host_key']
                master = workspace.process
                assert workspace.resources()['resources']['data']['memory_total_kib'] > 0
                assert workspace.process is master
            finally:
                workspace.close()
            if gateway_key == 'known':
                # A saved destination may reuse a discovered gateway. The
                # destination has its own identity and host-key record.
                from saved_servers import record
                from types import SimpleNamespace
                trust = Path.home() / '.config/pimux/known_hosts'
                trust.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                trust.write_text(f'[{beta_ip}]:2222 {public}\n')
                gateway = ssh_discovery.resolve_alias('gateway', [config])
                saved = record(dict(address=beta_ip, user='fixture', port='2222', name='via gateway',
                                    identity_file=manifest['hosts'][1]['identity_file'], jump='gateway'),
                               {'gateway': SimpleNamespace(host=gateway)})
                workspace = Workspace(saved)
                try:
                    assert workspace.open()['identity'][0] == manifest['hosts'][1]['node_id']
                    assert workspace.peer_key == row['host_key']
                finally:
                    workspace.close()
                assert trust.read_text() == f'[{beta_ip}]:2222 {public}\n'
        else:
            assert row['status'] == 'host_key_error' and row['snapshot'] is None, row
            assert 'Jump 1 (gateway)' in row['reason'], row
            with pytest.raises(ValueError, match=r'Jump 1 \(gateway\)'):
                Workspace(host).open()
        assert known.read_bytes() == known_before
        assert not marker.exists() and not control.exists()
    finally:
        docker('exec', alpha, 'python3', '-c',
               'from pathlib import Path; import os,signal,sys; Path("/etc/ssh/sshd_config").write_text(sys.argv[1]); os.kill(int(Path("/run/sshd/fixture.pid").read_text()),signal.SIGHUP)', original)


def test_real_public_key_preview_is_idempotent_read_only_and_verifies_target(endpoints, tmp_path):
    manifest, _, docker = endpoints
    host = manifest['hosts'][0]
    name = manifest['containers']['alpha']
    before = docker('exec', name, 'cat', '/home/fixture/.ssh/authorized_keys')
    public = Path(host['identity_file'] + '.pub')
    for _ in range(2):
        result = asyncio.run(access_preview.preview(host, public, home=tmp_path))
        assert result['status'] == 'already_listed', result
        assert result['connection']['host_key'] and not result['writes_supported']
        assert not result['requires_write_confirmation']
        assert result['connection']['snapshot']['account']['name'] == 'fixture'
    other = tmp_path / 'proposed_key'
    subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(other)], check=True)
    missing = asyncio.run(access_preview.preview(host, Path(str(other) + '.pub'), home=tmp_path))
    assert missing['status'] == 'authorization_missing' and missing['requires_write_confirmation']
    assert not missing['writes_supported']
    assert docker('exec', name, 'cat', '/home/fixture/.ssh/authorized_keys') == before


def test_remote_stderr_cannot_forge_verified_host_fingerprint(endpoints, monkeypatch):
    manifest, mode, _ = endpoints
    expected = asyncio.run(hosts.fetch_host(manifest['hosts'][1]))['host_key']
    assert expected
    mode('forged_stderr')
    captured = []
    exchange = hosts.exchange
    async def capture(*args, **kwargs):
        result = await exchange(*args, **kwargs)
        captured.append(result[2])
        return result
    monkeypatch.setattr(hosts, 'exchange', capture)
    row = asyncio.run(hosts.fetch_host(manifest['hosts'][1]))
    assert b'SHA256:BBBBBBBB' in b''.join(captured)
    assert row['status'] == 'connected' and row['host_key'] == expected


def test_unreachable_listener_is_bounded_and_keeps_the_healthy_snapshot(endpoints):
    import socket
    manifest, _, _ = endpoints
    with socket.socket() as reserve:
        reserve.bind(('127.0.0.1', 0))
        port = reserve.getsockname()[1]
        start = time.monotonic()
        rows = fetch([manifest['hosts'][0], {**manifest['hosts'][1], 'port':port, 'timeout':1}])
    assert time.monotonic() - start < 3
    assert rows[0]['status'] == 'connected' and rows[0]['snapshot'] is not None
    # Linux refuses this port immediately; the tested Darwin stack may time out.
    assert rows[1]['status'] in {'ssh_error', 'timeout'} and rows[1]['snapshot'] is None


def test_list_requests_reuse_a_single_verified_channel(endpoints, monkeypatch):
    manifest, _, docker = endpoints
    workspace = Workspace(manifest['hosts'][1])
    try:
        before = workspace.open()
        master = workspace.process
        assert len(master.args[-1]) < 512 and master.args[-1].endswith('--lists')
        assert workspace.lists.source
        monkeypatch.setattr(workspace, '_command', lambda *a, **k: pytest.fail('extra SSH channel'))
        for _ in range(5):
            assert workspace.refresh() == before
        assert not workspace.lists.source
        assert workspace.switch_socket()['instance'] is None
        assert workspace.switch_socket() == before
        assert workspace.process is master and master.poll() is None
        # A live list is required. A cached tree must not pass this test.
        docker('exec', manifest['containers']['beta'], 'runuser', '-u', 'fixture', '--',
               'tmux', '-L', 'pimux', 'rename-session', '-t', '=shared', 'renamed')
        try:
            assert workspace.refresh()['sessions'][0]['name'] == 'renamed'
        finally:
            docker('exec', manifest['containers']['beta'], 'runuser', '-u', 'fixture', '--',
                   'tmux', '-L', 'pimux', 'rename-session', '-t', '=renamed', 'shared')
        assert workspace.refresh() == before
    finally:
        workspace.close()
    assert master.poll() is not None and master.stdin.closed and master.stdout.closed


def test_workspace_keeps_its_verified_connection_through_a_short_stall(endpoints):
    """Freeze a disposable server long enough to miss several one-second probes."""
    manifest, _, docker = endpoints
    beta = manifest['containers']['beta']
    workspace = Workspace(manifest['hosts'][1])
    try:
        before = workspace.open()
        master = workspace.process
        docker('pause', beta)
        try:
            time.sleep(4)
        finally:
            docker('unpause', beta)
        assert workspace.refresh() == before
        assert workspace.process is master and master.poll() is None
    finally:
        workspace.close()


def test_workspace_actions_stale_targets_and_lost_transport(endpoints):
    manifest, _, docker = endpoints
    a, b = (Workspace(host) for host in manifest['hosts'])
    try:
        first, second = a.open(), b.open()
        assert first['identity'] != second['identity']
        assert first['sessions'] == second['sessions']
        master = b.process
        caps = b.resources()
        assert caps['resources']['data']['memory_total_kib'] > 0
        assert caps['network']['reason'] == caps['sessions']['reason'] == 'not_requested'
        assert b.process is master and master.poll() is None
        assert b.switch_socket()['instance'] is None and b.tmux_socket == 'default'
        assert b.switch_socket()['sessions'] == second['sessions']
        assert b.tmux_socket == b.host['socket'] == 'pimux' and b.process is master
        session_id, layout = b.change('create', instance=second['instance'], name='实验 一')
        experiment = next(s for s in layout['sessions'] if s['name'] == '实验 一')
        assert experiment['id'] == session_id
        wid, pane, *_ = experiment['panes'][0]
        target = [experiment['id'], wid, pane]
        created, layout = b.change('split', instance=second['instance'], target=target,
                                   direction='horizontal', single=True)
        panes = next(s for s in layout['sessions'] if s['id'] == experiment['id'])['panes']
        assert created != pane and {p[1] for p in panes} == {created, pane}
        assert all(p[0] == wid and p[6] == experiment['panes'][0][6] for p in panes)
        # A second client cannot replay a stale single-pane shortcut.
        with pytest.raises(ValueError, match='target changed'):
            b.change('split', instance=second['instance'], target=target, direction='vertical', single=True)
        assert next(s for s in b.refresh()['sessions'] if s['id'] == experiment['id'])['panes'] == panes
        assert a.refresh()['sessions'] == first['sessions']
        # A pane from a different session must not be accepted by tmux's target resolution.
        with pytest.raises(ValueError):
            b.run('split', instance=second['instance'], target=['$0', wid, pane], direction='vertical')
        def beta_tmux(*args):
            return docker('exec', manifest['containers']['beta'], 'runuser', '-u', 'fixture', '--',
                          'tmux', '-L', 'pimux', *args).strip()
        view = beta_tmux('new-session', '-d', '-t', experiment['id'], '-s', 'workspace-view',
                         '-P', '-F', '#{session_id}')
        beta_tmux('set-option', '-t', view, '@pimux_view', experiment['name'])
        beta_tmux('set-option', '-t', view, '@pimux_origin', experiment['id'])
        assert all(s['id'] != view for s in b.refresh()['sessions'])
        result, layout = b.change('close', instance=second['instance'], target=[experiment['id'], '', ''])
        assert result is None and layout['sessions'] == second['sessions']
        assert beta_tmux('list-sessions', '-F', '#{session_name}') == 'shared'
        assert b.refresh()['sessions'] == second['sessions']
        with pytest.raises(ValueError):
            b.run('close', instance=second['instance'], target=[experiment['id'], '', ''])
        b.process.kill()
        b.process.wait(timeout=3)
        with pytest.raises(ConnectionError):
            b.run('close', instance=second['instance'], target=['$0', '', ''])
        assert b.open()['sessions'] == second['sessions']
    finally:
        a.close()
        b.close()


def test_workspace_refuses_changed_node_and_recycled_session_ids(endpoints):
    manifest, _, _ = endpoints
    host = manifest['hosts'][0]
    other = Workspace({**host, 'node_id': manifest['hosts'][1]['node_id']})
    with pytest.raises(ValueError, match='Machine ID'):
        other.open()
    assert other.process is None

    # Use a separate initially empty socket. Restarting tmux there reuses $0.
    workspace = Workspace({**host, 'socket': 'workspace-restart'})
    try:
        assert workspace.open()['instance'] is None
        sid, old = workspace.change('create', instance=None, name='original')
        assert sid == '$0' and old['instance']
        _, empty = workspace.change('close', instance=old['instance'], target=['$0', '', ''])
        assert not empty['sessions']
        workspace.run('create', name='replacement')
        new = workspace.refresh()
        assert old['instance'] != new['instance'] and new['sessions'][0]['id'] == '$0'
        with pytest.raises(ValueError, match='server changed'):
            workspace.run('close', instance=old['instance'], target=['$0', '', ''])
        assert workspace.refresh()['sessions'][0]['name'] == 'replacement'
        workspace.run('close', instance=new['instance'], target=['$0', '', ''])
    finally:
        workspace.close()


def test_home_remote_dashboard_attaches_detaches_and_confirms_close(endpoints, tmp_path):
    import fcntl
    import select
    import struct
    import termios
    manifest, _, docker = endpoints
    config = Path.home() / '.config/pimux'
    config.mkdir(parents=True, exist_ok=True)
    (config / 'hosts.json').write_text(json.dumps({'version': 1, 'hosts': manifest['hosts']}))
    (config / 'language').write_text('en\n')
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 32, 140, 0, 0))
    mode = termios.tcgetattr(slave)
    env = {**os.environ, 'TERM': 'xterm-256color', 'PIMUX_LANGUAGE': 'en',
           'TMUX_TMPDIR': str(tmp_path)}
    process = subprocess.Popen([str(ROOT / 'bin/pimux')], env=env, stdin=slave, stdout=slave,
                               stderr=slave, start_new_session=True)
    output = bytearray()

    def send(keys):
        output.clear()
        os.write(master, keys)

    def expect(label):
        end = time.monotonic() + 12
        while label.encode() not in output and time.monotonic() < end:
            if select.select([master], [], [], .1)[0]:
                output.extend(os.read(master, 65536))
        assert label.encode() in output, output.decode(errors='replace')[-2200:]

    def remote(*args):
        return docker('exec', manifest['containers']['beta'], 'runuser', '-u', 'fixture', '--',
                      'tmux', '-L', 'pimux', *args).strip()

    def wait_attached():
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if remote('list-clients', '-F', '#{session_name}') == 'dashboard-test':
                break
            if select.select([master], [], [], .05)[0]:
                output.extend(os.read(master, 65536))
        else:
            pytest.fail('Selected SSH session was not attached: ' + output.decode(errors='replace')[-1500:])

    try:
        # Enter from the real home screen, using the same keys as a terminal user.
        expect('Session manager')
        send(b'b')
        expect('Fixture beta')
        send(b'\x1b[B\r')
        expect('SSH  /')
        expect('Sessions')
        expect('shared')
        send(b'n')
        expect('New session on')
        send(b'dashboard-test\r')
        expect('SSH  /')
        expect('dashboard-test')
        send(b'\r')
        wait_attached()
        expect('\x1b[?1049h')
        # No interposed shell screen between the picker and the SSH PTY.
        assert b'\x1b[?1049l' not in output
        initial = remote('display-message', '-p', '-t', '=dashboard-test:', '#{pane_pid}')
        send(b'\x02d')
        expect('Fixture beta')
        assert remote('display-message', '-p', '-t', '=dashboard-test:', '#{pane_pid}') == initial

        send(b'\r')
        wait_attached()
        # Drop only the authenticated connection inside this disposable endpoint.
        docker('exec', manifest['containers']['beta'], 'pkill', '-KILL', '-u', 'fixture', '-x', 'sshd')
        expect('Fixture beta')
        assert remote('display-message', '-p', '-t', '=dashboard-test:', '#{pane_pid}') == initial
        send(b'\r')
        expect('SSH  /')
        expect('dashboard-test')
        ordering = remote('list-panes', '-a', '-F', '#{session_name}').splitlines()
        # Reconnecting selects the first session, not its parent host row.
        send(b'\x1b[B' * ordering.index('dashboard-test') + b'\x1b[C\x1b[Bv')
        expect('Pane 1')
        assert remote('display-message', '-p', '-t', '=dashboard-test:', '#{window_panes}') == '2'
        send(b'\x1b[Dx')
        expect('Close session and its programs?')
        send(b'n')
        expect('Cancelled')
        assert remote('has-session', '-t', '=dashboard-test') == ''
        send(b'x')
        expect('Close session and its programs?')
        send(b'y')
        expect('SSH  /')
        expect('Fixture beta')
        assert remote('list-sessions', '-F', '#{session_name}') == 'shared'
        send(b'q')
        expect('Home')
        send(b'q')
        expect('Session manager')
        send(b'q')
        assert process.wait(timeout=6) == 0
        assert termios.tcgetattr(slave) == mode
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            from tests.test_pimux import wait_terminal
            wait_terminal(process, master, timeout=8)
        # Restore the disposable fixture even when a UI assertion fails.
        subprocess.run(['docker', 'exec', manifest['containers']['beta'], 'runuser', '-u', 'fixture', '--',
                        'tmux', '-L', 'pimux', 'kill-session', '-t', '=dashboard-test'], capture_output=True)
        os.close(master)
        os.close(slave)


def test_two_connected_servers_do_not_share_or_block_channels(endpoints):
    from workspaces_ui import Dashboard
    manifest, mode, _ = endpoints
    view = Dashboard(manifest['hosts'], [])
    processes = {}
    try:
        for hid in ('alpha', 'beta'):
            view.select_server(hid)
            assert view.on_key('KEY_ENTER')
            view.execute(None)
            assert view.selected == (hid, '$0', '', '')
            processes[hid] = view.links[hid].process
        assert len({p.pid for p in processes.values()}) == 2
        mode('timeout')
        assert not view.on_key('g')
        blocked = view.resource_jobs['beta']
        assert not view.on_key('KEY_ESCAPE')
        for key in ('KEY_LEFT', 'KEY_UP', 'KEY_ENTER', 'g'):
            assert not view.on_key(key)
        view.resource_jobs['alpha'].result(timeout=5)
        view.refresh()
        assert view.selected == ('alpha', '$0', '', '') and 'alpha' in view.snapshots
        assert not blocked.done() and 'beta' not in view.snapshots
        for hid, process in processes.items():
            assert view.links[hid].process is process and process.poll() is None
    finally:
        start = time.monotonic()
        view.close()
        assert time.monotonic() - start < 4
        assert all(process.poll() is not None for process in processes.values())


def test_parallel_terminals_choose_remote_windows_independently(endpoints, tmp_path):
    """Real SSH clients can choose different windows and detach together."""
    import fcntl
    import select
    import struct
    import termios
    from tests.test_pimux import wait_terminal
    manifest, _, docker = endpoints
    host = manifest['hosts'][0]
    config = tmp_path / 'parallel.json'
    config.write_text(json.dumps(dict(version=1, hosts=[host])))
    env = dict(os.environ, TERM='xterm-256color', TMUX_TMPDIR=str(tmp_path))
    clients = []

    def remote(*args):
        return docker('exec', manifest['containers']['alpha'], 'runuser', '-u', 'fixture', '--',
                      'tmux', '-L', 'pimux', *args).strip()

    def wait_for(test):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            if test():
                return
            for _, master, _, output in clients:
                if select.select([master], [], [], .02)[0]:
                    output.extend(os.read(master, 65536))
        pytest.fail(str([out[-850:] for _, _, _, out in clients]))

    def attach(keys, count):
        master, slave = os.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 110, 0, 0))
        process = subprocess.Popen([str(ROOT / 'bin/pimux'), 'hosts', '--config', str(config), 'manage'],
                                   env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        output = bytearray()
        clients.append((process, master, slave, output))
        wait_for(lambda: b'Remote servers' in output)
        output.clear()
        os.write(master, b'\r')
        wait_for(lambda: b'SSH  /' in output and b'Sessions' in output and b'shared' in output)
        output.clear()
        os.write(master, keys)
        wait_for(lambda: len(remote('list-clients', '-F', '#{client_name}').splitlines()) == count)
        return master

    extra = remote('new-window', '-d', '-t', '$0:', '-n', 'parallel-log', '-P', '-F',
                   '#{window_id}', 'exec sleep 300')
    try:
        remote('set-option', '-t', '$0', '@pimux_language', 'zh')
        initial = remote('list-panes', '-s', '-t', '$0:', '-F', '#{pane_id}:#{pane_pid}')
        first = attach(b'\r', 1)
        second = attach(b'/parallel-log\r', 2)
        state = remote('list-clients', '-F', '#{session_name} #{window_name} #{@pimux_origin}').splitlines()
        assert any(line.strip() == 'shared work' for line in state), state
        assert any(line.startswith('pimux-ssh-') and line.endswith(' parallel-log $0') for line in state), state
        assert remote('list-clients', '-f', '#{?@pimux_origin,1,0}', '-F',
                      '#{@pimux_language} #{@pimux_label}') == 'zh shared'
        os.write(second, b'\x02p')
        wait_for(lambda: remote('list-clients', '-F', '#{window_name}').splitlines() == ['work', 'work'])
        os.write(first, b'\x02n')
        wait_for(lambda: 'shared parallel-log' in remote('list-clients', '-F', '#{session_name} #{window_name}'))
        assert ' work' in remote('list-clients', '-F', '#{session_name} #{window_name}')
        assert remote('list-panes', '-s', '-t', '$0:', '-F', '#{pane_id}:#{pane_pid}') == initial
        attach(b'/parallel-log\r', 3)
        attach(b'/parallel-log\r', 4)
        for _, master, _, output in clients:
            output.clear()
            os.write(master, b'\x02d')
        wait_for(lambda: all(b'SSH  /' in output and b'Fixture alpha' in output and (b'Sessions' in output or b'Panes' in output)
                             for _, _, _, output in clients))
        for process, master, _, output in clients:
            os.write(master, b'qqq' if b'Panes' in output else b'qq')
            assert wait_terminal(process, master) == 0
        assert remote('list-sessions', '-F', '#{session_name}') == 'shared'
        assert remote('list-panes', '-s', '-t', '$0:', '-F', '#{pane_id}:#{pane_pid}') == initial
    finally:
        for process, master, slave, output in clients:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                wait_terminal(process, master)
            os.close(master)
            os.close(slave)
        remote('set-option', '-u', '-t', '$0', '@pimux_language')
        remote('kill-window', '-t', extra)




def test_manual_server_first_key_local_roundtrip_and_changed_key(endpoints, tmp_path):
    """Use real OpenSSH, an empty HOME and a normal 80x24 terminal."""
    import fcntl
    import select
    import struct
    import termios
    from tests.test_pimux import wait_terminal
    manifest, _, _ = endpoints
    host = manifest['hosts'][0]
    config = Path.home() / '.config/pimux'
    known = config / 'known_hosts'
    ssh = Path.home() / '.ssh'
    ssh.mkdir(mode=0o700)
    original = '# unrelated user configuration\n'
    (ssh / 'config').write_text(original)
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 80, 0, 0))
    mode = termios.tcgetattr(slave)
    env = dict(os.environ, TERM='xterm-256color', TMUX_TMPDIR=str(tmp_path), PIMUX_HOME_VIEW='servers',
               PIMUX_MOTION='on')
    # Model a local workstation even if the fixture runner itself uses SSH.
    for name in ('SSH_TTY', 'SSH_CONNECTION'):
        env.pop(name, None)
    process = subprocess.Popen([str(ROOT / 'bin/pimux')], env=env, stdin=slave, stdout=slave,
                               stderr=slave, start_new_session=True)
    output = bytearray()

    def see(keys, *labels):
        if keys:
            output.clear()
            os.write(master, keys)
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if all(label.encode() in output for label in labels):
                return
            if select.select([master], [], [], .05)[0]:
                output.extend(os.read(master, 65536))
        pytest.fail(str(labels) + output.decode(errors='replace')[-1800:])

    def masters():
        # The SSH master is in its own process group, directly under the picker.
        tree = subprocess.check_output(['ps', '-axo', 'pid=,ppid=,comm='], text=True)
        rows = [line.split(None, 2) for line in tree.splitlines()]
        family = {str(process.pid)}
        for _ in range(8):
            family.update(pid for pid, parent, _ in rows if parent in family)
        return {pid for pid, _, comm in rows if pid in family and Path(comm).name == 'ssh'}

    try:
        see(b'', 'Home', 'Add server')
        see(b'a', 'Add server', 'Address')
        target = f'fixture@127.0.0.1:{host["port"]}'
        see(target.encode() + b'\t\t\t\t\r', 'Jump host', 'Key file')
        see(b'\t' + host['identity_file'].encode() + b'\r', 'Save locally')
        see(b'\r', 'Home', 'Saved.', '127.0.0.1')
        inventory = hosts.read_config(config / 'hosts.json')
        assert len(inventory) == 1 and inventory[0]['port'] == host['port']
        assert not known.exists() and (ssh / 'config').read_text() == original
        assert fetch(inventory)[0]['status'] == 'host_key_error'
        assert not known.exists()
        see(b'\r', 'Connecting to', 'SHA256:', 'yes/no')
        assert b'\033[?1049l' not in output
        # Several animation frames would be due. The prompt owns the TTY.
        assert not select.select([master], [], [], .36)[0]
        see(b'no\r', 'Home', 'verification failed')
        assert not known.exists() or not known.read_bytes()
        see(b'\r', 'SHA256:', 'yes/no')
        see(b'yes\r', 'Reading sessions on', 'SSH  /', 'Sessions', 'shared')
        assert b'\033[?1049l' not in output
        assert known.is_file() and known.read_bytes()
        assert not (ssh / 'known_hosts').exists()
        saved = known.read_bytes()
        alive = masters()
        assert alive
        # The timeline is synchronous. Wait for the independent local ssh -G
        # preview to exit before comparing the remaining SSH processes.
        see(b'i', 'Connection details', 'Timing', 'Read sessions', 'Tailscale')
        see(b'i', 'SSH  /', 'Sessions', 'shared')
        assert masters() == alive and known.read_bytes() == saved
        see(b'\t', 'Session manager', 'Local')
        assert masters() == alive
        see(b'b', 'Home', 'Connected')
        see(b'\x1b[B\r', 'SSH  /', 'Sessions', 'shared')
        assert masters() == alive and known.read_bytes() == saved
        see(b'b', 'Home', 'Connected')
        see(b'd', 'Home', '127.0.0.1')
        assert not masters() & alive
        # A changed key must fail without prompting for replacement, even
        # during a deliberately initiated interactive workspace connection.
        other = Path(host['known_hosts']).read_text().splitlines()[1].split(' ', 1)[1]
        wrong = f'[127.0.0.1]:{host["port"]} {other}\n'
        known.write_text(wrong)
        see(b'\r', 'Home', 'verification failed')
        assert b'yes/no' not in output and known.read_text() == wrong
        os.write(master, b'q')
        assert wait_terminal(process, master) == 0 and termios.tcgetattr(slave) == mode
        assert (ssh / 'config').read_text() == original
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            wait_terminal(process, master, timeout=8)
        os.close(master)
        os.close(slave)


@pytest.mark.parametrize('key,phase,signal_no', [
    (b'\r', b'Reading sessions on', signal.SIGINT),
    (b'g', b'Reading resources from', signal.SIGINT),
    (b'\r', b'Reading sessions on', signal.SIGTERM),
])
def test_foreground_motion_cancels_without_losing_terminal_or_selection(endpoints, tmp_path, key, phase, signal_no):
    import fcntl
    import select
    import struct
    import termios
    from tests.test_pimux import wait_terminal

    manifest, mode, _ = endpoints
    mode('timeout')
    config = tmp_path / 'wait.json'
    config.write_text(json.dumps(dict(version=1, hosts=[manifest['hosts'][1]])))
    env = dict(os.environ, TERM='xterm-256color', PIMUX_MOTION='on', TMUX_TMPDIR=str(tmp_path))
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 80, 0, 0))
    original = termios.tcgetattr(slave)
    process = subprocess.Popen([str(ROOT / 'bin/pimux'), 'hosts', '--config', str(config), 'manage'],
                               env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    output = bytearray()

    def see(*parts):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            if all(part in output for part in parts):
                return
            if select.select([master], [], [], .05)[0]:
                output.extend(os.read(master, 65536))
        pytest.fail(output.decode(errors='replace')[-1200:])

    try:
        see(b'Remote servers', b'Fixture beta')
        output.clear()
        os.write(master, key)
        see(phase, b'Ctrl-C')
        output.clear()
        see(b'\0337\033[H', b'\0338')
        assert b'\033[?1049l' not in output
        children = subprocess.check_output(['pgrep', '-P', str(process.pid)]).split()
        output.clear()
        process.send_signal(signal_no)
        if signal_no == signal.SIGINT:
            see(b'Remote servers', b'Fixture beta', b'cancelled.', '▌'.encode())
            assert b'\033[?1049l' not in output
            os.write(master, b'q')
        assert wait_terminal(process, master, output=output) == (0 if signal_no == signal.SIGINT else 143)
        assert b'\033[?1049l' in output and termios.tcgetattr(slave) == original
        for child in children:
            with pytest.raises(ProcessLookupError):
                os.kill(int(child), 0)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            wait_terminal(process, master)
        os.close(master)
        os.close(slave)
