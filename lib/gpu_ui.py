# pimux-managed: standalone screen primitives adapted from pi.terminal (Apache-2.0).
# Modified for PiMux language, mouse events and terminal cleanup. See LICENSE.
"""The small terminal surface needed by the bundled GPU dashboard."""

from contextlib import contextmanager, nullcontext
import os
import signal
import sys
import time

from theme import ThemeConsole
from rich.console import Group
from rich.cells import cell_len
from rich.live import Live
from rich.segment import Segment, Segments
from rich.text import Text

TITLE_STYLE = "bold #b7a1e8"
SELECTED_STYLE = "on #272b34"
MUTED_STYLE = "dim #9ca3af"
console = ThemeConsole()


def tr(english, chinese):
    return chinese if os.environ.get("PIMUX_LANGUAGE") == "zh" else english


def status_text(label, *, tone="muted"):
    styles = {"info": "#63c5f8", "success": "green", "warning": "#e5a35b",
              "error": "red", "muted": MUTED_STYLE}
    return Text(str(label), style=styles[tone])


def key_hints(pairs):
    hints = Text()
    for key, label in pairs:
        if hints:
            hints.append("  ")
        hints.append(str(key), style="color(215)")
        hints.append(f" {label}", style="dim")
    return hints


def screen(body, footer, width, height, *, message=None):
    """Keep actions and feedback at the bottom of every full-screen view."""
    options = console.options.update(width=max(1, width))
    height = max(1, height)
    feedback = console.render_lines(message, options, pad=False)[:min(2, height - 1)] if message else []
    budget = height - len(feedback) - 1
    lines = console.render_lines(body, options, pad=False)[:budget]
    lines += [[] for _ in range(budget - len(lines))]
    footer = footer.copy()
    footer.no_wrap, footer.overflow = True, "ellipsis"
    return Group(Segments([segment for line in [*lines, *feedback]
                           for segment in [*line, Segment.line()]]), footer)


def edit_line(value, cursor, key):
    if key in {"KEY_LEFT", "KEY_RIGHT"}:
        cursor = max(0, min(len(value), cursor + (-1 if key == "KEY_LEFT" else 1)))
    elif key in {"KEY_HOME", "\x01"}:
        cursor = 0
    elif key in {"KEY_END", "\x05"}:
        cursor = len(value)
    elif key == "\x15":
        value, cursor = "", 0
    elif key in {"KEY_BACKSPACE", "\x7f", "\x08"} and cursor:
        value, cursor = value[:cursor - 1] + value[cursor:], cursor - 1
    elif key == "KEY_DELETE":
        value = value[:cursor] + value[cursor + 1:]
    elif key.isprintable() and not key.startswith(("KEY_", "MOUSE_")):
        value, cursor = value[:cursor] + key + value[cursor:], cursor + len(key)
    return value, cursor


def input_field(value, cursor, width, *, hidden=False):
    value = value.replace("\n", "↵").replace("\t", "⇥")
    shown = ("•" * len(value) if hidden else "".join(char if char.isprintable() else "?" for char in value)) + " "
    width = max(1, width)
    start = cursor
    while start > 0 and cell_len(shown[start - 1:cursor + 1]) < width:
        start -= 1
    field = Text(shown[start:], style="on #272b34")
    field.stylize("reverse bold", cursor - start, cursor - start + 1)
    field.truncate(width, overflow="crop")
    return field


@contextmanager
def terminal_input():
    """Use terminfo for key decoding without waiting for terminal replies.

    A PTY, SSH hop or multiplexer can swallow capability queries. Blessed's
    startup inquiries would then block the very first paint for seconds. Keep
    its locked-version integration here, separate from Rich's color handling.
    """
    from blessed.terminal import Terminal, TermcapResponse

    class InputTerminal(Terminal):
        def detect_term_program(self, *args, **kwargs):
            return True  # let wcwidth use TERM and TERM_PROGRAM

    no_color = os.environ.pop("NO_COLOR", None)
    try:
        term = InputTerminal(stream=console.file, _xtgettcap_data=TermcapResponse(supported=False))
    finally:
        if no_color is not None:
            os.environ["NO_COLOR"] = no_color
    # The same click + SGR modes as the Bash manager. Enable them locally
    # so Blessed decodes mouse reports even when the device ignores DECRQM.
    with term.cbreak():
        try:
            term._dec_mode_set_enabled(1000, 1006)
            yield term
        finally:
            term._dec_mode_set_disabled(1000, 1006)


class ScreenPainter:
    """Do a full paint only at entry, on resize or after leaving the screen."""
    def __init__(self):
        self.size = None
        self.lines = []

    def paint(self, frame, width, height, focus=None, *, marker=""):
        lines = frame.split("\n")
        if self.size != (width, height) or len(lines) != len(self.lines) or len(lines) < 2:
            output = "\033[H\033[2J" + frame
        else:
            # Keep the title, search and focused row together. Use absolute
            # positions for other changed lines so SSH needn't resend the tree.
            output = "\033[H\033[2K" + lines[0] + "\n\033[2K" + lines[1]
            for index in range(2, len(lines)):
                if index == focus or lines[index] != self.lines[index]:
                    output += f"\033[{index + 1};1H\033[2K" + lines[index]
        self.size, self.lines = (width, height), lines
        sys.stdout.write(output + marker)
        sys.stdout.flush()


@contextmanager
def display_screen(partial):
    if not partial:
        with Live(console=console, screen=True, auto_refresh=False,
                  redirect_stdout=False, redirect_stderr=False) as live:
            yield lambda body, size, full, marker: live.update(body, refresh=True)
        return
    painter = ScreenPainter()

    def update(body, size, full, marker):
        if full:
            painter.size = None
        with console.capture() as capture:
            console.print(body, width=size[0], end="")
        painter.paint(capture.get().rstrip("\n"), *size, marker=marker)

    with nullcontext() if console.is_alt_screen else console.screen():
        yield update


def run_screen(render, on_key, refresh, *, interval=1, can_refresh=None, partial=False, activity=None):
    refresh()
    if not console.is_terminal or not sys.stdin.isatty():
        console.print(render(console.width, console.height))
        return 0
    indicator = None
    if partial and activity:
        from terminal_motion import Indicator
        indicator = Indicator(console)
    aliases = {"\r": "KEY_ENTER", "\n": "KEY_ENTER", "\x1b": "KEY_ESCAPE",
               "KEY_EXIT": "KEY_ESCAPE"}

    def interrupted(signum, frame):
        raise KeyboardInterrupt

    previous = {sig: signal.signal(sig, interrupted) for sig in (signal.SIGTERM, signal.SIGHUP)}
    try:
        with terminal_input() as term, display_screen(partial) as paint:
            def draw(size, full):
                body = render(*size)
                marker = indicator.redraw(*size, activity()) if indicator else ""
                paint(body, size, full, marker)

            size = (console.width, console.height)
            draw(size, True)
            due = time.monotonic() + interval
            while True:
                deadline = min(due, indicator.due) if indicator and indicator.due is not None else due
                key = term.inkey(timeout=min(0.2, max(0, deadline - time.monotonic())), esc_delay=0.05)
                changed = False
                if key:
                    name = key.name if key.is_sequence else str(key)
                    name = aliases.get(name, name)
                    event = key if name and name.startswith("MOUSE_") else name
                    if name == "\x03" or on_key(event):
                        return 0
                    if name == "r" and (can_refresh is None or can_refresh()):
                        refresh()
                        due = time.monotonic() + interval
                    changed = True
                if time.monotonic() >= due:
                    # A polled view may have nothing new to paint. Keep
                    # traditional refresh callbacks (returning None) working.
                    changed = refresh() is not False or changed
                    due = time.monotonic() + interval
                new_size = (console.width, console.height)
                if changed or new_size != size:
                    size = new_size
                    draw(size, bool(key and name == "\x0c"))
                elif indicator and indicator.due is not None:
                    marker = indicator.tick(time.monotonic())
                    if marker:
                        sys.stdout.write(marker)
                        sys.stdout.flush()
    except KeyboardInterrupt:
        return 0
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
