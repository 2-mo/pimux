# Your first session

[简体中文](quickstart.zh-CN.md) · [Install PiMux](install.md)

Try this in a fresh terminal. You will leave a harmless clock running, detach and return to the same process. Pick a new session name if `first-run` already exists.

## Start on a Mac

1. Run `pimux`. The list comes from your SSH configuration and any saved PiMux hosts. Press `L` for the other language or `Tab` to work locally.
2. Press `/` and type an SSH alias. `Enter` connects to that host, after the usual SSH checks. To see how a host is reached before connecting, select it with the arrows and press `i`.
3. After connection, press `n`, type `first-run` and press `Enter`. Press `Enter` again to attach. If your existing sessions are missing, return to the server row with `←` and press `s` to check the native tmux socket.
4. For the next step, use the shell inside that session. The remote machine needs Python and tmux. It does not need a PiMux installation.

Forgot a shortcut? Press `:` or `Ctrl-P` on a host or session to search actions. Try `gpu` or `Tailscale`.

No aliases yet? Follow [Add your first server](hosts.md#add-your-first-server). For a local trial on your Mac, use `pimux local`, press `n` and choose a session name.

## Start on Linux

Run this on the Linux host where the process should live.

```sh
pimux -n first-run
```

This creates the session if necessary and attaches. Plain `pimux` opens the manager. Inside an existing PiMux workspace, the manager opens in a popup.

## Leave a process running

Run this inside your new session.

```sh
while true; do date; sleep 5; done
```

Press and release the tmux prefix, then press `d`. PiMux-managed local workspaces use `Ctrl-a`. Stock remote tmux uses `Ctrl-b`. The remote picker displays the selected session's prefix when available. A customized tmux configuration may change the detach key.

## Return and stop the clock

On the Mac server screen, select `first-run` and press `Enter`. On Linux, run `pimux -n first-run` again. The timestamps show what happened while you were away. Press `Ctrl-C` inside that pane to stop the clock. Use `exit` when the shell is no longer needed.

Detach keeps processes alive on that machine. A reboot, scheduler time limit or session close can still stop them. Save checkpoints separately.

## Make the next launch yours

```sh
pimux home servers
pimux language en
pimux theme auto
```

Choose `local` or `auto` for the home screen, `zh` for Chinese, or `light` and `dark` for explicit contrast. Use [the shortcut guide](shortcuts.md) to see which keys belong to which screen.
