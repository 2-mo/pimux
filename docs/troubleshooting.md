# Troubleshooting

[简体中文](troubleshooting.zh-CN.md) · [Install and update](install.md)

Start from a fresh terminal outside tmux. Preserve your running sessions while investigating.

```sh
command -v pimux
pimux doctor
pimux doctor --json
```

The human report includes local paths and terminal details. The JSON summary leaves out hostnames, paths and environment values. Check version, source revision, startup view, tmux support and terminfo before filing an issue.

## Command missing or wrong home screen

After a script install, open a new terminal or run `export PATH="$HOME/.local/bin:$PATH"`. Use `type -a pimux` to check for conflicting launchers. For Homebrew, verify the tap and formula revision with `brew info 2-mo/pimux/pimux-preview`. Some older builds have a similar version string. [Upgrade using the correct channel](install.md#upgrade-safely).

Use `pimux home auto` to restore platform defaults. Try `pimux hosts manage` for servers or `pimux local` for the local manager. Check for a `PIMUX_HOME_VIEW` override. Inside PiMux, `pimux` opens the current workspace manager.

## No aliases or duplicate names

Press `a` on Home to [add an address](hosts.md#add-your-first-server) without editing an SSH file. Press `H` to check for hidden entries, or `r` to refresh the local list. A server marked **SSH config** is a candidate. A **Connected** row has an open SSH connection. Check the destination and username with `i` before choosing between similar names.

```sh
pimux hosts discover
pimux hosts --ssh-config "$HOME/.ssh/config" manage
```

A concrete `Host gpu-lab` entry gives PiMux a target. A wildcard alone gives no address to choose. Review discovery notes for missing includes, custom VS Code settings or ambiguous names. Use a specific configuration when an alias exists in multiple files. See [host discovery](hosts.md#use-existing-vs-code--ssh-configuration).

## SSH fails or asks repeatedly

- Press `i` or run `pimux hosts route gpu-lab` to check the first failing hop, user and port. Confirm system SSH access for the same alias and configuration.
- **Unknown or changed key**. Stop and verify the fingerprint through the administrator. Do not bypass host-key checks. Confirm the destination after machine replacement or an alias change.
- **Authentication denied**. Check each hop's account and identity. Interactive and batch queries differ. Use the SSH agent or the [optional key workflow](hosts.md#public-key-authorization-preview) if allowed. A saved PiMux identity has its own target binding.
- **Timeout or relay**. After changing Wi-Fi or VPN, check the [Tailscale first hop](networking.md#understand-tailscale-status), gateway and destination separately. A TCP time does not verify login.
- **Protocol error**. Confirm `python3 --version` and `tmux -V` on the Linux target. Keep noninteractive shell startup free of banners or prompts on stdout. Interactive attachment needs PTY allocation.

## The host is connected but my job is missing

Check the account and current socket with `i`. Return to the host with `←` and use `s` to switch sockets. `r` refreshes the list. To inspect both directly from a shell on that Linux machine, use these read-only commands.

```sh
tmux -L pimux list-sessions
tmux -L default list-sessions
```

An absent server on one socket is normal. Check the project path and the scheduler's job status before creating anything new. With a lost response after a create, split or close, first reconnect and check what changed. The picker never repeats a write for you.

## Missing GPU data or delayed readings

Press `g` and check the timestamp, then `r`. Run `nvidia-smi` on the target if you normally have permission. Missing tools, driver restrictions and device visibility can all limit results. Mac `pimux gpu` shows local hardware. `G` compares only connected Linux hosts. The result is a snapshot and cannot reserve capacity.

## I can log in but my notebook stopped opening

PiMux does not start configured SSH forwards. Confirm the remote service is listening, verify which process owns the local port and restore the [dedicated tunnel](networking.md#keep-tunnels-separate). Check the editor connection too. A saved shell proxy cannot reopen a tunnel.

## Terminal motion

A brief mark beside the title signals a change of view. During a resource read or a folder scan, it moves while the result is pending. Background session checks leave it still. If the terminal redraws slowly, press `M` at Home or choose a setting from the shell.

| Command | Effect |
| --- | --- |
| `pimux motion off` | Keep status text and the selected row without animation. |
| `pimux motion auto` | Use the default. Respect `NO_COLOR` and the terminal’s color setting. |
| `pimux motion on` | Allow motion even with color disabled. |

`pimux motion` shows the current preference. Reopen an existing view after a command-line change. The setting lives in `~/.config/pimux/motion`. For a single run, use `PIMUX_MOTION=off pimux`. This environment variable takes precedence over the saved preference and `M`. Redirected output and `TERM=dumb` stay static.

## Blank screen, clipboard or colors

Use `pimux theme light`, `pimux theme dark` or `pimux theme auto` and reopen the view. Check `infocmp tmux-256color`. If a crashed application left mouse reporting active, use **Workspace → Reset mouse / screen modes** at a shell prompt. `pimux doctor --clipboard` sends a test string. Paste into a local editor to check OSC 52 support. The tmux buffer is still available with `Ctrl-a` then `]`.

## Share a useful bug report

[Open an issue](https://github.com/2-mo/pimux/issues/new) with the shortest reproduction, platform, terminal application, terminal size, expected outcome and the output of `pimux doctor --json`. For a slowdown, include the number of tabs, hosts and sessions and whether it happens before connecting. Review all output first. Keep private keys, tokens, addresses, SSH config, Tailscale peer lists and experiment logs out of public issues.
