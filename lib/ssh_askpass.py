# pimux-managed: send a masked terminal response directly to system OpenSSH.
import fcntl
import os
import select
import stat
import sys
import termios
import time


def main():
    path = os.environ['PIMUX_AUTH_TTY']
    if not path.startswith('/dev/'): raise ValueError('No authentication terminal')
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
    saved = None
    try:
        if not os.isatty(fd) or not stat.S_ISCHR(os.fstat(fd).st_mode): raise ValueError('Invalid terminal')
        saved = termios.tcgetattr(fd)
        hidden = termios.tcgetattr(fd); hidden[3] &= ~termios.ECHO
        termios.tcsetattr(fd, termios.TCSANOW, hidden)
        termios.tcflush(fd, termios.TCIFLUSH)
        raw = sys.argv[1]
        confirmation = (os.environ.get('PIMUX_CONFIRM_NEW_HOST') and
                        'SHA256:' in raw and 'yes/no' in raw)
        prompt = ''.join(char if char.isprintable() or (confirmation and char == '\n') else '?'
                         for char in raw[:1000 if confirmation else 500])
        if confirmation:
            advice = ('请先向管理员核对 SHA256 指纹。确认后输入 yes，取消输入 no。' if os.environ.get('PIMUX_LANGUAGE') == 'zh'
                      else 'Check this SHA256 fingerprint with the administrator. Type yes to trust or no to cancel.')
            prompt = advice + '\n' + prompt
        clear = '\033[2;1H\033[J' if os.environ.get('PIMUX_AUTH_SCREEN') == '1' else ''
        os.write(fd, (clear + '\n' + prompt + ' ').encode())
        end = time.monotonic() + 90
        secret = bytearray()
        while time.monotonic() < end:
            if not select.select([fd], [], [], .2)[0]: continue
            part = os.read(fd, 4096)
            if not part: raise ValueError('Authentication cancelled')
            secret.extend(part)
            if len(secret) > 4096: raise ValueError('Authentication response limit')
            if b'\n' in secret: break
        else: raise TimeoutError('Authentication response timeout')
        os.write(1, bytes(secret).split(b'\n', 1)[0] + b'\n')
        secret.clear()
    finally:
        if saved is not None:
            termios.tcsetattr(fd, termios.TCSANOW, saved)
            termios.tcflush(fd, termios.TCIFLUSH)
        os.write(fd, b'\n'); os.close(fd)


if __name__ == '__main__':
    try:
        # Pause this connection's progress writes before touching the TTY.
        # The lock is released on exit, including cancellation by OpenSSH.
        if os.environ.get('PIMUX_AUTH_SCREEN') == '1':
            guard = os.open(os.environ['PIMUX_SSH_LOG_DIR'], os.O_RDONLY | os.O_DIRECTORY)
            fcntl.flock(guard, fcntl.LOCK_EX)
        main()
    except (OSError, ValueError, KeyError, TimeoutError): raise SystemExit(1) from None
