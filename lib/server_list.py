# pimux-managed: terminal server picker, local preferences and scoped search.
"""Stable choices are host, session, window and pane IDs, never row numbers."""
from dataclasses import dataclass
import fcntl
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from gpu_ui import tr
from hosts import safe_text


def host_key(hid):
    return hid, '', '', ''


def read_ids(path):
    try:
        if not path.is_symlink() and path.stat().st_size <= 65536:
            return path.read_text().splitlines()
    except (OSError, UnicodeError):
        pass
    return []


def save_ids(path, values):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile('w', dir=path.parent, delete=False) as saved:
        try:
            saved.writelines(value + '\n' for value in values)
            saved.flush()
            os.replace(saved.name, path)
        finally:
            Path(saved.name).unlink(missing_ok=True)


class Preferences:
    def __init__(self):
        state = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'pimux'
        self.last = state / 'last-remote-host'
        self.pins = state / 'pinned-remote-hosts'
        self.pinned = read_ids(self.pins)

    def initial(self, links):
        last = read_ids(self.last)
        if last and last[0] in links:
            return host_key(last[0])
        return None

    def toggle(self, hid):
        self.pins.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(self.pins.with_suffix('.lock'), os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            pins = read_ids(self.pins)
            if hid in pins:
                pins.remove(hid)
            else:
                pins.insert(0, hid)
            save_ids(self.pins, pins)
            self.pinned = pins


@dataclass(frozen=True)
class Row:
    key: tuple
    title: str
    detail: str = ''


def server_rows(links, pinned, query):
    terms = query.casefold().split()
    order = dict.fromkeys([*pinned, *links])
    rows = []
    for hid in order:
        if hid not in links:
            continue
        host = links[hid].host
        if terms:
            fields = [host.get(k, '') for k in ('host_id', 'name', 'address', 'alias', 'user', 'socket', 'ssh_config')]
            text = ' '.join(fields).casefold()
            if not all(word in text for word in terms):
                continue
        rows.append(Row(host_key(hid), safe_text(host['name'])))
    return rows


def pane_summary(pane):
    if len(pane) < 9:
        return ''
    window, program, path, dead, _ = pane[4:]
    program = (tr('exited', '已退出') if dead else program) or '—'
    # Keep the project visible even on a narrow terminal. The full path is in details.
    project = Path(path).name or path
    parts = dict.fromkeys(part for part in (program, project or window) if part)
    return '  ·  '.join(safe_text(part) for part in parts)


def session_rows(hid, tree, expanded, query):
    terms = query.casefold().split()
    rows = []
    for session in tree['sessions']:
        sid, name, panes = session['id'], session['name'], session['panes']
        title = safe_text(name) + '  ' + sid
        root = (hid, sid, '', '')
        head = (name + ' ' + sid).casefold()
        needs = [word for word in terms if word not in head]
        opened = (hid, sid) in expanded
        if not needs:
            active = next((pane for pane in panes if len(pane) > 8 and pane[8]), panes[0] if panes else [])
            rows.append(Row(root, ('▾ ' if opened else '▸ ') + title, pane_summary(active)))
            if not opened:
                continue
        for entry in panes:
            wid, pane, wi, pi = entry[:4]
            if needs:
                searchable = f'{wi}.{pi} ' + ' '.join(map(str, entry[:7])).casefold()
                if not all(word in searchable for word in needs):
                    continue
            prefix = title + '  ' if needs else '    '
            location = tr('Window', '窗口') + f' {wi} · ' + tr('Pane', '分屏') + f' {pi}  {pane}'
            rows.append(Row((hid, sid, wid, pane), prefix + location, pane_summary(entry)))
    return rows
