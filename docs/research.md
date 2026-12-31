# Running experiments across servers

[简体中文](research.zh-CN.md) · [Server controls](shortcuts.md)

Suppose you train on `gpu-lab`, evaluate on `compute-02` and read logs from a Mac. Both machines have a session called `vision`. Keep the host, account and session visible while deciding which program to touch.

## Keep the right targets on Home

Choose **All servers** and pin `gpu-lab` and `compute-02` with `p`. Check each destination with `i`. If `gateway` only handles SSH forwarding, leave it in the jump settings. To add a private target, press `a` and follow [the connection form](hosts.md#add-your-first-server). Use `Tab` to work on local notes, then `b` to return Home with both connections open.

## Pick a server for the next run

1. Connect to `gpu-lab`, press `b` to return Home and connect to `compute-02`. Use `G` to compare **only connected hosts**. A slow host can keep loading while you inspect the other one.
2. Each row shows available system RAM and the single GPU with the most free memory among readable cards. `#2  21.5 GiB` means GPU index 2 had about 21.5 GiB free at collection time. Narrow terminals prioritize GPU information. A dash means unavailable.
3. Select a row, press `g` for all visible cards and `r` for a fresh snapshot. Samples may be cached for 60 seconds. Readings cover the machine as reported by its tools. A scheduler, container limit or another user may restrict what your job can use.
4. Check the cluster's allocation rules before launching. PiMux does not reserve GPUs, submit jobs or move a running process. Use the scheduler's allocation and device mapping, especially inside a job.

## Keep training and logs separate

Pick a name you will recognize next week, such as `vision-ablation`. Use `n` to create it or `/` to find it. To follow a log beside the running job, click **Split →** in the PiMux bottom bar. The new shell opens in the same directory. You can also press `Ctrl-a` then `v` to split, or `Ctrl-a` then `c` for a separate window. A stock tmux server keeps its own bindings.

If your training script writes a log, follow the actual file in a separate pane. Substitute your own run directory.

```sh
tail -n 60 -f runs/ablation/train.log
```

Stop the log reader with `Ctrl-C` **in the log pane**. Keep checkpoints, settings, commit IDs, job IDs and metrics in durable project storage. A terminal's scrollback can be truncated.

## Find the right pane from another tab

Open another terminal and connect to the same host. Try `/vision tail` to find the log reader or `/vision python` for training. Press `Tab` to keep the match. Use `i` to check the user, selected pane and directory, then `Enter` to attach. Two clients can choose different windows independently. Two views of the same pane both send input to its program.

If PiMux is installed on the Linux host, a local terminal or an authorized coding agent on that host can inspect pane metadata without attaching.

```sh
pimux ls --json 'vision python'
```

Use [the agent guide](agents.md) for reading a specific pane and recording exit codes. Review paths, command output and logs before sharing them.

## Resume after sleep or a Wi-Fi change

1. Reopen `pimux`, select the same server and press `i`. Check the [first hop and tunnel requirements](networking.md). Restore any required editor or notebook tunnel separately.
2. Reconnect. Verify the login account and the socket with `i`. Try `s` on the server row to check the other socket. Use `r` and search for the session and directory.
3. Read the log timestamps, verify any scheduler job ID and inspect the latest checkpoint. Low GPU utilization can mean data loading. An idle shell can also mean the program exited.
4. If a command lost its acknowledgement, first check whether it already happened. Start a new run only after accounting for the previous one.

Detaching leaves a tmux session on the host. Rebooting the machine, losing the scheduler allocation or closing the session can still end the process. Resume training from your own saved state when necessary.
