# Remote servers and sessions

[简体中文](hosts.zh-CN.md) · [Network paths](networking.md) · [Shortcuts](shortcuts.md)

On Mac, run `pimux` and choose this Mac or a favorite server. On Linux, press `b` in the local manager to open Home. On either platform, `pimux hosts manage --home` opens Home and `pimux hosts manage` opens the full server list.

## Add your first server

### Use an existing SSH alias

Choose **All servers**. Entries labeled **SSH config** come from local OpenSSH and VS Code settings. They may be compute nodes, gateways or aliases you no longer use. Discovery reads files locally. It does not log in, scan subnets or query remote machines.

- Press `/` to search, then `Tab` to keep the match. Press `i` to review the account, destination and jump hosts. `Esc` returns to the list.
- Press `p` on the machines where you work. If a gateway only forwards traffic, pin the destination behind it.
- Hide an unused entry with `h`. Press `H` for hidden servers and `h` on a row to restore it. Disconnect an active entry with `d` first. These preferences affect only PiMux on this computer.
- After editing your SSH settings, press `r` to reload in the background. Existing connections stay bound to their verified destinations. If an address changed, disconnect with `d` before reloading and checking the new route.

### Start with an address

1. On Home, press `a` or choose **Add server**. Paste `researcher@gpu.example.com:2222`. An IP, a Tailscale name or `user@[IPv6]:port` works too.
2. Press `Enter` to review the address, user and port. The defaults are your local username and port 22. Use `↑↓` or `Tab` to edit the fields or give the machine a memorable display name.
3. For an internal machine, expand **Jump host and key**. Choose a detected SSH alias or enter `login@gateway.example.com:2222`. For a destination key, enter a file path such as `~/.ssh/id_ed25519`. Never paste a password or private key into this form.
4. Press `Enter` on **Save server**. Saving writes only the local inventory, normally `~/.config/pimux/hosts.json`. It leaves `~/.ssh/config` untouched and opens no connection. `Esc` cancels.
5. Check the highlighted server on Home and press `Enter` to connect. For a new manual destination, compare the SHA256 fingerprint shown by OpenSSH with the administrator over a separate channel. Type `yes` only on a match, or `no` to cancel. New confirmations go to `~/.config/pimux/known_hosts`. A changed key blocks login. [Read about OpenSSH host verification](https://man.openbsd.org/ssh_config.5#StrictHostKeyChecking).

After disconnecting a manual entry, press `e` to edit or `x` then `y` to remove its local record. This leaves running programs, trusted host keys and public key authorizations in place. Existing SSH aliases and gateways selected from SSH config retain strict verification. For longer chains, see [jump hosts](networking.md#connect-through-a-jump-host).

### What appears on Home

Pins, open connections and the last successful server come first. PiMux fills the remaining places from the saved inventory, usually showing one to three servers. Deliberate pins and active connections always remain available. At launch, PiMux highlights the previous selection and waits for `Enter`. A bar `▌` and a highlighted row mark your selection. A star `★` marks a pin and a dot `●` marks an open connection.

At 80×24, Home shows one to three favorites as stacked cards. The second line shows where an entry came from, such as **SSH config** or **Manual**. Connected cards also show the account and session count. `○ Not connected` means this picker has no connection to that host. The server may still be online. Moving the cursor starts no SSH connections or latency checks.

## Find a running experiment

A remote Linux account needs Python 3.10+ and a stable `/etc/machine-id`. Session work also requires tmux 3.2+ and permission to allocate a PTY. For resources alone, tmux is optional.

1. Check `SSH / server name` at the top. The list contains that machine’s sessions. `Enter` opens one directly. `→` shows only that session’s panes. The first time you open it, the list selects the active pane. Go back with `←` and reopen it to resume at the same pane if it still exists.
2. Use `/` and words such as `vision tail` to match a session, window, command or path. Each word must match the session or the same pane’s metadata. No terminal output is searched. `Tab` selects a match without attaching. `Esc` restores the original selection.
3. Press `g` for memory and GPUs. Check the session, pane and program at the top, then press `Enter` to attach. Press `g` again to return. `G` compares connected hosts.
4. While attached, use the remote tmux prefix, then `d` to detach. The prefix is usually `Ctrl-b` on stock tmux or `Ctrl-a` in a PiMux workspace. The picker shows the prefix when available.
5. In the picker, `←` or `Esc` goes back one level. Press `b` to switch machines at Home. `Tab` opens local sessions and `b` returns Home with SSH connections intact. Press `d` on a server to disconnect it. Press `q` on Home to exit and close this picker’s connections.

Press `:` or `Ctrl-P` to search actions such as `gpu`, `jump` or `跳板`.

To check a slow login, press `i` on the selected server or session. The [connection timeline](networking.md#read-the-connection-timeline) includes the first list. Return with `i` or `Esc`. Press `b` to switch servers without repeating login. Later list refreshes use a read-only channel on the same connection.

### Identify a project by its session card

When two sessions both show `python`, check the working directory on the second line. It shows the program and path from the active pane. Long paths keep the project name at the end. Press `Enter` or click the name or path to attach. Click `▸` on the left or press `→` to choose a pane first. Clicks require terminal mouse reporting.

At 80×24, up to five sessions appear as cards. PiMux switches to single rows for longer lists, smaller windows and search. Resizing keeps the same session selected. Press `i` for details.

### Can't see your sessions?

Press `s` in the session list or on the connected server row. A standard SSH profile starts on `pimux`. Plain `tmux` normally uses `default`. Switching checks the other socket without creating a session, changing SSH settings or starting a new server. Disconnecting resets the selection. Check host, user and socket before creating another session with the same name.

### Create, split and close

On a connected host, press `n`, enter a name and press `Enter`. The new session is ready in the background. Press `Enter` again to attach. On the first creation after a reboot, the standard `pimux` socket uses the account’s installed PiMux theme and language if available. A custom runtime, a running stock server and the `default` socket keep their own configuration.

- **From the picker** click **Split →** or **Split ↓**, or press `v` or `-`. With just one pane, you can do this directly on the session row. With several, use `→` and select a pane first. PiMux highlights the new pane. Press `Enter` to enter it.
- **While attached** click a split button to start working immediately in the same directory. This requires a PiMux-managed tmux 3.4+ server and mouse reporting. In a PiMux workspace you can also press `Ctrl-a` then `v` or `-`. A stock server keeps its own bindings.
- **To leave a job running** use **detach** or the server’s prefix followed by `d`. Layout changes are shared with other people viewing the same window.

To close a session, select the session row, press `x` and check the host, socket, name and ID before pressing `y`. This ends the programs for everyone sharing it. `Esc` cancels.

### Multiple terminals and slow networks

When you create or close a session or split a pane in the picker, the same SSH request returns the updated list. If it takes more than 200 ms, the heading shows the action and host while your selection stays visible. If the connection drops, check the list before trying again. PiMux never repeats the edit automatically.

Two tabs can select different windows in the same session. Extra attachments use a grouped tmux view. They share the underlying programs, window layouts and active pane in each window. Avoid typing into the same pane from two terminals.

Each open host has a private authenticated SSH connection for this dashboard. While the picker is active, the selected host's session list refreshes about every five seconds and other connected hosts about every 30 seconds. `r` asks for a fresh view. Resource snapshots can be reused for 60 seconds. `g` on a disconnected host explicitly requests a one-time snapshot. Returning to the list keeps the context.

The comparison hides readings after 60 seconds. Press `r` for a fresh snapshot. Leaving this page open does not continuously query the GPUs.

### After a network interruption

A live workspace uses [SSH keepalives](https://man.openbsd.org/ssh_config.5#ServerAliveInterval) with a five-second interval and a limit of three unanswered probes. A brief pause can clear on the existing connection. Changing networks can still break a TCP connection.

If disconnected, press `Enter` on the host to reconnect. In the same picker, PiMux can highlight your previous pane after checking the machine, account, socket, tmux process and target IDs. Check the selection before pressing `Enter` to attach. A changed target requires a new selection. Closing the picker clears this cursor.

PiMux verifies the host, account, server instance and tmux IDs before acting. If a reply is lost, reconnect and check the outcome before doing anything else. Writes are never automatically replayed. [Learn how to recover after sleep or a network change](troubleshooting.md).

## Use existing VS Code / SSH configuration

```sh
pimux hosts
pimux hosts inspect server_a server_b
pimux hosts inspect server_a server_b --json
```

The first command only discovers candidates. It reads `~/.ssh/config` and VS Code / Code Insiders / VSCodium user settings and profile settings on macOS and Linux. JSONC comments and trailing commas are supported, including `remote.SSH.configFile`, absolute paths, `~/`, `${userHome}` and `${env:HOME}`. Custom user-data/workspace settings can be selected with `pimux hosts discover --settings /absolute/path/settings.json`. Relative VS Code config paths and unresolved variables are reported instead of guessed.

Discovery follows bounded literal/glob `Include` paths (relative user includes use `~/.ssh`), detects cycles/missing files and lists only concrete positive aliases. Wildcards, negated aliases and conditional `Match` rules are reported, not evaluated. It does not run `ssh -G`, `Match exec`, ProxyCommand, a shell or a network query. Candidate discovery is not a replacement for OpenSSH configuration evaluation; aliases inside conditional includes may still be conditional. Declared identity paths and unclassified broad matches are excluded before opening. Explicitly selected files receive only a short unbuffered type-header check before any body read; a private-key header stops the read. Every skipped, cyclic, missing, malformed or truncated input marks the scan incomplete and prevents connection.

When an alias exists in several configurations, choose only the configuration:

```sh
pimux hosts --ssh-config '/absolute/path/ssh config' inspect server_a server_b
```

An explicit inspect invokes system OpenSSH with that configuration. OpenSSH retains responsibility for Host/Include/Match, ProxyJump, identity/agent selection and host-key lookup. PiMux forces strict host-key verification, no key updates, no agent forwarding, no local commands, no shared control socket and no automatic agent/Keychain credential caching. Unselected/configured authentication remains noninteractive; an already verified saved identity can use masked prompts during terminal inspection, as described below. Custom ProxyCommand and Match exec directives are refused before connection. A private OpenSSH wrapper enforces the same strict policy on each implicit ProxyJump process, including known-host command suppression and no persistent control connection. Non-executing Match rules remain OpenSSH's responsibility. Incomplete configuration inspection also prevents connection; candidate discovery alone does not certify a configuration as connectable.

OpenSSH's implicit ProxyJump command mishandles spaces/metacharacters in its `-F` path on the tested Mac. PiMux freezes the inspected configuration and Include closure into private, short-lived files under `/tmp/pimux-access-*`, passing safe paths to OpenSSH. Original files are not changed. A saved target identity uses a second destination-only copy; jumps retain the original inspected rules. Temporary copies are removed after success, failure or cancellation.

Discovered profiles receive deterministic local host IDs from configuration path plus alias. Their server identity is authenticated by the existing SSH host key and returned Linux machine ID; the preview does **not** persist a new machine-ID pin automatically. To enforce an expected machine ID as well, use the explicit inventory below. Unknown or changed SSH host keys fail; there is no auto-accept, keyscan or disabling of verification. Without a saved verified identity, read-only inspection requires noninteractive authentication. A saved choice binds later results to the reviewed server/account as well as its selected public key; terminal inspection can request its passphrase, while batch inspection remains noninteractive. The separate setup wizard can request initial authentication through the system SSH client without storing passwords.

## Optional explicit inventory

```sh
pimux hosts add lab_a --name 'Lab A' --address 127.0.0.1 --port 2222 \
  --user fixture --node-id 0123456789abcdef0123456789abcdef \
  --known-hosts /absolute/path/verified_known_hosts --identity-file /absolute/path/test_key
pimux hosts list
pimux hosts inspect lab_a
pimux hosts inspect --all
```

`add` is a local atomic configuration write and does not connect. The optional file is `~/.config/pimux/hosts.json` (mode 0600), with version 1, unique `host_id` and expected `node_id` values. Existing malformed files and symlinks are refused. Direct entries use an explicitly supplied verified known-hosts file and an explicit identity file or the agent; they do not read ambient SSH configuration or search default private-key files. PiMux itself never reads identity-file contents. `--all` queries only this saved inventory, not every discovered alias. Inspection without targets is rejected.

## Snapshot and failure boundaries

The fixed SSH command runs bundled standard-library Python code in memory, with bytecode writes disabled. No remote agent is installed. Parameters are JSON on stdin, not shell fragments. Remote prerequisites are Linux, Python 3.10+ and a stable `/etc/machine-id`; tmux, iproute2 and NVIDIA tools are optional capabilities. Existing server shell startup output can contaminate stdout; that is rejected as a protocol error rather than silently stripped.

Protocol `pimux.snapshot` version 1 uses a length-delimited frame and a fresh request ID. The client validates frame size, version, exact fields, request/host/socket identity, machine ID, account and every resource row; duplicate JSON keys, non-finite numbers, wrong types, oversized output and leading/trailing pollution are rejected. It does not display partially parsed snapshots.

Each host result has a stable `host_id`, visible name, connection state, server hostname, account and node ID. A session key is `(host_id, socket, session_id)`, so duplicate session names and `$0` IDs on different hosts remain distinct. Capabilities independently report `available`, `unavailable`, `permission_denied` or `error`:

- Sessions: existing tmux sessions on the selected socket, literal names and window counts. No server/session creation, focus changes or process output capture.
- Resources: Linux load averages and `/proc/meminfo`; container cgroup limits are not inferred.
- Network: current interface names and addresses; no network changes or topology discovery.
- GPU: available NVIDIA memory telemetry; missing NVIDIA tooling is unavailable, not proof that there is no GPU.

The saved inventory is limited to 32 entries. Batch inspection queries selected hosts with four concurrent workers and a per-host 1–30 second deadline (default 10). Terminal inspection processes hosts sequentially so prompts cannot overlap; a saved identity with interactive authentication has a 120-second connection deadline. A failed host retains its own error while healthy results remain available. SSH errors, host-key/authentication errors, timeouts, protocol errors and identity mismatches are distinct. Collectors also bound each command and total lifetime. Cancellation kills task-owned client groups, closes owned OS pipes and waits for their leader with a bounded cleanup deadline, including output-flood cases. Remote query commands have their own deadline; an unresponsive kernel cannot be guaranteed to reap within a fixed wall-clock limit. Exit status is nonzero for a failed host connection/protocol; capability availability remains explicit inside each connected snapshot.

## Public-key authorization preview

```sh
pimux hosts access-preview server_a
# Only when several public keys exist or conditional rules leave ambiguity:
pimux hosts access-preview server_a --key /absolute/path/chosen_key.pub
```

This separate entry point discovers public `.pub` files and literal public companions mentioned by the selected configuration. It validates fingerprints, deduplicates identical public keys and preselects a sole candidate. With multiple candidates or unevaluated Match rules, it reports the selection requirement; supply `--key` to choose explicitly. Preview does not open an interactive key chooser and does not connect until that choice is unambiguous. It never generates long-lived credentials, reads private key files or derives public keys by opening private keys.

After an explicitly selected connection, the preview shows the actual account/server, verified SSH host-key fingerprint, server ID, selected public-key fingerprint and proposed authentication permission. The collector reads only the standard user's `.ssh/authorized_keys`, refuses symlinks/unsafe ownership or group/world-writable paths, preserves restrictions and detects an already-listed key irrespective of comments. Custom AuthorizedKeysFile/AuthorizedKeysCommand and server policy are not inferred; a file entry is not a claim that authentication with that key has been tested.

## Confirmed public-key setup

```sh
pimux hosts access-setup server_a
# Only when selection is ambiguous:
pimux hosts access-setup server_a --key /absolute/path/chosen_key.pub
```

The wizard chooses a sole applicable public key automatically. If none exists, it prepares a temporary Ed25519 key using native `ssh-keygen`; the user chooses its passphrase there. The key is retained as `~/.ssh/id_ed25519` when that name is unused, or under a unique `~/.ssh/pimux_<host-id>_<unique-id>_ed25519` name, only after confirmation. Existing SSH configuration remains untouched. The wizard reports the retained public-key path and remembers a successfully verified key for this target inside PiMux. It never overwrites an existing key. The private file is mode 0600, and cancellation before confirmation removes the temporary candidate. The program does not read existing private-key contents or put passwords/passphrases in command arguments, configuration or logs.

The user selects the target, authenticates when needed, and confirms one review showing the actual account/server, machine ID, independently verified SSH host-key fingerprint, public-key fingerprint and proposed persistent login permission. A newly generated key also shows its final path and protection. There is no noninteractive `--yes` option. Unknown/changed host keys stop the workflow; they are never automatically accepted. An encrypted key not already unlocked in an agent can require its passphrase again during verification.

The connection uses a private frozen copy of the inspected Include closure, preserving ordering and passing other rules to OpenSSH. Immediately after confirmation, it checks the original configuration and selected public key again. Changed inputs require a new confirmation. The connected server also compares the authorization file with the reviewed digest before appending. It refuses symlinks, hardlinked authorization files, unsafe ownership/permissions and oversized files; it does not elevate privileges, change sshd settings or overwrite other authorizations. A matching fingerprint with existing restriction options is preserved and never duplicated as an unrestricted entry.

An approved write appends one uniquely marked public-key line, records the operation, then opens a new connection with password and keyboard-interactive authentication disabled. Success requires the selected client-key fingerprint, the same verified server key, node ID and account. If verification fails, the new authorization may still exist. The wizard preserves the file and operation receipt and reports that recovery needs review. It does not automatically revoke an entry or replace/truncate the shared authorized_keys file: there is no enforceable exclusive-writer contract with other authorization managers. A digest check followed by replacement cannot protect concurrent edits. Revocation therefore requires a separately coordinated administrator action; this preview provides no automatic revoke command.

If the channel drops after a possible write, the client queries operation state under the selected key before considering the outcome. It never blindly repeats an append. Local mode-0600 receipts in `~/.local/state/pimux/enrollment/` and remote private `.ssh/.pimux-enrollment/` records support reconciliation. The next invocation recognizes pending local operations. Before every existing-key or recovery fast path it checks the original account/UID, node ID, verified host key, configuration digest and public-key fingerprint. A changed alias destination, even if independently trusted and already authorized with the same key, cannot resolve the original operation. Failed verification, unsupported login policy and nonterminal remote records preserve the original pending receipt; changed targets require review and fresh confirmation for a separate operation. `--operation ID` explicitly selects a recorded operation. If connectivity/authentication still prevents checking, the result remains unconfirmed. A generated key already retained by confirmation remains available for recovery.

### Reusing the selected identity

After `access-setup` proves that the selected public key authenticates on the reviewed server/account, PiMux stores only public-key metadata and target/configuration binding in private `~/.local/state/pimux/identities/` records. Ordinary `hosts inspect` and read-only access preview then reuse that identity automatically. An existing matching authorization needs verification but no new grant. The saved selection is also preferred when reopening the key chooser.

OpenSSH accumulates `IdentityFile` entries, so prepending `-i` does not isolate a key. For the destination, PiMux freezes the inspected Include closure and removes only IdentityFile/CertificateFile directives from a second temporary copy, supplying the chosen identity with `IdentitiesOnly=yes` and target password/keyboard-interactive authentication disabled. Host/Match and other options remain interpreted by OpenSSH. Each ProxyJump child receives the unmodified frozen configuration and keeps its own identity/certificate rules. PiMux neither edits original files nor creates an agent. Every system SSH invocation and jump wrapper forces `AddKeysToAgent=no`; macOS additionally forces `UseKeychain=no` before inherited configuration. Already-unlocked matching agent identities remain usable, while loading a file or entering its passphrase does not authorize automatic agent/Keychain persistence. Linux receives no macOS-only option. Temporary independent agents exist only in tests. This selected-public-key workflow does not substitute SSH certificates for the confirmed key.

Interactive inspection can ask OpenSSH's masked terminal helper to unlock an encrypted key; multiple hosts prompt sequentially. The parent saves and restores complete terminal attributes after each connection and on overall exit, including timeout, cancellation, SIGTERM and exceptions. Restoration applies attributes immediately and flushes residual input separately, without waiting for PTY output to drain. SSH process-group cleanup remains bounded; a killed prompt helper is not relied upon to restore echo. Batch inspection never prompts and reports when the selected key cannot authenticate. It does not silently fall back to another target identity. Already-unlocked matching identities may be used from an existing configured agent. Target results must still match the saved host key, node, account and accepted client-key fingerprint. Changed configuration or public metadata fails before connection; a different trusted server detected during the read discards the result.

`pimux hosts identity-reset server_a` removes only this local preference without connecting or revoking any server authorization. Then `access-setup` can select and verify another key. Pending authorization receipts retain their independent original-target recovery checks; resetting a preference never clears an unresolved operation. Ordinary SSH/VS Code commands keep using their existing configuration, since the saved choice applies to PiMux only.

### Jump hosts and Tailscale

Each jump uses strict host-key checks. A jump and a target can have separate passwords, passphrases and MFA. OpenSSH over a tailnet can use a normal key. When the helper detects Tailscale SSH policy login or cannot establish the login mode, it refuses authorization writes. See [networking](networking.md) for first-hop status, tunnels and policy boundaries.

## Verification scope

The SSH test suite uses disposable Linux servers with separate host keys, machine IDs and duplicate session names. It exercises authentication, real ProxyJump, independent windows, socket selection, failure isolation, stale targets, lost acknowledgements and selected-key recovery. Test-only agents and keys stay isolated. Tailscale status is covered with sample records. Remote macOS, real tailnet policy checks and physical GPU availability need separate validation.
