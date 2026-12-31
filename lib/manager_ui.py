# pimux-managed: shared Rich styling for the main workspace interface.
"""Render structured manager rows without mixing names, programs and paths."""

from dataclasses import dataclass, replace
import os
from pathlib import Path
import subprocess
import sys
import time

from rich.console import Group
from rich.cells import cell_len
from rich.text import Text

from gpu_ui import ScreenPainter, TITLE_STYLE, console, input_field, key_hints, screen, tr
from inspect_ui import text
from session_index import snapshot
from navigation import entries as navigation_entries, row as navigation_row
import terminal_motion as motion

TEXT = "#d8dce4"
MUTED = "#8993a7"
CYAN = "#63c5f8"
PURPLE = "#b7a1e8"
GREEN = "#9ccf9e"
WARNING = "#e5a35b"
SELECTED = "bold #d8dce4 on #303b4e"
SHELLS = {"bash", "zsh", "fish", "sh", "dash", "ksh"}


@dataclass
class Entry:
    session: str
    name: str
    program: str
    path: str
    count: str
    expanded: bool
    pinned: bool
    selected: bool
    pane: str = ""
    pane_index: str = ""
    state: str = ""


def path_label(value, width):
    home = os.path.expanduser("~")
    if value == home or value.startswith(home + "/"):
        value = "~" + value[len(home):]
    value = text(value).plain
    if cell_len(value) <= width:
        return value
    tail, used = [], 1
    for char in reversed(value):
        size = cell_len(char)
        if used + size > width:
            break
        tail.append(char)
        used += size
    return "…" + "".join(reversed(tail))


def age_label(seconds):
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds >= size:
            return f"{seconds // size}{unit}"
    return f"{seconds}s"


def state_label(entry, now=None):
    """Exited panes, mouse reporting left at a shell prompt, or long silence."""
    if not entry.name:
        exited = int(entry.state) if entry.state.isdigit() else 0
        return text(tr(f"  {exited} exited", f"  {exited} 个已退出"), WARNING) if exited else Text("")
    dead, status, activity, mouse = (entry.state.split(":") + ["", "", "", ""])[:4]
    if dead == "1":
        return text(tr(f"exit {status or '?'}", f"退出 {status or '?'}"), GREEN if status == "0" else "red")
    if mouse.strip("0") and entry.program.strip("[]") in SHELLS:
        return text(tr("⚠ mouse on", "⚠ 鼠标残留"), WARNING)
    if activity.isdigit():
        idle = int((now or time.time()) - int(activity))
        if idle >= 3600:
            return text(tr(f"idle {age_label(idle)}", f"{age_label(idle)} 无输出"), MUTED)
    return Text("")


def columns(*cells, gap=0):
    """Join fixed-width cells directly. Each label belongs to this frame."""
    line = Text(no_wrap=True, overflow="ellipsis")
    for index, (label, width) in enumerate(cells):
        if gap and index:
            line.append(" " * gap)
        label.truncate(max(1, width), overflow="ellipsis", pad=True)
        line.append_text(label)
    return line


def entry_row(entry, width, *, searching=False, state_column=False):
    row = text("▌" if entry.selected else " ", CYAN)
    if not entry.name:
        row.append("v " if entry.expanded else "> ", style=CYAN if entry.selected else MUTED)
        row.append_text(text(entry.session, "bold " + (CYAN if entry.selected else PURPLE)))
        row.append("  " + entry.count + " " + tr("window" if entry.count == "1" else "windows", "窗口"), style=MUTED)
        if entry.pinned:
            row.append("  *", style="bold color(215)")
        row.append_text(state_label(entry))
        row.no_wrap, row.overflow = True, "ellipsis"
        if entry.selected:
            row.pad_right(max(0, width - row.cell_len))
            row.stylize(SELECTED)
        return row
    row.append("    ")
    if searching or entry.pane:
        row.append_text(text(entry.session + " / ", MUTED))
    index, _, name = entry.name.partition(":")
    row.append_text(text(index + ("." + entry.pane_index if entry.pane else "") + ":", CYAN if entry.pane else MUTED))
    row.append_text(text(name, "bold " + (CYAN if entry.selected else TEXT)))
    row.no_wrap, row.overflow = True, "ellipsis"
    program_width = 16 if width >= 64 else min(12, max(7, width // 4))
    name_width = max(1, min(44, width * 2 // 5)) if width >= 64 else max(1, width - program_width - 2)
    program = text(entry.program, GREEN if entry.program not in {"[]", "[bash]", "[zsh]", "[sh]"} else MUTED)
    cells = [(row, name_width), (program, program_width)]
    if width >= 64:
        # Reserve the same columns on every visible row to keep paths aligned.
        if state_column:
            cells.append((state_label(entry), 11))
        path_width = max(1, width - sum(size + 2 for _, size in cells))
        path = text(path_label(entry.path, path_width), "#b0bacb" if entry.selected else MUTED)
        cells.append((path, path_width))
    line = columns(*cells, gap=2)
    if entry.selected:
        line.stylize(SELECTED)
    return line


def render(entries, navigation, *, width, height, selected, count, query="", searching=False, error="", notice="",
           nav_focused=False, nav_selected="manager", nav_offset=0, query_cursor=0):
    heading = text("  PiMux", TITLE_STYLE)
    if os.environ.get("SSH_TTY") or os.environ.get("SSH_CONNECTION"):
        machine = "SSH · " + text(os.uname().nodename).plain
    else:
        machine = tr("This Mac", "本机 Mac") if sys.platform == "darwin" else tr("Local", "本机")
    heading.append("  /  " + machine + "  /  ", style=CYAN)
    heading.append(tr("Session manager", "会话管理"), style=TEXT)
    heading.no_wrap, heading.overflow = True, "ellipsis"
    position = text(f" [{selected + 1 if count else 0}/{count}]", MUTED)
    search_width = max(1, width - position.cell_len)
    search = text(" / ", "color(215)")
    if searching:
        search.append_text(input_field(query, query_cursor, max(1, search_width - 3)))
    elif query:
        search.append_text(text(query, CYAN))
    else:
        search.append(tr("Search by project, program or path", "按项目、程序或目录搜索分屏"), style=MUTED)
    search.no_wrap, search.overflow = True, "ellipsis"
    search_bar = columns((search, search_width), (position, position.cell_len))
    if nav_focused or not (count or searching or query):
        search_bar = Text("")
    body = [heading, search_bar]
    if nav_focused:
        menu_heading = text(" " + tr("Menu", "菜单"), "bold " + CYAN)
        menu_heading.append(" · Tab " + tr("sessions", "会话"), style=MUTED)
        model = {node.identity: node for node in navigation_entries("home")}
        budget = max(1, height - 8)
        if nav_offset:
            menu_heading.append(" ↑", style=CYAN)
        if nav_offset + budget < len(navigation):
            menu_heading.append(" ↓", style=CYAN)
        body.append(menu_heading)
        for index in range(nav_offset, min(len(navigation), nav_offset + budget)):
            identity, expanded = navigation[index]
            node = model[identity]
            last = index + 1 == len(navigation) or model[navigation[index + 1][0]].parent != node.parent
            body.append(navigation_row(node, expanded=expanded, last=last,
                                       selected=identity == nav_selected, focused=True, width=width))
    else:
        title = tr("Panes", "分屏") if searching or query else tr("Sessions", "会话")
        level = text(" " + title, "bold " + CYAN)
        level.append("    Tab " + tr("menu", "菜单"), style=MUTED)
        body.append(level)
        state_column = any(entry.name and state_label(entry).plain for entry in entries)
        body.extend(entry_row(entry, width, searching=bool(query), state_column=state_column) for entry in entries)
        if not count and (query or searching):
            body.extend([text(tr(" No matching panes", " 没有匹配的分屏"), "bold " + TEXT),
                         key_hints([(" Esc", tr("clear search", "清除搜索"))])])
        elif not count:
            create = text("▌ " + tr("+ New session", "+ 新建会话"), SELECTED)
            create.truncate(width, overflow="ellipsis", pad=True)
            body.extend([create, text(tr("  No sessions yet. Press Enter to choose a name.",
                                         "  暂无会话。按 Enter 输入会话名称。"), MUTED)])
    if nav_focused:
        hints = [("↑↓", tr("select", "选择")), ("←→", tr("expand", "展开")),
                 ("Enter", tr("open", "进入")), ("Tab", tr("sessions", "会话")), ("q", tr("back", "返回"))]
        if width < 65:
            hints = [("↑↓", ""), ("←→", ""), ("Enter", tr("open", "进入")), ("Tab", ""), ("q", tr("back", "返回"))]
    elif searching:
        hints = [("↑↓", tr("select", "选择")), ("Enter", tr("open", "进入")), ("Esc", tr("clear", "清除"))]
        if width >= 80:
            hints.insert(1, ("←→", tr("edit", "编辑")))
            hints.insert(-1, ("Ctrl-d", tr("preview", "预览")))
    else:
        hints = [("Tab", tr("menu", "菜单")), ("/", tr("search", "搜索")), ("Enter", tr("open", "进入"))]
        hints.append(("q", tr("back", "返回")))
        if width >= 80:
            hints = [("↑↓", tr("select", "选择")), ("←→", tr("expand", "展开")), *hints]
        elif width >= 65:
            hints.insert(0, ("↑↓", tr("select", "选择")))
        else:
            hints = [("Tab", tr("menu", "菜单")), ("/", tr("find", "搜索")),
                     ("Enter", tr("open", "进入")), ("q", "")]
    if not searching:
        hints.insert(1, (":", tr("actions", "操作")))
    focused = next((entry for entry in entries if entry.selected), None)
    message = text(error, "red") if error else text(
        " " + focused.path if focused and focused.path and width < 64 and not nav_focused else
        tr(" Click to open · Tab returns to sessions", " 点击进入 · Tab 返回会话"), MUTED)
    message.no_wrap, message.overflow = True, "ellipsis"
    if not error and not nav_focused and not searching:
        actions = [("b", tr("home", "首页")), ("n", tr("new session", "新建会话"))]
        if not focused and not query:
            hints = [("Enter", tr("new session", "新建会话")), ("b", tr("home and servers", "首页和服务器")),
                     ("Tab", tr("menu", "菜单")), ("?", tr("help", "帮助")), ("q", tr("back", "返回"))]
            actions = []
        if focused:
            target = (tr("pane", "分屏") if focused.pane else
                      tr("window", "窗口") if focused.name else tr("session", "会话"))
            actions.append(("x", tr(f"close {target} (confirm)", f"关闭{target}（确认）")))
            if width >= 65:
                actions.append(("d", tr("preview", "预览")))
            if width >= 80:
                actions.append(("p", tr("unpin" if focused.pinned else "pin", "取消置顶" if focused.pinned else "置顶")))
        message = Group(message, key_hints(actions)) if focused and focused.path and width < 64 else key_hints(actions)
    if notice:
        message = text(notice, CYAN)
    return screen(Group(*body), key_hints(hints), width, height, message=message)


def read_pins(path, socket):
    try:
        rows = Path(path).read_text(errors="replace").split("\n")
    except OSError:
        return set()
    return {row.partition("\t")[2] for row in rows if row.startswith(socket + "\t")}


def session_rows(sessions, pins, expanded, query, searching):
    """Pair display entries with immutable action targets, including hidden panes."""
    result = []
    for sid, panes in sorted(sessions.items(), key=lambda item: item[1][0].session not in pins):
        name = panes[0].session
        pin = name in pins
        if not searching:
            count = len({pane.window_id for pane in panes})
            entry = Entry(name, "", "", "", str(count), sid in expanded, pin, False,
                          state=str(sum(pane.exited for pane in panes)))
            result.append(((sid, "", ""), entry))
            if sid not in expanded:
                continue
        for pane in panes:
            if not (pane.matches(query) if searching else pane.active):
                continue
            target = (sid, pane.window_id, pane.pane_id if searching else "")
            state = ":".join((str(int(pane.exited)), "" if pane.exit_status is None else str(pane.exit_status),
                              str(pane.activity or ""), pane.mouse))
            result.append((target, Entry(name, f"{pane.window_index}:{pane.window}", f"[{pane.program}]",
                                         pane.path, "", False, pin, False, target[2], str(pane.pane_index), state)))
    return result


class FramePainter(ScreenPainter):
    """Reuse a single tmux read during a burst of navigation or typing.

    Reread on explicit refresh, any screen transition, or after 60 ms.
    Actions always revalidate IDs directly with the server in the launcher.
    """
    sampled = None

    def __init__(self):
        super().__init__()
        self.mode = motion.preference()
        self.indicator = motion.Indicator(console)

    def delay(self):
        if self.indicator.due is not None:
            return f"{max(.001, self.indicator.due - time.monotonic()):.3f}"
        return ""

    def tick(self, control):
        sys.stdout.write(self.indicator.tick(time.monotonic()))
        sys.stdout.flush()
        print(self.delay(), file=control, flush=True)

    def panes(self, binary, socket):
        if self.sampled is None or time.monotonic() - self.sampled >= .06:
            self.index = snapshot(binary, socket)
            self.sampled = time.monotonic()
        return self.index


def draw_frame(request, binary, socket, pins, control, painter, notice=""):
    (language, width, height, selected, offset, visible, searching, query, cursor, error,
     focus, nav_id, nav_offset, sid, wid, pane, expanded, *nodes) = request
    os.environ["PIMUX_LANGUAGE"] = language
    width, height, selected, offset, visible = map(int, (width, height, selected, offset, visible))
    navigation = [(node[1:], node[0] == "1") for node in nodes]
    try:
        server, sessions = painter.panes(binary, socket)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
        server, sessions = None, {}
        error = tr("Could not read sessions. Press r to refresh or run pimux doctor.",
                   "无法读取会话。按 r 刷新，或运行 pimux doctor。")
    rows = session_rows(sessions, read_pins(pins, socket), set(expanded.split()), query,
                        searching == "true" or bool(query))
    if sid:
        selected = next((i for i, (target, _) in enumerate(rows) if target == (sid, wid, pane)), selected)
    selected = min(selected, max(0, len(rows) - 1))
    offset = max(0, selected - visible + 1, min(offset, selected, len(rows) - visible))
    page = rows[offset:offset + visible]
    entries = [replace(entry, selected=i == selected) for i, (_, entry) in enumerate(page, offset)]
    with console.capture() as capture:
        console.print(render(entries, navigation, width=width, height=height, selected=selected,
                             count=len(rows), query=query, searching=searching == "true", error=error, notice=notice,
                             nav_focused=focus == "true", nav_selected=nav_id,
                             nav_offset=int(nav_offset), query_cursor=int(cursor)), end="", width=width)
    cue = None if searching == "true" or error or not motion.enabled(console, painter.mode) else (focus, "idle")
    marker = painter.indicator.redraw(width, height, cue)
    painter.paint(capture.get().rstrip("\n"), width, height, 3 + selected - offset, marker=marker)
    # Only frame timing and IDs cross back to Bash. A click acts on the exact row *drawn*,
    # even if another client has since renamed a window or reordered the list.
    delay = painter.delay()
    print(len(rows), selected, offset, focus, server or 0, len(page), *([delay] if delay else []), file=control)
    for target, entry in page:
        print("|".join((*target, entry.pane_index)), file=control)
    control.flush()


def main(binary, socket, pins):
    # Bash owns terminal input and lifecycle. Its coprocess pipe (fd 3) only
    # carries navigation metadata and frame acknowledgements, never screen text.
    with os.fdopen(3, "w") as control:
        for node in navigation_entries("home"):
            print("|".join((node.identity, node.parent, node.key)), file=control)
        print("", file=control, flush=True)
        painter = FramePainter()
        notice = ""
        for line in sys.stdin.buffer:
            if line == b"motion\n":
                painter.mode, notice = motion.toggle(console, painter.mode, tr)
                continue
            if line == b"tick\n":
                painter.tick(control)
                continue
            if line == b"\n":
                painter = FramePainter()
                continue
            request = line.rstrip(b"\n").decode(errors="replace").split("\0")
            try:
                cols, rows = os.get_terminal_size(sys.stdout.fileno())
            except OSError:
                cols = rows = 0
            if cols and rows and request[1:3] != [str(cols), str(rows)]:
                print("resize", cols, rows, file=control, flush=True)
                continue
            draw_frame(request, binary, socket, pins, control, painter, notice)
            notice = ""
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
