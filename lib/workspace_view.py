# pimux-managed: responsive server, session and resource views.
"""Keyboard and mouse share one list of visible, ID-bound rows."""
from pathlib import Path
import sys
import time

from rich.console import Group
from rich.text import Text

from gpu_ui import MUTED_STYLE, TITLE_STYLE, input_field, key_hints, screen, tr
from hosts import safe_text

FOCUS = 'bold #d8dce4 on #303b4e'
ACCENT = 'bold #63c5f8'
SUCCESS = '#9ccf9e'
WARN = '#e5a35b'
SNAPSHOT_TTL = 60


def fit(text, width, *, pad=False):
    text = text.copy() if isinstance(text, Text) else Text(text)
    text.no_wrap, text.overflow = True, 'ellipsis'
    text.truncate(max(1, width), overflow='ellipsis', pad=pad)
    return text


def pair(left, right, width):
    if right and width > right.cell_len + 10:
        label = fit(left, width - right.cell_len - 2, pad=True)
        return label.append('  ').append_text(right)
    return fit(left, width)


def hints(pairs, width):
    """Show only complete keyboard hints. The full list is always under ?."""
    chosen = []
    for item in pairs:
        if key_hints([*chosen, item]).cell_len <= width:
            chosen.append(item)
    return key_hints(chosen or pairs[:1])


def latency_text(view, hid):
    if hid in view.requested or (view.probe_job and view.probe_job[0] == hid):
        return '…'
    if hid not in view.latencies:
        return ''
    status, ms, _ = view.latencies[hid]
    if status == 'ok':
        return f'{ms} ms'
    return {'timeout': tr('timeout', '超时'), 'refused': tr('refused', '端口拒绝'),
            'proxy': tr('proxy', '经代理')}.get(status, '—')


def host_line(view, row, width):
    hid = row.key[0]
    focus = view.selected[0] == hid
    active = focus and not view.in_sessions
    line = Text('▌ ' if focus else '  ', style=FOCUS if active else '')
    if hid in view.trees:
        line.append('● ', style=SUCCESS)
    elif hid in view.errors:
        line.append('! ', style='bold red')
    else:
        line.append('○ ', style=MUTED_STYLE)
    if hid in view.preferences.pinned:
        line.append('★ ', style=WARN)
    line.append(row.title, style=ACCENT if focus and not active else '')
    return pair(line, Text(latency_text(view, hid), style=MUTED_STYLE), width)


def session_line(view, row, width):
    focused = row.key == view.selected
    label = Text(('▌ ' if focused else '  ') + row.title, style=FOCUS if focused else '')
    if width >= 34 and row.detail:
        room = max(7, min(width // 3, width - label.cell_len - 2))
        detail = Text(row.detail, style='' if focused else MUTED_STYLE)
        if detail.cell_len > room:
            detail = Text(row.detail.partition('  ·  ')[0], style=detail.style)
        label = pair(label, fit(detail, room), width)
    return fit(label, width, pad=focused)


def location(host):
    if host.get('ssh_config'):
        config = str(host['ssh_config'])
        home = str(Path.home()) + '/'
        if config.startswith(home):
            config = '~/' + config[len(home):]
        return safe_text(host['alias']) + '  ·  ' + safe_text(config)
    return safe_text(host.get('user', '')) + '@' + safe_text(host['address']) + '  ·  ' + str(host.get('port', 22))


def welcome():
    return [
        Text(tr('No hosts. Add an SSH alias to get started.', '暂无服务器。添加一个 SSH 别名即可开始。'), style='bold'),
        Text(''),
        Text(tr('Example in ~/.ssh/config', '~/.ssh/config 示例'), style=ACCENT),
        Text('  Host lab'),
        Text('      HostName server.example.com'),
        Text('      User researcher'),
        Text(''),
        Text(tr('Verify the host key with your administrator before the first login.',
                '首次登录前，请向管理员核对主机密钥指纹。')),
        Text(tr('Check ssh lab, then press r to reload aliases.', '用 ssh lab 确认可以登录，再按 r 刷新别名。')),
        Text(tr('Use pimux hosts discover to review aliases.', '运行 pimux hosts discover 检查别名。'), style=MUTED_STYLE),
    ]


def offline(view, hid):
    host = view.links[hid].host
    lines = [Text(location(host), style=MUTED_STYLE), Text('')]
    if hid in view.errors:
        lines += [Text(safe_text(view.errors[hid]), style='red'),
                  key_hints([('i', tr('diagnose', '查看原因')), ('Enter', tr('reconnect', '重新连接'))])]
    else:
        lines += [Text(tr('Ready to connect', '等待连接'), style='bold'),
                  Text(tr('Choose a server, then press Enter to see sessions.', '按 Enter 连接，查看这台服务器上的会话。')),
                  Text(''), key_hints([('p', tr('pin or unpin', '置顶或取消')), ('t', tr('TCP timing', '测 TCP 延迟'))]),
                  key_hints([('g', tr('check resources', '查看资源')), ('i', tr('details', '详情'))])]
    return lines


def dashboard_actions(view):
    """Only offer actions supported by the current host, session or pane."""
    from navigation import Entry, GROUPS
    nodes = list(GROUPS)

    def add(key, identity, en, zh, group='workspace'):
        nodes.append(Entry(identity, group, key, en, zh))

    if view.selected:
        hid, sid, _, pane = view.selected
        connected = hid in view.trees
        if sid:
            add('Enter', 'attach', 'Attach to selection', '进入选中会话或分屏')
            add('/', 'search', 'Find session, program or path', '查找会话、程序或路径')
        else:
            if not connected:
                add('Enter', 'connect', 'Connect with SSH', '连接 SSH 服务器', 'network')
            elif view.trees[hid]['sessions']:
                add('Enter', 'sessions', 'Select a session', '切换会话')
            add('/', 'search', 'Find server or SSH alias', '查找服务器或 SSH 别名', 'network')
        add('g', 'gpu', 'GPU and memory on this server', '查看此服务器的显存和内存', 'resources')
        if view.trees:
            add('G', 'compare', 'Compare GPU memory on connected hosts', '比较已连接服务器的空闲显存', 'resources')
        add('i', 'route', 'SSH details, ProxyJump and Tailscale', '连接详情、跳板与 Tailscale', 'network')
        if not sid:
            if hid in view.preferences.pinned:
                add('p', 'unpin', 'Unpin server', '取消置顶服务器', 'network')
            else:
                add('p', 'pin', 'Pin server', '置顶服务器', 'network')
            add('t', 'latency', 'Time direct TCP connection', '测量直连 TCP 延迟', 'network')
            if connected:
                add('s', 'socket', 'Switch tmux socket', '切换会话套接字')
                add('d', 'disconnect', 'Disconnect and keep programs', '断开连接，保留程序', 'network')
        if connected:
            if sid:
                add('r', 'refresh', 'Refresh sessions', '刷新会话列表')
            add('n', 'create', 'New session', '新建会话')
        if pane:
            add('v', 'split-horizontal', 'Split left / right', '左右分屏')
            add('-', 'split-vertical', 'Split top / bottom', '上下分屏')
        elif sid:
            add('→', 'expand', 'Show panes', '展开分屏')
            add('x', 'close', 'Close session (confirm)', '关闭会话（需确认）')
        if sid:
            add('←', 'back', 'Go back one level', '返回上一级')
    if not view.in_sessions:
        add('r', 'refresh', 'Refresh SSH aliases and current sessions', '刷新 SSH 别名和当前会话', 'network')
    add('Tab', 'local', 'Local sessions (disconnect SSH)', '回到本机会话（断开 SSH）')
    if sys.platform == 'darwin':
        add('o', 'proxy', 'Local proxy settings', '本机代理设置', 'network')
    add('L', 'language', 'Language / 语言', 'Language / 语言', 'settings')
    add('?', 'help', 'Keyboard shortcuts', '快捷键帮助', 'settings')
    return nodes


def help_lines():
    groups = [
        (tr('Servers', '服务器'), [
            ('↑ ↓  j k', tr('Move selection. Home / End and PgUp / PgDn jump.', '移动选择。Home / End 跳转首尾，PgUp / PgDn 翻页。')),
            ('/', tr('Search names, SSH aliases, addresses or IDs', '搜索名称、SSH 别名、地址或 ID')),
            ('Tab', tr('Keep a search match without opening it', '搜索时保留选中项，退出输入')),
            ('Enter', tr('Connect or return to the last selected session', '连接或回到上次选择的会话')),
            (':  Ctrl-P', tr('Find an action in English or Chinese', '用中文或英文查找操作')),
            ('p', tr('Pin this server locally', '在本机置顶服务器')),
            ('r', tr('Reload SSH aliases and refresh the current connection', '重新读取 SSH 别名，刷新当前连接的会话')),
            ('t', tr('Measure TCP time on request. Jump hosts are skipped.', '按需测量 TCP 延迟。经跳板机的连接会跳过。')),
            ('i', tr('SSH hops, Tailscale and configured forwards', '查看 SSH 跳板、Tailscale 与端口转发配置')),
            ('G', tr('Compare memory on connected servers only', '比较已连接服务器的可用内存与显存')),
            ('s', tr('Switch between the configured and native tmux socket', '切换当前配置与原生 tmux 套接字')),
            ('d', tr('Disconnect SSH and keep remote programs running', '断开 SSH，保留远端程序')),
            ('L', tr('Switch to 简体中文', '切换至 English')),
            ('Tab', tr('Close remote links and return to local work', '断开远程连接，转到本机工作区')),
        ]),
        (tr('Sessions and panes', '会话与分屏'), [
            ('/', tr('Match session, window, program, path or ID', '搜索会话、窗口、程序、路径或 ID')),
            ('Enter', tr('Attach to the selected session or pane', '进入选中的会话或分屏')),
            ('→  ←', tr('Expand panes, collapse, then return to servers', '展开分屏、收起、返回服务器')),
            ('g', tr('Resources. Refresh with r or return with g', '查看资源，按 r 刷新，按 g 返回')),
            ('n', tr('Create a named session', '新建会话')),
            ('v  -', tr('Split selected pane left/right or top/bottom', '将选中的分屏左右拆分或上下拆分')),
            ('x', tr('Close a session and its programs after confirmation', '确认后关闭会话及其中的程序')),
            ('r', tr('Refresh the selected connected server', '刷新当前已连接的服务器')),
            ('Esc', tr('Cancel a search or go back one level', '取消搜索或返回上一级')),
            ('q', tr('Leave this view', '退出当前页面')),
        ]),
    ]
    if sys.platform == 'darwin':
        groups[0][1].append(('o', tr('Local proxy settings', '本机代理设置')))
    lines = []
    for title, items in groups:
        lines.append(Text(title, style=ACCENT))
        lines.extend(Text(f'  {key:<12}', style=WARN).append(label) for key, label in items)
        lines.append(Text(''))
    lines.append(Text(tr('Detach using the remote tmux prefix then d. Stock tmux uses Ctrl-b.',
                         '离开会话请按远端 tmux 前缀键，再按 d。原生 tmux 使用 Ctrl-b。')))
    return lines


def selected_work(view, hid):
    if not view.in_sessions:
        return None, None
    _, sid, _, pane_id = view.selected
    session = next((s for s in view.trees[hid]['sessions'] if s['id'] == sid), None)
    if session:
        for pane in session['panes']:
            if len(pane) >= 9 and (pane[1] == pane_id if pane_id else pane[8]):
                return session, pane
    return session, None


def selection_detail(pane):
    if not pane:
        return ''
    return '  ·  '.join(safe_text(v) for v in (pane[0], pane[1], *pane[4:7]) if v)


def work_heading(view, hid, width):
    """Keep the intended attachment visible even while scrolling through GPUs."""
    session, pane = selected_work(view, hid)
    if not session:
        return Text('')
    target = Text(session['id'] + '  ', style=ACCENT).append(safe_text(session['name']), style='bold')
    if not pane:
        return fit(target, width)
    command = tr('exited', '已退出') if pane[7] else safe_text(pane[5])
    detail = Text(f'{pane[0]} {pane[1]}  {command}', style=MUTED_STYLE)
    return pair(target, fit(detail, max(12, width // 2)), width)


def route_lines(view):
    from ssh_route import endpoint
    lines = [Text(tr('Configured SSH path · local preview', 'SSH 配置路径 · 本机预览'), style=ACCENT)]
    if view.route_job:
        return lines + [Text(tr('Reading local configuration…', '正在读取本机配置…'))]
    if view.route_error:
        return lines + [Text(safe_text(view.route_error), style=WARN)]
    if not view.route:
        return lines
    path = view.route['route']
    for n, hop in enumerate(path):
        label = tr('Target', '目标') if n == len(path) - 1 else tr(f'Jump {n + 1}', f'跳板 {n + 1}')
        lines.append(Text(f'  {label}   ', style=MUTED_STYLE).append(endpoint(hop)))
    states = {
        'direct': tr('direct', '直连'), 'peer_relay': tr('peer relay', '节点中继'),
        'derp': tr('DERP relay', 'DERP 中继'), 'offline': tr('peer offline', '节点离线'),
        'idle': tr('idle · no active path', '空闲 · 当前无活跃链路'),
        'stopped': tr('local client not running', '本机客户端未运行'),
        'not_installed': tr('CLI not found', '未找到 Tailscale 命令'),
        'ambiguous': tr('name is ambiguous', '名称有歧义'),
        'unmatched': tr('no matching peer', '未匹配到节点'),
    }
    state = view.route['tailscale']
    label = states.get(state, tr('status unavailable', '状态不可用'))
    lines.append(Text(tr('Tailscale · first hop   ', 'Tailscale · 首跳   '), style=ACCENT).append(label))
    if any(view.route['forwards'].values()):
        labels = [tr('Local', '本地'), tr('Remote', '远程'), tr('Dynamic', '动态')]
        counts = '   '.join(f'{name} {count}' for name, count in zip(labels, view.route['forwards'].values()) if count)
        lines += [Text(tr('Configured forwards   ', '已配置的端口转发   ') + counts, style=WARN),
                  Text(tr('PiMux leaves forwards off. Keep required tunnels open separately.',
                          'PiMux 不会启动这些转发。请单独保持所需的隧道连接。'))]
    return lines


def detail_lines(view, hid):
    host = view.links[hid].host
    lines = [Text(location(host)), Text('ID  ' + hid + '  ·  socket  ' + view.links[hid].tmux_socket)]
    if hid in view.trees:
        identity = view.trees[hid].get('identity')
        if identity:
            lines += [Text(tr('Connected as ', '登录账户 ') + safe_text(identity[1]) + f'  ·  UID {identity[2]}', style=SUCCESS)]
        if view.in_sessions:
            session, pane = selected_work(view, hid)
            if session:
                lines += [Text(''), Text(session['id'] + '  ' + safe_text(session['name']), style=ACCENT),
                          Text(selection_detail(pane))]
    lines += [Text(''), *route_lines(view)]
    if hid in view.latencies:
        minutes = max(0, int((time.time() - view.latencies[hid][2]) / 60))
        age = tr('just now', '刚刚') if not minutes else f'{minutes} ' + tr('min ago', '分钟前')
        lines.append(Text('TCP  ' + latency_text(view, hid) + '  ·  ' + age))
    if hid in view.errors:
        error = view.errors[hid]
        lines.extend([Text(''), Text(safe_text(error), style='red')])
        if 'host key' in error.lower() or 'machine' in error.lower():
            remedy = tr('Confirm the host identity with the administrator before reconnecting.',
                        '请先向管理员核对主机身份，再重新连接。')
        elif 'authenticat' in error.lower():
            remedy = tr('Check the account and keys for each SSH hop.', '请检查每一跳的账户和 SSH 密钥。')
        elif 'tmux' in error.lower():
            remedy = tr('Check Python 3 and tmux on the Linux target.', '请检查远端 Linux 的 Python 3 和 tmux。')
        else:
            remedy = tr('Check SSH access, the route and the remote account.', '请检查 SSH 连接、跳板路径与远端账户。')
        lines.append(Text(remedy, style=WARN))
    if view.notes:
        lines += [Text(''), Text(tr('Discovery notes', '发现提示'), style=ACCENT), *map(Text, view.notes)]
    return lines


def meter(used, total, width):
    if not total or width < 48:
        return Text('')
    count = min(24, width // 5)
    filled = min(count, max(0, round(used / total * count)))
    return Text('█' * filled, style=WARN if used / total >= .9 else SUCCESS).append('░' * (count - filled) + '  ', style=MUTED_STYLE)


def usage_line(used, total, width, *, ram=False):
    amount = total - used if ram else (total - used) / 1024
    free = tr(f'{amount:.1f} GiB free', f'空闲 {amount:.1f} GiB')
    reading = f'{used:.1f} / {total:.1f} GiB' if ram else f'{used:g} / {total:g} MiB'
    line = meter(used, total, width)
    return line.append(reading).append('   ' + free, style=SUCCESS)


def resource_lines(view, hid, width):
    lines = []
    if hid in view.resource_jobs:
        lines.append(Text(tr('Reading resources…', '正在读取资源…'), style=ACCENT))
    if hid in view.resource_errors:
        lines.append(Text(safe_text(view.resource_errors[hid]), style='red'))
        if hid not in view.trees:
            lines.append(Text(tr('Try connecting with Enter before opening resources.', '请先返回服务器列表，按 Enter 连接后再查看资源。')))
    if hid not in view.snapshots:
        return lines
    stamp, caps = view.snapshots[hid]
    age = max(0, int(time.monotonic() - stamp))
    if age >= SNAPSHOT_TTL:
        lines.append(Text(tr('Stale snapshot · r to refresh', '快照已过期 · 按 r 刷新'), style=WARN))
    clock = time.strftime('%H:%M:%S', time.localtime(time.time() - age))
    label = (tr('Last successful snapshot · ', '上次成功读取 · ') if hid in view.resource_errors
             else tr('Snapshot · ', '资源快照 · '))
    lines.append(Text(label + clock, style=MUTED_STYLE))
    metrics = caps['resources']['data']
    if metrics:
        total = metrics['memory_total_kib'] / 1048576
        used = total - metrics['memory_available_kib'] / 1048576
        lines += [
            Text(''), Text(tr('Memory', '内存'), style=ACCENT),
            usage_line(used, total, width, ram=True),
            Text(tr('Load  1 / 5 / 15 min     ', '负载  1 / 5 / 15 分钟     ')).append('  '.join(f'{n:.2f}' for n in metrics['load'])),
        ]
    else:
        lines.append(Text(tr('Memory and load unavailable', '无法获取内存和负载'), style=WARN))
    gpu = caps['gpu']
    lines += [Text(''), Text(tr('GPU memory', 'GPU 显存'), style=ACCENT)]
    for card in gpu['data'] or []:
        used, total = card['memory_used_mib'], card['memory_total_mib']
        lines.append(Text(f"GPU {card['index']}  " + safe_text(card['name']), style='bold'))
        if used is None or total is None or not 0 <= used <= total:
            lines.append(Text(tr('Memory unavailable', '显存读数不可用'), style=MUTED_STYLE))
        else:
            lines.append(usage_line(used, total, width))
    if not gpu['data']:
        description = tr('No GPU data', '暂无 GPU 数据')
        if gpu['reason'] == 'tool_missing':
            description += tr(' · nvidia-smi is missing', ' · 未找到 nvidia-smi')
        elif gpu['reason']:
            description += ' · ' + safe_text(gpu['reason'])
        lines.append(Text(description, style=MUTED_STYLE))
    return lines


def footer(view, width):
    if view.prompt:
        if view.prompt[0] == 'create':
            return hints([('Enter', tr('create', '创建')), ('Esc', tr('cancel', '取消'))], width)
        return hints([('y', tr('confirm close', '确认关闭')), ('Esc', tr('cancel', '取消'))], width)
    if view.editing:
        return hints([('Enter', tr('open', '进入')), ('Tab', tr('select', '选中')), ('↑↓', tr('choose', '选择')),
                      ('Esc', tr('restore', '还原')), ('Ctrl-U', tr('clear', '清空'))], width)
    pairs = []
    if view.selected:
        hid, sid, _, pane = view.selected
        connected = hid in view.trees
        action = tr('connect', '连接')
        if connected:
            action = tr('attach', '进入') if sid else tr('sessions', '会话')
            if not view.trees[hid]['sessions']:
                action = tr('create', '新建')
        pairs = [('Enter', action), ('/', tr('search', '搜索')), ('g', tr('resources', '资源'))]
        if sid:
            pairs.extend([('←', tr('back', '返回')), ('→', tr('panes', '分屏')),
                          ('n', tr('new', '新建')), ('v/-', tr('split', '拆分')) if pane else ('x', tr('close', '关闭'))])
        else:
            pairs.append(('p', tr('pin', '置顶')))
            if connected:
                pairs.extend([('s', tr('socket', '套接字')), ('n', tr('new', '新建')), ('d', tr('disconnect', '断开'))])
            pairs.append(('t', tr('latency', '延迟')))
        if len(view.trees) > 1:
            pairs.append(('G', tr('compare', '对比')))
        pairs.append(('i', tr('details', '详情')))
        if view.search_origin:
            pairs.append(('Esc', tr('clear', '还原')))
    else:
        pairs.append(('r', tr('reload aliases', '刷新别名')))
    if sys.platform == 'darwin':
        pairs.append(('o', tr('proxy', '代理')))
    return hints([*pairs, ('?', tr('help', '帮助')), ('q', tr('back', '返回'))], width)


def feedback(view, width):
    if view.prompt:
        if view.prompt[0] == 'create':
            title = view.message or tr('New session on ', '新建会话于 ') + view.prompt_label
            return Group(fit(Text(title, style=WARN), width), input_field(view.value, view.cursor, width))
        question = tr('Close session and its programs?', '关闭会话及其中的程序？')
        return Group(fit(Text(question, style='bold red'), width), fit(Text(view.prompt_label, style='bold'), width))
    if view.message:
        return fit(Text(view.message, style=WARN), width)
    if view.selected:
        hid = view.selected[0]
        if hid in view.errors:
            return fit(Text(safe_text(view.errors[hid]), style='red'), width)
        if view.in_sessions:
            session, pane = selected_work(view, hid)
            prefix = safe_text((session or {}).get('prefix', ''))
            if prefix.startswith('C-'):
                prefix = 'Ctrl-' + prefix[2:]
            note = tr('Detach  ', '离开  ') + prefix + ' d' if prefix and prefix != 'None' else ''
            return pair(Text(selection_detail(pane), style=MUTED_STYLE), Text(note, style=MUTED_STYLE), width)
        if hid in view.trees:
            count = len(view.trees[hid]['sessions'])
            return fit(Text(view.links[hid].tmux_socket + '  ·  ' + f"{count} " + tr('sessions', '个会话') + '  ·  ' + location(view.links[hid].host), style=SUCCESS), width)
        return fit(Text(location(view.links[hid].host), style=MUTED_STYLE), width)
    return fit(Text(tr('Tab opens local sessions.', '按 Tab 打开本机会话。'), style=MUTED_STYLE), width)


def panel(view, width, height):
    from gpu_ui import console
    title = {'help': tr('Keyboard shortcuts', '快捷键'), 'resources': tr('Resources', '资源'),
             'details': tr('Connection details', '连接详情')}[view.panel]
    pairs = [('Esc', tr('back', '返回')), ('↑↓', tr('scroll', '滚动'))]
    subtitle = Text('')
    if view.panel == 'help':
        lines = help_lines()
    else:
        hid = view.selected[0]
        title += '   /   ' + safe_text(view.links[hid].host['name'])
        if view.panel == 'details':
            lines = detail_lines(view, hid)
            pairs.insert(0, ('r', tr('refresh', '刷新')))
        else:
            lines = resource_lines(view, hid, width)
            pairs.insert(0, ('r', tr('refresh', '刷新')))
            if view.in_sessions:
                subtitle = work_heading(view, hid, width)
                pairs.insert(0, ('Enter', tr('attach', '进入')))
    wrapped = [fragment for line in lines for fragment in line.wrap(console, width)]
    view.page = max(1, height - 3)
    view.max_scroll = max(0, len(wrapped) - view.page)
    view.scroll = min(view.scroll, view.max_scroll)
    count = f'{view.scroll + 1}–{min(len(wrapped), view.scroll + view.page)} / {len(wrapped)}' if view.max_scroll else ''
    body = [pair(Text(title, style=TITLE_STYLE), Text(count, style=MUTED_STYLE), width), subtitle]
    return screen(Group(*body, *wrapped[view.scroll:view.scroll + view.page]), hints(pairs, width), width, height)


def window(rows, key, offset, page):
    index = next((n for n, row in enumerate(rows) if row.key == key), 0)
    offset = max(0, index - page + 1, min(offset, index, len(rows) - page))
    return offset, rows[offset:offset + page]


def render_dashboard(view, width, height):
    width, height = max(1, width), max(1, height)
    view.hits = []
    if view.panel == 'overview':
        return overview(view, width, height)
    if view.panel:
        return panel(view, width, height)
    hosts = view.hosts()
    if not view.in_sessions:
        view.position(hosts)
    hid = view.selected[0] if view.selected and hosts else None
    host = view.links[hid].host if hid else None
    tree = view.trees.get(hid)
    sessions = view.sessions(hid) if tree else []
    if view.in_sessions:
        view.position(sessions)
    wide = width >= 84 and bool(hosts)
    show_hosts = wide or not view.in_sessions
    show_sessions = wide or view.in_sessions
    left = min(36, max(25, width // 3)) if wide else width
    right = width - left - 3 if wide else width

    title = Text(tr('Remote servers', '远程服务器'), style=TITLE_STYLE)
    if view.links:
        title.append(f'   {len(view.trees)}/{len(view.links)}', style=MUTED_STYLE)
        if width >= 62:
            title.append(tr(' connected', ' 已连接'), style=MUTED_STYLE)
    nav = key_hints([(':', tr('actions', '操作')), ('Tab', tr('local', '本机')), ('L', tr('中文', 'English')),
                     ('?', tr('keys', '按键')), ('q', tr('back', '返回'))])
    if view.editing:
        nav = key_hints([('Tab', tr('select', '选中')), ('Esc', tr('cancel', '取消'))])
    elif width < 84:
        nav = hints([('Tab', tr('local', '本机')), ('?', tr('keys', '按键')),
                     (':', tr('actions', '操作')), ('L', tr('中文', 'English'))], width - title.cell_len - 2)
    if title.cell_len + nav.cell_len + 2 > width:
        nav = key_hints([('?', tr('keys', '按键'))]) if not view.editing else Text('')
    body = [pair(title, nav, width)]
    if view.search_origin is not None:
        label = tr('/ Sessions  ', '/ 会话  ') if view.in_sessions else tr('/ Servers  ', '/ 服务器  ')
        count = len(sessions if view.in_sessions else hosts)
        prompt = Text(label, style=ACCENT)
        field = input_field(view.query, view.query_cursor, max(1, width - prompt.cell_len - 8)) if view.editing else Text(view.query)
        body.append(pair(prompt.append_text(field), Text(f'[{count}]', style=MUTED_STYLE), width))
    elif height >= 10:
        body.append(Text(''))

    server_title = Text(tr('Servers', '服务器'), style=ACCENT if not view.in_sessions else MUTED_STYLE)
    server_title.append(f'   {len(hosts)}', style=MUTED_STYLE)
    session_title = Text(safe_text(host['name']) if host else '', style=ACCENT)
    if tree:
        if tree.get('identity'):
            session_title.append('   ' + safe_text(tree['identity'][1]) + ' · ' + view.links[hid].tmux_socket, style=MUTED_STYLE)
        session_title.append(f"   {len(tree['sessions'])} " + tr('sessions', '会话'), style=SUCCESS)
        if hid in view.manual_refresh:
            session_title.append('  …', style=MUTED_STYLE)
    if wide:
        body.append(fit(server_title, left, pad=True).append(' │ ', style=MUTED_STYLE).append_text(fit(session_title, right)))
    elif hosts:
        body.append(fit(server_title if show_hosts else session_title, width))
    view.page = max(1, height - len(body) - (3 if view.prompt else 2))
    view.host_offset, left_rows = window(hosts, (hid, '', '', ''), view.host_offset, view.page)
    view.session_offset, right_rows = window(sessions, view.selected, view.session_offset, view.page)
    view.visible_hosts = [row.key[0] for row in left_rows] if show_hosts else []
    if not hosts:
        lines = [Text(tr('No matching servers. Esc restores the list.', '没有匹配的服务器。按 Esc 还原。'))] if view.links else welcome()
        body.extend(fit(line, width) for line in lines[:view.page])
    else:
        if not tree:
            info = offline(view, hid)
        elif not tree['sessions']:
            info = [Text(tr('No sessions. Use s to switch sockets or n to create.', '暂无会话。按 s 切换套接字，或按 n 新建。'), style=MUTED_STYLE)]
        elif not sessions:
            info = [Text(tr('No match. Esc restores the list.', '没有匹配的会话。按 Esc 还原。'))]
        else:
            info = []
        for n in range(view.page):
            y = len(body)
            line = Text('')
            if show_hosts:
                if n < len(left_rows):
                    row = left_rows[n]
                    line = host_line(view, row, left)
                    view.hits.append((y, 0, left, row.key))
                # Limit the host highlight to its own column.
                line = Text('').append_text(fit(line, left, pad=wide))
            if wide:
                line.append(' │ ', style=MUTED_STYLE)
            if show_sessions:
                if n < len(right_rows):
                    row = right_rows[n]
                    line.append_text(session_line(view, row, right))
                    view.hits.append((y, width - right, width, row.key))
                elif n < len(info):
                    line.append_text(fit(info[n], right))
            body.append(line)
    return screen(Group(*body), footer(view, width), width, height, message=feedback(view, width))


def free_memory(caps):
    """Memory headroom is a snapshot, never a reservation or a scheduling signal."""
    metrics = caps['resources']['data']
    ram = f"{metrics['memory_available_kib'] / 1048576:.1f} GiB" if metrics else '—'
    free = []
    for card in caps['gpu']['data'] or []:
        total, used = card['memory_total_mib'], card['memory_used_mib']
        if total is not None and used is not None and 0 <= used <= total:
            free.append((total - used, card['index']))
    gpu = '—'
    if free:
        amount, index = max(free)
        gpu = f'#{index}  {amount / 1024:.1f} GiB'
    return ram, gpu


def overview(view, width, height):
    title = Text(tr('Connected servers', '已连接服务器'), style=TITLE_STYLE)
    title.append('   ' + tr('Available memory · most free GPU memory per host', '可用内存 · 单卡最大空闲显存'), style=MUTED_STYLE)
    body = [fit(title, width), Text('')]
    view.page = max(1, height - 5)
    hosts = view.overview
    index = hosts.index(view.compare_hid)
    view.scroll = max(0, index - view.page + 1, min(view.scroll, index, len(hosts) - view.page))
    for hid in hosts[view.scroll:view.scroll + view.page]:
        chosen = hid == view.compare_hid
        name = Text(('▌ ' if chosen else '  ') + safe_text(view.links[hid].host['name']), style=FOCUS if chosen else '')
        if hid not in view.trees:
            detail = Text(tr('Disconnected', '已断开'), style=WARN)
        elif hid in view.resource_jobs:
            detail = Text(tr('Reading…', '正在读取…'), style=MUTED_STYLE)
        elif hid in view.resource_errors or hid not in view.snapshots:
            detail = Text(tr('Unavailable · g for details', '不可用 · g 查看详情'), style=WARN)
        elif time.monotonic() - view.snapshots[hid][0] >= SNAPSHOT_TTL:
            detail = Text(tr('Stale · r to refresh', '已过期 · 按 r 刷新'), style=WARN)
        else:
            ram, gpu = free_memory(view.snapshots[hid][1])
            detail = Text(f'RAM  {ram:>10}    GPU  {gpu:>15}', style=SUCCESS)
            if width < 58:
                detail = Text('GPU  ' + gpu, style=SUCCESS)
        body.append(pair(name, detail, width))
    note = tr('Snapshots cached for 60s · — means unavailable', '快照缓存 60 秒 · — 表示数据不可用')
    keys = [('Enter', tr('sessions', '会话')), ('g', tr('details', '详情')),
            ('r', tr('refresh', '刷新')), ('Esc', tr('back', '返回'))]
    return screen(Group(*body), hints(keys, width), width, height, message=fit(Text(note, style=MUTED_STYLE), width))
