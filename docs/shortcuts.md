# Keyboard shortcuts

[简体中文](shortcuts.zh-CN.md) · [First session](quickstart.md)

Check the current screen first. The letters below work outside text input. `Esc` cancels search or returns one level. In an attached shell, normal typing goes to the running program.

## Home and servers

On Mac, run `pimux`. On Linux, press `b` in the local manager. Use `pimux hosts manage` to start in the full list.

| Key | Action |
| --- | --- |
| `a` | Add a server. Paste `user@host:port`, press `Enter` to review and press it again to save. |
| `e` / `x` | Edit a disconnected manual entry / remove its local record after `y`. |
| `h` / `H` | Hide a disconnected entry / show hidden entries. Use `h` there to restore a server. |
| `M` | Toggle motion on Home and in server, session or pane lists. The preference is saved locally. |
| `Ctrl-C` | Cancel a pending SSH connection. Once attached, the remote program handles this key. |

## Choose a server

| Key | Action |
| --- | --- |
| `↑` `↓` or `k` `j` | Select a row. The mouse wheel scrolls. |
| `Home` `End` or `PgUp` `PgDn` | Jump to an end or move by a page. |
| `/` | Filter names, aliases, IDs or configured addresses. During search, `Tab` keeps the match and `Ctrl-U` clears the text. |
| `Enter` | Connect or return to sessions. An empty list offers **New session**. |
| `:` or `Ctrl-P` | Search actions in English or Chinese for the selected host, session or pane. |
| `p` | Pin or unpin this host on this computer. |
| `i` / `t` | Review connection timing and the SSH route / time a direct TCP connection. |
| `g` / `G` | Check this host / compare connected hosts. |
| `s` / `d` | On a connected host, switch tmux sockets / disconnect and leave jobs running. |
| `r` | In the server list, reload SSH aliases and refresh the current connection. In a panel, refresh its contents. |
| `L` / `?` | Switch language / show keyboard help. |
| `Tab` / `q` | From Home, open local sessions and keep SSH connected / quit at Home. |
| `o` | Open local proxy settings on macOS. |

## Remote sessions and panes

| Key | Action |
| --- | --- |
| `/` | Find a session, window, command, directory or ID. Separate terms with spaces. `Tab` keeps the result for further actions. |
| `→` / `←` | View one session’s panes / go back one level. |
| `Enter` | Attach to a session or pane, including from its resource view. |
| `g` / `r` | Open or leave resources / request a new snapshot. |
| `G` | Compare hosts. `g` opens the highlighted host's details. `Enter` selects its sessions. |
| `b` / `s` | Return Home to switch machines / check the other tmux socket. |
| `n` | Create a detached session. Press `Enter` again to attach. |
| `v` / `-` | Split beside / below. Use the session row if it has only one pane. Otherwise select a pane first. `Enter` attaches to the new pane. |
| `x` | On a session, review the closure. `y` ends the whole session. `Esc` cancels. |

To detach after entering a remote session, use the **remote tmux prefix** then `d`. Stock tmux usually uses `Ctrl-b`. Use the prefix shown by the picker or check the remote configuration.

## Local manager

Run `pimux local` on either system. Linux opens here by default.

| Key | Action |
| --- | --- |
| `Tab` | Switch between the session list and tool menu. |
| `M` | Toggle terminal motion. Home shares this preference. |
| `/` | Find an individual pane by project, program, path or ID. |
| `:` or `Ctrl-P` | Search actions. Also available in the local action menu. |
| `d` / `Ctrl-D` | Preview a window / preview a result while searching. |
| `n` / `p` | Create a session / pin or unpin one. |
| `Enter` / `x` | Open the selection / review what will close. |
| `b` / `g` / `f` | Home and servers / local GPU / disk usage. |
| `i` / `t` / `o` / `e` | Local IPs / ports / proxy / environment. |
| `?` / `q` | Help / return or quit. |

## Inside a PiMux session

On a PiMux-managed tmux 3.4+ server with mouse reporting, click the bottom row once to split, zoom, list sessions or detach. The same controls work over SSH. If you see stock tmux, use the server’s own bindings.

**Can see the buttons but clicks do nothing?** In Apple Terminal, check [View → Allow Mouse Reporting](https://support.apple.com/guide/terminal/trmlc69728a5/mac) in that window. If a menu is still open, press `Esc` first. You can always use the keyboard in a PiMux session.

Press and release `Ctrl-a`, then press one action key. Repeat the prefix for each action.

| After the prefix | Action |
| --- | --- |
| `h` / `/` | Action menu / keyboard help |
| `s` / `w` | Sessions / windows |
| `c` / `,` | New window / rename window |
| `n` / `p` / `l` | Next / previous / last window |
| `v` / `-` | Split left/right or top/bottom |
| Arrows / `z` | Move between panes / zoom or restore |
| `g` | Local GPU dashboard |
| `y` / `]` | Copy directory / paste tmux buffer |
| `d` | Detach and keep tasks running |
| `x` | Confirm closing the pane and its program |

See [local tools](guide.md) for layouts, previews, environment settings, copy mode and GPU details.
