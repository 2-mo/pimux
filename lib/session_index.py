# pimux-managed: one read-only tmux snapshot for the local manager and CLI.
"""Address panes by server and tmux IDs only. Text fields are display labels."""

from dataclasses import asdict, dataclass
import json
import os
import re
import subprocess
import sys


@dataclass(frozen=True)
class Pane:
    session_id: str
    session: str
    window_id: str
    window_index: int
    window: str
    pane_id: str
    pane_index: int
    active: bool
    program: str
    path: str
    exited: bool
    exit_status: int | None
    activity: int | None
    mouse: str

    def matches(self, query):
        label = (f"{self.session} / {self.window_index}:{self.window} / {self.pane_index}  "
                 f"{self.window_index}.{self.pane_index}  [{self.program}]  {self.path}  {self.session_id} {self.window_id} {self.pane_id}")
        folded = label.casefold()
        return all(word in folded for word in query.casefold().split())


def label(field):
    # Strip record delimiters in tmux, before splitting. Keep spaces verbatim.
    return "#{s/[\001-\037\177]/ /:" + field + "}"


FORMAT = "\t".join((
    "#{pid}", "#{session_id}", label("session_name"), label("@pimux_origin"), label("@pimux_view"),
    "#{window_id}", "#{window_index}", label("window_name"), "#{pane_id}", "#{pane_index}",
    "#{pane_active}", label("pane_current_command"), label("pane_current_path"),
    "#{pane_dead}", "#{pane_dead_status}", "#{window_activity}",
    "#{mouse_any_flag}#{mouse_button_flag}#{mouse_standard_flag}",
))


def parse_rows(data):
    sessions, origins = {}, {}
    server = None
    for line in data.decode("utf-8", errors="replace").split("\n"):
        if not line:
            continue
        (pid, sid, name, origin, view, wid, wi, window, pane, pi, active, program, path,
         dead, status, activity, mouse) = line.split("\t")
        if not (re.fullmatch(r"[0-9]+", pid) and re.fullmatch(r"\$[0-9]+", sid)
                and re.fullmatch(r"@[0-9]+", wid) and re.fullmatch(r"%[0-9]+", pane)
                and server in (None, int(pid))):
            raise ValueError("Invalid tmux target")
        server = int(pid)
        origins[sid] = (origin, view)
        sessions.setdefault(sid, []).append(Pane(
            sid, name, wid, int(wi), window, pane, int(pi), active == "1", program, path,
            dead == "1", int(status) if status.isdigit() else None,
            int(activity) if activity.isdigit() else None, mouse))
    # Client views share root windows. Keep the last surviving view accessible
    # if its root was closed outside PiMux. Legacy views only store a name.
    names = {rows[0].session: sid for sid, rows in sessions.items()}
    logical = {}
    for sid, panes in sessions.items():
        origin, view = origins[sid]
        root = origin or names.get(view)
        # Reusing a closed session's name must never hide its surviving view.
        if root and root in sessions and root != sid and panes[0].window_id == sessions[root][0].window_id:
            continue
        logical[sid] = panes
    return server, logical


def snapshot(binary, socket):
    # Do not start a server, capture scrollback or change any selection.
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["LC_MESSAGES"] = "C"
    result = subprocess.run([binary, "-u", "-S", socket, "list-panes", "-a", "-F", FORMAT],
                            capture_output=True, env=env, timeout=4)
    if result.returncode:
        if b"no server running" in result.stderr or b"No such file or directory" in result.stderr:
            return None, {}
        raise RuntimeError("Cannot read tmux sessions")
    return parse_rows(result.stdout)


def windows(sessions, query):
    chinese = os.environ.get("PIMUX_LANGUAGE") == "zh"
    if not sessions:
        print("暂无会话。运行 pimux -n NAME 创建，或在 pimux 管理列表中按 n。" if chinese else
              "No sessions. Run pimux -n NAME or press n in the pimux manager.")
        return
    found = False
    for panes in sessions.values():
        counts = {}
        for pane in panes:
            counts[pane.window_id] = counts.get(pane.window_id, 0) + 1
        for pane in panes:
            if not pane.active:
                continue
            line = (f"{pane.session}  {pane.window_index}:{pane.window}  "
                    f"[{counts[pane.window_id]} panes]  {pane.path}")
            if query.casefold() in line.casefold():
                print(line)
                found = True
    if not found:
        print("没有匹配的窗口。" if chinese else "No matching windows.")


def main(binary, socket, query="", mode="json"):
    try:
        server, sessions = snapshot(binary, socket)
    except (subprocess.TimeoutExpired, RuntimeError, OSError, ValueError):
        print("Could not read the tmux workspace. Run pimux doctor.", file=sys.stderr)
        return 1
    if mode == "windows":
        windows(sessions, query)
        return 0
    panes = [asdict(row) for rows in sessions.values() for row in rows if row.matches(query)]
    print(json.dumps({"version": 1, "socket": socket, "server_pid": server, "panes": panes}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
