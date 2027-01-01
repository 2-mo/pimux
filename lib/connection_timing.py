# pimux-managed: timing for one interactive SSH connection.
"""Observe the client's existing events. Never use these estimates for trust."""
import math
import os
import stat

from rich.cells import cell_len
from rich.text import Text

from gpu_ui import tr

# Only the destination client describes the whole route. The first target
# greeting after a proxy command includes the work of every intervening hop.
EVENTS = {
    'ssh': ((b'debug1: Connecting to ', 'tcp'),
            (b'debug1: Setting implicit ProxyCommand', 'jump'),
            (b'debug1: Executing proxy command:', 'jump')),
    'tcp': ((b'debug1: Connection established.', 'banner'),),
    'jump': ((b'debug1: Remote protocol version ', 'kex'),),
    'banner': ((b'debug1: Remote protocol version ', 'kex'),),
    'kex': ((b'debug1: SSH2_MSG_NEWKEYS received', 'auth'),),
}
LABELS = {
    'ssh': ('SSH', 'SSH', '#63c5f8'),
    'prepare': ('Local prep', '本地准备', '#9ca3af'),
    'tcp': ('TCP connect', 'TCP 建连', '#63c5f8'),
    'banner': ('SSH greeting', 'SSH 响应', '#63c5f8'),
    'jump': ('Jump + greeting', '跳板与目标响应', '#63c5f8'),
    'kex': ('Key exchange', '密钥交换', '#b7a1e8'),
    'auth': ('Login', '登录认证', '#e5a35b'),
    'sessions': ('Read sessions', '读取会话', '#9ccf9e'),
}


def duration(seconds):
    if seconds < .001:
        return '<1 ms'
    return f'{seconds * 1000:.0f} ms' if seconds < 1 else f'{seconds:.2f} s'


class Timeline:
    """Keep only monotonic boundaries for the latest attempt on a link."""
    def __init__(self, start):
        self.start = self.due = start
        self.steps = [('ssh', start)]
        self.offset = 0
        self.ready = self.end = self.result = None
        self.prompt = False

    def _advance(self, phase, now):
        # Two events in the same poll have no separately measurable interval.
        if self.steps[-1][1] == now:
            self.steps.pop()
        self.steps.append((phase, now))

    def _events(self, root, now):
        fd = os.open(root / 'hop-0.log', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return
            data = os.pread(fd, 65536 - self.offset, self.offset)
        finally:
            os.close(fd)
        # Re-read a partial line next time. No host, prompt, key or raw log
        # text survives this call, even when a debug message spans two polls.
        complete = data.rfind(b'\n') + 1
        self.offset += complete
        for line in data[:complete].splitlines():
            phase = self.steps[-1][0]
            for prefix, following in EVENTS.get(phase, ()):
                if line.startswith(prefix):
                    if phase == 'ssh':
                        self.steps[0] = ('prepare', self.start)
                    self._advance(following, now)
                    break

    def observe(self, root, now, *, connected=False):
        if self.ready is not None or self.end is not None:
            return
        if now >= self.due or connected:
            self.due = now + .012
            try:
                self._events(root, now)
            except OSError:
                pass  # Timing is optional. The SSH client owns the log.
        if connected:
            if len(self.steps) == 2 and self.steps[-1][1] == now:
                # A connection that completed within one poll has no useful
                # intermediate timestamps, even if all messages are present.
                self.steps = [('ssh', self.start)]
            elif self.steps[-1][0] not in ('ssh', 'auth'):
                # A client without a familiar sequence of messages cannot
                # reliably attribute the rest of the handshake to this phase.
                self.steps[-1] = ('ssh', self.steps[-1][1])
            self.ready = now
            self._advance('sessions', now)

    def finish(self, now, result):
        self.end, self.result = now, result

    def lines(self, width, *, now=None, limit=None):
        """One shared time axis. The active or longest interval gets a caret."""
        live = self.end is None
        end = now if live else self.end
        total = end - self.start
        rows = [(phase, start, stop) for (phase, start), (_, stop) in
                zip(self.steps, self.steps[1:] + [(None, end)])]
        if limit is not None:
            rows = rows[-max(1, limit - 1):]
        focus = rows[-1] if live else max(rows, key=lambda row: row[2] - row[1])
        caption = tr('Timing', '连接耗时')
        if self.result == 'cancelled':
            caption += tr(' · Cancelled', ' · 已取消')
        elif self.result == 'failed':
            caption += tr(' · Failed', ' · 失败')
        elapsed = tr('Total ', '共 ') + duration(total)
        if self.ready is not None:
            subtotal = '  SSH ' + duration(self.ready - self.start)
            if cell_len(caption + subtotal + elapsed) + 2 <= width:
                caption += subtotal
        heading = Text(caption, 'bold #63c5f8')
        heading.truncate(max(1, width - cell_len(elapsed) - 1), overflow='ellipsis')
        heading.append(' ' * (width - cell_len(elapsed) - heading.cell_len) + elapsed, 'bold')
        lines = [] if limit == 1 else [heading]
        label_width = 15 if any(row[0] == 'jump' for row in rows) else 13
        axis = width - label_width - 13
        # Expand the live scale only at powers of two. Finished bars stay
        # still between changes. The result uses the actual elapsed time.
        span = 2 ** math.ceil(math.log2(max(total, .5))) if live else total
        if axis >= 28 and span > 0 and (limit is None or limit >= 8):
            middle, last = duration(span / 2), duration(span)
            ruler = '0 ' + ('─' * (axis // 2 - len(middle) // 2 - 3)) + ' ' + middle + ' '
            ruler += '─' * (axis - len(ruler) - len(last) - 1) + ' ' + last
            lines.append(Text(' ' * (label_width + 4) + ruler, '#9ca3af'))
        for row in rows:
            phase, start, stop = row
            en, zh, color = LABELS[phase]
            label = Text('› ' if row == focus else '  ', 'bold #e5a35b')
            label.append(tr(en, zh), 'bold' if row == focus else '')
            if axis >= 8 and span > 0:
                label.pad_right(label_width + 4 - label.cell_len)
                left = min(axis - 1, round(axis * (start - self.start) / span))
                right = max(left + 1, round(axis * (stop - self.start) / span))
                bar = '━' * (right - left)
                if live and row == focus:
                    bar = bar[:-1] + '▸'
                label.append(' ' * left + bar + ' ' * (axis - right), color)
            value = duration(stop - start)
            label.truncate(max(1, width - len(value) - 1), overflow='ellipsis')
            label.append(' ' * (width - len(value) - label.cell_len) + value, color)
            lines.append(label)
        if self.prompt and not live:
            lines.append(Text(tr('Includes time spent at an SSH prompt.', '包含等待 SSH 提示输入的时间。'), '#9ca3af'))
        for line in lines:
            line.truncate(max(1, width), overflow='ellipsis')
        return lines
