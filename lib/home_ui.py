# pimux-managed: the local starting point for choosing one workspace.
"""The home list never opens a connection, runs ssh -G or polls a device."""
import sys

from rich.console import Group
from rich.text import Text

from gpu_ui import MUTED_STYLE, TITLE_STYLE, screen, tr
from hosts import safe_text
from server_list import host_key
from workspace_view import ACCENT, CARD_WIDTH, FOCUS, SUCCESS, WARN, card, fit, hints, latency_text, pair


def source(host):
    if 'jump' in host:
        return tr('Manual', '手动添加')
    if 'ssh_config' in host:
        return tr('SSH config', 'SSH 自动识别')
    return tr('Inventory', '已配置')


def visible(view, *, hidden=False):
    excluded = set(view.preferences.hidden) - view.trees.keys()
    return {hid: link for hid, link in view.links.items() if (hid in excluded) == hidden}


def favorites(view):
    """Keep active connections reachable even when a profile was hidden elsewhere."""
    links = visible(view)
    preferred = [*view.preferences.pinned, *view.trees, view.preferences.recent, view.saved_here]
    items = [hid for hid in dict.fromkeys(preferred) if hid in links]
    # Offer a small starter list when importing a large inventory. A user's
    # deliberate pins and active connections are never capped or discarded.
    saved = [hid for hid, link in links.items() if 'ssh_config' not in link.host and hid not in items]
    return [*items, *saved[:max(0, 3 - len(items))]]


def choices(view):
    items = [':local', *favorites(view), ':all', ':add']
    if visible(view, hidden=True):
        items.append(':hidden')
    return items


def focus(view, key=None):
    items = choices(view)
    if key not in items:
        key = items[1] if len(items) > 3 and items[1] != ':all' else (':all' if visible(view) else ':add')
    view.place = key
    view.selected = host_key(key) if key in view.links else None


def highlighted(left, right, width, active):
    label = Text('▌ ' if active else '  ').append_text(left)
    result = fit(pair(label, right, width), width, pad=active)
    if active:
        result.stylize(FOCUS)
    return result


def server_name(view, hid):
    host = view.links[hid].host
    name = Text('')
    if hid in view.preferences.pinned:
        name.append('★ ', style=WARN)
    return name.append(safe_text(host['name']), style='bold')


def session_count(view, hid):
    count = len(view.trees[hid]['sessions'])
    return tr('1 session' if count == 1 else f'{count} sessions', f'{count} 个会话')


def server_card(view, hid, width):
    host = view.links[hid].host
    detail = Text(source(host), style=MUTED_STYLE)
    meta = Text()
    timing = view.links[hid].timing
    if timing and timing.end is None:
        state = Text('◌ SSH', style=ACCENT)
    elif hid in view.trees:
        state = Text('● ' + tr('Connected', '已连接'), style=SUCCESS)
        meta = Text(session_count(view, hid), style=MUTED_STYLE)
        identity = view.trees[hid].get('identity')
        if identity:
            detail.append('  ·  ' + safe_text(identity[1]))
    else:
        state = (Text('! ' + tr('Disconnected', '未连接'), style='red') if hid in view.errors else
                 Text('○ ' + tr('Not connected', '未连接'), style=MUTED_STYLE))
        if host.get('jump'):
            detail.append('  ·  ' + tr('via ', '经 ') + safe_text(host['jump']))
        if hid == view.preferences.recent:
            meta = Text(tr('Recent', '最近使用'), style=MUTED_STYLE)
    latency = latency_text(view, hid)
    if latency:
        meta.append(('  ·  ' if meta else '') + latency, style=MUTED_STYLE)
    return card(server_name(view, hid), state, detail, meta, width, view.place == hid, framed=True)


def server_line(view, hid, width, *, home=False):
    host = view.links[hid].host
    timing = view.links[hid].timing
    if timing and timing.end is None:
        state = Text('◌ SSH', style=ACCENT)
    elif hid in view.trees:
        state = Text('● ' + tr('Connected', '已连接'), style=SUCCESS)
        if width >= 55:
            state.append('  ·  ' + session_count(view, hid))
    elif hid in view.errors:
        state = Text('! ' + tr('Disconnected', '未连接'), style='red')
    elif home and hid == view.preferences.recent and hid not in view.preferences.pinned:
        state = Text(tr('Recent', '最近使用'), style=MUTED_STYLE)
    else:
        state = Text(source(host), style=MUTED_STYLE)
    latency = latency_text(view, hid)
    if latency:
        state.append('  ' + latency, style=MUTED_STYLE)
    return highlighted(server_name(view, hid), state, width, view.selected == host_key(hid))


def render_home(view, width, height):
    focus(view, view.place)
    keys = choices(view)
    links = visible(view)
    found = sum('ssh_config' in link.host for link in links.values())
    saved = favorites(view)
    # Reserve local, management, and footer rows first. Never put a destination
    # below the fold just to show a frame. The bottom border doubles as a gap.
    reserved = 12 + int(':hidden' in keys)
    compact = height < reserved + max(1, len(saved))
    cards = width >= CARD_WIDTH and 0 < len(saved) <= 3 and height >= reserved - 1 + len(saved) * 4
    title = Text('  PiMux  /  ' + tr('Home', '首页'), style=TITLE_STYLE)
    nav = hints([('L', tr('中文', 'English')), ('?', tr('help', '帮助'))], width - title.cell_len - 2)
    top = [pair(title, nav, width)]
    if not compact:
        top.extend([Text(''), Text(' ' + tr('Local', '当前设备'), style=ACCENT)])
    lines = []

    def row(key, label, detail):
        lines.append((key, highlighted(Text(label, style='bold'), Text(detail, style=MUTED_STYLE),
                                       width, view.place == key)))

    def group(label, *, gap=True):
        if not compact and gap:
            lines.append((None, Text('')))
        lines.append((None, Text(' ' + label, style=ACCENT)))

    local = tr('This Mac', '本机 Mac') if sys.platform == 'darwin' else tr('This computer', '本机')
    row(':local', local, tr('Local sessions  Tab', '本机会话  Tab'))
    group(tr('My servers', '常用服务器'))
    for hid in saved:
        if cards:
            lines.extend((hid, line) for line in server_card(view, hid, width))
        else:
            lines.append((hid, server_line(view, hid, width, home=True)))
    if not saved:
        note = (tr('Press p on a server to pin it here.', '在服务器列表按 p，把常用的几台固定在这里。')
                if links else tr('No servers yet. Add one below.', '还没有服务器。从下方添加第一台。'))
        lines.append((None, Text('  ' + note, style=MUTED_STYLE)))
    group(tr('Manage servers', '添加与管理'), gap=not cards)
    detected = tr(f'{found} from SSH', f'SSH 自动识别 {found} 个')
    if not links:
        detected = tr('No SSH aliases', '未识别到 SSH 别名')
    total = '  ' + str(len(links)) if links else ''
    row(':all', tr('All servers', '全部服务器') + total, detected)
    row(':add', tr('+ Add server', '+ 手动添加服务器'), tr('Address or user@host  a', '地址或 user@host  a'))
    if ':hidden' in keys:
        row(':hidden', tr('Hidden servers', '已隐藏的服务器'), str(len(visible(view, hidden=True))) + '  H')

    if height < 9:
        top = top[:1]
        lines = [(key, line) for key, line in lines if key]
    budget = max(1, height - len(top) - 2)
    index = next(i for i, (key, _) in enumerate(lines) if key == view.place)
    view.home_offset = max(0, index - budget + 1, min(view.home_offset, index, len(lines) - budget))
    view.page = budget
    view.visible_hosts = []
    for key, line in lines[view.home_offset:view.home_offset + budget]:
        if key:
            view.hits.append((len(top), 0, width, key))
            if key in view.links and (not view.visible_hosts or key != view.visible_hosts[-1]):
                view.visible_hosts.append(key)
        top.append(fit(line, width))

    notes = {
        ':local': tr('Manage tmux sessions on this computer.', '查看或新建本机 tmux 会话。'),
        ':all': tr('Only the server you open will connect. Press p to pin a favorite.',
                   '按 p 收藏常用服务器，按 Enter 才会连接。') if links else
                tr('Add a server with a, or reload SSH aliases with r.', '按 a 手动添加，或按 r 重新读取 SSH 别名。'),
        ':add': tr('Save an address. Port, jump host and key are optional.', '填写地址即可保存。端口、跳板机和密钥可选。'),
        ':hidden': tr('Restore hidden entries with h.', '选中隐藏的条目后按 h 恢复。'),
    }
    status = Text(notes.get(view.place, ''), style=MUTED_STYLE)
    pairs = [('↑↓', tr('choose', '选择')), ('Enter', tr('open', '进入'))]
    if view.selected:
        hid = view.selected[0]
        host = view.links[hid].host
        if hid in view.errors:
            status = Text(safe_text(view.errors[hid]), style='red')
            pairs[-1] = ('Enter', tr('reconnect', '重连'))
            pairs.append(('i', tr('details', '详情')))
            if 'jump' in host:
                pairs.append(('e', tr('edit', '编辑')))
        elif hid in view.trees:
            keys = [('g', tr('resources', '资源')), ('d', tr('disconnect', '断开连接'))]
            if len(view.trees) > 1:
                keys.append(('G', tr('compare servers', '多机对比')))
            if view.links[hid].timing:
                keys.append(('i', tr('timing', '耗时')))
            status = hints(keys, width)
        else:
            keys = [('p', tr('unpin', '取消收藏') if hid in view.preferences.pinned else tr('pin', '收藏'))]
            if 'jump' in host:
                keys += [('e', tr('edit', '编辑')), ('x', tr('remove', '移除'))]
            status = pair(Text(source(host), style=MUTED_STYLE), hints(keys, width), width)
            pairs[-1] = ('Enter', tr('connect', '连接'))
    if view.message:
        status = Text(view.message, style=WARN)
    pairs += [('/', tr('find', '查找')), ('a', tr('add', '添加')), (':', tr('actions', '操作')), ('q', tr('quit', '退出'))]
    return screen(Group(*top), hints(pairs, width), width, height, message=fit(status, width))
