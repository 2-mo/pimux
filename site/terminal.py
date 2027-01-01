"""Render the actual dashboard with isolated, fictional data for the website."""

from html import escape
import os
import re
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from rich.cells import cell_len
from rich.style import Style

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

import gpu_ui
import home_ui
from connection_timing import Timeline
from theme import ThemeConsole
import workspace_view
from workspaces_ui import Dashboard


HOSTS = ("gpu-lab", "studio", "compute-02", "edge", "build", "archive")
WORK = (
    ("attention", "train", "python", "/workspace/vision"),
    ("evaluation", "validate", "python", "/workspace/metrics"),
    ("dataset", "ingest", "rsync", "/data/samples"),
    ("analysis", "paper", "nvim", "/workspace/report"),
)
SCREENS = ("servers", "sessions", "panes", "memory", "route")


def sample(name):
    hosts = [dict(host_id=n, name=n, alias=n, ssh_config=str(Path.home() / ".ssh/config"),
                  socket="pimux", timeout=5, node_id=None) for n in HOSTS]
    view = Dashboard(hosts, [], home=True)
    view.preferences.pinned = ["gpu-lab", "studio"]
    view.go_home("gpu-lab")
    sessions = [
        dict(id=f"${i}", name=title, prefix="C-a",
             panes=[[f"@{i}", f"%{i}", 0, 0, window, program, path, False, True]])
        for i, (title, window, program, path) in enumerate(WORK)
    ]
    sessions[0]["panes"].append(["@0", "%4", 0, 1, "train", "tail", "/workspace/vision/logs", False, False])
    for hid in ("gpu-lab", "studio"):
        view.trees[hid] = dict(identity=["a" * 32, "researcher", 1001],
                               instance=["a" * 36, 123, 456], sessions=sessions if hid == "gpu-lab" else sessions[-1:])
    # Illustrative times for the same fictional jump route on every screen.
    timing = Timeline(0)
    timing.steps = [("prepare", 0), ("jump", .04), ("kex", .47), ("auth", .65), ("sessions", .94)]
    timing.ready = .94
    timing.finish(1.16, "ok")
    view.links["gpu-lab"].timing = timing
    if name == "servers":
        return view
    if name == "route":
        view.panel = "details"
        view.route = dict(route=[
            dict(alias="edge", user="login", hostname="gateway.example.com", port=2222),
            dict(alias="gpu-lab", user="researcher", hostname="gpu.internal.example.com", port=22),
        ], tailscale="direct", forwards=dict(localforward=1, remoteforward=0, dynamicforward=0))
    else:
        view.select_session("gpu-lab")
        if name in ("panes", "memory"):
            view.on_key("KEY_RIGHT")
            view.on_key("KEY_DOWN")
    if name == "memory":
        cards = [dict(index=i, name="NVIDIA A100", memory_used_mib=used, memory_total_mib=81920)
                 for i, used in enumerate([61184, 12288])]
        memory = dict(memory_total_kib=128 * 1048576, memory_available_kib=59 * 1048576, load=[3.4, 3.9, 3.2])
        view.snapshots["gpu-lab"] = 0, dict(resources=dict(data=memory), gpu=dict(data=cards))
        view.panel = "resources"
    return view


def svg(lines, width, height, chrome=False):
    """Keep CJK and ASCII on a fixed cell grid with no external font requests."""
    cell, row = 10, 25
    pad, top = (28, 64) if chrome else (0, 0)
    w, h = width * cell + 2 * pad, height * row + top + pad
    content = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        f'<rect width="{w}" height="{h}" rx="{16 if chrome else 0}" fill="#171a22"/>',
    ]
    if chrome:
        for i, color in enumerate(("#fa7a70", "#ebc063", "#6bce92")):
            content.append(f'<circle cx="{32 + 21 * i}" cy="28" r="6" fill="{color}"/>')
        content.append(f'<text x="{w // 2}" y="33" fill="#bac2d1" font-size="17" '
                       'font-family="monospace" text-anchor="middle">pimux</text>')
    content.append('<g font-family="SFMono-Regular,Menlo,Consolas,monospace" font-size="16.4" '
                   'fill="#e2e5ec" xml:space="preserve" style="font-variant-ligatures:none">')
    for index, line in enumerate(lines[:height]):
        x, y = pad, top + row * index
        for segment in line:
            if segment.control:
                continue
            text = segment.text
            style = segment.style or Style()
            size = cell_len(text) * cell
            if style.bgcolor:
                color = style.bgcolor.get_truecolor().hex
                content.append(f'<rect x="{x}" y="{y}" width="{size}" height="{row}" fill="{color}"/>')
            # SVG viewers collapse consecutive spaces in different ways. Position
            # each run independently instead of stretching text over empty cells.
            for match in re.finditer(r"\S+", text):
                label = match.group()
                dx = cell_len(text[:match.start()]) * cell
                ink = style.color.get_truecolor().hex if style.color else "#e2e5ec"
                # Terminals join box-drawing glyphs across cells. SVG text
                # metrics vary by font, so trace those strokes on the same grid.
                if label in ("│", "┃"):
                    weight = 1.5 if label == "│" else 3
                    content.append(f'<path d="M{x+dx+cell/2} {y}v{row}" stroke="{ink}" stroke-width="{weight}"/>')
                    continue
                if label.startswith(("╭─", "╰─")):
                    mid, start = y + row / 2, y + (row if label[0] == "╭" else 0)
                    radius = cell / 2
                    left, right = x + dx + radius, x + dx + cell_len(label) * cell - radius
                    turn = radius if start > mid else -radius
                    d = (f"M{left} {start}V{mid+turn}Q{left} {mid} {left+radius} {mid}"
                         f"H{right-radius}Q{right} {mid} {right} {mid+turn}V{start}")
                    content.append(f'<path d="{d}" fill="none" stroke="{ink}" stroke-width="1.5"/>')
                    continue
                color = f' fill="{ink}"' if style.color else ""
                weight = ' font-weight="bold"' if style.bold else ""
                content.append(f'<text x="{x + dx}" y="{y+18}" textLength="{cell_len(label) * cell}" '
                               f'lengthAdjust="spacingAndGlyphs"{color}{weight}>{escape(label)}</text>')
            x += size
    content.append("</g></svg>\n")
    return "\n".join(content)


def render(assets, language, readme=None):
    # No access to the developer's preferences, SSH configuration, tmux or network.
    clock = SimpleNamespace(time=lambda: 0, monotonic=lambda: 0, localtime=lambda _: None,
                            strftime=lambda *_: "10:42:16")
    with (TemporaryDirectory() as home,
          patch.dict(os.environ, HOME=home, XDG_STATE_HOME=home, PIMUX_LANGUAGE=language, PIMUX_THEME="dark"),
          patch.object(workspace_view, "time", clock),
          patch.object(home_ui, "sys", SimpleNamespace(platform="darwin")),
          patch.object(workspace_view, "sys", SimpleNamespace(platform="darwin"))):
        for name in SCREENS:
            view = sample(name)
            try:
                for variant, width, height in (("wide", 96, 20), ("small", 43, 20)):
                    console = ThemeConsole(width=width, height=height, force_terminal=True, theme="dark",
                                           no_color=False, color_system="truecolor", highlight=False)
                    with patch.object(gpu_ui, "console", console):
                        lines = console.render_lines(view.render(width, height), pad=False)
                    target = assets / f"{language}-{name}-{variant}.svg"
                    target.write_text(svg(lines, width, height), encoding="utf-8")
                    if name == "servers" and variant == "wide" and readme:
                        readme.write_text(svg(lines, width, height, chrome=True), encoding="utf-8")
            finally:
                view.close()
