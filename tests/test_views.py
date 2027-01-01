"""Focused checks for the standalone inspection and proxy views."""

import os
import base64
import io
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
from rich.console import Console

from inspect_ui import Document, text
import disk
import manager_ui
import ports
import proxy_ui
import network
from menu_ui import Menu
from navigation import visible


def network_sample():
    interfaces = network.parse_interfaces([
        {"ifname": "eth0", "flags": ["UP"], "link_type": "ether", "addr_info": [
            {"family": "inet", "local": "10.0.40.23", "prefixlen": 24},
            {"family": "inet", "local": "10.0.50.23", "prefixlen": 24},
            {"family": "inet6", "local": "fd12:40::23", "prefixlen": 64}]},
        {"ifname": "tailscale0", "flags": ["UP"], "operstate": "UNKNOWN", "addr_info": [
            {"family": "inet", "local": "100.93.12.8", "prefixlen": 32},
            {"family": "inet6", "local": "fd7a:115c:a1e0::8", "prefixlen": 128}]},
        {"ifname": "wan0", "flags": ["UP"], "addr_info": [
            {"family": "inet", "local": "100.65.2.3", "prefixlen": 24}]},
        {"ifname": "lo", "flags": ["UP"], "link_type": "loopback", "addr_info": [
            {"family": "inet", "local": "127.0.0.1", "prefixlen": 8}]},
        {"ifname": "kube-ipvs0", "flags": ["UP"], "linkinfo": {"info_kind": "dummy"}, "addr_info": [
            {"family": "inet", "local": "10.96.0.1", "prefixlen": 32}]},
        {"ifname": "veth7", "flags": ["UP"], "linkinfo": {"info_kind": "veth"}, "addr_info": [
            {"family": "inet6", "local": "fe80::42", "prefixlen": 64}]},
    ])
    routes = network.parse_routes([
        {"dst": "default", "gateway": "10.0.40.1", "dev": "eth0"},
        {"dst": "10.0.40.0/24", "dev": "eth0"},
        {"dst": "10.0.50.0/24", "dev": "eth0"},
        {"dst": "172.22.0.0/16", "dev": "tailscale0", "table": 52},
        {"dst": "172.22.0.0/16", "dev": "eth0", "gateway": "10.0.40.2"},
        {"dst": "100.93.12.99", "dev": "tailscale0", "table": 52},
        {"dst": "10.0.40.23", "type": "local", "dev": "eth0", "table": "local"},
    ], 4)
    routes += network.parse_routes([
        {"dst": "default", "gateway": "fd12:40::1", "dev": "eth0", "metric": 100},
        {"dst": "fd12:40::/64", "dev": "eth0"},
        {"dst": "fe80::/64", "dev": "veth7"},
    ], 6)
    return interfaces, routes, []


def test_network_selection_copies_ip_subnet_and_wrapped_link_local(monkeypatch):
    snapshot = network_sample()
    snapshot[0][-1] = network.Interface("veth7", True, "veth", (network.ipaddress.ip_interface("fe80::1234:5678:9abc:def0/64"),))
    monkeypatch.setattr(network, "read_local", lambda: snapshot)
    monkeypatch.setattr(network, "read_tailscale", lambda: None)
    monkeypatch.setattr(network.ProxyPanel, "refresh", lambda self: None)
    copied = []
    monkeypatch.setattr(network, "copy_value", lambda value, *args: copied.append(value))
    view = network.NetworkView()
    view.refresh()
    view.query = "eth0"
    view.render(40, 14)
    view.on_key("y")
    view.on_key("Y")
    assert copied == ["10.0.40.23", "10.0.40.0/24"]
    selected = view.selected
    view.refresh()
    view.render(40, 14)
    assert view.selected == selected
    view.on_key("/")
    view.on_key("y")
    assert len(copied) == 2 and view.query.endswith("y")
    view.on_key("KEY_ESCAPE")
    view.on_key("a")
    view.query = "veth7"
    view.render(30, 14)
    identity = next(key for key, value in view.targets.items() if value["copy_value"] == "fe80::1234:5678:9abc:def0%veth7")
    assert len(view.positions[identity]) > 1
    view.selected = identity
    view.render(30, 14)
    y, hits = next((y, hits) for y, hits in view.mouse_rows.items() if any(hit[2] == identity for hit in hits))
    view.selected = ""
    view.on_key(SimpleNamespace(name="MOUSE_LEFT", mouse_xy=(hits[0][0], y)))
    view.on_key("y")
    assert copied[-1] == "fe80::1234:5678:9abc:def0%veth7"


def test_network_clipboard_targets_the_requesting_terminal(monkeypatch):
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")
    monkeypatch.setattr(network.subprocess, "run", run)
    context = ("/opt/tmux/bin/tmux", "/tmp/isolated/socket", "%7")
    network.copy_value("2001:db8::23", context, "/dev/pts/9")
    assert calls == [[context[0], "-S", context[1], "set-buffer", "-w", "-t", "/dev/pts/9", "--", "2001:db8::23"]]
    with pytest.raises(RuntimeError):
        network.copy_value("192.0.2.23", context)
    assert len(calls) == 1
    stdout = io.StringIO()
    monkeypatch.setattr(network.sys, "stdout", stdout)
    network.copy_value("192.0.2.23")
    assert stdout.getvalue() == "\x1b]52;c;" + base64.b64encode(b"192.0.2.23").decode() + "\a"


def test_tree_menu_expands_groups_and_keeps_hidden_shortcuts(tmp_path):
    result = tmp_path / "selection"
    view = Menu(result)
    assert "workspace" in view.expanded and not result.exists()
    assert view.selected == "manager"
    view.on_key("KEY_DOWN")
    assert view.selected == "split-horizontal"
    view.on_key("KEY_LEFT")
    assert view.selected == "workspace"
    view.on_key("KEY_LEFT")
    assert "workspace" not in view.expanded
    assert view.on_key("c")
    assert result.read_text().strip() == "new-window"
    view = Menu(result)
    view.expanded.clear()
    assert view.on_key("l")
    assert result.read_text().strip() == "language"
    for key in ("v", "|", "｜"):
        view = Menu(result)
        assert view.on_key(key)
        assert result.read_text().strip() == "split-horizontal"
    view = Menu(result)
    view.selected = "resources"
    view.on_key("KEY_ENTER")
    view.render(80, 24)
    index = next(index for index, node in enumerate(visible(view.nodes, view.expanded)) if node.identity == "gpu")
    assert view.on_key(SimpleNamespace(name="MOUSE_LEFT", mouse_xy=(8, index - view.offset + 2)))
    assert result.read_text().strip() == "gpu"


def test_network_keeps_multiple_subnets_and_tailscale_routes_distinct(monkeypatch):
    snapshot = network_sample()
    monkeypatch.setattr(network, "read_local", lambda: snapshot)
    monkeypatch.setattr(network, "read_tailscale", lambda: {
        "name": "research.tail-demo.ts.net", "state": "Running",
        "addresses": [network.ipaddress.ip_address("100.93.12.8"), network.ipaddress.ip_address("fd7a:115c:a1e0::8")],
    })
    monkeypatch.setattr(network.ProxyPanel, "refresh", lambda self: None)
    view = network.NetworkView()
    view.refresh()
    content = "\n".join(line.plain for line in view.lines())
    for value in ("10.0.40.23/24", "10.0.50.23/24", "10.0.40.0/24", "10.0.50.0/24",
                  "fd12:40::/64", "100.93.12.8/32", "fd7a:115c:a1e0::8/128", "research.tail-demo.ts.net"):
        assert value in content
    assert content.count("100.93.12.8") == 1
    assert "100.93.12.99" not in content
    assert "10.96.0.1" not in content
    assert "fe80::42" not in content
    routes = [route for route in snapshot[1] if str(route.subnet) == "172.22.0.0/16"]
    assert {(route.device, route.table) for route in routes} == {("tailscale0", "52"), ("eth0", "main")}
    assert "Tailscale" not in next(block[0].plain for block in view.blocks if block[0].plain.startswith("wan0"))
    view.query = "172.22"
    content = "\n".join(line.plain for line in view.lines())
    assert "172.22.0.0/16" in content and "10.0.50.0/24" not in content
    view.query = ""
    view.on_key("a")
    content = "\n".join(line.plain for line in view.lines())
    assert "10.96.0.1/32" in content and "127.0.0.1/8" in content
    assert "fe80::42%veth7/64" in content
    monkeypatch.setattr(network, "read_local", lambda: ([interface for interface in snapshot[0] if interface.name != "tailscale0"], snapshot[1], []))
    view.refresh()
    assert "100.93.12.8" in "\n".join(line.plain for line in view.lines())


def test_network_public_lookup_is_manual_and_does_not_run_during_search(monkeypatch):
    monkeypatch.setattr(network, "read_local", network_sample)
    monkeypatch.setattr(network, "read_tailscale", lambda: None)
    monkeypatch.setattr(network.ProxyPanel, "refresh", lambda self: None)
    calls = []
    def public_ip():
        calls.append(True)
        return "8.8.8.8"
    monkeypatch.setattr(network, "query_public_ip", public_ip)
    view = network.NetworkView()
    view.refresh()
    view.on_key("/")
    view.on_key("p")
    assert view.query == "p" and calls == []
    view.on_key("KEY_ESCAPE")
    view.on_key("p")
    assert view.public == "8.8.8.8" and len(calls) == 1
    view.refresh()
    assert len(calls) == 1


@pytest.mark.parametrize("code,value,valid", [(0, "8.8.8.8", True), (0, "2001:4860:4860::8888", True),
                                              (0, "100.93.12.8", False), (0, "<html>error</html>", False), (28, "", False)])
def test_network_public_lookup_bypasses_proxies_and_validates_address(monkeypatch, code, value, valid):
    calls = []
    def run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, code, value, "")
    monkeypatch.setattr(network.subprocess, "run", run)
    if valid:
        assert network.query_public_ip() == value
    else:
        with pytest.raises(RuntimeError):
            network.query_public_ip()
    command, options = calls[0]
    assert command[command.index("--noproxy") + 1] == "*"
    assert command[command.index("--max-time") + 1] == "3" and options["timeout"] == 4


def test_network_optional_tailscale_uses_only_this_devices_addresses(monkeypatch):
    monkeypatch.setattr(network, "tailscale_binary", lambda: "/usr/bin/tailscale")
    monkeypatch.setattr(network, "read_json", lambda command, **opts: {
        "BackendState": "Running", "Self": {"DNSName": "research.tail-demo.ts.net.", "TailscaleIPs": ["100.93.12.8"]},
        "Peer": {"other": {"TailscaleIPs": ["100.93.12.99"]}},
    })
    status = network.read_tailscale()
    assert status["name"] == "research.tail-demo.ts.net"
    assert [str(address) for address in status["addresses"]] == ["100.93.12.8"]
    def unavailable(command, **opts):
        raise RuntimeError("daemon unavailable")
    monkeypatch.setattr(network, "read_json", unavailable)
    assert network.read_tailscale() is None
    monkeypatch.setattr(network, "tailscale_binary", lambda: None)
    assert network.read_tailscale() is None


def test_tailscale_mac_bundle_and_path_use_cli_mode_only_in_the_child(tmp_path, monkeypatch):
    import host_runtime
    import ssh_route
    bundled = tmp_path / "Test App.app" / "Contents/MacOS/Tailscale"
    bundled.parent.mkdir(parents=True)
    bundled.write_text("""#!/bin/sh
test "$TAILSCALE_BE_CLI" = 1 && test "$*" = "status --json" || exit 1
echo '{"BackendState":"Running","Self":{"DNSName":"local.test."},"Peer":{"id":{"Active":true,"Relay":"sea","DNSName":"lab.test."}}}'
""")
    bundled.chmod(0o755)
    monkeypatch.setattr(host_runtime, "MAC_TAILSCALE", bundled)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("TAILSCALE_BE_CLI", "0")
    monkeypatch.setattr(sys, "platform", "linux")
    assert host_runtime.tailscale_binary() is None
    monkeypatch.setattr(sys, "platform", "darwin")
    assert host_runtime.tailscale_binary() == str(bundled)
    assert network.read_tailscale()["name"] == "local.test"
    assert ssh_route.tailscale_status("lab", None) == "derp"
    cli = tmp_path / "tailscale"
    cli.symlink_to(bundled)
    assert host_runtime.tailscale_binary() == str(cli)
    assert ssh_route.tailscale_status("other", None) == "unmatched"
    assert os.environ["TAILSCALE_BE_CLI"] == "0"
    bundled.chmod(0o644)
    assert host_runtime.tailscale_binary() is None


def test_listener_parser_handles_ipv6_multiple_owners_and_hidden_pids():
    rows = ports.parse_listeners('''LISTEN 0 128 [::1]:8888 [::]:* users:(("python",pid=13,fd=3),("worker",pid=14,fd=4))
LISTEN 0 128 0.0.0.0:22 0.0.0.0:*
LISTEN 0 128 127.0.0.1:6006 0.0.0.0:* users:(("tensorboard",pid=12,fd=5))
''')
    assert [row.port for row in rows] == [22, 6006, 8888]
    assert rows[0].owners == ()
    assert rows[2].address == "[::1]:8888"
    assert rows[2].owners == ((13, "python"), (14, "worker"))


def test_port_inspection_finds_a_real_listener_without_affecting_it():
    if not shutil.which("ss"):
        pytest.skip("requires iproute2")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        rows = [row for row in ports.list_listeners() if row.port == port]
        assert any(pid == os.getpid() for row in rows for pid, _ in row.owners)
        content = "\n".join(line.plain for block in ports.port_blocks(port) for line in block)
        assert str(port) in content and str(os.getpid()) in content and str(Path.cwd()) in content
        assert listener.getsockname()[1] == port


@pytest.mark.parametrize("error", [FileNotFoundError(), subprocess.TimeoutExpired("ss", 3)])
def test_port_query_errors_are_visible(monkeypatch, error):
    def run(*args, **kwargs):
        raise error
    monkeypatch.setattr(ports.subprocess, "run", run)
    view = Document("ports", ports.port_blocks)
    view.refresh()
    assert view.error
    assert view.lines()[0].style == "red"


def test_document_filters_and_scrolls_full_paths_and_handles_literal_controls():
    path = "/research/very-long-project-path/" * 5
    view = Document("ports", lambda: [[text("8888 python"), text(path)], [text("6006 tensorboard")]], searchable=True)
    view.refresh()
    view.on_key("/")
    for char in "8888":
        view.on_key(char)
    view.on_key("KEY_ENTER")
    assert "tensorboard" not in "\n".join(line.plain for line in view.lines())
    console = Console(width=30)
    assert len(console.render_lines(view.render(30, 9), console.options)) <= 9
    view.on_key("KEY_END")
    assert view.offset > 0
    view.on_key(SimpleNamespace(name="MOUSE_SCROLL_UP"))
    assert view.offset < view.total - view.page_size
    assert not view.on_key("KEY_ESCAPE")
    assert view.query == "" and view.offset == 0
    assert view.on_key("KEY_ESCAPE")
    assert "\x1b" not in text("\x1b[2Jhello").plain


def test_disk_mounts_keep_one_whole_filesystem_per_device_and_hide_system_mounts():
    sample = "\n".join([
        r"22 1 8:4 / / rw,relatime shared:1 - ext4 /dev/sda4 rw",
        r"23 22 0:5 / /proc rw - proc proc rw",
        r"24 22 0:25 / /run rw - tmpfs tmpfs rw",
        r"25 22 8:1 / /boot rw - ext4 /dev/sda1 rw",
        r"26 22 259:2 / /data\040set rw - ext4 /dev/nvme1n1p1 rw",
        r"27 22 259:2 /projects /srv/projects rw - ext4 /dev/nvme1n1p1 rw",
        r"28 22 0:60 / /plstack rw - fuse.glusterfs 10.0.0.75:/vol01/plstack rw",
        r"29 22 0:61 / /var/lib/docker/overlay2/abc/merged rw - overlay overlay rw",
        r"30 22 0:62 / /plstack rw - nfs4 server:/new rw",
    ])
    assert [(mount.path, mount.kind, mount.hidden) for mount in disk.parse_mountinfo(sample)] == [
        ("/", "ext4", False), ("/boot", "ext4", True), ("/data set", "ext4", False),
        ("/plstack", "nfs4", False), ("/var/lib/docker/overlay2/abc/merged", "overlay", True)]
    macos = "\n".join([
        "/dev/disk3s1s1 on / (apfs, sealed, local, read-only, journaled)",
        "devfs on /dev (devfs, local, nobrowse)",
        "/dev/disk3s6 on /System/Volumes/VM (apfs, local, noexec, journaled, noatime, nobrowse)",
        "map auto_home on /System/Volumes/Data/home (autofs, automounted, nobrowse)",
        "/dev/disk5s1 on /Volumes/Research Data (apfs, local, nodev, nosuid, journaled, noowners)",
    ])
    assert [(mount.path, mount.hidden) for mount in disk.parse_macos_mounts(macos)] == [
        ("/", False), ("/System/Volumes/VM", True), ("/Volumes/Research Data", False)]


def test_disk_usage_reads_each_mount_and_isolates_a_stalled_one(tmp_path, monkeypatch):
    import json
    # Disk writes between separate statvfs calls can change free space and
    # inode counts. Compare all fields against the same native observation.
    report = tmp_path / "statvfs.json"
    with monkeypatch.context() as scope:
        capture = f"\nimport json\nwith open({str(report)!r}, 'w') as f: json.dump(s, f)\n"
        scope.setattr(disk, "STATVFS", disk.STATVFS + capture)
        usage = disk.read_usage([disk.Mount(str(tmp_path), "", "")])[str(tmp_path)]
    native = os.statvfs_result(json.loads(report.read_text()))
    block = native.f_frsize or native.f_bsize
    assert usage == disk.Usage(native.f_blocks * block, (native.f_blocks - native.f_bfree) * block,
                               native.f_bavail * block, native.f_files, native.f_files - native.f_ffree)
    assert disk.parse_statvfs("1024 100 30 20 1000 60") == disk.Usage(102400, 71680, 20480, 1000, 940)
    stalled = f"import sys, time\nif sys.argv[1] == {str(tmp_path)!r}: time.sleep(30)\n"
    monkeypatch.setattr(disk, "STATVFS", stalled + disk.STATVFS)
    started = time.monotonic()
    result = disk.read_usage([disk.Mount(str(tmp_path), "", ""), disk.Mount("/", "", "")], timeout=0.5)
    assert time.monotonic() - started < 5
    assert result[str(tmp_path)] is None and result["/"].total > 0


@pytest.mark.parametrize("value,label", [(0, "0B"), (28 * 1024, "28K"), (int(9.96 * 1024 ** 3), "10G"),
                                         (int(846.4 * 1024 ** 3), "847G"), (int(6.94 * 1024 ** 4), "7.0T")])
def test_disk_sizes_round_up_like_df(value, label):
    assert disk.size_label(value) == label
    assert disk.percent_label(73.01) == "74%" and disk.percent_label(None) == "—"


def test_disk_view_marks_current_directory_full_and_unanswered_mounts(monkeypatch):
    monkeypatch.delenv("PIMUX_LANGUAGE", raising=False)
    gib = 1024 ** 3
    mounts = [disk.Mount("/", "/dev/sda4", "ext4"), disk.Mount("/boot", "/dev/sda1", "ext4", True),
              disk.Mount("/data1", "/dev/nvme1n1p1", "ext4"), disk.Mount("/plstack", "server:/vol", "fuse.glusterfs")]
    usage = {"/": disk.Usage(100 * gib, 74 * gib, 26 * gib, 1000, 70), "/boot": disk.Usage(gib, gib // 2, gib // 2, 10, 1),
             "/data1": disk.Usage(100 * gib, 95 * gib, 5 * gib, 1000, 150), "/plstack": None}
    monkeypatch.setattr(disk, "list_mounts", lambda: mounts)
    monkeypatch.setattr(disk, "read_usage", lambda selected, timeout=2: {mount.path: usage[mount.path] for mount in selected})
    view = disk.DiskView("/data1/project")

    def rendered(width):
        console = Console(width=width, file=io.StringIO(), record=True)
        console.print(view.render(width, 20))
        return console.export_text()

    view.refresh(force=True)
    for width in (100, 50):
        output = rendered(width)
        assert "/boot" not in output and "no response" in output and "/data1 ●" in output and "95%" in output
    view.on_key("a")
    assert "/boot" in rendered(100)
    view.on_key("KEY_DOWN")
    view.on_key("KEY_DOWN")
    assert view.visible()[view.selected].path == "/data1"


def test_folder_sizes_list_largest_first_navigate_and_reuse_results(tmp_path, monkeypatch):
    monkeypatch.setattr(disk, 'list_mounts', lambda: [])
    (tmp_path / "small").mkdir()
    (tmp_path / "small/file").write_bytes(os.urandom(10_000))
    (tmp_path / "large/inner").mkdir(parents=True)
    (tmp_path / "large/inner/file").write_bytes(os.urandom(400_000))
    view = disk.DiskView(str(tmp_path))

    def finished():
        deadline = time.monotonic() + 10
        while view.scan.running and time.monotonic() < deadline:
            time.sleep(0.05)
        return view.scan.snapshot()

    view.open_scan(str(tmp_path))
    children, total, errors, failure = finished()
    assert [os.path.basename(path) for _, path in children] == ["large", "small"]
    assert total >= sum(size for size, _ in children) and not errors and not failure
    view.on_key("KEY_ENTER")
    assert view.scan.path == str(tmp_path / "large")
    assert [os.path.basename(path) for _, path in finished()[0]] == ["inner"]
    scan = view.scans[str(tmp_path)]
    view.on_key("KEY_BACKSPACE")
    assert view.scan is scan and not scan.running
    console = Console(width=60, file=io.StringIO(), record=True)
    console.print(view.render(60, 12))
    assert "large/" in console.export_text()
    assert view.refresh() is False and view.read_at is None
    assert not view.on_key("q") and view.scan is None
    assert view.on_key("q")


def test_folder_scan_stops_when_leaving_it(tmp_path, monkeypatch):
    monkeypatch.setattr(disk, 'list_mounts', lambda: [])
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "du").write_text("#!/bin/sh\nexec sleep 30\n")
    (tools / "du").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}:{os.environ['PATH']}")
    view = disk.DiskView(str(tmp_path))
    view.open_scan(str(tmp_path))
    process = view.scan.process
    assert view.scan.running
    view.render(60, 12)
    assert view.refresh() is True and view.read_at is None
    view.on_key("KEY_ESCAPE")
    assert view.scan is None and process.wait(timeout=5) != 0


def test_menu_opens_disk_usage_and_terminal_reset(tmp_path):
    for key, action in (("f", "disk"), ("m", "reset-terminal")):
        result = tmp_path / action
        assert Menu(result).on_key(key)
        assert result.read_text().strip() == action


def test_manager_marks_exited_silent_and_mouse_left_on_panes(monkeypatch):
    monkeypatch.delenv("PIMUX_LANGUAGE", raising=False)
    now = 1_800_000_000

    def label(program, state, name="2:job"):
        entry = manager_ui.Entry("work", name, program, "/srv", "", False, False, False, state=state)
        return manager_ui.state_label(entry, now).plain

    assert label("[python]", "1:1:0:000") == "exit 1"
    assert label("[bash]", f"0::{now}:101") == "⚠ mouse on"
    # A running full-screen program owns its mouse mode.
    assert label("[codex]", f"0::{now}:101") == ""
    assert label("[python]", f"0::{now - 16 * 86400}:000") == "idle 16d"
    assert label("[watch]", f"0::{now - 59}:000") == ""
    assert label("", "2", name="") == "  2 exited"


def test_manager_protocol_carries_pane_state(monkeypatch, capsys, tmp_path):
    from session_index import parse_rows

    monkeypatch.delenv("PIMUX_LANGUAGE", raising=False)
    data = b"55\t$2\twork\t\t\t@3\t1\ttrain\t%4\t0\t1\tpython\t/srv\t1\t2\t0\t000\n"
    monkeypatch.setattr(manager_ui, "snapshot", lambda *_: parse_rows(data))
    fields = ["en", "100", "20", "1", "0", "12", "false", "", "0", "",
              "false", "manager", "0", "", "", "", "$2"]
    control = io.StringIO()
    manager_ui.draw_frame(fields, "tmux", "/isolated", tmp_path / "pins", control, manager_ui.FramePainter())
    assert "exit 2" in capsys.readouterr().out
    assert control.getvalue().splitlines() == ["2 1 0 false 55 2", "$2|||", "$2|@3||0"]


@pytest.mark.parametrize("width", [40, 64, 80, 90, 110, 160])
@pytest.mark.parametrize("language", ["zh", "en"])
def test_manager_search_keeps_wide_labels_in_one_clickable_row(monkeypatch, width, language):
    from rich.cells import cell_len

    monkeypatch.setenv("PIMUX_LANGUAGE", language)
    monkeypatch.setenv("PIMUX_THEME", "dark")
    entries = [
        manager_ui.Entry(name, "1:train", "[python]", "/data/实验/runs", "", False, False,
                         selected, "%3", "1", state)
        for name, selected, state in [("训练" * 30, True, "1:7::0"), ("work", False, "0:::0")]
    ]
    body = manager_ui.render(entries, [("workspace", True), ("manager", False)], width=width,
                             height=14, selected=0, count=2, query="python", searching=True)
    console = Console(width=width)
    lines = console.render_lines(body, console.options, pad=False)
    rows = ["".join(segment.text for segment in line) for line in lines]
    assert rows[1].endswith(" [1/2]")
    assert [i for i, row in enumerate(rows) if "[python]" in row] == [3, 4]
    assert cell_len(rows[3].split("[python]")[0]) == cell_len(rows[4].split("[python]")[0])
    assert rows[3].startswith("▌") and "…" in rows[3] and "│" not in rows[3]
    assert all(cell_len(row) <= width for row in rows)
    if width >= 64:
        assert ("退出 7" if language == "zh" else "exit 7") in rows[3]
        assert all(row.rstrip().endswith("/runs") for row in rows[3:5])


@pytest.mark.parametrize("url", ["", "host:99999", "ftp://host:1234", "http://host:0", "http://host/path", "http://host?x=y", "http://bad host:80"])
def test_proxy_editor_rejects_invalid_addresses(url):
    with pytest.raises(ValueError):
        proxy_ui.normalize_url(url)


def test_proxy_editor_accepts_short_addresses_and_ipv6():
    assert proxy_ui.normalize_url("127.0.0.1:7890") == "http://127.0.0.1:7890"
    assert proxy_ui.normalize_url("socks5h://[::1]:1080") == "socks5h://[::1]:1080"


def test_proxy_edit_cancel_validation_and_mouse_use_same_persistence(tmp_path, monkeypatch):
    file = tmp_path / "proxy"
    monkeypatch.setenv("PIMUX_PROXY_FILE", str(file))
    monkeypatch.setenv("PIMUX_LAUNCHER", str(Path(__file__).resolve().parents[1] / "bin/pimux"))
    view = proxy_ui.ProxyPanel()
    view.refresh()
    assert view.mode == "inherit" and not view.url and not view.observed
    view.on_key("KEY_ENTER")
    assert view.editing
    for char in "invalid address":
        view.on_key(char)
    view.on_key("KEY_ENTER")
    assert view.error and view.editing and not file.exists()
    view.on_key("KEY_ESCAPE")
    assert not file.exists()
    view.on_key("e")
    for char in "http://user:private-pass@127.0.0.1:7890":
        view.on_key(char)
    console = Console(width=80)
    lines = console.render_lines(view.render(80, 24), console.options, pad=False)
    rendered = "".join(segment.text for line in lines for segment in line)
    assert "private-pass" not in rendered and "user:" not in rendered
    view.on_key("KEY_ENTER")
    assert view.mode == "on" and file.stat().st_mode & 0o777 == 0o600
    saved = file.read_text()
    view.on_key("e")
    view.on_key("\x15")
    view.on_key("KEY_ESCAPE")
    assert file.read_text() == saved
    view.render(80, 24)
    row = next(y for y, action in view.action_rows.items() if action == 0)
    view.on_key(SimpleNamespace(name="MOUSE_LEFT", mouse_xy=(5, row)))
    assert file.read_text().startswith("off\n")
    view.activate(2)
    assert file.read_text().startswith("inherit\n")


@pytest.mark.parametrize("width,height", [(40, 16), (80, 20), (110, 26)])
def test_proxy_layout_fits_and_reports_the_exact_pane(monkeypatch, width, height):
    calls = []
    monkeypatch.setattr(proxy_ui, "backend", lambda *args: "on\nhttp://127.0.0.1:7890\n")
    def run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "off\t12345\n", "")
    monkeypatch.setattr(proxy_ui.subprocess, "run", run)
    view = proxy_ui.ProxyPanel(("/usr/bin/tmux", "/tmp/specific-socket", "%12"))
    view.refresh()
    assert view.mode == "on" and view.observed == "off"
    assert calls[0][1:3] == ["-S", "/tmp/specific-socket"]
    assert calls[0][-2:] == ["%12", "#{@pimux_proxy_status}\t#{pane_pid}"]
    assert not view.inferred
    console = Console(width=width)
    for editing in (False, True):
        if editing:
            view.edit()
        lines = console.render_lines(view.render(width, height), console.options, pad=False)
        assert len(lines) <= height


@pytest.mark.parametrize("environment,session,tty,state,expected", [
    (b"https_proxy=http://example:7890\0", 10, 123, "S", "on"),
    (b"HTTPS_PROXY=http://example:7890\0", 10, 123, "S", "on"),
    (b"no_proxy=localhost\0http_proxy=\0", 10, 123, "S", "off"),
    (b"", 10, 123, "S", "off"),
    (b"https_proxy=http://example:7890\0", 20, 123, "S", ""),
    (b"https_proxy=http://example:7890\0", 10, 456, "S", ""),
    (b"https_proxy=http://example:7890\0", 10, 123, "Z", ""),
])
def test_legacy_proxy_uses_foreground_environment_only(tmp_path, monkeypatch, environment, session, tty, state, expected):
    import proxy_status

    shell = tmp_path / "10"
    foreground = tmp_path / "11"
    shell.mkdir()
    foreground.mkdir()
    (shell / "stat").write_text("10 (bash) S 1 10 10 123 11")
    (shell / "environ").write_bytes(b"HTTP_PROXY=http://shell-only:7890\0")
    (foreground / "stat").write_text(f"11 (foreground task) {state} 10 11 {session} {tty} 11")
    (foreground / "environ").write_bytes(environment)
    monkeypatch.setattr(proxy_status, "Path", lambda path: tmp_path / path.removeprefix("/proc/"))
    assert proxy_status.process_proxy_state(10) == expected
    assert proxy_status.process_proxy_state(0) == ""
    assert proxy_status.process_proxy_state(99) == ""


def test_proxy_panel_falls_back_only_without_a_shell_report(monkeypatch):
    monkeypatch.setattr(proxy_ui, "backend", lambda *args: "on\nhttp://saved-only:7890\n")
    response = ["\t12345\n"]
    monkeypatch.setattr(proxy_ui.subprocess, "run", lambda args, **kwargs:
                        subprocess.CompletedProcess(args, 0, response[0], ""))
    inspected = []
    monkeypatch.setattr(proxy_ui, "process_proxy_state", lambda pid: inspected.append(pid) or "on")
    view = proxy_ui.ProxyPanel(("tmux", "/tmp/specific", "%12"))
    view.refresh()
    assert view.observed == "on" and view.inferred and inspected == ["12345"]
    response[0] = "off\t12345\n"
    view.refresh()
    assert view.observed == "off" and not view.inferred and inspected == ["12345"]


def preview_tmux_stub(monkeypatch, panes):
    """Return requested native format fields without trimming or escaping paths."""
    import window_details

    def run(command, **kwargs):
        args = command[3:]
        if args[0] == 'capture-pane':
            output = 'output from ' + args[args.index('-t') + 1] + '\n'
        else:
            assert args[0] in {'list-panes', 'display-message'}, command
            selected = panes
            if args[0] == 'display-message':
                selected = [pane for pane in panes if pane['pane_id'] == args[args.index('-t') + 1]]
            format_string = args[args.index('-F') + 1] if '-F' in args else args[-1]
            rows = []
            for pane in selected:
                row = format_string
                for name, value in pane.items():
                    row = row.replace('#{' + name + '}', value)
                assert '#{' not in row, 'Unsupported stub format: ' + format_string
                rows.append(row)
            output = ''.join(row + '\n' for row in rows)
        if kwargs.get('text') or kwargs.get('encoding') or kwargs.get('errors'):
            output = output.replace('\r\n', '\n').replace('\r', '\n')
        else:
            output = output.encode('utf-8')
        return subprocess.CompletedProcess(command, 0, output, '')

    monkeypatch.setattr(window_details.subprocess, 'run', run)
    monkeypatch.setenv('PIMUX_LANGUAGE', 'en')


@pytest.mark.parametrize('cwd', ['/work/tab\tbranch\\研究  ', '/work/line\nbranch\\研究  ',
                                '/work/carriage\rreturn', '/work/trailing\n\n', '/work/trailing\r\n',
                                '/work/分隔\u2028branch '],
                         ids=['tab', 'newline', 'carriage-return', 'trailing-newlines', 'trailing-crlf', 'unicode-separator'])
@pytest.mark.parametrize('dead', [False, True], ids=['live', 'exited'])
def test_window_preview_preserves_path_boundaries_and_status(monkeypatch, cwd, dead):
    import window_details

    panes = [
        dict(pane_id='%1', pane_pid='101', pane_dead=str(int(dead)), pane_dead_status='7' if dead else '',
             pane_current_command='bash', pane_current_path=cwd, **{'@pimux_command_status': '7'}),
        dict(pane_id='%2', pane_pid='102', pane_dead='0', pane_dead_status='',
             pane_current_command='python', pane_current_path='/work/second', **{'@pimux_command_status': '0'}),
    ]
    preview_tmux_stub(monkeypatch, panes)

    def no_proc(path):
        raise FileNotFoundError(str(path))

    # An unreadable/dead process must not mask corruption of native metadata.
    monkeypatch.setattr(window_details.Path, 'readlink', no_proc)
    blocks = window_details.window_blocks('tmux', '/test/socket', '@1')
    assert len(blocks) == 2
    assert blocks[0][0].plain == '%1 · PID 101 · bash'
    assert blocks[0][1].plain == ('Exited · exit 7' if dead else 'Shell idle · last command exit 7')
    assert blocks[0][2].plain == text('Cwd: ' + cwd).plain
    assert blocks[0][-1].plain == 'output from %1'
    assert blocks[1][0].plain == '%2 · PID 102 · python'
    assert blocks[1][2].plain == 'Cwd: /work/second'
    assert blocks[1][-1].plain == 'output from %2'


def test_window_preview_prefers_native_foreground_cwd_over_shell_proc(monkeypatch):
    import window_details

    native = '/work/foreground\\研究  '
    preview_tmux_stub(monkeypatch, [dict(
        pane_id='%1', pane_pid='101', pane_dead='0', pane_dead_status='',
        pane_current_command='python', pane_current_path=native, **{'@pimux_command_status': '0'},
    )])
    monkeypatch.setattr(window_details.Path, 'readlink', lambda path: Path('/work/parent-shell'))
    blocks = window_details.window_blocks('tmux', '/test/socket', '@1')
    assert blocks[0][2].plain == 'Cwd: ' + native


def test_window_preview_preserves_multiline_program_name(monkeypatch):
    import window_details

    program = 'py\tworker\nname'
    preview_tmux_stub(monkeypatch, [dict(
        pane_id='%1', pane_pid='101', pane_dead='0', pane_dead_status='',
        pane_current_command=program, pane_current_path='/work/child', **{'@pimux_command_status': '7'},
    )])
    blocks = window_details.window_blocks('tmux', '/test/socket', '@1')
    assert blocks[0][0].plain == text('%1 · PID 101 · ' + program).plain
    assert blocks[0][1].plain == 'Process alive · last command exit 7'
    assert blocks[0][2].plain == 'Cwd: /work/child'


def test_search_actions_across_languages_without_triggering_shortcuts(tmp_path, monkeypatch):
    result = tmp_path / "result"
    monkeypatch.setenv("PIMUX_LANGUAGE", "en")
    menu = Menu(result)
    menu.expanded.clear()
    menu.selected = "network"
    assert not menu.on_key(":")
    for key in "qjx":
        assert not menu.on_key(key)
    assert menu.choices() == [] and not menu.on_key("KEY_ENTER")
    menu.render(38, 8)
    assert not result.exists()
    assert not menu.on_key("KEY_ESCAPE")
    assert menu.selected == "network" and not menu.expanded
    menu.on_key(":")
    for key in "资源 磁盘":
        assert not menu.on_key(key)
    assert menu.selected == "disk"
    assert menu.on_key("KEY_ENTER") and result.read_text() == "disk\n"

    monkeypatch.setenv("PIMUX_LANGUAGE", "zh")
    home = Menu(result, home=True)
    for key in "network ports":
        assert not home.on_key(key)
    assert home.selected == "ports"
    home.render(44, 9)
    assert home.on_key(SimpleNamespace(name="MOUSE_LEFT", mouse_xy=(4, 2)))
    assert result.read_text() == "ports\n"
    assert all(item.identity != "close-pane" for item in Menu(result, home=True).choices())


def test_palette_cursor_edit_and_cancel_never_send_an_action(tmp_path):
    result = tmp_path / "result"
    view = Menu(result, home=True)
    for key in ["p", "r", "o", "y", "KEY_LEFT", "x"]:
        assert not view.on_key(key)
    assert view.selected == "proxy"
    assert view.on_key("KEY_ESCAPE")
    assert not result.exists()


def test_local_repaint_omits_unchanged_rows_and_resets_on_resize(capsys):
    painter = manager_ui.FramePainter()
    first = "PiMux\nfiltered\nunmoved-session\nother-session\nlong label"
    painter.paint(first, 56, 5, 4)
    assert capsys.readouterr().out.endswith(first)
    painter.paint(first.replace("long label", "next"), 56, 5, 4)
    delta = capsys.readouterr().out
    assert "unmoved-session" not in delta and "\033[2J" not in delta
    assert "\033[5;1H\033[2Knext" in delta
    painter.paint(first, 80, 5, 3)
    assert capsys.readouterr().out.endswith(first)


def test_motion_marks_only_one_cell_and_finishes_without_restarting(monkeypatch):
    import terminal_motion as motion
    from rich.cells import cell_len
    from rich.text import Text

    now = 21.
    monkeypatch.setattr(motion, 'time', SimpleNamespace(monotonic=lambda: now))
    cue = ('home', 'idle')
    term = Console(force_terminal=True, width=80, color_system='truecolor')
    mark = motion.Indicator(term)
    assert not mark.redraw(80, 2, cue)
    assert not mark.redraw(7, 24, cue)
    assert mark.redraw(80, 24, cue).startswith('\033[H')
    for glyph in motion.BLOOM[1:] + ' ':
        now = mark.due
        raw = mark.tick(now)
        assert raw.startswith('\033[H') and '\n' not in raw and '\033[2J' not in raw
        assert Text.from_ansi(raw[3:]).plain == glyph and cell_len(glyph) == 1
    assert mark.due is None and mark.redraw(80, 24, cue) == ''
    cue = ('resources', 'busy')
    assert mark.redraw(80, 24, cue)
    now += 120  # No playback of missed frames after a suspended terminal.
    mark.tick(now)
    assert now < mark.due <= now + motion.STEP
    cue = ('resources', 'ready')
    assert '✓' in mark.redraw(80, 24, cue)
    now += 1
    assert mark.tick(now) == '\033[H ' and mark.due is None
    cue = ('resources', 'busy')
    mark.redraw(80, 24, cue)
    cue = ('resources', 'idle')
    assert mark.redraw(80, 24, cue) == '' and mark.due is None
    cue = None
    assert not mark.redraw(80, 24, cue) and not mark.tick(now + 1)


def test_motion_ticks_never_invoke_render_refresh_or_key_handlers(monkeypatch):
    from contextlib import nullcontext
    import gpu_ui
    import terminal_motion

    now, renders, reads, keys = 0., [], [], []
    clock = SimpleNamespace(monotonic=lambda: now)
    monkeypatch.setattr(gpu_ui, 'time', clock)
    monkeypatch.setattr(terminal_motion, 'time', clock)
    monkeypatch.setenv('TERM', 'xterm-256color')
    monkeypatch.setattr(gpu_ui, 'console', Console(force_terminal=True, width=80, height=24))
    monkeypatch.setattr(gpu_ui.sys.stdin, 'isatty', lambda: True)

    def inkey(timeout, esc_delay):
        nonlocal now
        assert 0 < timeout <= .2 and now < 1
        now += timeout
        return SimpleNamespace(name='KEY_DOWN', is_sequence=True) if now >= .7 else ''

    monkeypatch.setattr(gpu_ui, 'terminal_input', lambda: nullcontext(SimpleNamespace(inkey=inkey)))

    def render(*size):
        renders.append(size)
        return '  heading\n  selection'

    gpu_ui.run_screen(render, lambda key: keys.append(key) or True, lambda: reads.append(now),
                      interval=2, partial=True, activity=lambda: ('home', 'idle'))
    assert reads == [0.] and renders == [(80, 24)] and keys == ['KEY_DOWN']


@pytest.mark.parametrize('mode,rows', [('on', 2), ('off', 3)])
def test_slow_edit_feedback_preserves_the_picker_and_does_not_flash(monkeypatch, tmp_path, mode, rows):
    import terminal_motion as motion
    now = 0.
    monkeypatch.setenv('TERM', 'xterm-256color')
    monkeypatch.setattr(motion, 'time', SimpleNamespace(monotonic=lambda: now))
    stream = io.StringIO()
    term = Console(force_terminal=True, file=stream, width=44, height=14)
    progress = motion.Progress(term, mode, 'lab', '正在分屏', '请稍候', delay=.2, hint_rows=rows,
                               backdrop=lambda *_: pytest.fail('a status update must not repaint the list'))
    for now in (0, .11, .19):
        progress(tmp_path)
    assert not stream.getvalue()
    now = .21
    progress(tmp_path)
    first = stream.getvalue()
    assert '正在分屏' in first and 'lab' in first and '请稍候' in first
    assert f'\033[{15 - rows};1H\033[J' in first and '\033[2J' not in first and '\n' not in first
    now = .45
    progress(tmp_path)
    assert (stream.getvalue() == first) == (mode == 'off')
    assert stream.getvalue().count('请稍候') == 1 and '\033[2J' not in stream.getvalue()


def test_motion_progress_clips_wide_text_and_reflows_only_on_resize(monkeypatch, tmp_path):
    import terminal_motion as motion
    monkeypatch.setenv('TERM', 'xterm-256color')
    now, renders = 0., []
    monkeypatch.setattr(motion, 'time', SimpleNamespace(monotonic=lambda: now))

    def render(width, height):
        renders.append((width, height))
        return 'Home\n\n▌ lab\n\n\nkeys\nfooter'

    stream = io.StringIO()
    term = Console(force_terminal=True, file=stream, width=36, height=7)
    progress = motion.Progress(term, 'on', '实验室' * 20, '正在连接', 'Ctrl-C', backdrop=render,
                               next_action='正在读取会话')
    assert '▌ lab' in stream.getvalue() and 'keys' not in stream.getvalue()
    stream.seek(0)
    stream.truncate()
    now = 1.2
    progress(tmp_path)
    assert '1s' in stream.getvalue() and '\n' not in stream.getvalue()
    assert progress.line(now).cell_len < 36
    term.width = 26
    now += .2
    progress(tmp_path, connected=True)
    assert '正在读取会话' in stream.getvalue() and progress.line(now).cell_len < 26
    assert renders == [(36, 7), (26, 7)]
    assert '实验' in progress.line(now).plain and progress.line(now).plain.endswith('1s')
    sink = io.StringIO()
    pipe = Console(force_terminal=False, file=sink, width=40)
    static = motion.Progress(pipe, 'on', 'lab', 'Connecting to', 'Ctrl-C')
    now += 2
    static(tmp_path)
    assert sink.getvalue() == 'Connecting to lab…\n'


@pytest.mark.parametrize('mode', ['on', 'off', 'no-color'])
def test_timing_paints_only_changed_rows_and_never_waits_for_a_frame(tmp_path, monkeypatch, mode):
    import terminal_motion as motion
    from connection_timing import Timeline
    monkeypatch.setenv('PIMUX_LANGUAGE', 'en')
    monkeypatch.setenv('TERM', 'xterm-256color')
    if mode == 'no-color':
        monkeypatch.setenv('NO_COLOR', '1')
        mode = 'auto'
    now = 0.
    monkeypatch.setattr(motion, 'time', SimpleNamespace(monotonic=lambda: now))
    stream = io.StringIO()
    term = Console(force_terminal=True, file=stream, width=80, height=24)
    chart = Timeline(now)
    status = motion.Progress(term, mode, 'lab', 'Connecting', 'Ctrl-C', timing=chart,
                             backdrop=lambda *_: 'Home\n╭──╮\n▌ lab\n│SSH│\n╰──╯\n╭──╮\n other',
                             next_action='Reading sessions')
    assert '▌ lab' in stream.getvalue() and 'Timing' not in stream.getvalue()
    stream.seek(0)
    stream.truncate()
    log = tmp_path / 'hop-0.log'
    log.write_bytes(b'debug1: Connecting to fake\n')
    now = .15
    status(tmp_path)
    assert 'Timing' not in stream.getvalue()
    now = .4
    status(tmp_path)
    first = stream.getvalue()
    assert chart.steps[-1] == ('tcp', .15)
    if mode == 'on':
        assert 'Timing' in first and 'TCP connect' in first and '▸' in first
        assert '\033[6;1H\033[2K' in first and '\033[5;1H' not in first
        assert '\033[2J' not in first and '\n' not in first
    else:
        assert not first
    stream.seek(0)
    stream.truncate()
    now = .43
    status(tmp_path)
    assert not stream.getvalue()
    now = .62
    status(tmp_path)
    assert 'TCP connect' in stream.getvalue() if mode == 'on' else not stream.getvalue()
    term.width, term.height = 31, 7
    now = .9
    status(tmp_path, connected=True)
    assert 'Reading sessions' in stream.getvalue()
    assert 'Read sessions' in stream.getvalue() if mode == 'on' else 'Read sessions' not in stream.getvalue()
    assert chart.ready == .9
