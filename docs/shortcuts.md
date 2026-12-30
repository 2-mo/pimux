# Keyboard shortcuts

[简体中文](shortcuts.zh-CN.md) · [First session](quickstart.md)

Check the current screen first. The letters below work outside text input. `Esc` cancels search or returns one level. In an attached shell, normal typing goes to the running program.

## Server list

Open with `pimux hosts manage`. Fresh Mac installations start here.

| Key | Action |
| --- | --- |
| `↑` `↓` or `k` `j` | Select a row. The mouse wheel scrolls. |
| `Home` `End` or `PgUp` `PgDn` | Jump to an end or move by a page. |
| `/` | Filter names, aliases, IDs or configured addresses. During search, `Tab` keeps the match and `Ctrl-U` clears the text. |
| `Enter` | Connect or return to sessions. On a connected empty host, prompt for a name. |
| `:` or `Ctrl-P` | Search actions in English or Chinese for the selected host, session or pane. |
| `p` | Pin or unpin this host on this computer. |
| `i` / `t` | Preview the configured route / time a direct TCP connection. |
| `g` / `G` | Check this host / compare connected hosts. |
| `s` / `d` | On a connected host, switch tmux sockets / disconnect and leave jobs running. |
| `r` | In the server list, reload SSH aliases and refresh the current connection. In a panel, refresh its contents. |
| `L` / `?` | Switch language / show keyboard help. |
| `Tab` / `q` | Close links and open local sessions / leave the picker. |
| `o` | Open local proxy settings on macOS. |

## Remote sessions and panes

| Key | Action |
| --- | --- |
| `/` | Find a session, window, command, directory or ID. Separate terms with spaces. `Tab` keeps the result for further actions. |
| `→` / `←` | Expand panes / collapse and return to hosts. |
| `Enter` | Attach to a session or pane, including from its resource view. |
| `g` / `r` | Open or leave resources / request a new snapshot. |
| `G` | Compare hosts. `g` opens the highlighted host's details. `Enter` selects its sessions. |
| `n` | Create a detached session. Press `Enter` again to attach. |
| `v` / `-` | On a pane, split left/right or top/bottom. |
| `x` | On a session, review the closure. `y` ends the whole session. `Esc` cancels. |

To detach after entering a remote session, use the **remote tmux prefix** then `d`. Stock tmux usually uses `Ctrl-b`. Use the prefix shown by the picker or check the remote configuration.

## Local manager

Run `pimux local` on either system. Linux opens here by default.

| Key | Action |
| --- | --- |
| `Tab` | Switch between the session list and tool menu. |
| `/` | Find an individual pane by project, program, path or ID. |
| `:` or `Ctrl-P` | Search actions. Also available in the local action menu. |
| `d` / `Ctrl-D` | Preview a window / preview a result while searching. |
| `n` / `p` | Create a session / pin or unpin one. |
| `Enter` / `x` | Open the selection / review what will close. |
| `b` / `g` / `f` | Remote servers / local GPU / disk usage. |
| `i` / `t` / `o` / `e` | Local IPs / ports / proxy / environment. |
| `?` / `q` | Help / return or quit. |

## Inside a local PiMux session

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
