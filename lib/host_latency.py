# pimux-managed: opt-in, rate-limited TCP timing for one SSH endpoint.
"""No authentication. Run DNS and connect in a cancellable child with a deadline."""
import asyncio
import fcntl
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys
from tempfile import TemporaryDirectory
import time

TIMING_TTL = 300


def tcp(address, port):
    endpoints = socket.getaddrinfo(address, port, type=socket.SOCK_STREAM)
    if not endpoints:
        raise OSError('No address')
    family, kind, proto, _, target = endpoints[0]
    with socket.socket(family, kind, proto) as client:
        client.settimeout(2)
        start = time.monotonic()
        client.connect(target)
        return max(1, round((time.monotonic() - start) * 1000))


def measure(host, cancel, config):
    from hosts import exchange
    if host.get('jump'):
        return 'proxy', None

    def run(args):
        status, out, _ = asyncio.run(exchange(args, b'', 3, cancel=cancel))
        if status:
            raise ValueError('Measurement unavailable')
        return out.decode().strip()

    address, port = host.get('address'), host.get('port', 22)
    if config:
        settings = run(['/usr/bin/ssh', '-G', '-F', config, '-o', 'CanonicalizeHostname=no', '--', host['alias']])
        options = dict(line.split(' ', 1) for line in settings.splitlines() if ' ' in line)
        if any(options.get(key, 'none') != 'none' for key in ('proxyjump', 'proxycommand')):
            return 'proxy', None
        address, port = options['hostname'], int(options['port'])
    result = run([sys.executable, '-I', '-S', __file__, address, str(port)])
    if result in ('timeout', 'refused'):
        return result, None
    return 'ok', int(result)


def probe(host, cancel=None):
    state = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'pimux'
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(state / 'latency.lock', os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 'pending', None, 0
        # A reused alias can point somewhere else after a config edit.
        # Bind the cache to the same frozen Include tree that ssh -G reads.
        with TemporaryDirectory() as directory:
            config, digest = None, None
            if host.get('ssh_config'):
                from ssh_discovery import inspected_configuration
                try:
                    config, digest = inspected_configuration(host['ssh_config'], directory)
                except (OSError, ValueError):
                    return 'unavailable', None, time.time()
            identity = [host['host_id'], host.get('address'), host.get('port'), host.get('alias'), host.get('jump'), digest]
            key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
            return cached_probe(state, key, host, cancel, config)


def cached_probe(state, key, host, cancel, config):
    db = sqlite3.connect(state / 'latency.sqlite3', timeout=1)
    try:
        db.execute('CREATE TABLE IF NOT EXISTS probes (host TEXT PRIMARY KEY, started REAL, status TEXT, ms INTEGER)')
        db.execute('BEGIN IMMEDIATE')
        now = time.time()
        row = db.execute('SELECT started, status, ms FROM probes WHERE host=?', (key,)).fetchone()
        if row and 0 <= now - row[0] < TIMING_TTL:
            return (row[1] or 'unavailable'), row[2], row[0]
        last, = db.execute('SELECT MAX(started) FROM probes').fetchone()
        if last is not None and 0 <= now - last < 2:
            return 'pending', None, 0
        db.execute('DELETE FROM probes WHERE started <= ? OR started > ?', (now - TIMING_TTL, now))
        db.execute('INSERT OR REPLACE INTO probes VALUES (?, ?, NULL, NULL)', (key, now))
        db.commit()
        try:
            status, ms = measure(host, cancel, config)
        except ConnectionAbortedError:
            db.execute('DELETE FROM probes WHERE host=? AND started=?', (key, now))
            db.commit()
            return 'pending', None, 0
        except TimeoutError:
            status, ms = 'timeout', None
        except (OSError, ValueError, KeyError, UnicodeError):
            status, ms = 'unavailable', None
        db.execute('UPDATE probes SET status=?, ms=? WHERE host=? AND started=?', (status, ms, key, now))
        db.commit()
        return status, ms, now
    finally:
        db.close()


if __name__ == '__main__':
    try:
        print(tcp(sys.argv[1], int(sys.argv[2])))
    except TimeoutError:
        print('timeout')
    except ConnectionRefusedError:
        print('refused')
    except OSError:
        raise SystemExit(1) from None
