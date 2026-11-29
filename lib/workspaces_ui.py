# pimux-managed: interactive multi-server tmux workspace.
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from rich.console import Group
from rich.text import Text

from gpu_ui import TITLE_STYLE, edit_line, input_field, key_hints, run_screen, screen, tr
from hosts import safe_text
from ssh_discovery import discover, profile
from workspace_connection import Workspace


class Dashboard:
    def __init__(self, hosts, notes):
        self.links = {host['host_id']: Workspace(host) for host in hosts}
        self.trees = {}
        self.errors = {}
        self.expanded = set()
        self.jobs = {}
        self.workers = ThreadPoolExecutor(max_workers=4)
        self.next_refresh = 0
        self.selected = None
        self.offset, self.page = 0, 1
        self.pending = self.prompt = None
        self.value, self.cursor = '', 0
        self.message = ' · '.join(safe_text(note) for note in dict.fromkeys(notes)
                                  if note != 'pattern_or_negation_not_a_target')

    def close(self):
        for task in self.jobs.values():
            task.cancel()
        self.workers.shutdown(wait=True, cancel_futures=True)
        for link in self.links.values():
            link.close()

    def refresh(self, force=False):
        now = time.monotonic()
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
                    for wid, pane, window_index, pane_index in session['panes']:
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
        if key_name == 'r':
            self.refresh(force=True)
        elif key_name == 'KEY_ENTER':
            if hid not in self.trees:
                return self.start('connect', self.selected)
            if sid:
                return self.start('attach', self.selected)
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
        action, (hid, sid, wid, pane), instance = self.pending
        self.pending = None
        link = self.links[hid]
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
                    print(tr('Connecting to ', '正在连接 ') + safe_text(link.host['name']), flush=True)
                self.trees[hid] = link.open(tty)
                self.errors.pop(hid, None)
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
        self.next_refresh = time.monotonic() + 5

    def render(self, width, height):
        rows = self.rows()
        index = self.position(rows)
        self.page = max(1, height - (5 if self.prompt or self.message else 4))
        self.offset = max(0, min(self.offset, index, len(rows) - self.page))
        self.offset = max(self.offset, index - self.page + 1)
        heading = Text(tr('Remote servers', '远程服务器'), style=TITLE_STYLE, no_wrap=True, overflow='ellipsis')
        heading.append(f'  {len(self.links)}', style='dim')
        body = [heading, Text('')]
        for key, label in rows[self.offset:self.offset + self.page]:
            line = Text(('▌ ' if self.selected == key else '  ') + label,
                        style='reverse' if self.selected == key else '', no_wrap=True, overflow='ellipsis')
            body.append(line)
        if not rows:
            body.append(Text(tr('No hosts. Add an SSH alias or use pimux hosts add.',
                                '暂无服务器。请配置 SSH 别名或使用 pimux hosts add。')))
        feedback = Text(self.message) if self.message else None
        if self.selected and not feedback:
            hid = self.selected[0]
            host = self.links[hid].host
            config = host.get('ssh_config')
            if config:
                home_prefix = os.path.expanduser('~') + '/'
                if config.startswith(home_prefix):
                    config = '~/' + config[len(home_prefix):]
            detail = self.errors.get(hid) or (tr('Config', '配置') + '  ' + config if config else host.get('address', ''))
            feedback = Text(safe_text(detail), style='dim', no_wrap=True, overflow='ellipsis')
        if self.prompt:
            if self.prompt[0] == 'create':
                feedback = Group(feedback, input_field(self.value, self.cursor, width))
                hints = [('Enter', tr('create', '创建')), ('Esc', tr('cancel', '取消'))]
            else:
                hints = [('y', tr('confirm close', '确认关闭')), ('Esc', tr('cancel', '取消'))]
        else:
            hints = [('↑↓', tr('select', '选择'))]
            if self.selected:
                hid, sid, _, pane = self.selected
                if hid not in self.trees:
                    hints.append(('Enter', tr('connect', '连接')))
                else:
                    if not sid:
                        hints.append(('d', tr('disconnect', '断开连接')))
                    if sid:
                        hints += [('Enter', tr('attach', '进入')), ('←→', tr('panes', '分屏列表'))]
                        hints += ([('v/-', tr('split', '分屏'))] if pane else [('x', tr('close', '关闭'))])
                    hints += [('n', tr('new session', '新建会话')), ('r', tr('refresh', '刷新'))]
            hints.append(('q', tr('back', '返回')))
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
