# pimux-managed: server-first terminal workspace for remote Linux tmux.
"""Keep the picker local. Only an explicit action can open a connection."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import asyncio
import os
import signal
import sqlite3
import subprocess
import sys
from threading import Event
import time

from gpu_ui import console, edit_line, run_screen, tr
from connection_timing import Timeline
from host_latency import TIMING_TTL, probe
from hosts import fetch_host, safe_text
from server_list import Preferences, host_key, server_rows, session_rows
import home_ui
import terminal_motion as motion
from ssh_discovery import discover, profile
from workspace_connection import Workspace
from workspace_view import SNAPSHOT_TTL, render_dashboard

STEPS = {'KEY_UP': -1, 'k': -1, 'KEY_DOWN': 1, 'j': 1, 'MOUSE_SCROLL_UP': -3, 'MOUSE_SCROLL_DOWN': 3}


def server_list(inventory, config_files):
    found = discover(config_files=config_files)
    by_id = {host['host_id']: host for host in inventory}
    for candidate in found['candidates']:
        host = profile(candidate['alias'], candidate['ssh_config'])
        by_id.setdefault(host['host_id'], host)
    notes = [safe_text(note) for note in dict.fromkeys(found['notes'])
             if note != 'pattern_or_negation_not_a_target']
    return list(by_id.values()), notes


class Dashboard:
    def __init__(self, hosts, notes, *, latency=False, reload_servers=None, home=False, inventory_path=None):
        self.links = {host['host_id']: Workspace(host) for host in hosts}
        self.trees, self.errors, self.last_session = {}, {}, {}
        self.pane_focus = {}
        self.session_cache = None
        self.interrupted = {}
        self.empty_host = None
        self.return_home = home
        self.section = 'home' if home else 'servers'
        self.inventory_path = inventory_path
        self.saved_here = None
        self.editor = None
        self.place, self.home_offset = None, 0
        self.preferences = Preferences()
        self.motion = motion.preference()
        self.selected = self.preferences.initial(self.links)
        self.notes = notes
        self.reload_servers, self.reload_job = reload_servers, None
        self.jobs, self.cancellations, self.due = {}, {}, {}
        # Reserve interactive capacity even if several background polls stall.
        self.workers = ThreadPoolExecutor(max_workers=3)
        self.foreground = ThreadPoolExecutor(max_workers=2)
        self.route_job, self.route, self.route_error = None, None, ''
        self.overview, self.compare_hid = [], None
        self.latency, self.requested = latency, []
        self.probe_job, self.probe_due = None, 0
        self.probe_cancel = Event()
        self.manual_refresh = set()
        self.visible_hosts, self.latencies = [], {}
        self.snapshots, self.resource_jobs, self.resource_errors = {}, {}, {}
        self.stale = set()
        self.search_origin = None
        self.editing = False
        self.query, self.query_cursor = '', 0
        self.host_offset = self.session_offset = 0
        self.panel, self.scroll, self.max_scroll = None, 0, 0
        self.palette, self.palette_origin = None, None
        self.page, self.hits = 1, []
        self.pending = self.prompt = None
        self.message, self.value, self.cursor = '', '', 0
        if home:
            home_ui.focus(self, self.selected[0] if self.selected else None)
        else:
            self.position(self.rows())

    @property
    def in_sessions(self):
        return bool(self.selected and (self.selected[1] or self.selected[0] == self.empty_host))

    @property
    def in_panes(self):
        return bool(self.in_sessions and self.selected[3] and not self.editing)

    @property
    def at_home(self):
        return self.section == 'home' and not self.in_sessions

    def activity(self):
        """Only the current layer and explicit foreground work get a cue."""
        if self.editor or self.palette or self.prompt or self.editing or not motion.enabled(console, self.motion):
            return None
        hid = self.selected[0] if self.selected else None
        if self.panel in ('resources', 'overview'):
            visible = self.overview if self.panel == 'overview' else [hid]
            if any(key in self.resource_jobs for key in visible):
                return self.panel, 'busy'
            ok = visible and all(key in self.snapshots and key not in self.resource_errors for key in visible)
            return self.panel, 'ready' if ok else 'idle'
        if self.panel == 'details':
            if self.route_job:
                return 'details', 'busy'
            return 'details', 'ready' if self.route and not self.route_error else 'idle'
        if self.panel:
            return self.panel, 'idle'
        scope = ('panes' if self.in_panes else 'sessions', hid) if self.in_sessions else self.section
        busy = hid in self.manual_refresh or (not self.in_sessions and (self.reload_job or hid in self.requested))
        return scope, 'busy' if busy else 'idle'

    def go_home(self, key=None):
        if self.selected:
            self.select_server(self.selected[0])
        self.end_search()
        self.section, self.return_home = 'home', True
        home_ui.focus(self, key)

    def browse(self, section='servers'):
        self.end_search()
        self.section, self.host_offset = section, 0
        if not self.hosts():
            self.selected = None
        self.position(self.hosts())

    def panes(self):
        hid, sid = self.selected[:2]
        session = next(s for s in self.trees[hid]['sessions'] if s['id'] == sid)
        panes = session['panes']
        if panes:
            previous = self.pane_focus.get(hid, {}).get(sid)
            current = next((p for p in panes if len(p) > 8 and p[8]), panes[0])
            if previous:
                current = next((p for p in panes if p[:2] == previous), current)
            self.end_search()
            self.session_offset = 0
            self.selected = (hid, sid, *current[:2])

    def split_target(self):
        """A session row may stand for a pane only when there is exactly one."""
        if not self.in_sessions or not self.selected[1] or self.editing:
            return None
        hid, sid, _, pane = self.selected
        if pane:
            return self.selected
        for session in self.trees[hid]['sessions']:
            if session['id'] == sid and len(session['panes']) == 1:
                return hid, sid, *session['panes'][0][:2]
        return None

    def back(self):
        if self.in_panes:
            hid, sid, wid, pane = self.selected
            self.pane_focus.setdefault(hid, {})[sid] = [wid, pane]
            self.selected = (hid, sid, '', '')
            self.session_offset = 0
        elif self.in_sessions:
            self.select_server(self.selected[0])
        elif self.section == 'hidden' and not self.return_home:
            self.browse()
        elif self.return_home and not self.at_home:
            self.go_home(self.selected[0] if self.selected else self.place)
        else:
            return True
        return False

    def close(self):
        self.probe_cancel.set()
        if self.route_job:
            self.route_job[0].set()
        for event in self.cancellations.values():
            event.set()
        self.workers.shutdown(wait=True, cancel_futures=True)
        self.foreground.shutdown(wait=True, cancel_futures=True)
        for link in self.links.values():
            link.close()

    def cancel_reads(self, hid):
        # Never delay attachment or exit for a slow SSH status request. Only
        # read operations run here. Never cancel and replay a mutation.
        self.manual_refresh.discard(hid)
        event = self.cancellations.pop(hid, None)
        if event:
            event.set()
        for jobs in (self.jobs, self.resource_jobs):
            job = jobs.pop(hid, None)
            if job and not job.cancel():
                job.exception()

    def deliver_tree(self, hid, tree):
        previous = self.trees.get(hid)
        changed = previous and previous['instance'] != tree['instance']
        if changed:
            self.last_session.pop(hid, None)
            self.pane_focus.pop(hid, None)
        updated = previous != tree
        if updated:
            self.trees[hid] = tree
            if hid in self.pane_focus:
                remaining = {s['id'] for s in tree['sessions']}
                for sid in self.pane_focus[hid].keys() - remaining:
                    del self.pane_focus[hid][sid]
        if self.empty_host == hid and tree['sessions'] and not changed:
            self.select_session(hid)
        self.due[hid] = time.monotonic() + 5
        if self.selected and self.selected[0] == hid and (changed or not self.valid(self.selected)):
            self.select_server(hid, remember=False)
            self.message = tr('The target changed. Select a session again.', '目标已变更，请重新选择会话。')
        return updated

    def valid(self, key):
        hid, sid, wid, pane = key
        if not sid:
            return hid in self.links
        for session in self.trees.get(hid, {}).get('sessions', []):
            if sid == session['id']:
                return not pane or any(p[:2] == [wid, pane] for p in session['panes'])
        return False

    def forget_tree(self, hid, error=None, *, focus=None):
        self.cancel_reads(hid)
        self.session_cache = None
        if error and hid in self.trees:
            tree = self.trees[hid]
            focus = focus or self.selected
            if not focus or focus[0] != hid or not focus[1]:
                focus = self.last_session.get(hid)
            if focus and self.valid(focus):
                self.interrupted[hid] = (self.links[hid].tmux_socket, tree['identity'], tree['instance'], focus)
        elif not error:
            self.interrupted.pop(hid, None)
        self.links[hid].close()
        for table in (self.trees, self.last_session, self.pane_focus, self.snapshots, self.errors, self.resource_errors):
            table.pop(hid, None)
        if error:
            self.errors[hid] = str(error)
        if self.selected and self.selected[0] == hid:
            self.select_server(hid, remember=False)

    def after_connect(self, hid, tree):
        # Resume only the cursor and only in this running picker. A tmux
        # restart can reuse every numeric ID, even for a different job.
        previous = self.interrupted.pop(hid, None)
        if previous:
            socket, identity, instance, focus = previous
            if (socket != self.links[hid].tmux_socket or identity != tree['identity']
                    or instance != tree['instance'] or not self.valid(focus)):
                self.select_server(hid, remember=False)
                self.message = tr('Previous target changed. Choose a session again.', '原目标已变更，请重新选择会话。')
                return
            self.last_session[hid] = focus
            self.message = tr('Reconnected · check selection before attaching.', '已重新连接，请核对选中项后再进入。')
        self.select_session(hid)

    def discard_latency(self, hid):
        """An edited or removed endpoint cannot inherit a queued TCP sample."""
        if self.probe_job and self.probe_job[0] == hid:
            self.probe_cancel.set()
            self.probe_job, self.probe_cancel = None, Event()
        if hid in self.requested:
            self.requested.remove(hid)
        if hid in self.visible_hosts:
            self.visible_hosts.remove(hid)
        self.latencies.pop(hid, None)

    def refresh_latency(self, now):
        wall = time.time()
        expired = [hid for hid, (_, _, sample) in self.latencies.items() if not 0 <= wall - sample < TIMING_TTL]
        for hid in expired:
            del self.latencies[hid]
        changed = bool(expired)
        if self.probe_job:
            hid, future = self.probe_job
            if not future.done():
                return changed
            self.probe_job = None
            try:
                status, ms, sampled = future.result()
            except (OSError, sqlite3.Error):
                status, ms, sampled = 'unavailable', None, time.time()
            if status != 'pending':
                self.latencies[hid] = status, ms, sampled
                if hid in self.requested:
                    self.requested.remove(hid)
                changed = True
        if now >= self.probe_due and not self.prompt:
            for hid in self.requested or (self.visible_hosts if self.latency else []):
                if hid in self.links and (hid in self.requested or hid not in self.latencies):
                    self.probe_job = hid, self.workers.submit(probe, self.links[hid].host, self.probe_cancel)
                    self.probe_due = now + 2
                    return True
        return changed

    def reload_aliases(self):
        if not self.reload_job or not self.reload_job.done():
            return False
        # Avoid changing the row under an open dialog, search or action.
        if self.panel or self.prompt or self.palette or self.editor or self.search_origin is not None:
            return False
        job, self.reload_job = self.reload_job, None
        try:
            hosts, self.notes = job.result()
        except (OSError, ValueError):
            self.message = tr('Could not reload SSH aliases.', '无法重新读取 SSH 别名。')
            return True
        # Keep every authenticated master, even if its alias disappeared from
        # disk. Never replace a verified transport or silently change accounts.
        links = {}
        for host in hosts:
            hid = host['host_id']
            old = self.links.get(hid)
            if old and (hid in self.trees or old.host == host):
                links[hid] = old
            else:
                if old:
                    old.close()
                    self.errors.pop(hid, None)
                    self.interrupted.pop(hid, None)
                links[hid] = Workspace(host)
        for hid in self.trees:
            links.setdefault(hid, self.links[hid])
        for hid in self.links.keys() - links.keys():
            self.links[hid].close()
            self.errors.pop(hid, None)
            self.interrupted.pop(hid, None)
        self.links = links
        self.preferences = Preferences()
        self.probe_cancel.set()
        self.probe_job, self.probe_cancel = None, Event()
        self.requested.clear()
        self.visible_hosts.clear()
        self.latencies.clear()
        for table in (self.snapshots, self.resource_errors):
            for hid in table.keys() - self.trees.keys():
                del table[hid]
        if self.at_home:
            home_ui.focus(self, self.place)
        elif not self.in_sessions:
            rows = self.hosts()
            if not rows:
                self.selected = None
            self.position(rows)
        if not self.in_sessions:
            self.message = tr('SSH aliases reloaded', '已重新读取 SSH 别名') + f'  ·  {len(links)} ' + tr('servers', '台服务器')
        return True

    def refresh(self, force=False):
        now = time.monotonic()
        changed = self.reload_aliases()
        changed = self.refresh_latency(now) or changed
        # Mark a cached reading stale once. Do not poll GPUs or redraw just
        # to count seconds when a resource panel is left open.
        if self.panel in ('resources', 'overview'):
            visible = self.overview if self.panel == 'overview' else [self.selected[0]]
            stale = {hid for hid in visible if hid in self.snapshots and now - self.snapshots[hid][0] >= SNAPSHOT_TTL}
            changed = changed or stale != self.stale
            self.stale = stale
        if self.route_job and self.route_job[1].done():
            _, job = self.route_job
            self.route_job = None
            try:
                self.route = job.result()
            except (ValueError, OSError) as error:
                self.route_error = str(error)
            changed = changed or self.panel == 'details'
        for hid, future in list(self.resource_jobs.items()):
            if future.done():
                del self.resource_jobs[hid]
                self.cancellations.pop(hid, None)
                try:
                    self.snapshots[hid] = time.monotonic(), future.result()
                except (OSError, ValueError) as error:
                    self.resource_errors[hid] = str(error)
                # A late reply still populates the cache. It should not
                # repaint a session list the user has already returned to.
                if self.panel == 'overview' or (self.panel == 'resources' and self.selected[0] == hid):
                    changed = True
        for hid, future in list(self.jobs.items()):
            if future.done():
                del self.jobs[hid]
                if hid in self.manual_refresh:
                    self.manual_refresh.remove(hid)
                    changed = True
                self.cancellations.pop(hid, None)
                try:
                    changed = self.deliver_tree(hid, future.result()) or changed
                except (OSError, ValueError) as error:
                    self.forget_tree(hid, error)
                    changed = True
        if self.prompt:
            return changed
        for hid in self.trees:
            active = self.selected and hid == self.selected[0]
            if hid in self.jobs or hid in self.resource_jobs:
                continue
            if (force and active) or now >= self.due.get(hid, 0) + (0 if active else 25):
                self.cancellations[hid] = Event()
                pool = self.foreground if active else self.workers
                self.jobs[hid] = pool.submit(self.links[hid].refresh, self.cancellations[hid])
        return changed

    def hosts(self):
        links = home_ui.visible(self, hidden=self.section == 'hidden')
        return server_rows(links, self.preferences.pinned, '' if self.in_sessions else self.query)

    def sessions(self, hid):
        pane_session = self.selected[1] if self.in_panes else None
        tree = self.trees[hid]
        query = self.query if self.in_sessions else ''
        # Refresh replaces the snapshot. Cursor movement and repainting can
        # reuse the labels, but actions still revalidate live tmux IDs.
        key = hid, pane_session, query, os.environ.get('PIMUX_LANGUAGE')
        cache = self.session_cache
        if cache is None or cache[0] is not tree or cache[1] != key:
            self.session_cache = tree, key, session_rows(hid, tree, pane_session, query)
        return self.session_cache[2]

    def rows(self):
        return self.sessions(self.selected[0]) if self.in_sessions else self.hosts()

    def position(self, rows):
        for index, row in enumerate(rows):
            if row.key == self.selected:
                return index
        if rows:
            self.selected = rows[0].key
        return 0

    def end_search(self, restore=False):
        if restore and self.search_origin is not None:
            key, self.host_offset, self.session_offset, self.section, self.place = self.search_origin
            self.selected = key if not key or self.valid(key) else host_key(key[0])
            if self.at_home:
                home_ui.focus(self, self.place)
        self.search_origin = None
        self.editing = False
        self.query, self.query_cursor = '', 0

    def select_server(self, hid, *, remember=True):
        # Invalidate old session hits before returning to the server list.
        # A restarted tmux can immediately reuse every previous numeric ID.
        self.hits = []
        if remember and self.in_sessions and self.selected[1]:
            self.last_session[self.selected[0]] = self.selected
        self.end_search()
        self.selected = host_key(hid)
        self.empty_host = None
        if self.section == 'home':
            self.place = hid
        self.session_offset = 0
        self.panel = None

    def select_session(self, hid):
        self.hits = []
        self.end_search()
        sessions = self.trees[hid]['sessions']
        self.empty_host = None if sessions else hid
        if sessions:
            last = self.last_session.get(hid)
            self.selected = last if last and self.valid(last) else (hid, sessions[0]['id'], '', '')
        else:
            self.selected = host_key(hid)

    def start(self, action, key):
        tree = self.trees.get(key[0])
        if action == 'create' and tree and not self.in_sessions:
            self.select_session(key[0])
        request = (action, key, tree['instance'] if tree else None)
        if action in {'create', 'close'}:
            hid, sid, _, _ = key
            host = self.links[hid].host
            self.prompt_label = safe_text(host['name']) + ' / ' + self.links[hid].tmux_socket
            if action == 'close':
                session = next(s for s in tree['sessions'] if s['id'] == sid)
                self.prompt_label = sid + '  ' + self.prompt_label + '  ·  ' + safe_text(session['name'])
            if tree.get('identity'):
                self.prompt_label += '  ·  ' + safe_text(tree['identity'][1])
            self.prompt = request
            self.value, self.cursor = '', 0
            return False
        self.pending = request
        return True

    def inspect_route(self):
        from ssh_route import preview
        if self.route_job:
            self.route_job[0].set()
        self.route, self.route_error = None, ''
        cancel = Event()
        self.route_job = cancel, self.foreground.submit(preview, self.links[self.selected[0]].host, cancel)
        self.panel, self.scroll = 'details', 0

    def open_resources(self, force=False):
        self.panel, self.scroll = 'resources', 0
        return self.request_resources(self.selected[0], force)

    def request_resources(self, hid, force, *, background=False):
        cached = self.snapshots.get(hid)
        if hid in self.resource_jobs or (not force and cached and time.monotonic() - cached[0] < SNAPSHOT_TTL):
            return False
        self.resource_errors.pop(hid, None)
        if hid not in self.trees:
            return self.start('inspect', self.selected)
        self.cancel_reads(hid)
        self.cancellations[hid] = Event()
        pool = self.workers if background else self.foreground
        self.resource_jobs[hid] = pool.submit(self.links[hid].resources, self.cancellations[hid])
        return False

    def compare(self, force=False):
        self.overview = [row.key[0] for row in server_rows(self.links, self.preferences.pinned, '')
                         if row.key[0] in self.trees]
        if not self.overview:
            self.message = tr('Connect to a server to compare resources.', '请先连接服务器，再比较资源。')
            self.panel = None
            return
        current = self.compare_hid if self.panel == 'overview' else self.selected[0] if self.selected else None
        self.compare_hid = current if current in self.overview else self.overview[0]
        self.panel, self.scroll = 'overview', 0
        for hid in self.overview:
            self.request_resources(hid, force, background=hid != self.compare_hid)

    def compare_key(self, name, steps):
        if name in steps or name in ('KEY_HOME', 'KEY_END'):
            index = self.overview.index(self.compare_hid)
            size = len(self.overview)
            delta = steps.get(name, -size if name == 'KEY_HOME' else size)
            self.compare_hid = self.overview[min(size - 1, max(0, index + delta))]
        elif name == 'r':
            self.compare(force=True)
        elif name in ('KEY_ENTER', 'g') and self.compare_hid in self.trees:
            self.select_server(self.compare_hid)
            self.select_session(self.compare_hid)
            if name == 'g':
                return self.open_resources()
        elif name in ('G', 'q', 'KEY_ESCAPE', 'KEY_LEFT'):
            self.panel = None
        return False

    def prompt_key(self, name):
        action = self.prompt[0]
        if name == 'KEY_ESCAPE' or (action == 'close' and name != 'y'):
            self.prompt = None
            self.message = tr('Cancelled', '已取消')
        elif action == 'close' or (name == 'KEY_ENTER' and self.value.strip()):
            if action == 'create':
                from remote_workspace import session_name
                try:
                    session_name(self.value)
                except ValueError:
                    self.message = tr('Use 1–100 letters, numbers, spaces, _ or -. Do not start with -.',
                                      '限 1–100 个字母、汉字、数字、空格、下划线或短横线，不能以短横线开头。')
                    return False
            self.pending, self.prompt = self.prompt, None
            return True
        elif action == 'create':
            self.value, self.cursor = edit_line(self.value, self.cursor, name)
        return False

    def panel_key(self, name, steps):
        if self.panel == 'overview':
            return self.compare_key(name, steps)
        if name in steps:
            self.scroll = min(self.max_scroll, max(0, self.scroll + steps[name]))
        elif name in ('KEY_HOME', 'KEY_END'):
            self.scroll = 0 if name == 'KEY_HOME' else self.max_scroll
        elif name == 'r' and self.panel == 'details':
            self.inspect_route()
        elif name == 'r' and self.panel == 'resources':
            return self.open_resources(force=True)
        elif name == 'KEY_ENTER' and self.panel == 'resources' and self.in_sessions and self.selected[1]:
            self.panel = None
            return self.start('attach', self.selected)
        elif name in ('q', 'KEY_LEFT', 'KEY_ESCAPE', 'KEY_ENTER', '?', 'g', 'i'):
            self.panel = None
        return False

    def click(self, xy):
        x, y = xy
        for row, left, right, key in self.hits:
            if y != row or not left <= x < right:
                continue
            if isinstance(key, tuple) and len(key) == 3 and key[0] == ':action':
                return self.dispatch_action(key[1], key[2])
            if key == ':timing':
                self.inspect_route()
                return False
            if key == ':back':
                if self.editing:
                    self.end_search(restore=True)
                    return False
                if not self.return_home and self.section == 'servers' and not self.in_sessions:
                    self.go_home()
                    return False
                return self.back()
            if self.at_home:
                if key in home_ui.choices(self):
                    home_ui.focus(self, key)
                    return self.enter_home()
                return False
            if key == ':create':
                return self.start('create', self.selected) if self.empty_host else False
            if key == ':add':
                return self.edit_server()
            if not self.valid(key):
                return False
            self.end_search()
            self.selected = key
            if self.section == 'hidden':
                return self.hide_server()
            if key[1] and not key[3] and x - left < 4:
                self.panes()
                return False
            return self.activate()
        return False

    def activate(self):
        hid, sid, _, _ = self.selected
        if hid not in self.trees:
            self.end_search()
            return self.start('connect', self.selected)
        if sid:
            return self.start('attach', self.selected)
        if self.empty_host == hid:
            return self.start('create', self.selected)
        self.select_session(hid)
        return False

    def enter_home(self):
        if self.selected:
            return self.activate()
        if self.place == ':local':
            self.pending = ('local', (), None)
            return True
        if self.place == ':add':
            return self.edit_server()
        self.browse('hidden' if self.place == ':hidden' else 'servers')
        return False

    def edit_server(self, action='add'):
        from server_editor import ServerEditor
        if self.reload_job:
            self.message = tr('Reloading. Try again in a moment.', '正在刷新，请稍后再试。')
            return False
        old = None
        if action != 'add':
            if not self.selected:
                return False
            hid = self.selected[0]
            old = self.links[hid].host
            if 'jump' not in old:
                self.message = tr('Use h to hide this entry in PiMux.', '按 h 可在 PiMux 中隐藏这条记录。')
                return False
            if hid in self.trees:
                self.message = tr('Disconnect with d before editing.', '请先按 d 断开连接，再编辑。')
                return False
        self.editor = ServerEditor(self.inventory_path, old, self.links, remove=action == 'remove')
        return False

    def editor_key(self, key):
        done, host = self.editor.on_key(key)
        if not done:
            return False
        editor, self.editor = self.editor, None
        if host:
            hid = host['host_id']
            if hid in self.links:
                self.links.pop(hid).close()
            self.errors.pop(hid, None)
            self.discard_latency(hid)
            self.snapshots.pop(hid, None)
            self.resource_errors.pop(hid, None)
            self.interrupted.pop(hid, None)
            if editor.remove:
                self.go_home(':all')
                self.message = tr('Entry removed. No remote changes.', '已移除本机记录，远端未改动。')
            else:
                self.links[hid] = Workspace(host)
                self.saved_here = hid
                self.go_home(hid)
                self.message = tr('Saved. Press Enter to connect.', '已保存。按 Enter 连接。')
        return False

    def hide_server(self):
        if not self.selected:
            return False
        hid = self.selected[0]
        if hid in self.trees:
            self.message = tr('Disconnect with d before hiding.', '请先按 d 断开连接，再隐藏。')
            return False
        try:
            self.preferences.toggle(hid, hidden=True)
        except OSError:
            self.message = tr('Could not update hidden servers.', '无法更新隐藏列表。')
            return False
        if self.at_home:
            home_ui.focus(self)
        else:
            self.browse(self.section)
        self.message = (tr('Hidden in PiMux. Press H to restore.', '已在 PiMux 隐藏。按 H 可恢复。')
                        if hid in self.preferences.hidden else tr('Server restored.', '已恢复显示。'))
        return False

    def action_target(self):
        if not self.selected:
            return None
        hid = self.selected[0]
        tree = self.trees.get(hid)
        bound = (tree.get('identity'), tree['instance']) if tree else None
        return self.selected, self.links[hid].tmux_socket, bound, self.split_target()

    def open_actions(self):
        from menu_ui import Menu
        from workspace_view import dashboard_actions
        self.palette_origin = self.action_target()
        context = ''
        if self.selected:
            hid, sid, _, pane = self.selected
            context = '  '.join(filter(None, (safe_text(self.links[hid].host['name']), sid, pane)))
        self.palette = Menu(None, home=True, nodes=dashboard_actions(self), context=context)

    def action_key(self, key):
        if not self.palette.on_key(key):
            return False
        node = self.palette.chosen
        self.palette = None
        origin = self.palette_origin
        self.palette_origin = None
        if node is None:
            return False
        return self.dispatch_action(node.key, origin)

    def dispatch_action(self, key, origin):
        # Background refresh can remove a target or replace a server with the
        # same IDs. Never dispatch an action onto the newly highlighted row.
        if self.action_target() != origin:
            self.message = tr('The target changed. Choose an action again.', '目标已变更，请重新选择操作。')
            return False
        key = {'Enter': 'KEY_ENTER', 'Esc': 'KEY_ESCAPE', 'Tab': 'KEY_TAB',
               '←': 'KEY_LEFT', '→': 'KEY_RIGHT'}.get(key, key)
        return self.on_key(key)

    def on_key(self, key):
        if self.editor:
            return self.editor_key(key)
        if self.palette:
            return self.action_key(key)
        name = getattr(key, 'name', None) or key
        steps = {**STEPS, 'KEY_PGUP': -self.page, 'KEY_PGDOWN': self.page}
        self.message = ''
        if self.prompt:
            return self.prompt_key(name)
        if self.panel:
            return self.panel_key(name, steps)
        if self.search_origin is not None and name == 'KEY_ESCAPE':
            self.end_search(restore=True)
            return False
        if name == 'MOUSE_LEFT':
            return self.click(key.mouse_xy)
        if self.editing:
            if name in ('\t', 'KEY_TAB'):
                # Commit the highlighted match without opening an SSH channel.
                # Keep an otherwise hidden matching pane visible in the full tree.
                if self.rows():
                    self.end_search()
                return False
            if name not in {'KEY_UP', 'KEY_DOWN', 'KEY_PGUP', 'KEY_PGDOWN', 'KEY_ENTER',
                            'MOUSE_SCROLL_UP', 'MOUSE_SCROLL_DOWN'}:
                self.query, self.query_cursor = edit_line(self.query, self.query_cursor, name)
                self.position(self.rows())
                return False
            if name == 'KEY_ENTER':
                if not self.rows():
                    return False
                if self.in_sessions:
                    return self.start('attach', self.selected)
                self.end_search()
                return self.activate()
        elif name in (':', '\x10'):
            self.open_actions()
            return False
        elif name == '/' and not self.empty_host and self.section != 'hidden':
            self.search_origin = self.selected, self.host_offset, self.session_offset, self.section, self.place
            if self.at_home:
                self.section = 'servers'
            self.editing = True
            self.position(self.rows())
            return False
        elif name == 'M':
            self.motion, self.message = motion.toggle(console, self.motion, tr)
            return False
        elif name == 'L':
            launcher = os.environ.get('PIMUX_LAUNCHER')
            if launcher:
                language = tr('zh', 'en')
                try:
                    subprocess.run([launcher, 'language', language], stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=True)
                    os.environ['PIMUX_LANGUAGE'] = language
                except (OSError, subprocess.SubprocessError):
                    self.message = tr('Cannot save language. Use pimux language zh.', '语言未能保存，请用 pimux language en。')
            return False
        elif name == '?':
            self.panel, self.scroll = 'help', 0
            return False
        elif name in ('\t', 'KEY_TAB'):
            self.pending = ('local', (), None)
            return True
        elif name == 'o' and sys.platform == 'darwin':
            self.pending = ('proxy', (), None)
            return True
        if not self.editing:
            if name in ('q', 'KEY_ESCAPE') or (name == 'KEY_LEFT' and not self.at_home):
                return self.back()
            if name == 'b':
                self.go_home(self.selected[0] if self.selected else self.place)
                return False
            if name == 'G' and self.section != 'hidden':
                self.compare()
                return False
            if not self.in_sessions:
                if name == 'r' and self.reload_servers and not self.reload_job:
                    self.reload_job = self.foreground.submit(self.reload_servers)
                    self.message = tr('Reading SSH aliases…', '正在读取 SSH 别名…')
                if name == 'a':
                    return self.edit_server()
                if name == 'H':
                    self.browse('hidden')
                    return False
                if name == 'h' or (name == 'KEY_ENTER' and self.section == 'hidden'):
                    return self.hide_server()
                if name in ('e', 'x') and self.section != 'hidden':
                    return self.edit_server('edit' if name == 'e' else 'remove')
                if self.at_home and name == 'KEY_ENTER':
                    return self.enter_home()
        if self.at_home:
            items = home_ui.choices(self)
            index = items.index(self.place)
        else:
            rows = self.rows()
            if not rows and not self.empty_host:
                if name == 'KEY_ENTER' and not self.editing and self.section == 'servers':
                    return self.edit_server()
                return False
            index = self.position(rows)
            items = [row.key for row in rows]
        if name in steps or name in ('KEY_HOME', 'KEY_END'):
            if items:
                target = index + steps.get(name, -len(items) if name == 'KEY_HOME' else len(items))
                item = items[min(len(items) - 1, max(0, target))]
                if self.at_home:
                    home_ui.focus(self, item)
                else:
                    self.selected = item
            return False
        if self.section == 'hidden' or not self.selected:
            return False
        hid, sid, _, pane = self.selected
        if name == 'KEY_ENTER':
            return self.activate()
        if name == 'i':
            self.inspect_route()
        elif name == 'g':
            return self.open_resources()
        elif name == 'p' and not self.in_sessions:
            try:
                self.preferences.toggle(hid)
                if self.at_home:
                    home_ui.focus(self, hid)
                self.message = (tr('Pinned to Home.', '已加入首页常用服务器。') if hid in self.preferences.pinned
                                else tr('Unpinned.', '已取消收藏。'))
            except OSError:
                self.message = tr('Could not save pinned servers.', '无法保存服务器收藏设置。')
        elif name == 't' and not self.in_sessions:
            if hid not in self.requested:
                self.requested.append(hid)
            self.refresh_latency(time.monotonic())
        elif name == 'r':
            self.refresh(force=True)
            if hid in self.jobs:
                self.manual_refresh.add(hid)
        elif name == 's' and hid in self.trees:
            return self.start('socket', self.selected)
        elif name == 'd' and not sid and hid in self.trees:
            return self.start('disconnect', self.selected)
        elif name == 'n' and hid in self.trees:
            return self.start('create', self.selected)
        elif name in {'KEY_RIGHT', 'l'}:
            if sid and not pane:
                self.panes()
            elif not sid and hid in self.trees:
                self.select_session(hid)
        elif name == 'h' and self.in_sessions:
            return self.back()
        elif name in {'v', '-'} and sid:
            target = self.split_target()
            if target:
                return self.start('horizontal' if name == 'v' else 'vertical', target)
            self.panes()
            self.message = tr('Choose a pane, then press v or -.', '先选中要拆分的分屏，再按 v 或 -。')
        elif name == 'x' and sid and not pane:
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
        self.cancel_reads(hid)
        if action == 'disconnect':
            self.forget_tree(hid)
            return
        if action == 'inspect':
            try:
                progress = None
                if tty:
                    progress = motion.Progress(console, self.motion, safe_text(link.host['name']),
                                               tr('Reading resources from', '正在读取资源'),
                                               tr('Ctrl-C cancels the request', '按 Ctrl-C 取消请求'),
                                               backdrop=self.render)
                row = asyncio.run(fetch_host(link.host, tty=tty, resources_only=True, progress=progress))
            except KeyboardInterrupt:
                self.panel = None
                self.message = tr('Resource read cancelled.', '已取消读取资源。')
                return
            if row['snapshot']:
                self.snapshots[hid] = time.monotonic(), row['snapshot']['capabilities']
            else:
                self.resource_errors[hid] = row['reason'] or row['status']
            return
        try:
            if action == 'socket':
                self.end_search()
                self.last_session.pop(hid, None)
                self.pane_focus.pop(hid, None)
                self.deliver_tree(hid, link.switch_socket())
                self.select_session(hid)
                self.message = tr('Viewing socket ', '当前套接字 ') + link.tmux_socket
                return
            if action == 'connect':
                if tty:
                    link.timing = Timeline(time.monotonic())
                    progress = motion.Progress(console, self.motion, safe_text(link.host['name']),
                                               tr('Connecting to', '正在连接'),
                                               tr('Ctrl-C cancels the connection', '按 Ctrl-C 取消连接'),
                                               backdrop=self.render, timing=link.timing,
                                               next_action=tr('Reading sessions on', '正在读取会话'))
                    try:
                        tree = link.open(tty, progress=progress)
                    except (OSError, ValueError, KeyboardInterrupt) as error:
                        link.timing.finish(time.monotonic(), 'cancelled' if isinstance(error, KeyboardInterrupt) else 'failed')
                        raise
                    link.timing.finish(time.monotonic(), 'ok')
                else:
                    tree = link.open()
                self.snapshots.pop(hid, None)
                self.errors.pop(hid, None)
                self.deliver_tree(hid, tree)
                self.after_connect(hid, tree)
                try:
                    self.preferences.remember(hid)
                except OSError:
                    self.message = tr('Could not save the last server.', '无法保存上次连接的服务器。')
                return
            operation = 'split' if action in {'horizontal', 'vertical'} else action
            if operation == 'attach':
                self.end_search()
                link.run('attach', instance=instance, target=[sid, wid, pane])
                # Detach returns to the last selection immediately. The next
                # screen paint schedules a fresh read on the existing worker.
                # Writes still recheck live identity and IDs in tmux.
                self.due[hid] = 0
                self.manual_refresh.add(hid)
                return
            options = {'single': not self.in_panes, 'direction': action} if operation == 'split' else {}
            if operation == 'create':
                options['name'] = self.value
            if tty:
                label = {'create': tr('Creating session on', '正在新建会话 ·'),
                         'split': tr('Splitting pane on', '正在分屏 ·'),
                         'close': tr('Closing session on', '正在关闭会话 ·')}[operation]
                options['progress'] = motion.Progress(
                    console, self.motion, safe_text(link.host['name']), label,
                    tr('Waiting for the updated session list', '等待服务器返回新的会话列表'),
                    backdrop=self.render, delay=.2, hint_rows=2 if operation == 'split' else 3)
            result, tree = link.change(operation, instance=instance, target=[sid, wid, pane], **options)
            self.deliver_tree(hid, tree)
            if operation == 'split' and tree['instance'] == instance:
                created = (hid, sid, wid, result)
                if result and self.valid(created):
                    self.end_search()
                    self.selected, self.session_offset = created, 0
                    self.message = tr('New pane selected. Enter to attach.', '已选中新分屏，按 Enter 进入。')
                else:
                    self.message = tr('New pane no longer available.', '新分屏已不在原窗口中。')
            if operation == 'create' and self.valid((hid, result, '', '')) and result:
                self.end_search()
                self.selected = (hid, result, '', '')
                self.message = tr('Session created. Enter to attach.', '已创建会话，按 Enter 进入。')
            elif operation == 'close':
                self.select_session(hid)
                self.message = tr('Session closed.', '已关闭会话。')
        except (OSError, ValueError, KeyboardInterrupt) as error:
            if action == 'connect' and isinstance(error, KeyboardInterrupt):
                self.message = tr('Connection cancelled.', '已取消连接。')
                return
            # A lost reply can follow a successful mutation. Require a fresh
            # snapshot and selection. Never replay the request.
            self.message = safe_text(str(error)) or tr('Interrupted', '已中断')
            self.select_server(hid, remember=False)
            if action != 'connect' and link.process is not None:
                try:
                    self.deliver_tree(hid, link.refresh())
                    return
                except (OSError, ValueError):
                    pass
            self.forget_tree(hid, self.message, focus=key)
            self.message = ''

    def render(self, width, height):
        if self.editor:
            return self.editor.render(width, height)
        if self.palette:
            return self.palette.render(width, height)
        return render_dashboard(self, width, height)


def manage(inventory, config_files=None, *, latency=False, home=False, inventory_path=None):
    def terminate(signum, frame):
        raise SystemExit(128 + signum)

    def load():
        from hosts import read_config
        return server_list(read_config(inventory_path) if inventory_path else inventory, config_files)

    tty = os.ttyname(sys.stdin.fileno()) if sys.stdin.isatty() and sys.stdout.isatty() else None
    dashboard = Dashboard(*server_list(inventory, config_files), latency=bool(tty and latency),
                          reload_servers=load, home=home, inventory_path=inventory_path)
    screen = ExitStack()
    try:
        while True:
            # Keep the picker visible until the remote terminal takes over.
            if tty and not console.is_alt_screen:
                for sig in (signal.SIGTERM, signal.SIGHUP):
                    screen.callback(signal.signal, sig, signal.signal(sig, terminate))
                screen.enter_context(console.screen())
            run_screen(dashboard.render, dashboard.on_key, dashboard.refresh, interval=.12,
                       can_refresh=lambda: False, partial=True, activity=dashboard.activity)
            if dashboard.pending is None:
                return 0
            attaching = dashboard.pending[0] == 'attach'
            if dashboard.pending[0] in ('local', 'proxy'):
                screen.close()
            if dashboard.pending[0] == 'local':
                launcher = os.environ.get('PIMUX_LAUNCHER')
                if not launcher or os.environ.get('PIMUX_RETURN_LOCAL') or os.environ.get('TMUX'):
                    return 0
                dashboard.pending = None
                dashboard.go_home(':local')
                # Suspend painting while local tmux owns the terminal. Existing
                # authenticated masters remain private to this one picker.
                result = subprocess.run([launcher, 'local'], env={**os.environ, 'PIMUX_RETURN_HOME': '1'})
                dashboard.motion = motion.preference()
                if result.returncode:
                    dashboard.message = tr('Could not open local sessions.', '无法打开本机会话。')
                continue
            dashboard.execute(tty)
            if tty and attaching:
                # tmux leaves the alternate buffer on detach. Reclaim it
                # even after a dropped link, before redrawing the picker.
                console.set_alt_screen(True)
                console.show_cursor(False)
    finally:
        try:
            screen.close()
        finally:
            dashboard.close()
