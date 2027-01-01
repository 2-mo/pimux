# Using PiMux on a Mac

[简体中文](macos.zh-CN.md) · [Install on macOS](install.md#macos)

Open PiMux in your usual terminal. Your terminal app still controls tabs, fonts, shell and system shortcuts. The Mac preview targets Apple silicon and macOS 15+. Intel Macs have not been validated.

## From a new tab to your work

1. Run `pimux`. Home shows **This Mac**, **My servers** and **Manage servers**. Browse SSH aliases under **All servers**, pin the ones you use with `p` or [add an address](hosts.md#add-your-first-server) with `a`. Press `L` to switch language.
2. Press `Enter` on a machine. The header shows **SSH** and that server’s name. Press `/` to find a session, command or path. During search, press `Tab` to keep a match or `Esc` to restore your selection.
3. `Enter` attaches immediately. `→` lets you choose a pane first. `g` shows resources for this machine. In a single-pane session, use `v` or `-` right on the session row, then `Enter` to open the new split. Once inside, click a [PiMux split button](shortcuts.md) if shown. To leave programs running, click **detach** or use the displayed prefix then `d`.
4. In the picker, `Esc` goes back one level on every screen size. Press `b` for Home. Connect another host and press `G` to compare free memory. Use a second terminal tab for simultaneous input.

PiMux highlights the last successful host at startup and waits for you to connect. On a card, `●` means connected and `▌` marks your selection. Once connected, [use working directories to tell sessions apart](hosts.md#identify-a-project-by-its-session-card).

Press `i` to review [SSH jumps, Tailscale and forwards](networking.md). Press `s` on the connected server or session list to check another tmux socket.

## While connecting

The selected row stays in place. **Connecting to** includes any jump hosts and SSH authentication. Check the fingerprint with your administrator before accepting a new key. Animation pauses while OpenSSH needs an answer. **Reading sessions on** means SSH is connected and PiMux is waiting for the remote session list. Press `Ctrl-C` to cancel the connection.

If the wait lasts about 300 ms, a [connection timeline](networking.md#read-the-connection-timeline) opens below the server. The moving tip marks the current step. Press `i` after login or click **Timing** to review it. With motion off, `i` still shows the result.

The small mark by the title settles on its own. You can move, search or open a session immediately. Press `M` on Home or a server list to [change motion settings](troubleshooting.md#terminal-motion).

## Work on the Mac itself

Choose **This Mac** on Home, or press `Tab` outside search. Press `b` in the local manager to return Home. Existing SSH connections stay open while you work locally. Network changes can still interrupt them. Use `d` on an individual server to disconnect or `q` on Home to close the picker.

Run `pimux local` for a separate local manager or `pimux -n notes` to open a named local session. `pimux home local` starts locally by default. `pimux home auto` restores Home on Mac.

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
