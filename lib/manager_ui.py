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
from rich.table import Column, Table
from rich.text import Text

from gpu_ui import TITLE_STYLE, console, input_field, key_hints, screen, tr
from inspect_ui import text
from session_index import snapshot
from navigation import entries as navigation_entries, row as navigation_row

TEXT = "#d8dce4"
MUTED = "#8993a7"
CYAN = "#63c5f8"
PURPLE = "#b7a1e8"
GREEN = "#9ccf9e"
WARNING = "#e5a35b"
SELECTED = "on #303b4e"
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
    columns = [Column(width=name_width, no_wrap=True, overflow="ellipsis"),
               Column(width=program_width, no_wrap=True, overflow="ellipsis")]
    cells = [row, text(entry.program, GREEN if entry.program not in {"[]", "[bash]", "[zsh]", "[sh]"} else MUTED)]
    if width >= 64:
        # Rows share the state column whenever any visible row needs it.
        state_width = 11 if state_column else 0
        if state_column:
            columns.append(Column(width=state_width, no_wrap=True, overflow="ellipsis"))
            cells.append(state_label(entry))
        columns.append(Column(ratio=1, no_wrap=True, overflow="ellipsis"))
        cells.append(text(path_label(entry.path, max(1, width - name_width - program_width - state_width
                                                     - 4 - 2 * state_column)),
                          "#b0bacb" if entry.selected else MUTED))
    table = Table.grid(*columns, padding=(0, 2), expand=True)
    table.add_row(*cells, style=SELECTED if entry.selected else "")
    return table


def render(entries, navigation, *, width, height, selected, count, query="", searching=False, error="",
           sidebar_width=0, nav_focused=False, nav_selected="manager", nav_offset=0, query_cursor=0):
    heading = text(" PiMux", TITLE_STYLE)
    heading.append(" · ", style=MUTED)
    heading.append(tr("Session manager", "会话管理"), style=TEXT)
    heading.no_wrap, heading.overflow = True, "ellipsis"
    position = text(f"[{selected + 1 if count else 0}/{count}] ", MUTED)
    search_width = max(1, width - position.cell_len)
    search = text(" / ", "color(215)")
    if searching:
        search.append_text(input_field(query, query_cursor, max(1, search_width - 3)))
    elif query:
        search.append_text(text(query, CYAN))
    else:
        search.append(tr("Search by project, program or path", "按项目、程序或目录搜索分屏"), style=MUTED)
    search.no_wrap, search.overflow = True, "ellipsis"
    search_bar = Table.grid(Column(width=search_width), Column(width=position.cell_len, justify="right"), expand=True)
    search_bar.add_row(search, position)
    main_width = width - sidebar_width - 2 if sidebar_width else width
    menu_heading = text(" " + tr("Menu", "菜单"), "bold " + (CYAN if nav_focused else PURPLE))
    menu_heading.append(" · Tab", style=MUTED)
    sessions_heading = text(" " + (tr("Panes", "分屏") if searching or query else tr("Sessions", "会话")), "bold " + (PURPLE if nav_focused else CYAN))
    if not sidebar_width:
        sessions_heading = text(" " + tr("Menu · Tab", "菜单 · Tab"), MUTED)
    model = {node.identity: node for node in navigation_entries("home")}
    tree = []
    budget = max(1, height - 8)
    if nav_offset:
        menu_heading.append(" ↑", style=CYAN)
    if nav_offset + budget < len(navigation):
        menu_heading.append(" ↓", style=CYAN)
    for index in range(nav_offset, min(len(navigation), nav_offset + budget)):
        identity, expanded = navigation[index]
        node = model[identity]
        last = index + 1 == len(navigation) or model[navigation[index + 1][0]].parent != node.parent
        tree.append(navigation_row(node, expanded=expanded, last=last,
                                   selected=identity == nav_selected, focused=nav_focused,
                                   width=sidebar_width or width))
    state_column = any(entry.name and state_label(entry).plain for entry in entries)
    session_rows = [entry_row(replace(entry, selected=entry.selected and not nav_focused),
                              main_width, searching=bool(query), state_column=state_column) for entry in entries]
    if not count:
        session_rows.extend([Text(""), text(tr(" No matching panes" if query or searching else " No sessions yet",
                                               " 没有匹配的分屏" if query or searching else " 暂无会话"), "bold " + TEXT),
                             key_hints([(" Esc", tr("clear search", "清除搜索"))] if query or searching else
                                       [(" n", tr("new session", "新建会话")), ("Enter", tr("confirm", "确认"))])])
    body = [heading, search_bar]
    if sidebar_width:
        grid = Table.grid(Column(width=sidebar_width), Column(width=2), Column(width=main_width), padding=0)
        grid.add_row(menu_heading, text("│ ", MUTED), sessions_heading)
        for index in range(max(len(tree), len(session_rows))):
            grid.add_row(tree[index] if index < len(tree) else Text(""), text("│ ", "#424b5c"),
                         session_rows[index] if index < len(session_rows) else Text(""))
        body.append(grid)
    elif nav_focused:
        body.extend([menu_heading, *tree])
    else:
        body.extend([sessions_heading, *session_rows])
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
        " " + focused.path if focused and focused.path and main_width < 64 and not nav_focused else
        tr(" Click an item to open · arrows to expand · Tab to switch focus",
           " 点击进入 · 方向键展开 · Tab 切换区域"), MUTED)
    message.no_wrap, message.overflow = True, "ellipsis"
    if not error and not nav_focused and not searching:
        actions = [("n", tr("new session", "新建会话"))]
        if not focused:
            actions.extend([("b", tr("servers", "远程服务器")), ("?", tr("help", "帮助"))])
        if focused:
            target = (tr("pane", "分屏") if focused.pane else
                      tr("window", "窗口") if focused.name else tr("session", "会话"))
            actions.append(("x", tr(f"close {target} (confirm)", f"关闭{target}（确认）")))
            if width >= 65:
                actions.append(("d", tr("preview", "预览")))
            if width >= 80:
                actions.append(("p", tr("unpin" if focused.pinned else "pin", "取消置顶" if focused.pinned else "置顶")))
        message = Group(message, key_hints(actions)) if focused and focused.path and main_width < 64 else key_hints(actions)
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


class FramePainter:
    """Do a full paint only at entry, on resize or after leaving the screen."""
    def __init__(self):
        self.size = None
        self.lines = []

    def paint(self, frame, width, height, focus):
        lines = frame.split("\n")
        if self.size != (width, height) or len(lines) != len(self.lines) or len(lines) < 2:
            output = "\033[H\033[2J" + frame
        else:
            # Keep the title, search and focused row together. Use absolute
            # positions for other changed lines so SSH needn't resend the tree.
            output = "\033[H" + lines[0] + "\n\033[2K" + lines[1]
            for index in range(2, len(lines)):
                if index == focus or lines[index] != self.lines[index]:
                    output += f"\033[{index + 1};1H\033[2K" + lines[index]
        self.size, self.lines = (width, height), lines
        sys.stdout.write(output)
        sys.stdout.flush()


def draw_frame(request, binary, socket, pins, control, painter):
    (language, width, height, selected, offset, visible, searching, query, cursor, error,
     sidebar, focus, nav_id, nav_offset, sid, wid, pane, expanded, *nodes) = request
    os.environ["PIMUX_LANGUAGE"] = language
    width, height, selected, offset, visible = map(int, (width, height, selected, offset, visible))
    navigation = [(node[1:], node[0] == "1") for node in nodes]
    try:
        server, sessions = snapshot(binary, socket)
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
    if focus == "auto":
        focus = "false" if rows else "true"
    page = rows[offset:offset + visible]
    entries = [replace(entry, selected=i == selected) for i, (_, entry) in enumerate(page, offset)]
    with console.capture() as capture:
        console.print(render(entries, navigation, width=width, height=height, selected=selected,
                             count=len(rows), query=query, searching=searching == "true", error=error,
                             sidebar_width=int(sidebar), nav_focused=focus == "true", nav_selected=nav_id,
                             nav_offset=int(nav_offset), query_cursor=int(cursor)), end="", width=width)
    painter.paint(capture.get().rstrip("\n"), width, height, 3 + selected - offset)
    # Only machine IDs cross back to Bash. A click acts on the exact row *drawn*,
    # even if another client has since renamed a window or reordered the list.
    print(len(rows), selected, offset, focus, server or 0, len(page), file=control)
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
        for line in sys.stdin.buffer:
            if line == b"\n":
                painter = FramePainter()
                continue
            request = line.rstrip(b"\n").decode(errors="replace").split("\0")
            draw_frame(request, binary, socket, pins, control, painter)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
