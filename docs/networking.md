# SSH jumps, Tailscale and tunnels

[简体中文](networking.zh-CN.md) · [Remote servers](hosts.md)

When you change networks, check three things separately. Which machine does SSH contact first? Can each hop reach the next? Does the application also depend on a port forward? A working shell answers only part of this.

## Preview the route

Select an alias and press `i`. Press `r` to refresh and `Esc` to return. From a shell, use either command.

```sh
pimux hosts route gpu-lab
pimux hosts route gpu-lab --json
```

PiMux asks the local system OpenSSH client to evaluate the inspected config with `ssh -G` and hostname canonicalization off. It shows each configured user, hostname, port and the configured tmux socket. No SSH session or port forward is started. This is a configuration preview. DNS, firewalls, host keys and login policies still matter when you connect. The JSON contains hostnames and usernames. Review it before sharing.

## Connect through a jump host

For a single jump, press `a` on Home. Enter the **destination** first. Use `Tab` to reach **Jump host and key**, press `Enter` and choose an existing gateway alias or type `login@gateway.example.com:2222`. The key field is for the destination. A selected gateway alias uses its own OpenSSH settings. Save, press `i` and check both accounts before connecting.

A Tailscale IP or MagicDNS name can be the destination or the first hop. Use a name that the connecting side can resolve. For example, a gateway can reach a private lab hostname that your Mac cannot resolve directly.

For an existing OpenSSH workflow or a longer chain, adapt this example in `~/.ssh/config`. Replace all example hosts, ports and accounts. Verify the host key for each hop independently before accepting it in SSH.

```sshconfig
Host edge
    HostName gateway.example.com
    User login
    Port 2222

Host gpu-lab
    HostName gpu.internal.example.com
    User researcher
    ProxyJump edge
```

Select `gpu-lab` directly. The gateway handles transport, so you can keep the target's identity and account separate from the gateway's. A second gateway can have its own `Host core` block. For two hops, use `ProxyJump edge,core` in the destination block. PiMux supports a route of up to seven jumps and one destination, with loop checks. See the [OpenSSH ProxyJump manual](https://man.openbsd.org/ssh_config.5#ProxyJump).

When a jump fails, look for the hop label in the error. Verify that hop's hostname, port, host key and login method. A forwarding denial can mean the gateway does not allow connecting to the next target. Ask the administrator about the permitted route. PiMux refuses custom `ProxyCommand` and `Match exec`. Choose a separate, compatible configuration when needed.

```sh
pimux hosts --ssh-config "$HOME/.ssh/research.conf" manage
```

## Understand Tailscale status

Route preview reads the local [Tailscale status](https://tailscale.com/docs/reference/tailscale-cli#status) as JSON when the CLI is available. PiMux looks for `tailscale` on PATH first. On a Mac it can also use the [CLI bundled with the app](https://tailscale.com/docs/reference/tailscale-cli?tab=macos) in `/Applications`. PiMux sets `TAILSCALE_BE_CLI=1` for that command to keep the check in the terminal.

PiMux matches only the first hop by exact Tailscale IP, MagicDNS name or unique short name. With `ProxyJump edge`, a direct path describes your connection to `edge`. It cannot tell you how the gateway reaches the GPU server. PiMux does not store the peer list or change the tailnet.

| What you see | How to interpret it |
| --- | --- |
| Direct | The local client reports a current peer address for an active connection. |
| Peer relay or DERP relay | Traffic currently travels through a relay. Input latency can change. Recheck after the connection has been active. |
| Idle | No active path is reported. A relay region alone cannot identify the current path. |
| Offline | The local client reports that peer offline. Check the peer and network before changing SSH settings. |
| CLI missing, stopped, unmatched or ambiguous | Check `tailscale status` locally and the first hop's actual `HostName`. A private IP behind a subnet router may have no direct match. |

Status fields vary by client version. Unknown readings stay unknown. PiMux does not initiate peer pings, scan an address range or change routes. See [Tailscale connection types](https://tailscale.com/docs/reference/connection-types).

**OpenSSH over a tailnet** keeps server-side OpenSSH authentication. **Tailscale SSH** uses tailnet login policy and may require a separate approval. An authorized_keys entry cannot grant that policy access. PiMux refuses key enrollment on detected policy sessions and unknown login modes. Ask your administrator which login method applies.

## Read the connection timeline

Press `Enter` on a server. If you are still waiting after about 300 ms, timing bars appear below the selected row. `›` follows the current step. The list opens as soon as it is ready, including during an animation. A short terminal shows just the latest steps. `Ctrl-C` cancels the attempt.

Press `i` in the session list or on that server to review the last attempt. You can also click **Timing** above the sessions. In this view `›` marks the longest step. The bars share a clock starting at zero. **SSH** ends when PiMux verifies the SSH connection. **Total** includes reading and checking the first session list. For example, if SSH took 940 ms and the total was 1.16 s, the list took 220 ms.

| Longest step | What to check |
| --- | --- |
| Local prep | The picker, SSH config, key selection and client startup run locally. This can include name resolution. |
| TCP connect or SSH greeting | Check the destination port and the first hop. A quick TCP connection can still leave you waiting for the SSH server to reply. |
| Jump + greeting | Includes the jump chain through the target’s first SSH response. Check the configured path above and Tailscale on the first hop. One bar cannot tell which gateway delayed the connection. |
| Key exchange or Login | Both can involve several round trips. Waiting at a host key or password prompt counts toward the elapsed time. |
| Read sessions | SSH is ready. Check remote shell startup, Python, tmux and server load. Try `r` in the session list to compare a refresh on the same connection. |

PiMux estimates boundaries from events the local OpenSSH client already reports. Closely spaced events can share an interval. Unrecognized events fall back to an SSH interval. A failed or cancelled attempt shows only what was observed. Timing adds no network probes. PiMux keeps one timeline per server in this picker’s memory, with no credentials or raw log text. Reconnecting replaces it. Press `i` again or `Esc` to go back.

## Check latency when needed

On the server row, press `t` to time a direct TCP connection to the configured SSH endpoint. This contacts the selected endpoint without authenticating. It skips jump routes. `pimux hosts manage --latency` opts into timing visible direct hosts. Results are cached locally for five minutes per host and configuration. Changing an included SSH file invalidates the previous timing on the next request. Measurements are spaced at least two seconds apart across terminals. This measures a TCP connection, excluding DNS and authentication. It cannot predict application delay.

## Keep tunnels separate

PiMux suppresses configured local, remote and dynamic forwards on its SSH connections. The details view shows counts from the destination's configuration. Multiple tabs can therefore open without competing for a configured listening port. A required notebook or proxy tunnel needs its own connection.

For example, if your administrator permits this and a notebook is already listening on the server's loopback port 8888, open a separate local terminal. Use a dedicated alias without other forwarding rules.

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18888:127.0.0.1:8888 gpu-lab
```

Keep that terminal open. Use `http://127.0.0.1:18888` with the notebook's normal authentication. Stop only this tunnel with `Ctrl-C` when done. Check the server listener and the tunnel separately. A reverse tunnel (`RemoteForward`) makes a service available in the opposite direction. A local editor's forwarded port may last only while that editor is connected.

`pimux proxy` controls the local PiMux shell's proxy environment. A running remote process keeps its original environment. `pimux ip` shows local interfaces. The explicit `p` action there requests your public egress address from [ipify](https://www.ipify.org/). It does not describe the SSH path.
