# pimux-managed: explicit local preview of SSH hops and Tailscale status.
"""Configuration hints, never a replacement for SSH's verified transport."""
import asyncio
import ipaddress
import re
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import hosts
from host_runtime import tailscale_binary, tailscale_env
from hosts import safe_text, strict_json
from ssh_discovery import inspected_configuration

MAX_HOPS = 8  # includes the destination, matching the SSH wrapper
FORWARDS = ('localforward', 'remoteforward', 'dynamicforward')


def parse_jump(spec):
    """Keep alias spelling intact so OpenSSH still evaluates Host and Match."""
    parsed = urlsplit(spec if spec.lower().startswith('ssh://') else '//' + spec)
    netloc = parsed.netloc.rsplit('@', 1)[-1]
    alias = netloc.split(']', 1)[0][1:] if netloc.startswith('[') else netloc.split(':', 1)[0]
    if (not alias or alias.startswith('-') or parsed.password is not None or parsed.query
            or parsed.fragment or parsed.path not in ('', '/') or not parsed.hostname
            or any(not c.isprintable() or c.isspace() for c in spec)):
        raise ValueError('Cannot preview this ProxyJump entry')
    return alias, parsed.username, parsed.port


def settings(config, alias, user=None, port=None, cancel=None):
    # -G evaluates a frozen, inspected Include closure without starting SSH.
    # A preview never attempts DNS canonicalisation or opens forwards.
    args = ['/usr/bin/ssh', '-G', '-F', str(config), '-o', 'CanonicalizeHostname=no',
            '-o', 'PermitLocalCommand=no', '-o', 'KnownHostsCommand=none']
    if user is not None:
        args.extend(['-l', user])
    if port is not None:
        args.extend(['-p', str(port)])
    status, out, _ = asyncio.run(hosts.exchange([*args, '--', alias], b'', 2, cancel=cancel))
    if status:
        raise ValueError('OpenSSH could not evaluate the selected configuration')
    pairs = [line.split(' ', 1) for line in out.decode().splitlines() if ' ' in line]
    options = dict(pairs)
    if options.get('proxycommand', 'none') != 'none':
        raise ValueError('Custom ProxyCommand cannot be previewed')
    forwards = {name: sum(k == name for k, _ in pairs) for name in FORWARDS}
    try:
        hop = dict(alias=alias, user=options['user'], hostname=options['hostname'], port=int(options['port']))
    except (KeyError, ValueError):
        raise ValueError('Incomplete OpenSSH route') from None
    jump = options.get('proxyjump', 'none')
    return hop, jump.split(',') if jump.lower() != 'none' else [], forwards


def ssh_path(host, cancel=None):
    if 'ssh_config' not in host and 'jump' not in host:
        return [dict(alias=host['host_id'], user=host['user'], hostname=host['address'],
                     port=host['port'])], dict.fromkeys(FORWARDS, 0)
    with TemporaryDirectory(prefix='pimux-route-', dir='/tmp') as directory:
        if 'jump' in host:
            from saved_servers import materialize
            host, _ = materialize(host, directory)
            config = host['ssh_config']
        else:
            config, _ = inspected_configuration(host['ssh_config'], directory)
        target, pending, forwards = settings(config, host['alias'], cancel=cancel)
        route = [target]
        seen = {(host['alias'], None, None)}
        # OpenSSH visits a comma-separated chain in order. The last jump
        # receives -J with every earlier hop, overriding its own ProxyJump.
        while pending:
            if len(route) + len(pending) > MAX_HOPS:
                raise ValueError('SSH route exceeds seven jump hosts')
            spec = parse_jump(pending.pop())
            if spec in seen:
                raise ValueError('ProxyJump loop in SSH configuration')
            seen.add(spec)
            hop, nested, _ = settings(config, *spec, cancel=cancel)
            route.insert(0, hop)
            if not pending:
                pending = nested
        return route, forwards


def _address(value):
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return str(value).casefold().rstrip('.')


def tail_peer(status, hostname):
    """Match one local-facing hop by IP, MagicDNS FQDN or unique short name.

    Never return the tailnet inventory, endpoint addresses or user profiles.
    Relay is also set on direct and idle peers, so Active and CurAddr matter.
    """
    if not isinstance(status, dict):
        return 'unavailable'
    if status.get('BackendState') != 'Running':
        return 'stopped' if status.get('BackendState') else 'unavailable'
    peers = status.get('Peer')
    if not isinstance(peers, dict):
        return 'unavailable'
    target = _address(hostname)
    matches = []
    for peer in peers.values():
        if not isinstance(peer, dict):
            continue
        dns = str(peer.get('DNSName') or '').casefold().rstrip('.')
        names = {dns, dns.partition('.')[0]} if dns else set()
        addresses = peer.get('TailscaleIPs')
        if isinstance(addresses, list):
            names.update(_address(value) for value in addresses if isinstance(value, str))
        if target in names:
            matches.append(peer)
    if len(matches) != 1:
        return 'ambiguous' if matches else 'unmatched'
    peer = matches[0]
    if peer.get('Online') is False:
        return 'offline'
    if peer.get('Active') is not True:
        return 'idle' if peer.get('Active') is False else 'unknown'
    for field, label in (('CurAddr', 'direct'), ('PeerRelay', 'peer_relay'), ('Relay', 'derp')):
        if isinstance(peer.get(field), str) and peer[field]:
            return label
    return 'unknown'


def tailscale_status(hostname, cancel):
    binary = tailscale_binary()
    if not binary:
        return 'not_installed'
    try:
        status, out, _ = asyncio.run(hosts.exchange([binary, 'status', '--json'], b'', 2,
                                                    env=tailscale_env(), cancel=cancel))
        return 'unavailable' if status else tail_peer(strict_json(out), hostname)
    except (ValueError, OSError, RecursionError):
        return 'unavailable'


def preview(host, cancel=None):
    path, forwards = ssh_path(host, cancel)
    return dict(version=1, host_id=host['host_id'], socket=host['socket'], route=path,
                forwards=forwards, tailscale=tailscale_status(path[0]['hostname'], cancel))


def endpoint(hop):
    address = hop['hostname']
    if ':' in address:
        address = '[' + address + ']'
    return safe_text(hop['alias']) + '  ·  ' + safe_text(f"{hop['user']}@{address}:{hop['port']}")


def report(data):
    lines = ['Configured SSH route · local preview only']
    for index, hop in enumerate(data['route']):
        label = 'Target' if index == len(data['route']) - 1 else 'Jump ' + str(index + 1)
        lines.append(f'  {label}  {endpoint(hop)}')
    lines += ['Socket  ' + data['socket'], 'Tailscale (first hop)  ' + data['tailscale']]
    if any(data['forwards'].values()):
        lines.append('Configured forwards are not started by PiMux. Keep required tunnels open separately.')
    return '\n'.join(lines)


def ssh_failure(root):
    """Classify only local OpenSSH logs. Never expose a raw diagnostic or key."""
    rules = [
        ((b'host key verification failed', b'host identification has changed'), 'host_key_error', 'SSH host key verification failed'),
        ((b'permission denied', b'no more authentication methods'), 'authentication_error', 'SSH authentication denied'),
        ((b'could not resolve hostname',), 'ssh_error', 'SSH name resolution failed'),
        ((b'connection refused',), 'ssh_error', 'SSH connection refused'),
        ((b'connection timed out', b'operation timed out'), 'ssh_error', 'SSH connection timed out'),
        ((b'administratively prohibited', b'stdio forwarding failed'), 'ssh_error', 'SSH forwarding to the next hop failed'),
    ]
    logs = [root / f'hop-{depth}.log' for depth in range(MAX_HOPS)]
    depth = max((n for n, path in enumerate(logs) if path.exists()), default=0)
    for n in range(depth, -1, -1):
        log = logs[n]
        if not log.exists():
            continue
        with log.open('rb') as stream:
            detail = stream.read(65536).lower()
        for markers, kind, description in rules:
            if any(marker in detail for marker in markers):
                if n:
                    name = log.with_suffix('.alias')
                    alias = name.read_text() if name.is_file() else ''
                    label = f'Jump {depth - n + 1}'
                    if re.fullmatch(r'[a-zA-Z0-9_.:@\[\]-]{1,255}', alias):
                        label += ' (' + alias + ')'
                    description = label + ' · ' + description
                return kind, description
    return None
