# Install and update

[简体中文](install.zh-CN.md) · [First session](quickstart.md)

Install PiMux on the machine where you open your terminal. A Mac can manage Linux servers without installing PiMux on each one. To get PiMux's local theme, dashboards and key bindings inside a Linux shell, install it there too.

## Choose a channel

| Channel | Use it for | Update |
| --- | --- | --- |
| Current main | All features in this guide, on macOS or Linux | `pimux update` follows main |
| [Homebrew preview](macos.md#homebrew-preview) | A pinned Mac build managed by Homebrew | `brew upgrade 2-mo/pimux/pimux-preview` |
| [Linux release](https://github.com/2-mo/pimux/releases/latest) | The latest published stable archive | Run the release installer again |
| Reviewed checkout | A specific commit you control | Reinstall from the chosen checkout |

New features ship on main first. A release may have different commands, even if the version string looks familiar. Run `pimux doctor` to check the executable, installation channel and revision. Use one installation method per machine and one user account at a time.

## macOS

Already have `pimux-preview`? [Upgrade the formula](macos.md#homebrew-preview) to keep a single installation.

Use an Apple silicon Mac running macOS 15 or later with Git and [Homebrew](https://brew.sh/). Run as yourself in Terminal, iTerm2 or another terminal. These commands save the bootstrap script in the current directory. Use a fresh directory if a file called `install-pimux.sh` already exists. You can review the script before running the second command.

```sh
curl -fsSL https://raw.githubusercontent.com/2-mo/pimux/main/install-macos.sh -o install-pimux.sh &&
  bash install-pimux.sh
```

The script clones main, prints its commit and uses Homebrew to install Bash, tmux, ncurses, Python 3.14 and uv. It starts PiMux on interactive terminals. Set `PIMUX_NO_OPEN=1` before `bash install-pimux.sh` to skip launch. See [the Mac guide](macos.md) for shell, clipboard and package details.

## Linux

Use an ordinary account with Bash, Git and curl. To use the features on this site, include `--main`.

```sh
curl -fsSL https://raw.githubusercontent.com/2-mo/pimux/main/install.sh -o install-pimux.sh &&
  bash install-pimux.sh --main
```

For the stable archive, run `bash install-pimux.sh` without `--main`. It downloads the Linux archive and checks SHA-256 against the published checksums. This needs `tar` and `sha256sum`. Do not run the whole installer under `sudo`.

Ubuntu 24.04 with Bash 5.2 and tmux 3.4 is the reference environment. Use Python 3.10+, tmux 3.2+, `tmux-256color` terminfo, coreutils, grep, sed, util-linux, iproute2, OpenSSH client and curl. The Bash 4.2 startup guard alone does not establish full compatibility. On Debian and Ubuntu, the installer shows required apt changes and asks before running them. If you lack permission, give the printed package command to your administrator. On other distributions, provide the dependencies first.

## Check your installation

Open a new terminal after installing. In the current shell, use these commands for a script installation.

```sh
export PATH="$HOME/.local/bin:$PATH"
command -v pimux
pimux doctor
pimux
```

A fresh Mac opens Home with local sessions, favorite servers and the option to add a host. Linux opens the local session manager. Run `pimux home servers` or `pimux home local` to choose explicitly. `pimux home auto` restores platform defaults. `PIMUX_HOME_VIEW=local pimux` overrides the choice for one launch. Inside an existing PiMux workspace, the manager stays in that workspace.

If you see an unknown command after upgrading, run `type -a pimux`. The first entry wins. For a script installation, compare `"$HOME/.local/bin/pimux" doctor` with `pimux doctor`. If they differ, put the chosen directory first on PATH in your shell startup file. The script warns about a conflicting executable and leaves the other copy in place.

## Files and shell changes

- The script installs `~/.local/bin/pimux`, runtime files under `~/.local/share/pimux` and settings in `~/.config/pimux`. It uses uv for locked Python packages. Linux also installs Starship when needed. Mac can reuse an existing Starship.
- To maintain PATH yourself, use `PIMUX_SKIP_PATH=1 bash install-pimux.sh` on Mac or add `--main` on Linux. Otherwise the installer adds a command path entry to supported Bash and Zsh startup files. It backs up files it changes and preserves edited managed files during upgrades.
- The default local tmux socket is `pimux`. Your usual tmux sessions remain on their original socket. See [existing tmux sessions](guide.md#compatibility-and-existing-tmux-sessions).

## Upgrade safely

Run `pimux update` for an installation made with these scripts. On older builds without channel tracking, rerun your preferred installer to set the channel. For Homebrew, use the formula commands above. To install from a reviewed checkout with the prerequisites on PATH, run `bash scripts/setup-tmux.sh` in that checkout.

An update can replace a binary while the old tmux server still runs. PiMux leaves an incompatible running server alone. Finish important jobs before retiring it. Use `pimux reload` for compatible settings and create a new window for new shell integration. A reload does not restart your programs.

## Uninstall

Use `pimux uninstall` for a script installation or `brew uninstall 2-mo/pimux/pimux-preview` for the formula. The script removes the managed launcher. Settings, runtime files, backups, shell PATH entries and running sessions remain. Keep the launcher while you need PiMux shortcuts. Removing PiMux does not revoke any public key on a remote host. See [key setup and recovery](hosts.md#confirmed-public-key-setup).
