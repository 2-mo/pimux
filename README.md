# PiMux

Find a Linux server, check GPU memory, and step back into a running tmux pane from your terminal. Use PiMux locally on Linux or manage several hosts from a Mac.

[Website](https://2-mo.github.io/pimux/) · [Quick start](docs/quickstart.md) · [Keyboard shortcuts](docs/shortcuts.md) · [简体中文](docs/README.zh-CN.md)

![PiMux Home with local sessions, two favorite servers and an Add server option](docs/screenshots/servers.svg)

## Install

The examples below install **current main**. The [Linux stable release](https://github.com/2-mo/pimux/releases/latest) follows a separate release cycle. For the server manager in this guide, use main or the updated [Homebrew preview](docs/macos.md).

### macOS

Already using `pimux-preview`? Run `brew update && brew upgrade 2-mo/pimux/pimux-preview` to stay on Homebrew. Check `type -a pimux` if an older command still opens.

Use an Apple silicon Mac with macOS 15+, Git and [Homebrew](https://brew.sh/). The installer opens Home in an interactive terminal.

```sh
curl -fsSL https://raw.githubusercontent.com/2-mo/pimux/main/install-macos.sh -o install-pimux.sh &&
  bash install-pimux.sh
```

### Linux

Use Git and Bash. The installer checks terminal dependencies and asks before changing apt packages.

```sh
curl -fsSL https://raw.githubusercontent.com/2-mo/pimux/main/install.sh -o install-pimux.sh &&
  bash install-pimux.sh --main
```

Open a new terminal or run `export PATH="$HOME/.local/bin:$PATH"`. See [installation, updates and removal](docs/install.md) for dependencies, shell changes and the stable channel.

## Get back to work

| On a Mac | On a Linux host |
| --- | --- |
| Open `pimux`. Choose this Mac, a favorite or **All servers**. | Run `pimux` to browse, or `pimux -n vision` to start a project. |
| Press `p` to pin an SSH alias or `a` to [add a server](docs/hosts.md). | Use `/` to find a pane, `d` to preview it and `Enter` to open it. |
| `Enter` connects. Use `/` to search, `→` to view panes and `g` for resources. | Press `Ctrl-a`, release it, then `g` for the local GPU dashboard. |
| `Enter` attaches. In a single-pane session, `v` opens a split beside the running task. | Click **detach** or press `Ctrl-a` then `d`. Run `pimux -n vision` to return. |

**Inside a PiMux workspace**, click **Split →** or **Split ↓** on the bottom bar to open a shell in the same directory. Click **Zoom** to work in one pane, then **Back** to restore the layout. These buttons require a PiMux-managed tmux 3.4+ server and mouse reporting. [Keyboard controls](docs/shortcuts.md) also work on tmux 3.2+. Stock remote tmux uses its own bindings, usually `Ctrl-b` then `d` to detach.

On Home, `●` marks connected servers and `▌` marks your selection. [Session cards](docs/hosts.md#identify-a-project-by-its-session-card) show the active program and working directory. Longer lists use one row per session.

`Esc` goes back a level. Press `b` to switch machines at Home or `G` to compare connected GPUs. `Tab` opens local sessions while Home keeps the SSH connections open.

Waiting for a server? Watch the [connection timeline](docs/networking.md#read-the-connection-timeline) or press `i` after login to see where the time went. Press `M` at Home to toggle motion. `pimux motion off` keeps text feedback and the timing details.

Use `pimux local` or `pimux hosts manage --home` on either platform. Set your default with `pimux home local`, `pimux home servers` or `pimux home auto`. Change language with `pimux language zh` or `pimux language en`.

Browsing server names stays local. Each connection uses system OpenSSH. A remote workspace needs Linux, Python 3.10+, tmux 3.2+ and a verified SSH host key. PiMux runs its helper in memory. Detaching keeps processes on the host. Closing a shared session ends its programs for all clients.

## Guides

- [Start your first session](docs/quickstart.md) and [learn the local tools](docs/guide.md)
- [Manage remote sessions](docs/hosts.md) and [diagnose ProxyJump, Tailscale and tunnels](docs/networking.md)
- [Run experiments across servers](docs/research.md) and [work with a coding agent](docs/agents.md)
- [Troubleshoot installation, lost connections and missing sessions](docs/troubleshooting.md)

[Changes](docs/CHANGELOG.md) · [Development](docs/development.md) · [Apache-2.0](LICENSE)
