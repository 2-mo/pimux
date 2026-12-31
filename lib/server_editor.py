# pimux-managed: create, edit and remove PiMux-owned server entries.
"""Forms are local. The picker must get a separate Open action before SSH."""
import getpass
from pathlib import Path

from rich.console import Group
from rich.text import Text

from gpu_ui import MUTED_STYLE, TITLE_STYLE, edit_line, input_field, screen, tr
from home_ui import highlighted
from hosts import safe_text, update_host
from saved_servers import endpoint, record
from workspace_view import ACCENT, fit, hints


class ServerEditor:
    def __init__(self, path, old, links, *, remove=False):
        self.path = path or Path.home() / '.config/pimux/hosts.json'
        self.old, self.links, self.remove = old, links, remove
        self.fields = dict(address='', user=getpass.getuser(), port='22', name='', jump='', identity_file='')
        if old:
            self.fields = {field: str(old[field] or '') for field in self.fields}
        self.advanced = bool(self.fields['jump'] or self.fields['identity_file'])
        self.active, self.cursor = 'address', len(self.fields['address'])
        self.error, self.offset, self.hits = '', 0, {}
        self.aliases = sorted({link.host['alias'] for link in links.values() if 'alias' in link.host})
        self.choosing, self.alias_index = False, 0

    def order(self):
        rows = ['address', 'user', 'port', 'name', 'more']
        if self.advanced:
            rows.append('jump')
            if self.aliases:
                rows.append('pick')
            rows.append('identity_file')
        return rows + ['save']

    def focus(self, key):
        if self.active == 'address' and self.fields['address'] and key != 'address':
            # Split a paste once, so later user/port edits are authoritative.
            try:
                user, host, number = endpoint(self.fields['address'].strip())
            except ValueError as error:
                self.show_error(error)
                return False
            self.fields['address'] = host
            if user:
                self.fields['user'] = user
            if number:
                self.fields['port'] = str(number)
        self.active, self.cursor = key, len(self.fields.get(key, ''))
        return True

    def show_error(self, error):
        messages = {
            'Invalid address': ('address', '输入主机名、IP 或 user@host:port。'),
            'Invalid user': ('user', '请检查远端用户名。'),
            'Invalid port': ('port', '端口须为 1–65535 的数字。'),
            'Choose a unique display name': ('name', '已有同名服务器，请换一个显示名称。'),
            'Invalid display name': ('name', '显示名称限 100 个可见字符。'),
            'Invalid jump host': ('jump', '使用 SSH 别名或 user@host:port 指定跳板机。'),
            'That jump alias is ambiguous': ('jump', '多个配置中有这个别名，请改用明确的跳板机地址。'),
            'Use a literal file path': ('identity_file', '请填写以 / 或 ~/ 开头的密钥路径。'),
            'Entry changed. Reload with r before editing.': ('save', '另一窗口已修改记录。取消后按 r 刷新。'),
            'At most 32 explicit hosts are supported': ('save', '最多可保存 32 台服务器。'),
        }
        field, message = messages.get(str(error), (self.active, '无法保存，请检查配置和文件权限。'))
        if isinstance(error, OSError):
            self.error = tr('Cannot save. Check file permissions.', '无法保存，请检查文件权限。')
        else:
            self.error = tr(safe_text(str(error)), message)
        if self.active != 'address' or field not in ('user', 'port'):
            self.active = field
            self.cursor = len(self.fields.get(field, ''))

    def save(self):
        try:
            host = None if self.remove else record(self.fields, self.links, self.old)
            update_host(self.path, host, previous=self.old)
            return True, self.old if self.remove else host
        except (ValueError, OSError) as error:
            self.show_error(error)
            return False, None

    def on_key(self, key):
        name = getattr(key, 'name', None) or key
        clicked = self.hits.get(key.mouse_xy[1]) if name == 'MOUSE_LEFT' else None
        self.error = ''
        if self.choosing:
            if name == 'KEY_ESCAPE':
                self.choosing = False
            elif name == 'KEY_ENTER' or clicked in self.aliases:
                self.fields['jump'] = clicked or self.aliases[self.alias_index]
                self.choosing = False
                self.focus('jump')
            elif name in ('KEY_UP', 'k', 'MOUSE_SCROLL_UP'):
                self.alias_index = max(0, self.alias_index - 1)
            elif name in ('KEY_DOWN', 'j', 'MOUSE_SCROLL_DOWN'):
                self.alias_index = min(len(self.aliases) - 1, self.alias_index + 1)
            return False, None
        if name == 'KEY_ESCAPE':
            return True, None
        if self.remove:
            return self.save() if name == 'y' else (True, None)
        if clicked is not None:
            if not self.focus(clicked):
                return False, None
            if clicked in self.fields:
                return False, None
            name = 'KEY_ENTER'
        order = self.order()
        index = order.index(self.active)
        if name in ('KEY_UP', 'KEY_BTAB', 'KEY_DOWN', 'KEY_TAB', '\t'):
            step = -1 if name in ('KEY_UP', 'KEY_BTAB') else 1
            self.focus(order[(index + step) % len(order)])
        elif name == 'KEY_ENTER':
            if self.active == 'save':
                return self.save()
            if self.active == 'more':
                self.advanced = not self.advanced
                if self.advanced:
                    self.focus('jump')
            elif self.active == 'pick':
                self.choosing, self.alias_index = True, 0
            elif self.focus('save'):
                try:
                    record(self.fields, self.links, self.old)
                except ValueError as error:
                    self.show_error(error)
        elif self.active in self.fields:
            value, cursor = edit_line(self.fields[self.active], self.cursor, name)
            if len(value) <= 4096:
                self.fields[self.active], self.cursor = value, cursor
        return False, None

    def render(self, width, height):
        self.hits = {}
        if self.remove:
            title = Text(tr('Remove saved server?', '移除已保存的服务器？'), style='bold red')
            label = Text(safe_text(self.old['name']) + '  ·  ' + safe_text(self.old['address']), style='bold')
            note = tr('Removes only this PiMux entry. Remote sessions keep running.', '只移除本机 PiMux 记录。远端会话继续运行。')
            body = Group(title, Text(''), fit(label, width), Text(note))
            keys = [('y', tr('remove', '确认移除')), ('Esc', tr('cancel', '取消'))]
            return screen(body, hints(keys, width), width, height, message=Text(self.error, style='red'))
        if self.choosing:
            title = Text(tr('Jump host  /  SSH aliases', '跳板机  /  SSH 自动识别'), style=TITLE_STYLE)
            body = [title]
            page = max(1, height - 2)
            first = max(0, self.alias_index + 1 - page)
            for alias in self.aliases[first:first + page]:
                self.hits[len(body)] = alias
                body.append(highlighted(Text(alias), Text(''), width, self.aliases[self.alias_index] == alias))
            keys = [('Enter', tr('choose', '选用')), ('Esc', tr('back', '返回'))]
            return screen(Group(*body), hints(keys, width), width, height)
        labels = {
            'address': tr('Address', '地址'), 'user': tr('User', '用户名'), 'port': tr('Port', '端口'),
            'name': tr('Name', '显示名称'), 'jump': tr('Jump host', '跳板机'), 'identity_file': tr('Key file', '密钥路径'),
            'more': ('▾ ' if self.advanced else '▸ ') + tr('Jump host and key', '跳板机与密钥'),
            'pick': tr('Choose an SSH alias…', '从 SSH 别名选择跳板机…'),
            'save': tr('Save server', '保存服务器'),
        }
        help_text = {
            'address': tr('Host, IP or user@host:port. Tailscale names work too.', '主机名、IP 或 user@host:port。也可用 Tailscale 名称。'),
            'user': tr('The account you sign in to on the server.', '登录服务器时使用的账号。'),
            'port': tr('SSH port, usually 22.', 'SSH 端口，通常为 22。'),
            'name': tr('Optional. Defaults to the address.', '选填。留空时使用地址。'),
            'jump': tr('SSH alias or user@gateway:port. Leave blank for direct SSH.', 'SSH 别名或 user@gateway:port。直连请留空。'),
            'pick': tr('Choose a gateway from local SSH settings.', '从本机 SSH 配置选取跳板机。'),
            'identity_file': tr('Optional path such as ~/.ssh/id_ed25519. Never paste a private key.', '填路径，比如 ~/.ssh/id_ed25519。请勿粘贴密钥内容。'),
            'more': tr('Optional. Press Enter to show or hide settings.', '选填。按 Enter 展开或收起。'),
            'save': tr('Save locally without connecting. SSH config stays unchanged.', '仅保存到本机，不会连接或修改 SSH 配置。'),
        }
        title = tr('Edit server', '编辑服务器') if self.old else tr('Add server', '添加服务器')
        body = [Text(' PiMux  /  ' + title, style=TITLE_STYLE)]
        if height >= 15:
            body += [Text(''), Text(' ' + tr('Connection', '连接信息'), style=ACCENT)]
        order = self.order()
        page = max(1, height - len(body) - 2)
        index = order.index(self.active)
        self.offset = max(0, index - page + 1, min(self.offset, index, len(order) - page))
        for field in order[self.offset:self.offset + page]:
            active = field == self.active
            self.hits[len(body)] = field
            if field in self.fields:
                label = fit(Text(('▌ ' if active else '  ') + labels[field], style=ACCENT if active else ''),
                            min(15, max(8, width // 3)), pad=True)
                room = max(1, width - label.cell_len)
                value = self.fields[field]
                if active:
                    data = input_field(value, self.cursor, room)
                    data.pad_right(max(0, room - data.cell_len))
                elif value:
                    data = Text(safe_text(value))
                else:
                    data = Text((self.fields['address'] if field == 'name' else '') or tr('Optional', '选填'), style=MUTED_STYLE)
                line = label.append_text(data)
            else:
                note = ''
                if field == 'more' and not self.advanced and (self.fields['jump'] or self.fields['identity_file']):
                    note = tr('Configured', '已设置')
                if field == 'save':
                    note = 'Enter'
                line = highlighted(Text(labels[field], style='bold'), Text(note, style=MUTED_STYLE), width, active)
            body.append(fit(line, width))
        message = Text(self.error, style='red') if self.error else Text(help_text[self.active], style=MUTED_STYLE)
        action = (tr('review', '检查') if self.active in self.fields else
                  tr('save', '保存') if self.active == 'save' else tr('choose', '选择'))
        keys = [('Enter', action), ('Tab / ↑↓', tr('field', '切换项目')), ('Esc', tr('cancel', '取消')), ('Ctrl-U', tr('clear', '清空'))]
        return screen(Group(*body), hints(keys, width), width, height, message=fit(message, width))
