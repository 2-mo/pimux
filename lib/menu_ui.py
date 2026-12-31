# pimux-managed: grouped, keyboard and mouse action menu.
"""Use the home screen's navigation tree in the client-local action popup."""

import argparse
from pathlib import Path

from rich.console import Group
from rich.text import Text

from gpu_ui import TITLE_STYLE, edit_line, input_field, key_hints, run_screen, screen, tr
from inspect_ui import text
from navigation import actions, entries, row, visible


class Menu:
    def __init__(self, result, *, pinned=False, home=False, nodes=None, context=""):
        self.result = Path(result) if result is not None else None
        self.context = context
        self.chosen = None
        self.nodes = nodes if nodes is not None else entries("home" if home else "menu", pinned=pinned)
        self.expanded = {"workspace"}
        self.selected = next((node.identity for node in self.nodes if node.parent == "workspace"), "workspace")
        self.offset = 0
        self.page_size = 1
        self.home = home
        self.searching = False
        if home:
            self.find()

    def find(self):
        self.origin = (self.selected, self.offset)
        self.searching = True
        self.query, self.cursor, self.offset = "", 0, 0
        self.selected = actions(self.nodes, "")[0].identity

    def choices(self):
        return actions(self.nodes, self.query) if self.searching else visible(self.nodes, self.expanded)

    def choose(self, node):
        if not node.parent:
            if node.identity in self.expanded:
                self.expanded.remove(node.identity)
            else:
                self.expanded.add(node.identity)
            return False
        self.chosen = node
        if self.result is not None:
            self.result.write_text(node.identity + "\n")
        return True

    def on_key(self, key):
        name = getattr(key, "name", None) or key
        if not isinstance(name, str):
            return False
        if self.searching:
            if name == "KEY_ESCAPE":
                self.selected, self.offset = self.origin
                self.searching = False
                return self.home
            if name not in {"KEY_UP", "KEY_DOWN", "KEY_PGUP", "KEY_PGDOWN", "KEY_ENTER",
                            "MOUSE_LEFT", "MOUSE_SCROLL_UP", "MOUSE_SCROLL_DOWN"}:
                before = self.query
                self.query, self.cursor = edit_line(self.query, self.cursor, name)
                if self.query != before:
                    matches = self.choices()
                    self.selected = matches[0].identity if matches else ""
                    self.offset = 0
                return False
        elif name in {":", "\x10"}:
            self.find()
            return False
        if name in {"|", "｜"}:
            name = "v"
        nodes = self.choices()
        index = next((i for i, node in enumerate(nodes) if node.identity == self.selected), 0)
        if not nodes:
            return False
        node = nodes[index]
        if name in {"q", "KEY_ESCAPE"}:
            return True
        if name == "MOUSE_LEFT":
            _, y = key.mouse_xy
            index = self.offset + y - 2
            if 0 <= y - 2 < self.page_size and index < len(nodes):
                self.selected = nodes[index].identity
                return self.choose(nodes[index])
            return False
        steps = {"KEY_UP": -1, "KEY_DOWN": 1, "k": -1, "j": 1,
                 "MOUSE_SCROLL_UP": -3, "MOUSE_SCROLL_DOWN": 3,
                 "KEY_PGUP": -self.page_size, "KEY_PGDOWN": self.page_size}
        if name in steps:
            self.selected = nodes[max(0, min(len(nodes) - 1, index + steps[name]))].identity
        elif name in {"KEY_LEFT", "h"}:
            if node.parent:
                self.selected = node.parent
            else:
                self.expanded.discard(node.identity)
        elif name == "KEY_RIGHT":
            if not node.parent:
                self.expanded.add(node.identity)
        elif name == "KEY_ENTER":
            return self.choose(node)
        else:
            target = next((item for item in self.nodes if item.parent and item.key == name), None)
            if target:
                return self.choose(target)
        return False

    def render(self, width, height):
        nodes = self.choices()
        index = next((i for i, node in enumerate(nodes) if node.identity == self.selected), 0)
        self.page_size = max(1, height - 3)
        self.offset = max(0, min(self.offset, len(nodes) - self.page_size, index))
        if index >= self.offset + self.page_size:
            self.offset = index - self.page_size + 1
        heading = text(tr("PiMux · Work terminal", "PiMux · 工作终端"), TITLE_STYLE)
        if self.searching:
            heading = text(tr("PiMux · Find an action", "PiMux · 查找操作"), TITLE_STYLE)
        heading.append(f"  [{index + 1 if nodes else 0}/{len(nodes)}]", style="#8993a7")
        if self.context:
            heading.append("   /   " + self.context, style="#9ca3af")
        heading.no_wrap, heading.overflow = True, "ellipsis"
        if self.searching:
            subtitle = input_field(self.query, self.cursor, width)
        else:
            subtitle = text(tr("Press an action key or click a row.", "直接按操作键，或点击对应行。"), "#9ca3af")
            subtitle.truncate(max(1, width), overflow="ellipsis")
        body = [heading, subtitle]
        if not nodes:
            body.append(text(tr("No matching actions. Edit your search or press Esc.",
                                "没有匹配的操作。请修改搜索或按 Esc 返回。"), "#8993a7"))
        for index in range(self.offset, min(len(nodes), self.offset + self.page_size)):
            node = nodes[index]
            if self.searching:
                line = Text("▌ " if self.selected == node.identity else "  ", style="#63c5f8", no_wrap=True)
                line.append(f"{node.key}  ", style="bold color(215)")
                line.append(node.label, style="#d8dce4")
                line.truncate(max(1, width), overflow="ellipsis", pad=True)
                if self.selected == node.identity:
                    line.stylize("on #303b4e")
                body.append(line)
                continue
            last = index + 1 == len(nodes) or nodes[index + 1].parent != node.parent
            body.append(row(node, expanded=node.identity in self.expanded, last=last,
                            selected=node.identity == self.selected, width=width))
        hints = [("↑↓", tr("select", "选择")), ("Enter", tr("open", "进入"))]
        if self.searching:
            hints += [("Esc", tr("back", "返回")), ("Ctrl-U", tr("clear", "清空"))]
        else:
            hints = [(":", tr("find", "查找")), *hints, ("q", tr("back", "返回")), ("←→", tr("expand", "展开"))]
        return screen(Group(*body), key_hints(hints), width, height)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("result")
    parser.add_argument("--pinned", action="store_true")
    parser.add_argument("--home", action="store_true")
    args = parser.parse_args()
    view = Menu(args.result, pinned=args.pinned, home=args.home)
    return run_screen(view.render, view.on_key, lambda: None, interval=60)


if __name__ == "__main__":
    raise SystemExit(main())
