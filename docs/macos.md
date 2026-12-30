# Using PiMux on a Mac

[简体中文](macos.zh-CN.md) · [Install on macOS](install.md#macos)

Use your usual terminal. PiMux opens the server list first on a fresh Mac. Your shell, terminal tabs, fonts and system shortcuts stay under the terminal application's control. The Mac preview targets Apple silicon and macOS 15+. Intel Macs have not been validated.

## From a new tab to your work

1. Run `pimux`. Type `/` and part of a server name. If the list is empty, [add an SSH alias](hosts.md#add-your-first-server). Press `Tab` to keep the match before using a letter shortcut, or `Esc` to restore your earlier selection.
2. Select a server and press `Enter`. After connection, search by session name, project path or foreground command. `→` shows individual panes. On a small screen, `←` steps back to the server list.
3. With a session selected, `g` shows resources. `Enter` opens that session directly from the resource view. While attached, use the remote tmux prefix, commonly `Ctrl-b` then `d` to detach.
4. To compare two machines, return to the server list with `←`, connect another host, then press `G`. Use separate tabs for simultaneous sessions.

The last successfully connected host is highlighted on your next launch. Reconnecting is explicit. Use `p` to pin frequent hosts and `i` to review [SSH jumps, Tailscale and forwards](networking.md). A missing session often lives on a different tmux socket. Try `s` on the connected server row.

## Work on the Mac itself

Press `Tab` in the server picker to close its links and open the local manager. Or run `pimux local` in another tab. Use `pimux -n notes` for a named local session. `pimux home local` makes local sessions the default. `pimux home auto` restores the Mac server picker.

- Keep using `⌘T` and `⌘V` in terminals that bind them to a new tab and paste. Inside a local PiMux window, press and release `Ctrl-a`, then `y` to copy the directory. `pimux doctor --clipboard` helps verify OSC 52 support. Use `Ctrl-a` then `]` to paste the tmux buffer.
- `pimux gpu` shows local Apple GPU information when available. Utilization depends on the driver. To see a Linux GPU, use `g` on that host.
- `o` opens the Mac's local proxy settings from the server picker. A server process inherits its own environment. Configure any remote proxy there.

## Homebrew preview

Choose this package if you prefer a revision pinned in the project tap over tracking main. The formula installs its own Python environment and uses Homebrew's Bash, tmux, ncurses and Python 3.14. It leaves shell startup files alone. Review [the formula](../Formula/pimux-preview.rb) before trusting this third-party tap.

```sh
brew tap 2-mo/pimux https://github.com/2-mo/pimux
brew trust --formula 2-mo/pimux/pimux-preview
brew install 2-mo/pimux/pimux-preview
pimux
```

Already installed? Run `brew update` and `brew upgrade 2-mo/pimux/pimux-preview`. Old beta.2 revisions only offered remote snapshots. Check `command -v pimux` and `pimux doctor` after upgrading. Use `brew uninstall 2-mo/pimux/pimux-preview` for removal. See [package lifecycle](../packaging/homebrew/README.md).

If an older launcher still opens, run `type -a pimux`. Compare `"$(brew --prefix 2-mo/pimux/pimux-preview)/bin/pimux" doctor` with `pimux doctor`. Put the preferred installation first on PATH before changing or removing either copy.

## Bring your own runtime

To install from a reviewed checkout, provide Bash 5.1+, tmux 3.2+, Python 3.10+, curl, system OpenSSH, ssh-keygen, infocmp and `tmux-256color` terminfo. Set `PIMUX_BASH` to the absolute path of modern Bash, put tmux on PATH and run `bash scripts/setup-tmux.sh`. The setup script can fetch uv locally. It records Bash in `~/.config/pimux/shell.conf` and preserves existing runtime selections. The system Bash 3.2 can start the bootstrap.

Developers can build a separate pinned runtime with Xcode command-line tools. Use a new, permanent directory with no spaces or commas. Replace the sample path if needed.

```sh
python3 scripts/build-macos-runtime.py "$HOME/.local/share/pimux-build"
export PIMUX_BASH="$HOME/.local/share/pimux-build/prefix/bin/bash"
export PATH="$HOME/.local/share/pimux-build/prefix/bin:$PATH"
bash scripts/setup-tmux.sh
```

Keep that directory while the installation uses it. For a regular installation use the [Mac bootstrap](install.md#macos) or the formula above.
