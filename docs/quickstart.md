# Your first session

[简体中文](quickstart.zh-CN.md) · [Install PiMux](install.md)

Try this in a fresh terminal. You will leave a harmless clock running, detach and return to the same process. Pick a new session name if `first-run` already exists.

## Start on a Mac

Run `pimux`. Home opens with one row highlighted. Press `L` for Chinese or English. The arrows move the highlight. `Enter` opens the selected item.

| Where you want to work | What to do |
| --- | --- |
| This Mac | Press `Tab`. With no local sessions, press `Enter`, type a name and confirm. |
| An existing SSH alias | Open **All servers**, choose the alias and press `p` to pin it. `Enter` connects. |
| A new server | Press `a`, enter `user@host:port`, review and save with `Enter`. Select the saved server to connect. [Check the first fingerprint and optional jump host](hosts.md#add-your-first-server). |

Once connected, check the **SSH** header and server name. Press `n`, enter `first-run` and press `Enter` to create the session. Press `Enter` again to attach. To find an existing session, try `/` or press `s` to check the other tmux socket. The Linux server needs Python and tmux. PiMux itself can stay on your Mac.

The session list shows one server at a time. `→` opens just the selected session’s panes, `Esc` goes back one level and `b` returns Home. Press `:` or `Ctrl-P` to find actions such as `gpu` or `Tailscale`.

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

If the PiMux bottom bar shows **Split →**, click it to open a second shell. The clock keeps running on the left. Click the clock pane again. Use **detach** to leave both running.

From the keyboard press and release the tmux prefix, then press `d`. PiMux workspaces use `Ctrl-a`. Stock remote tmux normally uses `Ctrl-b`. The remote picker shows the selected session’s prefix when available.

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
