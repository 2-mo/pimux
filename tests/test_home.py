"""Terminal home, one-level navigation and locally owned SSH entries."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from rich.cells import cell_len
from rich.console import Console

import hosts
from saved_servers import endpoint, record
from ssh_discovery import profile
from workspaces_ui import Dashboard, server_list


def screen(view, width=80, height=24):
    terminal = Console(width=width, height=height, highlight=False, color_system=None)
    with terminal.capture() as captured:
        terminal.print(view.render(width, height))
    lines = captured.get().splitlines()
    assert len(lines) == height and all(cell_len(line) <= width for line in lines)
    return lines


def click(view, lines, label, x=12):
    index, = [i for i, row in enumerate(lines) if label in row]
    return view.on_key(SimpleNamespace(name='MOUSE_LEFT', mouse_xy=(x, index)))


def keys(view, *names):
    for name in names:
        assert not view.on_key(name)


def tree():
    return dict(identity=['a' * 32, 'remote-user', 1001], instance=['b' * 36, 13, 29], sessions=[
        dict(id='$2', name='evaluation', prefix='C-b', panes=[
            ['@1', '%0', 0, 0, 'plot', 'python', '/research/plot', False, True]]),
        dict(id='$5', name='training', prefix='C-b', panes=[
            ['@2', '%4', 1, 0, 'run', 'python', '/research/vision', False, True],
            ['@2', '%6', 1, 1, 'run', 'tail', '/research/logs', False, False]])])


@pytest.mark.parametrize('language', ['en', 'zh'])
def test_home_cards_distinguish_focus_connection_and_source_without_probes(tmp_path, monkeypatch, language):
    monkeypatch.setenv('PIMUX_LANGUAGE', language)
    monkeypatch.setattr('workspaces_ui.probe', lambda *args: pytest.fail('unexpected TCP probe'))
    addresses = [profile(n, tmp_path / 'config') for n in ('gpu', 'studio', 'manual', 'spare')]
    addresses[2] = dict(host_id='manual', name='compute', address='node.example', user='student',
                        jump='gateway', socket='pimux', timeout=5, port=22, node_id=None)
    view = Dashboard(addresses, [], home=True)
    try:
        a, b, c, hidden = view.links
        view.preferences.pinned = [a, b]
        view.preferences.hidden = [hidden]
        view.trees = {a: tree(), b: dict(tree(), sessions=tree()['sessions'][:1])}
        view.latencies[b] = ('ok', 12, 1)
        view.go_home(c)
        lines = screen(view)
        assert view.visible_hosts == [a, b, c] and not view.pending and not view.jobs
        assert sum('╭' in line for line in lines) == 3
        assert sum('●' in line for line in lines) == 2
        assert '○' in next(line for line in lines if '▌' in line)
        assert 'compute' in next(line for line in lines if '▌' in line)
        one = next(line for line in lines if '12 ms' in line)
        assert ('1 session ' if language == 'en' else '1 个会话') in one
        assert ('SSH config' if language == 'en' else 'SSH 自动识别') in one
        assert 'remote-user' in one
        manual = next(line for line in lines if 'gateway' in line)
        assert ('Manual' if language == 'en' else '手动添加') in manual
        assert 'training' not in str(lines)
        assert all(any(hit[3] == key for hit in view.hits) for key in (':local', ':all', ':add', ':hidden'))
        for key in (a, b, c):
            assert sum(hit[3] == key for hit in view.hits) == 4
        for width, height in ((38, 24), (80, 15), (43, 24), (80, 24)):
            lines = screen(view, width, height)
            assert ('╭' in str(lines)) == (width >= 43 and height == 24)
            assert view.place == c and sum('▌' in line for line in lines) == 1
        assert not click(view, lines, '12 ms')
        assert view.in_sessions and view.selected == (b, '$2', '', '')
        keys(view, 'KEY_LEFT')
        view.errors[c] = 'Access refused'
        assert click(view, screen(view), 'gateway')
        assert view.pending == ('connect', (c, '', '', ''), None)
        assert not view.jobs and not view.probe_job
    finally:
        view.close()


def test_session_cards_keep_program_path_and_selection_across_resize_search_and_click(tmp_path):
    view = Dashboard([profile('lab', tmp_path / 'config')], [], home=True)
    try:
        hid, = view.links
        data = tree()
        data['sessions'][1]['panes'][0][6] = '/data/' + '目录/' * 50 + '训练-run'
        view.deliver_tree(hid, data)
        view.select_session(hid)
        lines = screen(view, 48, 20)
        path_row, = [y for y, line in enumerate(lines) if '训练-run' in line]
        assert '…' in lines[path_row] and 'python' in lines[path_row]
        assert 'training' in lines[path_row - 1] and '2 panes' in lines[path_row - 1]
        assert not view.click((14, path_row - 2)) and not view.pending
        assert not view.click((2, path_row - 1)) and view.in_panes
        assert view.selected == (hid, '$5', '@2', '%4')
        assert '┃' not in str(screen(view))
        keys(view, 'KEY_LEFT')
        target = (hid, '$5', '', '')
        keys(view, '/', *'run')
        assert '┃' not in str(screen(view))
        keys(view, 'KEY_ESCAPE')
        for w, h in ((38, 9), (80, 13), (80, 24)):
            displayed = screen(view, w, h)
            assert view.selected == target and 'training' in next(line for line in displayed if '▌' in line)
            assert ('┃' in str(displayed)) == (h == 24)
        assert click(view, displayed, '训练-run') and view.pending == ('attach', target, data['instance'])
    finally:
        view.close()


@pytest.mark.parametrize('directory', [False, True])
def test_long_lists_stay_dense_and_old_card_clicks_do_not_cross_a_restart(tmp_path, directory):
    view = Dashboard([profile(f'lab-{n}', tmp_path / 'config') for n in range(4)], [], home=True)
    try:
        hid = next(iter(view.links))
        view.preferences.pinned = list(view.links)
        data = tree()
        data['sessions'] += [dict(data['sessions'][0], id=f'$1{n}', name=f'run-{n}') for n in range(12)]
        view.deliver_tree(hid, data)
        view.go_home(hid)
        assert '╭' not in str(screen(view))
        if directory:
            view.browse()
            assert '╭' not in str(screen(view))
        keys(view, 'KEY_ENTER', 'KEY_END')
        lines = screen(view)
        assert '┃' not in str(lines) and 'evaluation' in str(lines) and 'run-11' in str(lines)
        keys(view, 'KEY_HOME')
        view.deliver_tree(hid, tree())
        lines = screen(view)
        assert '┃' in str(lines) and view.selected[1] == '$2'
        view.deliver_tree(hid, dict(tree(), instance=['c' * 36, 42, 73]))
        assert not click(view, lines, 'training')
        assert not view.in_sessions and not view.pending
    finally:
        view.close()


@pytest.mark.parametrize('language', ['en', 'zh'])
def test_home_separates_detected_aliases_pins_and_hidden_servers(tmp_path, monkeypatch, language):
    from workspace_connection import Workspace
    monkeypatch.setenv('PIMUX_LANGUAGE', language)
    monkeypatch.setattr(Workspace, 'open', lambda *args: pytest.fail('unexpected SSH connection'))
    config = tmp_path / 'ssh config'
    content = 'Host *\n User test\nHost ' + ' '.join(f'lab-{i:02}' for i in range(18)) + '\n'
    config.write_text(content)
    view = Dashboard(*server_list([], [config]), home=True)
    try:
        lines = screen(view)
        assert sum('▌' in row for row in lines) == 1
        assert all('lab-' not in row for row in lines)
        assert '18' in next(row for row in lines if '▌' in row)
        assert view.at_home and not view.pending and not view.jobs
        keys(view, '/', *'lab-11', 'KEY_ESCAPE')
        assert view.at_home and view.place == ':all'
        keys(view, 'KEY_ENTER', '/', *'lab-11', 'KEY_TAB', 'p')
        pinned = view.selected
        assert view.links[pinned[0]].host['name'] == 'lab-11'
        keys(view, 'KEY_ESCAPE')
        assert view.at_home and view.selected == pinned
        lines = screen(view)
        assert 'lab-11' in next(row for row in lines if '▌' in row)
        assert 'lab-10' not in '\n'.join(lines)
        keys(view, 'KEY_DOWN', 'KEY_ENTER', '/', *'lab-10', 'KEY_TAB', 'h')
        assert all(row.title != 'lab-10' for row in view.hosts())
        assert not view.latencies and not view.jobs and view.probe_job is None
        second = Dashboard(*server_list([], [config]), home=True)
        try:
            assert second.selected == pinned
            keys(second, 'H')
            assert [row.title for row in second.hosts()] == ['lab-10']
            keys(second, 'h', 'KEY_ESCAPE')
            assert second.at_home and not second.preferences.hidden
            assert len(second.links) == 18
        finally:
            second.close()
        assert config.read_text() == content
        assert not view.pending and not view.preferences.last.exists()
    finally:
        view.close()


@pytest.mark.parametrize('width,height', [(38, 9), (43, 14), (80, 24), (84, 24), (160, 34)])
def test_home_one_focus_and_same_target_after_every_back_step(tmp_path, width, height):
    view = Dashboard([profile(name, tmp_path / 'config') for name in ('lab-a', 'lab-b', 'other')], [], home=True)
    try:
        a, b, _ = view.links
        view.preferences.pinned = [a, b]
        view.trees = {a: tree(), b: tree()}
        view.go_home(b)
        lines = screen(view, width, height)
        assert sum('▌' in line for line in lines) == 1
        assert not click(view, lines, 'lab-b')
        lines = screen(view, width, height)
        assert 'lab-b' in lines[0] and 'SSH' in lines[0]
        assert 'lab-a' not in str(lines) and 'Pane 1' not in str(lines)
        keys(view, 'KEY_DOWN', 'KEY_RIGHT', 'KEY_DOWN')
        target = (b, '$5', '@2', '%6')
        assert view.selected == target
        lines = screen(view, width, height)
        assert 'training' in str(lines) and 'evaluation' not in str(lines)
        assert 'lab-a' not in str(lines) and '│' not in str(lines)
        assert 'Pane 1' in next(line for line in lines if '▌' in line)
        assert sum('▌' in line for line in lines) == 1
        keys(view, '/', *'evaluation', 'KEY_ESCAPE')
        assert view.selected == target
        keys(view, 'KEY_LEFT')
        assert view.selected == (b, '$5', '', '') and not view.in_panes
        keys(view, 'KEY_RIGHT')
        assert view.selected == target
        keys(view, 'KEY_ESCAPE')
        keys(view, 'KEY_ESCAPE')
        assert view.at_home and view.selected == (b, '', '', '')
        keys(view, 'KEY_UP', 'KEY_ENTER')
        assert view.selected == (a, '$2', '', '')
        keys(view, 'b', 'KEY_DOWN', 'KEY_ENTER')
        assert view.selected == (b, '$5', '', '')
        assert view.on_key('KEY_ENTER') and view.pending[1] == view.selected
        assert set(view.trees) == {a, b}
    finally:
        view.close()


def test_connected_empty_workspace_stays_on_the_server_and_offers_create(tmp_path):
    view = Dashboard([profile('lab', tmp_path / 'config')], [], home=True)
    try:
        hid, = view.links
        view.trees[hid] = dict(tree(), sessions=[], instance=None)
        view.go_home(hid)
        keys(view, 'KEY_ENTER')
        lines = screen(view)
        assert 'SSH' in lines[0] and 'lab' in lines[0]
        assert 'New session' in next(row for row in lines if '▌' in row)
        assert not view.prompt and not view.pending
        assert not click(view, lines, 'New session')
        assert 'New session on lab' in str(screen(view))
        keys(view, 'KEY_ESCAPE')
        view.panel = 'details'
        assert 'Connection details' in screen(view)[0]
        keys(view, 'q', 'KEY_ESCAPE', 'n')
        assert view.in_sessions and 'New session on lab' in str(screen(view))
        keys(view, 'KEY_ESCAPE', 'b')
        assert view.at_home and not view.pending
    finally:
        view.close()


def test_add_review_cancel_edit_and_remove_without_connecting(tmp_path, monkeypatch):
    from workspace_connection import Workspace
    monkeypatch.setattr(Workspace, 'open', lambda *args: pytest.fail('unexpected SSH connection'))
    path = tmp_path / 'pimux/hosts.json'
    view = Dashboard([], [], home=True, inventory_path=path)
    try:
        assert view.place == ':add'
        assert not click(view, screen(view), 'Add server')
        keys(view, *'me@node.example:2222', 'KEY_ENTER')
        lines = screen(view)
        assert '2222' in str(lines) and 'node.example' in str(lines) and 'me' in str(lines)
        assert not path.exists() and view.editor.active == 'save'
        keys(view, 'KEY_ESCAPE')
        assert view.at_home and not path.exists()
        keys(view, 'a', *'me@node.example:2222', 'KEY_ENTER', 'KEY_ENTER')
        saved, = hosts.read_config(path)
        assert path.stat().st_mode & 0o777 == 0o600
        assert saved['address'] == 'node.example' and saved['user'] == 'me' and saved['port'] == 2222
        assert view.at_home and view.selected[0] == saved['host_id']
        assert not view.pending and not view.jobs and not view.trees
        keys(view, 'e', 'KEY_TAB', 'KEY_TAB', '\x15', '2', '2', 'KEY_TAB', '\x15', *'训练机', 'KEY_ENTER', 'KEY_ENTER')
        changed, = hosts.read_config(path)
        assert changed == dict(saved, port=22, name='训练机')
        keys(view, 'x', 'KEY_ENTER')
        assert hosts.read_config(path) == [changed]
        keys(view, 'x', 'y')
        assert not hosts.read_config(path) and not view.links and view.at_home
        assert not (Path.home() / '.ssh/config').exists()
    finally:
        view.close()


@pytest.mark.parametrize('alias', ['gate', 'lab_gate'])
def test_form_picks_a_jump_alias_internally_and_freezes_only_that_route(tmp_path, alias):
    from access_transport import configuration_digest, connection
    from ssh_route import ssh_path
    cfg = tmp_path / 'ssh-config'
    original = f'Host {alias}\n HostName edge.example\n User admin\n Port 2200\nHost *\n RemoteForward 9001 localhost:9000\n'
    cfg.write_text(original)
    path = tmp_path / 'hosts.json'
    view = Dashboard(*server_list([], [cfg]), home=True, inventory_path=path)
    try:
        keys(view, 'a', *'student@gpu.internal', *['KEY_TAB'] * 4, 'KEY_ENTER', 'KEY_TAB', 'KEY_ENTER')
        assert view.editor.choosing
        assert not click(view, screen(view), alias)
        keys(view, 'KEY_TAB', 'KEY_TAB', *'~/.ssh/lab key', 'KEY_ENTER', 'KEY_ENTER')
        host, = hosts.read_config(path)
        assert host['jump_config'] == str(cfg) and host['jump'] == alias
        assert host['identity_file'] == str(Path.home() / '.ssh/lab key')
        route, forwards = ssh_path(host)
        assert [(hop['hostname'], hop['user'], hop['port']) for hop in route] == [
            ('edge.example', 'admin', 2200), ('gpu.internal', 'student', 22)]
        assert not any(forwards.values()) and cfg.read_text() == original
        digest = configuration_digest(host)
        with connection(host) as (args, env, root):
            assert 'PIMUX_CONFIRM_NEW_HOST' not in env
            assert 'StrictHostKeyChecking=yes' in args
            assert str(root / 'saved.conf') in args
            assert 'IdentityFile "' in (root / 'saved.conf').read_text()
            cfg.write_text(original.replace('edge.example', 'other.example'))
            assert digest != configuration_digest(host)
            assert any('edge.example' in p.read_text() for p in root.glob('config-*'))
        cfg.write_text('Host unrelated\n HostName other.example\n')
        with pytest.raises(ValueError, match='no longer exists'):
            ssh_path(host)
        cfg.write_text(f'Match exec "false"\nHost {alias}\n HostName edge.example\n')
        with pytest.raises(ValueError, match='execution directives'):
            ssh_path(host)
    finally:
        view.close()


def test_saved_inventory_compares_the_selected_entry_before_overwriting(tmp_path):
    from ssh_route import ssh_path
    path = tmp_path / 'hosts.json'
    first = record(dict(address='student@[fd7a:115c:a1e0::1]:2200', user='u', port='22', name='lab',
                        jump='researcher@bastion.example:2222', identity_file=''), {})
    route, _ = ssh_path(first)
    assert route[0]['user'] == 'researcher' and route[0]['port'] == 2222
    assert route[1]['hostname'] == 'fd7a:115c:a1e0::1' and route[1]['port'] == 2200
    hosts.add_host(path, first)
    other = dict(first, host_id='second', name='second')
    hosts.add_host(path, other)
    changed = dict(first, port=22)
    hosts.update_host(path, changed, previous=first)
    for update in [None, dict(first, name='late edit')]:
        with pytest.raises(ValueError, match='changed'):
            hosts.update_host(path, update, previous=first)
    assert hosts.read_config(path) == [changed, other]


@pytest.mark.parametrize('value', ['user:password@lab', 'user@@lab', '-V', 'node/dir', 'x:0', 'host:65536',
                                   'host%h', 'node\nUser neighbor', '::1%eth0', '[::1]:', 'user@gate,hop'])
def test_server_address_rejects_commands_passwords_and_malformed_endpoints(value):
    with pytest.raises(ValueError):
        endpoint(value)


@pytest.mark.parametrize('mode,mono', [('light', False), ('dark', False), ('default', False), ('default', True)])
def test_highlight_covers_one_full_row_on_each_level(tmp_path, mode, mono):
    from theme import ThemeConsole
    terminal = ThemeConsole(theme=mode, width=80, height=24, no_color=mono, force_terminal=True, color_system='truecolor')
    view = Dashboard([profile('lab', tmp_path / 'config')], [], home=True)
    try:
        hid, = view.links
        view.trees[hid] = tree()
        view.go_home(hid)
        for steps in ((), ('KEY_ENTER',), ('KEY_RIGHT',)):
            keys(view, *steps)
            lines = terminal.render_lines(view.render(80, 24))
            focused, = [line for line in lines if any('▌' in segment.text for segment in line)]
            assert sum(segment.cell_length for segment in focused) == 80
            for segment in focused:
                if mono:
                    assert segment.style.reverse
                else:
                    style = segment.style
                    assert style.color and style.bgcolor and style.color != style.bgcolor
    finally:
        view.close()


def test_edit_and_removal_retire_latency_work_without_opening_a_new_endpoint(tmp_path, monkeypatch):
    from threading import Event
    started = Event()

    def measure(host, cancel):
        started.set()
        assert cancel.wait(4)
        return 'ok', 1, 1

    monkeypatch.setattr('workspaces_ui.probe', measure)
    view = Dashboard([], [], home=True, inventory_path=tmp_path / 'hosts.json')
    try:
        keys(view, 'a', *'2027lab@node', 'KEY_ENTER', 'KEY_ENTER')
        hid, = view.links
        assert view.links[hid].host['user'] == '2027lab'
        keys(view, 't')
        assert started.wait(2)
        cancelled, job = view.probe_cancel, view.probe_job[1]
        keys(view, 'e', '\x15', *'changed', 'KEY_ENTER', 'KEY_ENTER')
        assert cancelled.is_set() and not view.probe_job
        job.result(timeout=2)
        assert view.links[hid].host['address'] == 'changed'
        view.errors[hid] = 'Connection interrupted'
        assert 'reconnect' in screen(view)[-1]
        view.probe_due = float('inf')
        keys(view, 't')
        assert hid in view.requested and hid in view.visible_hosts
        keys(view, 'x', 'y')
        assert not view.visible_hosts and not view.requested and not view.latencies
        assert not view.refresh_latency(float('inf')) and not view.links
    finally:
        view.close()


def test_cursor_reuses_labels_until_snapshot_query_language_or_level_changes(tmp_path, monkeypatch):
    view = Dashboard([profile('lab', tmp_path / 'config')], [], home=True)
    try:
        hid, = view.links
        view.deliver_tree(hid, tree())
        view.select_session(hid)
        labels = view.rows()
        assert not view.deliver_tree(hid, tree())
        keys(view, 'KEY_DOWN')
        assert labels is view.rows()
        keys(view, 'KEY_RIGHT')
        assert 'Pane 1' in view.rows()[1].title
        monkeypatch.setenv('PIMUX_LANGUAGE', 'zh')
        assert '分屏 1' in view.rows()[1].title
        keys(view, '/', *'plot')
        assert [row.key for row in view.rows()] == [(hid, '$2', '@1', '%0')]
        keys(view, 'KEY_ESCAPE', 'KEY_LEFT')
        updated = tree()
        updated['sessions'][1]['name'] = 'changed'
        view.deliver_tree(hid, updated)
        assert 'changed' in view.rows()[1].title
        assert view.selected == (hid, '$5', '', '')
    finally:
        view.close()


def test_pane_cursor_follows_ids_across_reorder_but_never_crosses_machines_or_restarts(tmp_path):
    view = Dashboard([profile(n, tmp_path / 'config') for n in ('alpha', 'beta')], [], home=True)
    try:
        a, b = view.links
        for hid in (a, b):
            view.deliver_tree(hid, tree())
        view.select_session(a)
        keys(view, 'KEY_DOWN', 'KEY_RIGHT', 'KEY_DOWN', 'KEY_LEFT')
        updated = tree()
        updated['sessions'][1]['panes'].reverse()
        view.deliver_tree(a, updated)
        keys(view, 'KEY_RIGHT')
        assert view.selected == (a, '$5', '@2', '%6')
        keys(view, 'KEY_LEFT', 'b')
        view.select_session(b)
        keys(view, 'KEY_DOWN', 'KEY_RIGHT')
        assert view.selected == (b, '$5', '@2', '%4')
        updated = dict(updated, instance=['c' * 36, 43, 73])
        view.deliver_tree(a, updated)
        view.select_session(a)
        keys(view, 'KEY_DOWN', 'KEY_RIGHT')
        assert view.selected == (a, '$5', '@2', '%4')
        assert not view.pending
    finally:
        view.close()


def test_finishing_background_reads_does_not_repaint_an_unrelated_screen(tmp_path):
    from concurrent.futures import Future
    from threading import Event
    view = Dashboard([profile('lab', tmp_path / 'config')], [], home=True)
    try:
        hid, = view.links
        view.deliver_tree(hid, tree())
        view.select_session(hid)
        route, resources = Future(), Future()
        route.set_result({'route': []})
        resources.set_result({'gpu': {'data': []}})
        view.route_job = Event(), route
        view.resource_jobs[hid] = resources
        assert not view.refresh()
        assert view.route == {'route': []} and hid in view.snapshots
        assert not view.resource_jobs and not view.route_job
    finally:
        view.close()


def test_motion_follows_the_visible_layer_and_can_be_disabled_in_place(tmp_path, monkeypatch):
    from concurrent.futures import Future
    import terminal_motion as motion
    import workspaces_ui
    from workspace_view import dashboard_actions
    monkeypatch.setenv('TERM', 'xterm-256color')
    monkeypatch.delenv('PIMUX_MOTION', raising=False)
    monkeypatch.delenv('NO_COLOR', raising=False)
    monkeypatch.setenv('PIMUX_MOTION_FILE', str(tmp_path / 'motion'))
    monkeypatch.setattr(workspaces_ui, 'console', Console(force_terminal=True))
    view = Dashboard([profile('lab', tmp_path / 'config')], [], home=True)
    try:
        hid, = view.links
        assert view.activity() == ('home', 'idle')
        assert any(node.key == 'M' for node in dashboard_actions(view))
        keys(view, 'M')
        assert motion.preference() == 'off' and view.activity() is None
        keys(view, 'M', '/', 'M')
        assert view.query == 'M' and motion.preference() == 'on'
        assert view.activity() is None
        keys(view, 'KEY_ESCAPE')
        view.deliver_tree(hid, tree())
        view.select_session(hid)
        cue = view.activity()
        keys(view, 'KEY_DOWN')
        view.jobs[hid] = Future()
        assert cue == view.activity() == (('sessions', hid), 'idle')
        keys(view, 'KEY_RIGHT')
        assert view.activity() == (('panes', hid), 'idle')
        view.panel = 'resources'
        view.resource_jobs[hid] = Future()
        assert view.activity() == ('resources', 'busy')
        view.panel = None
        assert view.activity()[1] == 'idle'
        view.panel = 'overview'
        view.overview = [hid]
        assert view.activity() == ('overview', 'busy')
        view.resource_jobs.clear()
        view.snapshots[hid] = (0, {})
        assert view.activity() == ('overview', 'ready')
        view.resource_errors[hid] = 'timeout'
        assert view.activity() == ('overview', 'idle')
        view.panel = None
        view.jobs.clear()
        monkeypatch.setenv('PIMUX_MOTION', 'off')
        keys(view, 'M')
        assert 'PIMUX_MOTION=off' in view.message and motion.path().read_text() == 'on\n'
    finally:
        view.close()


@pytest.mark.parametrize('language', ['en', 'zh'])
def test_connection_timing_is_proportional_private_and_fits_small_screens(tmp_path, monkeypatch, language):
    from connection_timing import Timeline
    monkeypatch.setenv('PIMUX_LANGUAGE', language)
    chart = Timeline(40.)
    log = tmp_path / 'hop-0.log'
    chart.observe(tmp_path, 40.01)
    for now, message in (
            (.05, b'debug1: Connecting t'),
            (.1, b'o private-alias [secret-ip] port 22.\r\n'),
            (.3, b'debug1: Connection established.\r\n'),
            (.6, b'debug1: Remote protocol version 2.0, remote software version secret-version\n'),
            (1., b'debug1: SSH2_MSG_NEWKEYS received\r\n'),
            (1.3, b'debug1: Offering public key: private-path\n\x1b[2J\n'),
            (1.4, b'debug1: Connecting to a second time\n')):
        with log.open('ab') as stream:
            stream.write(message)
        chart.observe(tmp_path, 40 + now)
    chart.observe(tmp_path, 41.8, connected=True)
    assert chart.offset == log.stat().st_size
    log.write_bytes(b'debug1: Connecting to a forwarded port\n')
    chart.observe(tmp_path, 42.)
    chart.finish(42.5, 'ok')
    assert chart.steps == [('prepare', 40.), ('tcp', 40.1), ('banner', 40.3), ('kex', 40.6),
                           ('auth', 41.), ('sessions', 41.8)]
    assert 'private' not in repr(vars(chart)) and 'secret' not in repr(vars(chart))
    for width in (10, 21, 32, 43, 80, 132):
        lines = chart.lines(width)
        assert all(line.cell_len <= width and '\x1b' not in line.plain for line in lines)
        assert sum(line.plain.startswith('›') for line in lines) == 1
        if width >= 43:
            assert 'SSH 1.80 s' in lines[0].plain and lines[0].plain.endswith('2.50 s')
            bars = [line.plain for line in lines if '━' in line.plain]
            starts = [cell_len(line[:line.index('━')]) for line in bars]
            assert len(bars) == 6 and starts == sorted(starts)
            assert max(bars, key=lambda line: line.count('━')).startswith('›')
            assert bars[-1].endswith('700 ms') and bars[4].endswith('800 ms')
    assert ('Read sessions' if language == 'en' else '读取会话') in bars[-1]


def test_proxy_timing_groups_hops_and_falls_back_on_missing_events(tmp_path):
    from connection_timing import Timeline
    log = tmp_path / 'hop-0.log'
    chart = Timeline(0.)
    log.write_bytes(b'debug1: Setting implicit ProxyCommand from ProxyJump: private\n'
                    b'debug1: Executing proxy command: ssh jump\n')
    (tmp_path / 'hop-1.log').write_bytes(b'debug1: Connecting to other\n')
    chart.observe(tmp_path, .1)
    with log.open('ab') as out:
        out.write(b'debug1: Connection established.\ndebug1: Remote protocol version 2.0\n')
    chart.observe(tmp_path, 1.)
    with log.open('ab') as out:
        out.write(b'debug1: SSH2_MSG_NEWKEYS received\n')
    chart.observe(tmp_path, 1.2)
    chart.observe(tmp_path, 1.5, connected=True)
    chart.finish(2., 'ok')
    assert [key for key, _ in chart.steps] == ['prepare', 'jump', 'kex', 'auth', 'sessions']
    assert not any('TCP' in line.plain for line in chart.lines(70))
    log.unlink()
    log.symlink_to(tmp_path / 'hop-1.log')
    chart = Timeline(0.)
    chart.observe(tmp_path, .2)
    chart.observe(tmp_path, .7, connected=True)
    assert chart.steps == [('ssh', 0.), ('sessions', .7)] and chart.offset == 0
    log.unlink()
    log.write_bytes(b'debug1: Connecting to host\n')
    chart = Timeline(0.)
    chart.observe(tmp_path, .1)
    chart.observe(tmp_path, .4, connected=True)
    assert chart.steps == [('prepare', 0.), ('ssh', .1), ('sessions', .4)]
    chart = Timeline(0.)
    chart.observe(tmp_path, .2, connected=True)
    assert chart.steps == [('ssh', 0.), ('sessions', .2)]
    chart = Timeline(0.)
    chart.finish(0., 'cancelled')
    assert all(line.cell_len <= 18 for line in chart.lines(18))


@pytest.mark.parametrize('outcome', ['ok', 'failed', 'cancelled'])
def test_timing_is_bound_to_the_server_and_click_returns_to_same_session(tmp_path, monkeypatch, outcome):
    import io
    monkeypatch.setenv('PIMUX_LANGUAGE', 'en')
    monkeypatch.setattr('workspaces_ui.console', Console(width=80, height=24, file=io.StringIO()))
    monkeypatch.setattr('workspaces_ui.probe', lambda *args: pytest.fail('unexpected TCP probe'))
    monkeypatch.setattr('ssh_route.preview', lambda *args: None)
    view = Dashboard([profile(n, tmp_path / 'config') for n in ('one', 'two')], [], home=True)
    a, b = view.links
    view.preferences.pinned = [a, b]
    calls = []

    def attempt(tty, *, progress):
        calls.append(tty)
        if outcome == 'failed':
            raise ValueError('Authentication refused')
        if outcome == 'cancelled':
            raise KeyboardInterrupt
        progress(tmp_path, connected=True)
        return tree()

    try:
        monkeypatch.setattr(view.links[a], 'open', attempt)
        view.go_home(a)
        assert view.on_key('KEY_ENTER')
        view.execute('/fake-tty')
        chart = view.links[a].timing
        assert chart.result == outcome and view.links[b].timing is None
        target = view.selected
        lines = screen(view)
        if outcome == 'ok':
            assert view.in_sessions and 'Timing' in str(lines)
            assert not click(view, lines, 'Timing', x=14)
        else:
            assert not view.in_sessions
            keys(view, 'i')
        assert view.panel == 'details'
        details = '\n'.join(screen(view))
        assert 'Timing' in details
        assert {'ok': 'Read sessions', 'failed': 'Failed', 'cancelled': 'Cancelled'}[outcome] in details
        keys(view, 'i')
        assert view.panel is None and view.selected == target
        view.go_home(b)
        keys(view, 'i')
        assert 'Timing' not in str(screen(view))
        assert calls == ['/fake-tty']
    finally:
        view.close()
