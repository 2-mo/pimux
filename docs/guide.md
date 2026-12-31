# Local workspace and tools

[简体中文](guide.zh-CN.md) · [Install and update](install.md) · [Remote servers](hosts.md)

Run `pimux local` to open the local manager. This is the default on Linux. On Mac, press `Tab` in the server picker to get here. The tools below inspect the machine running PiMux. Linux-specific readings depend on local tools, drivers and permissions.

## Your workspace

- **Ready-made styling.** Linux enables the tmux theme and Starship prompt together. Mac uses Starship when available. The prompt shows the current directory, Git branch, Python environment, time and slow command duration.
- **Independent window selection.** Two terminals can view different windows in the same session while sharing the running programs.
- **Search, then jump.** Window entries show the active pane’s foreground program. Open the manager, press `/`, and type a session name, window name, program or directory. Matches update as you type. Arrows select, Enter opens, Backspace edits, and Esc clears the search. Search ignores case. Separate literal terms with spaces. Press `Ctrl-D` to preview a match before opening it.
- **Pinned sessions.** Press `p` on a manager entry, or pin the current session from `Ctrl-a h`. Pinned sessions stay at the top with a `*`; the same action unpins them. Preferences survive reconnects and recreating a session with the same name.
- **Mouse support.** Click manager entries to open them, click the left arrow to expand or collapse, and use the wheel to scroll the manager or GPU details. Mouse support is enabled automatically.
- **GPU activity at a glance.** Bold circles show approximate utilization, with four GPUs per group. Press `Ctrl-a g` for the built-in GPU dashboard: compact cards, utilization trends, memory bars and optional process details.
- **English and Chinese.** Open `Ctrl-a h`, choose `Language / 语言`, then select a language. The preference is saved automatically.
- **An isolated tmux server.** Fresh installations use their own `pimux` socket. Your normal tmux configuration is preserved. Shell startup files receive only a command-path entry. Styled shells load your existing Bash setup, then apply PiMux's prompt inside the workspace.

PiMux is a workspace inside your existing terminal or SSH connection; it is not a terminal emulator. It runs ordinary shell commands and keeps tasks alive when you detach. Closing a shared window or session ends its tasks for every connected terminal; the manager asks before doing so. Server reboots do not preserve running processes.

## Everyday commands

Press `Tab` in the local manager to swap the session list for the menu. All widths show one list at a time. Use arrows to select or expand, `Enter` to open and `Tab` to return to sessions. The menu and `Ctrl-a h` group tools into **Workspace, Resources, Network and Settings**. Press `:` or `Ctrl-P` to search actions, or use `e`, `o`, `g`, `f`, `t`, `i` and `?` directly.

```bash
pimux local           # Session manager; never creates a session implicitly
pimux -n work         # Create or enter a named session
pimux hosts manage    # Open the interactive remote server manager
pimux ls              # List sessions, windows and directories
pimux ls project      # Filter the listing
pimux gpu             # Live GPU details
pimux disk            # Capacity per filesystem; folder sizes on request
pimux ports           # Listeners, processes and directories; optionally add a port
pimux env             # Environment defaults, including the proxy shortcut
pimux proxy           # Open proxy settings directly
pimux help            # Searchable help
pimux motion          # Show motion settings. Choose auto, off or on.
pimux doctor          # Version, tmux, color and clipboard diagnostics
pimux reload          # Reload without restarting tasks
pimux update          # Follow the current installation channel
pimux --version
```

`pimux help` or `Ctrl-a /` opens searchable help from the actual bindings. Help, paths and detail views use the same bottom action bar; `q` / Esc returns.

### Split without opening a menu

On a PiMux-managed tmux 3.4+ server, click **Split →** or **Split ↓** in the bottom row. A new shell opens beside or below the active pane in the same directory. **Zoom** fills the window with that pane. **Back** restores the layout. **List** opens sessions, **More** opens the full menu and **detach** leaves your programs running.

At 80 columns the first status row shows **SSH** or **Local**, the machine’s short hostname, session and window. PiMux uses the session’s `SSH_CONNECTION` marker to identify an SSH login. The hostname can differ from the SSH alias you chose. At 100 columns the bottom row adds **New** and **GPU**. Narrower terminals keep the split actions and shorten the path. Copy mode has its own controls.

For the keyboard, press and release `Ctrl-a`, then press the action key. The orange badge means PiMux is waiting for that key. `Esc` cancels. Use this path on tmux 3.2–3.3, with `--system`, or when the terminal does not forward mouse clicks. `Ctrl-a h` opens the full menu with the first action selected.

| Key | Action |
|---|---|
| `h` | Action menu |
| `s` / `w` | Session manager / current session's windows |
| `g` | GPU details; `q` or Esc returns |
| `c` / `,` | New window / rename window |
| `1`–`9` / `0` | Select a numbered window |
| `p` / `n` / `l` | Previous / next / last window |
| `L` | Previous session |
| `v` / `-` | Split left/right / top/bottom |
| Arrow keys | Select a pane |
| `z` | Zoom or restore the pane |
| `x` | Close the selected pane and its programs, after confirmation |
| `[` / `]` | Copy mode / paste tmux's buffer |
| `P` / `y` | Full directory path / copy current path |
| `/` | Keyboard help |
| `r` / `d` | Reload / detach and leave tasks running |

You can split any selected pane again. For a top pane above two lower panes, press `Ctrl-a`, then `-`; select the lower pane, then press `Ctrl-a`, then `v`. Press and release the prefix for every split. Both ASCII `|` and fullwidth `｜` also split left/right; they are different from a backslash `\`.

In the manager, `n` creates a session with the current directory name prefilled: Enter accepts, or edit the name or clear it to cancel. The action bar names the session, window or pane that `x` will close after confirmation; `q` returns. Closing the last pane also closes its window. `Ctrl-a d` detaches while keeping tasks running. The GPU popup refreshes every second. Click a card or use the arrows to select a GPU; the wheel moves between rows, and Page Up/Down changes pages. Press `d` for memory capacity, temperature, power and compute processes. Expanded details retain full process paths and show launch commands and working directories when visible to your Linux user. Long lines wrap, and the wheel or Page Up/Down scrolls through all details; arrows still select GPUs. Press `r` to refresh or `q` / Esc to return. Both popups belong to the current client and do not replace another terminal's application pane.

A **bold, inverted window number** means a PiMux Bash foreground command returned a nonzero exit code. The next successful command in that pane clears its report; another split pane's failure keeps the window highlighted. Ctrl-C counts as cancellation. The indicator follows Bash's command and pipeline status, without interpreting log text. Select a window and press `d` in the manager to see its panes and last exit codes.

After upgrading, open a new window with `Ctrl-a c` to enable reporting in a new shell. Existing programs keep running.

## Find and arrange panes

Press `/` in the manager to list individual panes across projects, including panes that are not focused. Search by session, window, foreground program name or directory, and press Enter or click a result to jump directly to that pane. A label such as `2.1:train` means window 2, pane 1. Left/Right moves the search cursor, Home/End jumps to either end, Backspace/Delete edits at the cursor, and Ctrl-U clears the query. Esc clears the search. Returning from another tool preserves the selected pane and query.

Choose **Workspace → Arrange panes** from the local manager’s `Tab` menu or `Ctrl-a h`. The local manager targets your selected window or search result. The action menu targets the current pane. Equal columns, equal rows, tiling and swapping panes are available in one place. Choose **Adjust size**, then hold the arrows to resize continuously; Enter or Esc finishes resizing. Tab changes the target pane, and q returns. Layout changes apply to everyone viewing that window; running programs keep their processes. Pane focus follows tmux's shared window behavior.

A full-screen program that crashes can leave mouse reporting on, so moving or scrolling the mouse types sequences such as `35;40;61M` at the prompt. PiMux shells turn mouse reporting off at every prompt, keeping the last exit status. For a shell started before this was installed, or one still stuck on the alternate screen, choose **Workspace → Reset mouse / screen modes** in `Ctrl-a h`. It applies only at a shell prompt: it restores the normal screen and cursor, and presses Ctrl-C to clear the typed sequences. A running program keeps its own modes.

## IP addresses and subnet routes

Choose **IP** in the main interface, press `i`, or use `pimux ip`. The page shows each interface's IPv4/IPv6 addresses and CIDR subnets, plus default and subnet routes with their device, gateway and routing table. Multiple addresses on one interface and policy routing tables remain distinct.

When available, [Tailscale's local status](https://tailscale.com/docs/reference/tailscale-cli#status) adds this device's addresses and MagicDNS name, including userspace mode. The page does not require Tailscale to be installed. Press `a` to toggle loopback, container and link-local interfaces, `/` to filter, and the wheel or PgUp/PgDn to scroll.

Select an address with ↑/↓ or a click, then press `y` (or Enter) to copy the IP without its prefix; `Y` copies its subnet as CIDR. IPv6 link-local copies retain `%interface`. Gateways, route CIDRs and MagicDNS names are selectable too. Inside tmux, the value goes to the tmux buffer and only the requesting terminal's clipboard; terminal support for OSC 52 is required for local clipboard transfer. `Ctrl-a ]` can paste the tmux buffer.

Local information refreshes every three seconds. `pimux ip --all --once` prints all interfaces.

Press `p` to request the public egress IP from [ipify](https://www.ipify.org/), with a three-second request limit. This query bypasses HTTP/SOCKS proxies and follows the current system route. Opening the page or refreshing local information does not query that service. The terminal's proxy state or saved PiMux preference is labelled separately.

## Disk usage

Choose **Resources → Disk usage** in the main interface or `Ctrl-a h`, press `f` on the home screen, or run `pimux disk`. Each filesystem shows its type, size, used and free space, a usage bar and inode usage; 90% or more of either turns orange, and `●` marks the filesystem of the current directory. Sizes round up like `df -h`. Boot partitions, tmpfs and per-container mounts are hidden; `a` or `pimux disk --all` shows them. Each mount is read in its own short-lived process with a two-second limit, so a stalled network mount shows **no response** instead of freezing the page.

Press Enter for folder sizes of the selected filesystem, or `.` for the current directory. Sizes come from `du`, staying on that filesystem; entries appear largest first as `du` finishes them, and Esc stops a scan. Enter opens a subfolder, Backspace goes to the parent, and `r` scans again; finished results are reused while the page stays open. Large data disks can take minutes, so nothing is scanned until you ask. `pimux disk DIR --once` prints one directory's sizes for scripts.

## Ports and window previews

Choose **Ports** in the main `pimux` interface to inspect local TCP listeners, owning processes, commands and working directories. The optional `pimux ports` shortcut and **Listening ports** in `Ctrl-a h` remain available. Press `/` to filter by port, process or directory; Enter finishes typing and Esc clears the search. Use `pimux ports 8888` for an exact port lookup. Visibility follows system permissions. These are server listeners, not a service health check or your local forwarded addresses.

Window rows in the manager also show `exit N` for exited panes retained by tmux, `idle 3h` / `idle 16d` when a window has printed nothing for an hour or more, and `⚠ mouse on` for a shell prompt still receiving mouse reports. Collapsed sessions show how many of their panes have exited.

In the manager, select a window and press `d` to preview each pane's idle/alive state, working directory and last 60 lines of output. Selecting a session previews its current window. Exit codes are available for exited panes retained by tmux. Previews refresh every three seconds; scroll with the wheel or arrows, and use `q` / Esc to return to the same manager selection. Inspection does not change another client's selected window or send keys to applications.

Previews follow the foreground program's working directory reported by tmux. Tabs, line breaks and trailing spaces in pane metadata do not split records or hide exit status. The manager displays control characters as spaces so window lists and searches keep targeting the same IDs.

## Environment defaults

Choose **Env** in the main `pimux` interface, use the optional `pimux env` shortcut, or choose **Environment** from `Ctrl-a h`. The list distinguishes saved defaults, disabled entries and inherited values; Network proxy stays at the top as a shortcut. Press `/` to search names, Enter to view/edit, `n` to add, Space to enable/disable and `i` to restore inheritance. While editing, Enter saves, Esc cancels and F2 reveals or masks the value.

Settings are **PiMux-wide defaults**. New PiMux windows apply them automatically, and integrated Bash shells apply changes at the next prompt. Commands such as `pimux env set/on/off/reset` apply immediately to subsequent commands in an integrated shell. Older windows need a new shell: return and press `Ctrl-a c`; the panel explains when this is needed. Running programs retain their original environment.

```bash
pimux env set HF_HOME /data/models    # Save and export a literal value
pimux env off HF_HOME                # Unset it, keeping the saved value
pimux env on HF_HOME                 # Re-enable the saved value
pimux env reset HF_HOME              # Restore each shell's inherited value/export state
pimux env show HF                    # Print matching variables with sensitive values masked
```

Values are literal text, may be empty, and never evaluate shell expressions such as `$()` or `$VAR`. Unchanged defaults do not repeatedly overwrite manual exports. Variables maintained by the shell, tmux or environment tools, such as PATH and HOME, are visible but read only. Proxy addresses use the dedicated proxy entry; `no_proxy` / `NO_PROXY` may be set separately here. Settings live in `~/.config/pimux/environment.json` with owner-only access. Token/password variables are masked by default.

A menu-opened page reads inherited values from the foreground process's startup environment. A direct command can also inspect the environment it received. Saved defaults are distinguished from running-program values.

## Network proxy

The small cyan `⛓︎` before the GPU circles appears when a proxy is detected in the active pane. PiMux uses the shell's report first. In older panes without a report, it reads the foreground process's startup environment on the five-second status refresh. With no proxy or unreadable process information, the icon stays hidden without reserving space. This indicates environment settings, not a connectivity test.

Choose **Proxy** in the main `pimux` interface, use the optional `pimux proxy` shortcut, or choose **Network proxy** from `Ctrl-a h`. The panel separates PiMux preferences, the current terminal's reported proxy state and the saved address. Select with arrows and Enter, or click an action. Disabling keeps the address; using the startup environment restores each shell's original settings.

Press `e` to edit inline. A short address such as `127.0.0.1:7890` is accepted. Enter saves and enables it, Esc cancels, and Ctrl-u clears the field. Invalid addresses show an inline error. Authentication is masked in both display and editing. For older panes, the panel labels detected settings as coming from the foreground process. A saved preference alone never marks a terminal as active. Process inspection sees the startup environment; later manual changes inside an older shell become visible when it starts a new foreground command, or after opening an integrated PiMux window.

```bash
pimux proxy                            # Open the settings panel
pimux proxy show                       # Print preferences and inherited environment
pimux proxy set http://127.0.0.1:7890    # Replace with your proxy address; enables it
pimux proxy off                        # Disable
pimux proxy on                         # Re-enable the saved address
pimux proxy reset                      # Restore the shell's startup environment
```

In an integrated PiMux Bash shell, these commands apply to subsequent commands immediately. Changes made from the menu or another terminal apply at the next prompt; press Enter if the shell is already waiting at a prompt. New PiMux windows apply the preference automatically. Running programs keep their existing environment.

Preferences affect the standard HTTP/HTTPS/ALL proxy environment variables in PiMux Bash shells. Enabling a proxy appends `localhost,127.0.0.1,::1` to the current `no_proxy` / `NO_PROXY` entries so local services bypass it; bypass rules are otherwise left unchanged. System proxy settings and external terminals are not rewritten. HTTP, HTTPS and SOCKS URLs are accepted; support depends on the command using the proxy. Status output masks authentication information, and the preference file is readable/writable only by its owner.

## GPU circles

`○ ◔ ◑ ◕  ● ○ ◑ ●`

From left to right, circles follow the machine's physical GPU order in `nvidia-smi`. They represent whole-GPU activity, not just your processes. The five fill levels represent utilization below 10%, 10–34%, 35–64%, 65–89%, and 90–100%.

- Gray: low activity and less than 256 MiB of used memory — approximately idle.
- Cyan: computation is active.
- Orange: memory is occupied but computation is low, or a query is unavailable (`?`). Waiting for data can also cause low utilization; this is not a process-health diagnosis.

The status bar refreshes on a five-second timer; window changes and other redraws may update it sooner. Without `nvidia-smi`, the circles disappear automatically. The bundled dashboard reads structured telemetry from the NVIDIA driver through `nvidia-smi`; it does not need RIPO or an installed `pi` command. Process visibility still follows driver permissions.

## Compatibility and existing tmux sessions

See [installation requirements](install.md) and [the macOS guide](macos.md). On Windows, use a terminal connected to Linux over SSH. Native Windows is unsupported.

The tmux 3.2 minimum comes from popups, status formats and client-targeted clipboard support. Prefer your distribution's matching tmux/ncurses packages: Ubuntu 22.04's tmux 3.2a with ncurses 6.3 passed the focused terminal checks. Old tmux source builds linked to newer ncurses can crash during clipboard copying; this [upstream issue](https://github.com/tmux/tmux/issues/3699) was addressed in tmux 3.4. A version check cannot certify a custom build's library combination. Use a distribution fix or rebuild with the upstream compatibility fix; PiMux does not redirect clipboard output to another client as a workaround.

For an existing system tmux session, `pimux --system ls` lists it and `pimux --system -n NAME` enters it. Detach first when switching between tmux servers. Inside an existing PiMux workspace, the plain `pimux` command automatically uses its server. Reloads update PiMux sessions; ordinary sessions keep their settings and key actions.

An optional `~/.config/pimux/runtime.conf` can select an already-installed tmux binary and a different socket. Its three lines are the primary binary's absolute path, the primary socket name, and the system binary's absolute path. This is only needed for an existing parallel tmux installation; fresh installs need no runtime file.

Choose **Copy current directory path** in `Ctrl-a h`, or press `Ctrl-a y`. The path goes into the tmux buffer and is sent only to the requesting terminal's clipboard. Clipboard transfer uses OSC 52 and depends on the outer terminal; `Ctrl-a ]` can always paste the tmux buffer. Use `pimux doctor --clipboard`, then paste into a local editor to verify. In VS Code, the terminal's normal right-click menu remains available; PiMux's menu is on `Ctrl-a h`.
