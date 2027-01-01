# pimux-managed: optional, clock-driven terminal feedback.
"""Small, interruptible cues. No timers, threads or terminal capability probes."""

import argparse
import fcntl
import os
from pathlib import Path
import tempfile
import time

from rich.text import Text

MODES = ('auto', 'off', 'on')
BLOOM = '·✧✦✶✦✧'
BLOOM_STEP = .085
PULSE = '·✧✦✶✳✶✦✧'
STEP = .11
ACCENT = 'bold #e5a35b'
SUCCESS = 'bold #9ccf9e'


def path():
    return Path(os.environ.get('PIMUX_MOTION_FILE', '~/.config/pimux/motion')).expanduser()


def override():
    value = os.environ.get('PIMUX_MOTION')
    return value if value in MODES else None


def preference():
    forced = override()
    if forced:
        return forced
    try:
        mode = path().read_text().strip()
    except (OSError, UnicodeError):
        mode = ''
    return mode if mode in MODES else 'auto'


def save(mode):
    dest = path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=dest.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(mode + '\n')
            stream.flush()
            tmp.replace(dest)
        finally:
            tmp.unlink(missing_ok=True)


def enabled(console, mode):
    if not console.is_terminal or console.is_dumb_terminal or mode == 'off':
        return False
    return mode == 'on' or ('NO_COLOR' not in os.environ and not console.no_color)


def toggle(console, mode, tr):
    forced = override()
    if forced:
        return forced, tr('Motion set by ', '动效由环境变量控制 ') + 'PIMUX_MOTION=' + forced
    target = 'off' if enabled(console, mode) else 'on'
    try:
        save(target)
    except OSError:
        return mode, tr('Could not save motion preference.', '无法保存动效偏好。')
    return target, tr('Motion on', '已开启动效') if target == 'on' else tr('Motion off', '已关闭动效')


def encode(console, text):
    with console.capture() as captured:
        console.print(text, end='', no_wrap=True, overflow='crop')
    return captured.get()


class Indicator:
    """Overlay one reserved cell at the top left of a partial-paint screen.

    The view reports (page, state) only at normal paints. Selection and
    polling are deliberately absent from the page identity. Late frames skip
    ahead to the current time and never hold up input or extend a transition.
    """
    def __init__(self, console):
        self.console = console
        self.scope = self.state = self.due = None
        self.frames = {}
        self.shown = ''

    def redraw(self, width, height, cue):
        if cue is None or width < 8 or height < 4:
            self.scope = self.state = self.due = None
            self.shown = ''
            return ''
        scope, state = cue
        now = time.monotonic()
        if scope != self.scope or state != self.state:
            previous = self.state if scope == self.scope else None
            self.sequence, self.step = '', STEP
            if state == 'busy':
                self.sequence = PULSE
            elif previous == 'busy' and state == 'ready':
                self.sequence, self.step = '✓', .55
            elif previous is None:
                self.sequence, self.step = BLOOM, BLOOM_STEP
            self.scope, self.state, self.start = scope, state, now
        self.shown = ''  # The regular paint restores the blank title cell.
        return self._frame(now)

    def _frame(self, now):
        index = int((now - self.start) / self.step + 1e-7)
        if self.state != 'busy' and index >= len(self.sequence):
            self.due = None
            glyph = ' '
        else:
            self.due = self.start + (index + 1) * self.step
            glyph = self.sequence[index % len(self.sequence)]
        if glyph == (self.shown or ' '):
            return ''
        self.shown = glyph
        if glyph not in self.frames:
            style = SUCCESS if glyph == '✓' else ACCENT
            self.frames[glyph] = ' ' if glyph == ' ' else encode(self.console, Text(glyph, style))
        return '\033[H' + self.frames[glyph]

    def tick(self, now):
        return self._frame(now) if self.due is not None and now >= self.due else ''


class Progress:
    """Keep the selected row visible while SSH owns the foreground."""
    def __init__(self, console, mode, host, action, hint, *, backdrop=None, next_action=None,
                 delay=0, hint_rows=2, timing=None):
        self.console, self.host = console, host
        self.backdrop, self.hint = backdrop, hint
        self.action, self.next_action = action, next_action
        self.moving = enabled(console, mode)
        self.timing = timing
        self.start = timing.start if timing else time.monotonic()
        self.due = self.start + (delay or STEP)
        self.paused = False
        self.waiting = bool(delay)
        self.hint_rows = hint_rows
        if self.waiting:
            self.size = console.size
            return
        self.layout(console.size)
        self.paint(encode(console, self.line(0)), full=True)

    def layout(self, size, *, capture=True):
        # Capture once, including when the key came from the action palette.
        # Replace the title and shortcuts. No stale actions while connecting.
        self.size = size
        self.body = ''
        if capture and self.backdrop and size.height >= 5:
            with self.console.capture() as content:
                self.console.print(self.backdrop(*size), width=size.width, end='')
            self.body = '\n'.join(content.get().split('\n')[1:size.height - 2])
        if self.timing:
            rows = self.body.split('\n')
            focus = next((i for i, row in enumerate(rows, 2) if '▌' in row), 1)
            # Preserve the entire selected card, including its bottom edge.
            if focus < len(rows) and '╰' in rows[focus]:
                focus += 2
            self.chart_row = min(max(2, size.height - 1), focus + 1)
            self.chart = {}
        tip = Text('  ' + self.hint, style='#9ca3af')
        tip.truncate(max(1, size.width - 1))
        self.footer = encode(self.console, tip)

    def waterfall(self, now):
        width = self.size.width - 1
        room = self.size.height - self.chart_row
        if width < 18 or room < 1 or now - self.start < .3:
            return ''
        gap = int(room >= 5)
        lines = self.timing.lines(width, now=now, limit=room - gap)
        changes = []
        for row in range(self.chart_row, self.size.height):
            index = row - self.chart_row - gap
            line = encode(self.console, lines[index]) if 0 <= index < len(lines) else ''
            if self.chart.get(row) != line:
                changes.append(f'\033[{row};1H\033[2K' + line)
                self.chart[row] = line
        return '\0337' + ''.join(changes) + '\0338' if changes else ''

    def paint(self, line, *, full=False, replace_hints=False, now=None):
        if not self.console.is_terminal or self.console.is_dumb_terminal:
            self.console.print(self.line(0))
            return
        output = '\033[H\033[2J' + line if full else '\0337\033[H\033[2K' + line + '\0338'
        if full and self.size.height >= 2:
            output += '\n' + self.body + f'\033[{self.size.height};1H' + self.footer + '\033[2;1H'
        elif replace_hints and self.size.height > self.hint_rows:
            # Confirmations take one extra row. Keep the selection in place.
            row = self.size.height - self.hint_rows + 1
            output += f'\0337\033[{row};1H\033[J' + self.footer + '\0338'
        if self.timing and self.moving and now is not None:
            if full:
                self.chart.clear()
            output += self.waterfall(now)
        self.console.file.write(output)
        self.console.file.flush()

    def line(self, elapsed, *, first=False):
        index = int(elapsed / STEP)
        title = Text()
        if self.moving:
            title.append(PULSE[index % len(PULSE)] + ' ', ACCENT)
        verb = Text(self.action, style='#d8dce4' if self.moving else 'bold')
        # Accent the verb only. Keep the machine name and elapsed time legible.
        if self.moving and index and not first:
            head = index % (len(verb) + 6)
            if head < len(verb):
                verb.stylize(ACCENT, head, head + 1)
        title.append_text(verb)
        suffix = f'  {int(elapsed)}s' if elapsed >= 1 else ''
        width = max(1, self.size.width - 1)
        # Preserve at least four cells of the target before showing a clock.
        if width < title.cell_len + len(suffix) + 6:
            suffix = ''
        title.append(' ' + self.host + '…', 'bold #63c5f8')
        title.truncate(width - len(suffix), overflow='ellipsis')
        return title.append(suffix, style='#9ca3af')

    def __call__(self, root, *, connected=False):
        now = time.monotonic()
        if self.timing:
            self.timing.observe(root, now, connected=connected)
        changed = bool(connected and self.next_action)
        if not changed and (self.paused or now < self.due or (not self.moving and not self.waiting)):
            return
        self.due = now + STEP
        first, self.waiting = self.waiting, False
        restore = changed and self.paused
        if changed:
            self.action, self.next_action = self.next_action, None
            self.paused = False
        size = self.console.size
        if size != self.size or first:
            restore = restore or size != self.size
            self.layout(size, capture=restore)
        if size.height < 2 and not (changed or restore):
            return
        line = encode(self.console, self.line(now - self.start if self.moving else 0, first=changed or first))
        # askpass owns this connection's private directory lock while a
        # fingerprint, password or passphrase is on screen. Never wait for it.
        try:
            fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                self.paint(line, full=restore, replace_hints=first, now=now)
            finally:
                os.close(fd)
        except BlockingIOError:
            # Leave the prompt alone until the verified session-read phase.
            self.paused = True
            if self.timing:
                self.timing.prompt = True
        except OSError:
            self.moving = False


def main(argv=None):
    from gpu_ui import tr
    parser = argparse.ArgumentParser(prog='pimux motion', description=tr('PiMux terminal motion', 'PiMux 终端动效'))
    parser.add_argument('mode', nargs='?', choices=MODES)
    args = parser.parse_args(argv)
    if args.mode:
        try:
            save(args.mode)
        except OSError as error:
            parser.exit(1, tr('Could not save motion preference', '无法保存动效偏好') + f' ({error})\n')
        print(tr(f'Saved motion: {args.mode}. Reopen a view to apply.', f'动效已设为 {args.mode}，重新打开页面即可生效。'))
        if override():
            print(f'PIMUX_MOTION={override()}' + tr(' overrides the saved preference in this shell.', ' 优先于已保存的偏好。'))
    else:
        print(tr('Motion: ', '终端动效：') + preference() + (' (PIMUX_MOTION)' if override() else ''))
        print('pimux motion auto | pimux motion off | pimux motion on')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
