# pimux-managed: interactive multi-server tmux workspace.
import os
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
import fcntl
import socket
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from rich.console import Console, Group
from rich.text import Text

from gpu_ui import TITLE_STYLE, edit_line, input_field, key_hints, run_screen, screen, tr
from hosts import aggregate, run_operation, safe_text
from inspect_ui import Document
from ssh_discovery import discover, inspected_configuration, profile
from workspace_connection import Workspace


def measure(host):
    address, port = host.get('address'), host.get('port', 22)
    if host.get('ssh_config'):
        with TemporaryDirectory() as directory:
            config, _ = inspected_configuration(host['ssh_config'], directory)
            result = subprocess.run(
                ['ssh', '-G', '-F', config, '--', host['alias']], capture_output=True,
                text=True, timeout=3, check=True)
            options = dict(line.split(' ', 1) for line in result.stdout.splitlines() if ' ' in line)
            if any(options.get(key, 'none') != 'none' for key in ('proxyjump', 'proxycommand')):
                return 'proxy', None
            address, port = options['hostname'], int(options['port'])
    # Resolve first so the displayed duration excludes name resolution.
    endpoints = socket.getaddrinfo(address, port, type=socket.SOCK_STREAM)
    if not endpoints:
        return 'unavailable', None
    family, kind, proto, _, target = endpoints[0]
    with socket.socket(family, kind, proto) as client:
        client.settimeout(2)
        start = time.monotonic()
        client.connect(target)
        return 'ok', max(1, round((time.monotonic() - start) * 1000))


def probe(host):
    state = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'pimux'
    state.mkdir(parents=True, exist_ok=True)
    with (state / 'latency.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 'pending', None, 0
        return cached_probe(state, host)


def cached_probe(state, host):
    db = sqlite3.connect(state / 'latency.sqlite3', timeout=1)
    try:
        db.execute('CREATE TABLE IF NOT EXISTS probes (host TEXT PRIMARY KEY, started REAL, status TEXT, ms INTEGER)')
        db.execute('BEGIN IMMEDIATE')
        now = time.time()
        key = host['host_id']
        row = db.execute('SELECT started, status, ms FROM probes WHERE host=?', (key,)).fetchone()
        if row and 0 <= now - row[0] < 300:
            return (row[1] or 'unavailable'), row[2], row[0]
        last, = db.execute('SELECT MAX(started) FROM probes').fetchone()
        if last is not None and 0 <= now - last < 2:
            return 'pending', None, 0
        db.execute('INSERT OR REPLACE INTO probes VALUES (?, ?, NULL, NULL)', (key, now))
        db.commit()
        try:
            status, ms = measure(host)
        except (TimeoutError, subprocess.TimeoutExpired):
            status, ms = 'timeout', None
        except ConnectionRefusedError:
            status, ms = 'refused', None
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            status, ms = 'unavailable', None
        db.execute('UPDATE probes SET status=?, ms=? WHERE host=? AND started=?', (status, ms, key, now))
        db.commit()
        return status, ms, now
    finally:
        db.close()


class Dashboard:
    def __init__(self, hosts, notes):
        self.links = {host['host_id']: Workspace(host) for host in hosts}
        self.trees = {}
        self.errors = {}
        self.expanded = set()
        self.jobs = {}
        self.workers = ThreadPoolExecutor(max_workers=4)
        self.probes = ThreadPoolExecutor(max_workers=1)
        self.probe_job = None
        self.probe_due = 0
        self.visible_hosts = []
        self.latencies = {}
        self.snapshots = {}
        self.next_refresh = 0
        state = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state')
        self.last_host_file = state / 'pimux' / 'last-remote-host'
        self.selected = None
        try:
            last = self.last_host_file.read_text().strip()
            if last in self.links:
                self.selected = (last, '', '', '')
        except (OSError, UnicodeError):
            pass
        self.search_origin = None
        self.editing = self.details = False
        self.query, self.query_cursor = '', 0
        self.offset, self.page = 0, 1
        self.pending = self.prompt = None
        self.value, self.cursor = '', 0
        self.message = ' · '.join(safe_text(note) for note in dict.fromkeys(notes)
                                  if note != 'pattern_or_negation_not_a_target')

    def close(self):
        self.probes.shutdown(wait=False, cancel_futures=True)
        for task in self.jobs.values():
            task.cancel()
        self.workers.shutdown(wait=True, cancel_futures=True)
        for link in self.links.values():
            link.close()

    def refresh(self, force=False):
        now = time.monotonic()
        if self.probe_job:
            hid, future = self.probe_job
            if future.done():
                self.probe_job = None
                try:
                    status, ms, sampled = future.result()
                except (OSError, sqlite3.Error):
                    status, ms, sampled = 'unavailable', None, time.time()
                if status != 'pending':
                    self.latencies[hid] = status, ms, sampled
        if not self.probe_job and now >= self.probe_due and not self.prompt:
            for hid in self.visible_hosts:
                if hid not in self.latencies or time.time() - self.latencies[hid][2] >= 300:
                    self.probe_job = hid, self.probes.submit(probe, self.links[hid].host)
                    self.probe_due = now + 2
                    break
        for hid, future in list(self.jobs.items()):
            if future.done():
                del self.jobs[hid]
                try:
                    tree = future.result()
                    old = self.trees.get(hid)
                    if old and old['instance'] != tree['instance']:
                        self.expanded = {key for key in self.expanded if key[0] != hid}
                        if self.selected and self.selected[0] == hid:
                            self.selected = (hid, '', '', '')
                    self.trees[hid] = tree
                except (OSError, ValueError) as error:
                    self.errors[hid] = str(error)
                    self.trees.pop(hid, None)
                    self.links[hid].close()
        if self.prompt or (not force and now < self.next_refresh):
            return
        self.next_refresh = now + 5
        for hid in self.trees:
            if hid not in self.jobs:
                self.jobs[hid] = self.workers.submit(self.links[hid].refresh)

    def rows(self):
        rows = []
        for hid, link in self.links.items():
            name = safe_text(link.host['name'])
            if self.query.casefold() not in name.casefold():
                continue
            tree = self.trees.get(hid)
            label = name
            if tree:
                label += '  ·  ' + tr('connected', '已连接')
            elif hid in self.errors:
                label += '  ·  ' + tr('connection error', '连接异常')
            rows.append(((hid, '', '', ''), label))
            if not tree:
                continue
            for session in tree['sessions']:
                sid = session['id']
                opened = (hid, sid) in self.expanded
                arrow = '▾' if opened else '▸'
                rows.append(((hid, sid, '', ''), f'  {arrow} {safe_text(session["name"])}  {sid}'))
                if opened:
                    for wid, pane, window_index, pane_index, *_ in session['panes']:
                        label = tr('Window', '窗口') + f' {window_index} · ' + tr('Pane', '分屏') + f' {pane_index}  {pane}'
                        rows.append(((hid, sid, wid, pane), '      ' + label))
        return rows

    def position(self, rows):
        for index, (key, _) in enumerate(rows):
            if key == self.selected:
                return index
        # When an external change removes a target, fall back to its host.
        # Never carry selection onto another session by its old row number.
        if rows:
            index = next((i for i, (key, _) in enumerate(rows)
                          if self.selected and key[0] == self.selected[0]), 0)
            self.selected = rows[index][0]
            return index
        return 0

    def start(self, action, key):
        hid, sid, wid, pane = key
        tree = self.trees.get(hid)
        session = next((row for row in tree['sessions'] if row['id'] == sid), None) if tree else None
        name = self.links[hid].host['name']
        label = safe_text(name) + ' [' + safe_text(hid) + '/' + safe_text(self.links[hid].host['socket']) + ']'
        if session:
            label += ' / ' + safe_text(session['name']) + ' ' + sid
        request = (action, key, tree['instance'] if tree else None)
        if action in {'create', 'close'}:
            self.prompt = request
            self.value, self.cursor = '', 0
            self.message = ((tr('New session on ', '新建会话于 ') + label) if action == 'create' else
                            (tr('Close session and its programs? ', '关闭会话及其中的程序？ ') + label))
            return False
        self.pending = request
        return True

    def on_key(self, key):
        key_name = getattr(key, 'name', None) or key
        if self.prompt:
            action = self.prompt[0]
            if key_name == 'KEY_ESCAPE' or (action == 'close' and key_name != 'y'):
                self.prompt = None
                self.message = tr('Cancelled', '已取消')
            elif (action == 'close' and key_name == 'y') or (action == 'create' and key_name == 'KEY_ENTER' and self.value.strip()):
                self.pending, self.prompt = self.prompt, None
                return True
            elif action == 'create':
                self.value, self.cursor = edit_line(self.value, self.cursor, key_name)
            return False
        if self.search_origin is not None and key_name == 'KEY_ESCAPE':
            self.selected, self.offset = self.search_origin
            self.search_origin = None
            self.editing = False
            self.query, self.query_cursor = '', 0
            return False
        if self.editing:
            if key_name not in {'KEY_UP', 'KEY_DOWN', 'KEY_PGUP', 'KEY_PGDOWN', 'KEY_ENTER', 'MOUSE_LEFT', 'MOUSE_SCROLL_UP', 'MOUSE_SCROLL_DOWN'}:
                self.query, self.query_cursor = edit_line(self.query, self.query_cursor, key_name)
                return False
            if key_name in {'KEY_ENTER', 'MOUSE_LEFT'} and self.rows():
                self.editing = False
        elif key_name == '/':
            if self.search_origin is None:
                self.search_origin = (self.selected, self.offset)
            self.editing = True
            return False
        elif key_name == 'o' and sys.platform == 'darwin':
            self.pending = ('proxy', (), None)
            return True
        elif key_name == 'i':
            self.details = not self.details
            return False
        if key_name in {'q', 'KEY_ESCAPE'}:
            return True
        rows = self.rows()
        if not rows:
            return False
        index = self.position(rows)
        steps = {'KEY_UP': -1, 'k': -1, 'KEY_DOWN': 1, 'j': 1, 'MOUSE_SCROLL_UP': -3,
                 'MOUSE_SCROLL_DOWN': 3, 'KEY_PGUP': -self.page, 'KEY_PGDOWN': self.page}
        if key_name in steps:
            self.selected = rows[min(len(rows) - 1, max(0, index + steps[key_name]))][0]
            return False
        if key_name == 'MOUSE_LEFT':
            _, y = key.mouse_xy
            if not 0 <= y - 2 < min(self.page, len(rows) - self.offset):
                return False
            self.selected = rows[self.offset + y - 2][0]
            key_name = 'KEY_ENTER'
        hid, sid, wid, pane = self.selected
        if key_name == 'g':
            return self.start('resources', self.selected)
        if key_name == 'r':
            self.refresh(force=True)
        elif key_name == 'KEY_ENTER':
            if hid not in self.trees:
                return self.start('connect', self.selected)
            if sid:
                return self.start('attach', self.selected)
            sessions = self.trees[hid]['sessions']
            if sessions:
                self.selected = (hid, sessions[0]['id'], '', '')
                return False
            return self.start('create', self.selected)
        elif key_name == 'd' and not sid and hid in self.trees:
            return self.start('disconnect', self.selected)
        elif key_name == 'n' and hid in self.trees:
            return self.start('create', self.selected)
        elif key_name in {'KEY_RIGHT', 'l'} and sid:
            self.expanded.add((hid, sid))
        elif key_name in {'KEY_LEFT', 'h'} and sid:
            self.expanded.discard((hid, sid))
            self.selected = (hid, sid, '', '')
        elif key_name in {'v', '-'} and pane:
            return self.start('horizontal' if key_name == 'v' else 'vertical', self.selected)
        elif key_name == 'x' and sid and not pane:
            return self.start('close', self.selected)
        return False

    def execute(self, tty):
        action, key, instance = self.pending
        self.pending = None
        if action == 'proxy':
            from proxy_ui import main as open_proxy
            open_proxy([])
            return
        hid, sid, wid, pane = key
        link = self.links[hid]
        if action == 'resources':
            self.show_resources(hid, tty)
            return
        job = self.jobs.pop(hid, None)
        if job and not job.cancel():
            # The completed operation performs its own authoritative refresh.
            job.exception()
        try:
            if action == 'disconnect':
                link.close()
                self.trees.pop(hid, None)
            elif action == 'connect':
                if tty:
                    terminal = Console()
                    self.message = tr('Connecting to ', '正在连接 ') + safe_text(link.host['name']) + '…'
                    with terminal.screen():
                        terminal.print(self.render(terminal.width, max(4, terminal.height - 3)))
                        self.trees[hid] = link.open(tty)
                else:
                    self.trees[hid] = link.open(None)
                self.errors.pop(hid, None)
                sessions = self.trees[hid]['sessions']
                if sessions:
                    self.selected = (hid, sessions[0]['id'], '', '')
                try:
                    self.last_host_file.parent.mkdir(parents=True, exist_ok=True)
                    with NamedTemporaryFile('w', dir=self.last_host_file.parent, delete=False) as saved:
                        saved.write(hid)
                    os.replace(saved.name, self.last_host_file)
                except OSError:
                    pass
            else:
                operation = 'split' if action in {'horizontal', 'vertical'} else action
                result = link.run(operation, instance=instance, target=[sid, wid, pane], name=self.value, direction=action)
                self.trees[hid] = link.refresh()
                if operation == 'create' and any(row['id'] == result for row in self.trees[hid]['sessions']):
                    self.selected = (hid, result, '', '')
            self.message = ''
        except (OSError, ValueError, KeyboardInterrupt) as error:
            # A lost reply can follow a successful mutation. Require a fresh
            # snapshot and selection; never replay the request.
            self.message = safe_text(str(error)) or tr('Interrupted', '已中断')
            self.selected = (hid, '', '', '')
            if action != 'connect' and link.process is not None:
                try:
                    self.trees[hid] = link.refresh()
                    return
                except (OSError, ValueError):
                    pass
            link.close()
            self.trees.pop(hid, None)
            self.errors[hid] = self.message
            self.message = ''
        self.next_refresh = time.monotonic() + 5

    def show_resources(self, hid, tty):
        host = self.links[hid].host
        cached = self.snapshots.get(hid)
        if not cached or time.monotonic() - cached[0] >= 60:
            print(tr('Reading resources from ', '正在读取资源 ') + safe_text(host['name']), flush=True)
            row, = run_operation(aggregate([host], tty=tty))
            self.snapshots[hid] = time.monotonic(), row
        row = self.snapshots[hid][1]
        snapshot = row.get('snapshot')
        if not snapshot:
            self.message = safe_text(row.get('reason') or row['status'])
            return
        caps = snapshot['capabilities']
        blocks = []
        gpu = caps['gpu']
        gpu_lines = [Text('GPU', style='bold')]
        for card in gpu['data'] or []:
            used, total = card['memory_used_mib'], card['memory_total_mib']
            memory = f'{used:g} / {total:g} MiB' if None not in (used, total) else '—'
            gpu_lines.append(Text(f"{card['index']}  {safe_text(card['name'])}  {memory}"))
        if len(gpu_lines) == 1:
            gpu_lines.append(Text('—'))
        blocks.append(gpu_lines)
        metrics = caps['resources']['data']
        if metrics:
            total = metrics['memory_total_kib'] / 1048576
            used = total - metrics['memory_available_kib'] / 1048576
            blocks.append([Text(tr('Memory', '内存'), style='bold'), Text(f'{used:.1f} / {total:.1f} GiB')])
            blocks.append([Text(tr('Load (1 / 5 / 15 min)', '负载（1 / 5 / 15 分钟）'), style='bold'),
                           Text('  '.join(f'{n:.2f}' for n in metrics['load']))])
        title = safe_text(host['name']) + ' · ' + tr('Resources', '资源')
        view = Document(title, lambda: blocks)
        view.refresh()
        def draw(width, height):
            view.total, view.page_size = len(view.lines()), max(1, height - 3)
            return screen(Group(Text(title, style=TITLE_STYLE), Text(''), *view.lines()[view.offset:view.offset + max(1, height - 3)]),
                          key_hints([('↑↓', tr('scroll', '滚动')), ('q', tr('back', '返回'))]), width, height)
        run_screen(draw, view.on_key, lambda: None)

    def render(self, width, height):
        rows = self.rows()
        index = self.position(rows)
        self.page = max(1, height - (5 if self.prompt or self.message else 4))
        self.offset = max(0, min(self.offset, index, len(rows) - self.page))
        self.offset = max(self.offset, index - self.page + 1)
        heading = Text(tr('Remote servers', '远程服务器'), style=TITLE_STYLE, no_wrap=True, overflow='ellipsis')
        if self.search_origin is None:
            heading.append(f'  {len(self.links)}', style='dim')
        search_line = Text('')
        if self.search_origin is not None:
            matches = sum(not key[1] for key, _ in rows)
            heading.append(f'  ({matches}/{len(self.links)})', style='dim')
            search_line = input_field(self.query, self.query_cursor, width) if self.editing else Text('/ ' + self.query, no_wrap=True)
        body = [heading, search_line]
        visible = rows[self.offset:self.offset + self.page]
        self.visible_hosts = [key[0] for key, _ in visible if not key[1]]
        for key, label in visible:
            line = Text(('▌ ' if self.selected == key else '  ') + label,
                        style='reverse' if self.selected == key else '', no_wrap=True, overflow='ellipsis')
            if not key[1]:
                status, ms, _ = self.latencies.get(key[0], ('pending', None, 0))
                states = {'pending': '…', 'timeout': tr('timeout', '超时'), 'refused': tr('refused', '端口拒绝'),
                          'proxy': tr('via proxy', '经代理'), 'unavailable': tr('unmeasured', '未测得')}
                value = f'{ms} ms' if status == 'ok' else states[status]
                line.truncate(max(1, width - Text(value).cell_len - 2), overflow='ellipsis', pad=True)
                line.append('  ' + value)
            line.truncate(max(1, width), overflow='ellipsis', pad=True)
            body.append(line)
        if not rows and self.query:
            body.append(Text(tr('No matching servers', '没有匹配的服务器')))
        elif not rows:
            body.append(Text(tr('No hosts. Add an SSH alias or use pimux hosts add.',
                                '暂无服务器。请配置 SSH 别名或使用 pimux hosts add。')))
        feedback = Text(self.message) if self.message else None
        if rows and self.selected and not feedback:
            hid = self.selected[0]
            host = self.links[hid].host
            config = host.get('ssh_config')
            if config:
                home_prefix = os.path.expanduser('~') + '/'
                if config.startswith(home_prefix):
                    config = '~/' + config[len(home_prefix):]
            detail = self.errors.get(hid) or (tr('Config', '配置') + '  ' + config if config else host.get('address', ''))
            if self.details and hid in self.latencies:
                minutes = max(0, int((time.time() - self.latencies[hid][2]) / 60))
                detail += '  ·  ' + (tr('just now', '刚刚') if not minutes else f'{minutes} ' + tr('min ago', '分钟前'))
            if self.details or hid in self.errors:
                feedback = Text(safe_text(detail), style='dim', no_wrap=True, overflow='ellipsis')
        if self.prompt:
            if self.prompt[0] == 'create':
                feedback = Group(feedback, input_field(self.value, self.cursor, width))
                hints = [('Enter', tr('create', '创建')), ('Esc', tr('cancel', '取消'))]
            else:
                hints = [('y', tr('confirm close', '确认关闭')), ('Esc', tr('cancel', '取消'))]
        else:
            hints = [('↑↓', tr('select', '选择'))]
            if self.selected and rows:
                hid, sid, _, pane = self.selected
                if hid not in self.trees:
                    hints.append(('Enter', tr('connect', '连接')))
                else:
                    if not sid:
                        action = tr('sessions', '会话') if self.trees[hid]['sessions'] else tr('new session', '新建会话')
                        hints.extend([('Enter', action), ('d', tr('disconnect', '断开连接'))])
                    if sid:
                        hints += [('Enter', tr('attach', '进入')), ('←→', tr('panes', '分屏列表'))]
                        hints += ([('v/-', tr('split', '分屏'))] if pane else [('x', tr('close', '关闭'))])
                    hints += [('n', tr('new session', '新建会话')), ('r', tr('refresh', '刷新'))]
            if not self.editing and rows:
                hints.insert(1, ('g', tr('resources', '资源')))
            if not self.editing and sys.platform == 'darwin':
                hints.append(('o', tr('proxy', '代理')))
            if self.search_origin is not None:
                hints.append(('Esc', tr('clear search', '清除搜索')))
            if not self.editing:
                hints.extend([('/', tr('search', '搜索')), ('i', tr('details', '详情')), ('q', tr('back', '返回'))])
        return screen(Group(*body), key_hints(hints), width, height, message=feedback)


def manage(inventory, config_files=None):
    found = discover(config_files=config_files)
    by_id = {host['host_id']: host for host in inventory}
    for candidate in found['candidates']:
        host = profile(candidate['alias'], candidate['ssh_config'])
        by_id.setdefault(host['host_id'], host)
    dashboard = Dashboard(by_id.values(), found['notes'])
    try:
        tty = os.ttyname(sys.stdin.fileno()) if sys.stdin.isatty() else None
        while True:
            run_screen(dashboard.render, dashboard.on_key, dashboard.refresh, interval=.5)
            if dashboard.pending is None:
                return 0
            dashboard.execute(tty)
    finally:
        dashboard.close()
