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
        self.hidden_path = state / 'hidden-remote-hosts'
        self.pinned = read_ids(self.pins)
        self.hidden = read_ids(self.hidden_path)
        self.recent = next(iter(read_ids(self.last)), None)

    def initial(self, links):
        if self.recent in links and self.recent not in self.hidden:
            return host_key(self.recent)
        return None

    def remember(self, hid):
        save_ids(self.last, [hid])
        self.recent = hid

    def toggle(self, hid, *, hidden=False):
        path = self.hidden_path if hidden else self.pins
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(path.with_suffix('.lock'), os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            values = read_ids(path)
            if hid in values:
                values.remove(hid)
            else:
                values.insert(0, hid)
            save_ids(path, values)
            if hidden:
                self.hidden = values
            else:
                self.pinned = values


@dataclass(frozen=True)
class Row:
    key: tuple
    title: str
    detail: str = ''
    pane_count: int = 0
    program: str = ''
    directory: str = ''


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


def work_row(key, title, pane, pane_count=0):
    if len(pane) < 9:
        return Row(key, title, pane_count=pane_count)
    window, program, path, dead, _ = pane[4:]
    program = safe_text((tr('exited', '已退出') if dead else program) or '—')
    project = safe_text(Path(path).name or path or window)
    summary = program + ('  ·  ' + project if project and project != program else '')
    # Cards use the active pane's path. Compact and search rows keep the basename.
    return Row(key, title, summary, pane_count, program, safe_text(path) if pane_count else '')


def session_rows(hid, tree, pane_session, query):
    """Show one level at a time. A search may reach panes across sessions."""
    terms = query.casefold().split()
    rows = []
    for session in tree['sessions']:
        sid, name, panes = session['id'], session['name'], session['panes']
        if pane_session and sid != pane_session:
            continue
        needs = []
        if terms:
            head = (name + ' ' + sid).casefold()
            needs = [word for word in terms if word not in head]
        if not pane_session and not needs:
            active = next((pane for pane in panes if len(pane) > 8 and pane[8]), panes[0] if panes else [])
            rows.append(work_row((hid, sid, '', ''), '▸ ' + safe_text(name), active, len(panes)))
            continue
        for entry in panes:
            wid, pane, wi, pi = entry[:4]
            if needs:
                searchable = f'{wi}.{pi} ' + ' '.join(map(str, entry[:7])).casefold()
                if not all(word in searchable for word in needs):
                    continue
            prefix = safe_text(name) + '  /  ' if not pane_session else ''
            location = tr('Window', '窗口') + f' {wi} · ' + tr('Pane', '分屏') + f' {pi}'
            rows.append(work_row((hid, sid, wid, pane), prefix + location, entry))
    return rows
