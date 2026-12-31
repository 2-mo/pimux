# pimux-managed: local, literal server profiles entered in the terminal.
"""Keep connection details in the inventory. Never edit ~/.ssh/config."""
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import secrets

from ssh_discovery import ALIAS, inspected_configuration

USER = re.compile(r'[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}')


def address(value):
    if not isinstance(value, str) or not value or '%' in value:
        raise ValueError('Invalid address')
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        if (len(value) > 253 or not all(re.fullmatch(r'[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?', part)
                                        for part in value.removesuffix('.').split('.'))):
            raise ValueError('Invalid address') from None
    return value


def port(value):
    if not re.fullmatch('[0-9]{1,5}', value) or not 1 <= int(value) <= 65535:
        raise ValueError('Invalid port')
    return int(value)


def endpoint(value):
    """Parse [user@]host[:port] with optional brackets around IPv6."""
    if not isinstance(value, str) or len(value) > 400:
        raise ValueError('Invalid address')
    user, at, host = value.rpartition('@')
    if at and not USER.fullmatch(user):
        raise ValueError('Invalid user')
    number = None
    if host.startswith('['):
        match = re.fullmatch(r'\[([A-Fa-f0-9:]+)\](?::([0-9]+))?', host)
        if not match or ':' not in match[1]:
            raise ValueError('Invalid address')
        host = match[1]
        if match[2]:
            number = port(match[2])
    elif host.count(':') == 1:
        host, raw_port = host.split(':')
        number = port(raw_port)
    return user, address(host), number


def path_literal(value):
    if (not isinstance(value, str) or not value.startswith('/') or len(value) > 4096 or
            any(not c.isprintable() or c in '%$"\\' for c in value)):
        raise ValueError('Use a literal file path')
    return '"' + value + '"'


def validate(host):
    address(host['address'])
    if not isinstance(host['user'], str) or not USER.fullmatch(host['user']):
        raise ValueError('Invalid user')
    if not isinstance(host['jump'], str):
        raise ValueError('Invalid jump host')
    if host['jump_config'] is not None:
        path_literal(host['jump_config'])
        if not ALIAS.fullmatch(host['jump']):
            raise ValueError('Select a single SSH alias')
    elif host['jump']:
        # A concrete SSH alias such as lab_gate need not be a DNS name.
        try:
            endpoint(host['jump'])
        except ValueError:
            raise ValueError('Invalid jump host') from None
    if host['identity_file'] is not None:
        path_literal(host['identity_file'])


def record(fields, links, old=None):
    from hosts import validate_host
    values = {key: value.strip() for key, value in fields.items()}
    user, host, number = endpoint(values['address'])
    name = values['name'] or host
    if not name.isprintable() or len(name) > 100:
        raise ValueError('Invalid display name')
    if any(link.host != old and link.host['name'].casefold() == name.casefold() for link in links.values()):
        raise ValueError('Choose a unique display name')
    key = values['identity_file']
    if key.startswith('~/'):
        key = str(Path.home() / key[2:])
    jump = values['jump']
    aliases = [link.host['ssh_config'] for link in links.values() if link.host.get('alias') == jump]
    if len(aliases) > 1:
        raise ValueError('That jump alias is ambiguous')
    if old and jump and jump == old['jump']:
        # Editing a label must not silently replace a previously chosen route.
        config = old['jump_config']
    else:
        config = aliases[0] if aliases else None
    return validate_host(dict(host_id=old['host_id'] if old else 'saved-' + secrets.token_hex(8),
                              name=name, address=host, port=number or port(values['port']),
                              user=user or values['user'], node_id=old['node_id'] if old else None,
                              identity_file=key or None, jump=jump, jump_config=config,
                              timeout=old['timeout'] if old else 10, socket=old['socket'] if old else 'pimux'))


def materialize(host, directory, *, selected_identity=False):
    """Project one validated profile to a private -F file shared by ssh and ssh -G.

    A discovered jump alias gets the original frozen configuration. Its wildcard
    defaults (including identity files) must never spill onto the destination.
    """
    from hosts import PROFILE_FIELDS, validate_host
    validate_host(host)
    alias = host['host_id']
    root = Path(directory)
    known = [Path.home() / name for name in ('.config/pimux/known_hosts', '.ssh/known_hosts', '.ssh/known_hosts2')]
    trust = 'UserKnownHostsFile ' + ' '.join(path_literal(str(path)) for path in known)
    lines = ['Host ' + alias, 'HostName ' + host['address'], 'User ' + host['user'],
             'Port ' + str(host['port']), trust]
    if host['identity_file'] and not selected_identity:
        lines += ['IdentityFile ' + path_literal(host['identity_file']), 'IdentitiesOnly yes']
    included = None
    if host['jump']:
        if host['jump_config']:
            config, included = inspected_configuration(host['jump_config'], root, require_alias=host['jump'])
            if host['jump'].casefold() == alias.casefold():
                raise ValueError('Invalid jump host')
            lines += ['ProxyJump ' + host['jump'], 'Host * !' + alias, 'Include ' + path_literal(config)]
        else:
            user, gateway, number = endpoint(host['jump'])
            lines += ['ProxyJump pimux-gateway', 'Host pimux-gateway', 'HostName ' + gateway, trust]
            if number:
                lines.append('Port ' + str(number))
            if user:
                lines.append('User ' + user)
    path = root / 'saved.conf'
    with path.open('x') as stream:
        stream.write('\n'.join(lines) + '\n')
    path.chmod(0o600)
    projected = {field: host[field] for field in PROFILE_FIELDS if field in host}
    projected.update(ssh_config=str(path), alias=alias)
    digest = hashlib.sha256(json.dumps([host, included], sort_keys=True).encode()).hexdigest()
    return projected, digest
