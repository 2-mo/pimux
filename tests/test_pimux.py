"""Exercise personal config writes and real tmux session lifecycle in isolation."""

import os
import json
import fcntl
import re
import select
import shutil
import signal
import socket
import struct
import subprocess
import termios
import time
import tempfile
import sys
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1]


def use_nvidia_gpu_fixture(directory):
    """Select the fake NVIDIA provider only in this test's private UI copy.

    Real launchers and Python runtimes still execute the dashboard. Do not spoof
    sys.platform: terminal, process and network code must retain native behavior.
    Production platform dispatch is covered separately in test_apple_gpu.py.
    """
    (directory / 'gpu.py').rename(directory / '_gpu_fixture_subject.py')
    (directory / 'gpu.py').write_text(
        'import _gpu_fixture_subject as gpu\n'
        'gpu.query_gpus = gpu.query_nvidia_gpus\n'
        'gpu.query_processes = gpu.query_nvidia_processes\n'
        'raise SystemExit(gpu.main())\n'
    )


@pytest.fixture
def nvidia_gpu_source(tmp_path):
    """Exercise multi-GPU interactions on every OS without requiring hardware."""
    source = tmp_path / 'gpu-source'
    source.mkdir()
    for name in ('bin', 'lib', 'config'):
        shutil.copytree(SOURCE / name, source / name,
                        ignore=shutil.ignore_patterns('__pycache__'))
    # Keep the checkout's real locked runtime, rather than a fake Python shim.
    (source / '.venv').symlink_to(SOURCE / '.venv', target_is_directory=True)
    use_nvidia_gpu_fixture(source / 'lib')
    return source


def wait_terminal(process, master, timeout=5, output=None):
    """Drain terminal output while waiting; Darwin's small PTY buffer can fill
    during tmux teardown before the client has a chance to exit."""
    deadline = time.monotonic() + timeout
    while process.poll() is None and time.monotonic() < deadline:
        if select.select([master], [], [], .02)[0]:
            try:
                data = os.read(master, 65536)
                if output is not None:
                    output.extend(data)
            except OSError:
                break
    return process.wait(timeout=max(.01, deadline - time.monotonic()))


def wait_server_exit(pid):
    """kill-server can return before the old daemon releases its listener."""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        result = subprocess.run(["ps", "-p", pid, "-o", "stat="], text=True, capture_output=True)
        state = result.stdout.strip()
        if not state and result.returncode in (0, 1) and not result.stderr:
            return
        result.check_returncode()
        if state.startswith("Z"):
            return
        time.sleep(.01)
    pytest.fail(f"tmux server {pid} did not exit")


def install(home, function="install_files"):
    return subprocess.run(
        ["bash", "-c", 'source "$1"; "$2" "$3" "$4"', "test",
         str(SOURCE / "scripts/setup-tmux.sh"), function, str(home), str(SOURCE)],
        text=True, capture_output=True,
    )


def test_installer_reports_a_shadowing_entry_without_touching_it(tmp_path):
    personal = tmp_path / ".local/bin"
    earlier = tmp_path / "other"
    alias = tmp_path / "link"
    for directory in (personal, earlier, alias):
        directory.mkdir(parents=True)
    for directory in (personal, earlier):
        launcher = directory / "pimux"
        launcher.write_text('#!/bin/sh\necho executed > "$HOME/marker"\n')
        launcher.chmod(0o755)
    (alias / "pimux").symlink_to(personal / "pimux")

    def hint(*directories):
        return subprocess.run(
            ["bash", "-c", 'source "$1"; installer_command_hint "$PIMUX_INSTALL_PATH"',
             "test", str(SOURCE / "scripts/setup-tmux.sh")],
            env=dict(os.environ, HOME=str(tmp_path), PIMUX_INSTALL_PATH=os.pathsep.join(map(str, directories))),
            text=True, capture_output=True, check=True,
        ).stdout

    warning = hint(earlier, personal)
    assert str(earlier / "pimux") in warning and "type -a pimux" in warning
    assert 'export PATH="$HOME/.local/bin:$PATH"' in warning
    assert hint(personal, earlier) == hint(alias) == ""
    assert "export PATH=" in hint(tmp_path)
    assert not (tmp_path / "marker").exists()


@pytest.mark.parametrize("tmux_present", [False, True])
def test_installer_checks_external_tmux_before_installing_dependencies(tmp_path, tmux_present):
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "bash").symlink_to(shutil.which("bash"))
    for name in ("dirname", "readlink"):
        (tools / name).symlink_to(shutil.which(name))
    present = tools / "present"
    present.write_text("#!/bin/sh\nprintf 'tmux 3.4\\n'\n")
    present.chmod(0o755)
    dependencies = ["infocmp", "flock", "timeout", "curl", "ss", "ip", "ssh", "ssh-keygen"]
    if tmux_present:
        dependencies.append("tmux")
    for name in dependencies:
        (tools / name).symlink_to(present)
    apt = tools / "apt-get"
    apt.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$PIMUX_DEPENDENCY_LOG"\n')
    apt.chmod(0o755)
    sudo = tools / "sudo"
    sudo.write_text('#!/bin/sh\nexec "$@"\n')
    sudo.chmod(0o755)
    log = tmp_path / "packages.log"
    env = dict(os.environ, PATH=str(tools), HOME=str(tmp_path), PIMUX_DEPENDENCY_LOG=str(log),
               PIMUX_BASH=str(tools / "bash"))
    result = subprocess.run(
        [str(tools / "bash"), "-c", 'OSTYPE=linux-gnu; source "$1" && install_dependencies',
         "test", str(SOURCE / "scripts/setup-tmux.sh")],
        env=env, text=True, capture_output=True,
    )
    assert (result.returncode == 0) == tmux_present, result.stdout + result.stderr
    if tmux_present:
        assert not log.exists()
    else:
        assert not log.exists()  # Missing dependencies never imply consent.


def test_install_exposes_short_command_and_preserves_user_settings(tmp_path):
    home = tmp_path / 'personal "terminal" $dir'
    home.mkdir()
    dotfiles = {'.tmux.conf': '# personal tmux\n', '.bashrc': '# personal shell\n'}
    for name, value in dotfiles.items():
        (home / name).write_text(value)
    profile = home / 'personal-profile'
    profile.write_text('# personal login shell\n')
    (home / '.bash_profile').symlink_to(profile)
    (home / '.zshrc').write_text('# personal zsh\n')
    for _ in range(2):
        result = install(home)
        assert result.returncode == 0, result.stderr
        assert (home / '.tmux.conf').read_text() == dotfiles['.tmux.conf']
        assert (home / '.bashrc').read_text().startswith(dotfiles['.bashrc'])
        assert (home / '.bash_profile').is_symlink()
        assert profile.read_text().startswith('# personal login shell\n')
        # Simulate a new user's shell with no ~/.local/bin in its inherited PATH.
        for file in ('.bashrc', '.bash_profile', '.zshrc', '.zprofile'):
            result = subprocess.run(
                ['bash', '-c', 'source "$1"; source "$1"; command -v pimux; printf "%s" "$PATH"',
                 'test', str(home / file)],
                env={**os.environ, 'HOME': str(home), 'PATH': '/usr/bin:/bin'},
                text=True, capture_output=True, check=True,
            )
            command, path = result.stdout.split('\n')
            assert command == str(home / '.local/bin/pimux')
            assert path.split(':').count(str(home / '.local/bin')) == 1
    assert not (home / '.profile').exists()  # Bash already uses .bash_profile.
    assert len(list(home.glob('.bashrc.pimux-backup.*'))) == 1
    assert os.access(home / '.local/bin/pimux', os.X_OK)
    config = home / '.config/pimux'
    assert (config / 'macos.py').read_bytes() == (SOURCE / 'lib/macos.py').read_bytes()
    assert os.access(config / 'ssh-hop', os.X_OK)
    for module in ('theme.py', 'terminal_motion.py', 'hosts.py', 'host_snapshot.py', 'session_index.py', 'ssh_route.py',
                   'home_ui.py', 'saved_servers.py', 'server_editor.py', 'server_list.py', 'workspace_view.py', 'connection_timing.py',
                   'host_latency.py', 'ssh_discovery.py', 'ssh-hop', 'ssh_hop.py', 'access_preview.py', 'access_setup.py',
                   'access_agent.py', 'access_identity.py', 'access_transport.py', 'ssh_askpass.py'):
        assert (config / module).read_bytes() == (SOURCE / 'lib' / module).read_bytes()
    theme = config / 'tmux.conf'
    theme.write_text('# pimux-managed: previous theme\n')
    result = install(home)
    assert result.returncode == 0, result.stderr
    backups = list(config.glob('tmux.conf.pimux-backup.*'))
    assert len(backups) == 1
    assert backups[0].read_text() == '# pimux-managed: previous theme\n'


def test_install_refuses_unrelated_launcher_and_keeps_symlink(tmp_path):
    config = tmp_path / 'personal.conf'
    config.write_text('# existing dotfiles\n')
    main = tmp_path / '.tmux.conf'
    main.symlink_to(config)
    bindir = tmp_path / '.local/bin'
    bindir.mkdir(parents=True)
    launcher = bindir / 'pimux'
    launcher.write_text('# unrelated user tool\n')
    result = install(tmp_path)
    assert result.returncode != 0
    assert launcher.read_text() == '# unrelated user tool\n'
    assert main.is_symlink()
    assert config.read_text() == '# existing dotfiles\n'


def test_installed_gpu_dashboard_uses_its_own_runtime(tmp_path, monkeypatch):
    home = tmp_path / 'home'
    home.mkdir()
    unrelated = tmp_path / 'research-environment'
    unrelated.mkdir()
    marker = unrelated / 'keep.txt'
    marker.write_text('existing research environment')
    monkeypatch.setenv('VIRTUAL_ENV', str(unrelated))
    assert install(home).returncode == 0
    result = install(home, 'install_gpu_runtime')
    assert result.returncode == 0, result.stderr
    assert marker.read_text() == 'existing research environment'
    assert list(unrelated.iterdir()) == [marker]
    runtime = home / '.local/share/pimux/venv/bin/python'
    assert runtime.is_file()
    discovery = subprocess.run([str(home / '.local/bin/pimux'), 'hosts', 'discover', '--json'],
                               env={**os.environ, 'HOME': str(home)}, capture_output=True, text=True)
    assert discovery.returncode == 0 and not json.loads(discovery.stdout)['candidates'], discovery.stderr
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    smi = bindir / 'nvidia-smi'
    smi.write_text('#!/bin/sh\necho "0, Installed GPU, 50, 1024, 8192, 50, 100, 250"\n')
    smi.chmod(0o755)
    use_nvidia_gpu_fixture(home / '.config/pimux')
    env = dict(os.environ, HOME=str(home), PATH=f'{bindir}:{os.environ["PATH"]}')
    env['PIMUX_ENV_FILE'] = str(home / '.config/pimux/environment.json')
    env.pop('TMUX', None)
    env.pop('TMUX_PANE', None)
    result = subprocess.run([str(home / '.local/bin/pimux'), '__gpu'], env=env,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert 'GPU 0' in result.stdout and '50.0%' in result.stdout
    ss = bindir / 'ss'
    ss.write_text('#!/bin/sh\necho \'LISTEN 0 128 127.0.0.1:8888 0.0.0.0:* users:(("demo",pid=2147483647,fd=3))\'\n')
    ss.chmod(0o755)
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        port = str(listener.getsockname()[1]) if sys.platform == 'darwin' else '8888'
        result = subprocess.run([str(home / '.local/bin/pimux'), 'ports', port], env=env,
                                capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        assert port in result.stdout
        assert (str(os.getpid()) if sys.platform == 'darwin' else 'demo') in result.stdout
    ip = bindir / 'ip'
    ip.write_text('''#!/bin/sh
case "$*" in
    *address*) printf '%s' '[{"ifname":"eth0","flags":["UP"],"addr_info":[{"family":"inet","local":"192.0.2.23","prefixlen":24}]}]' ;;
    *) printf '[]' ;;
esac
''')
    ip.chmod(0o755)
    result = subprocess.run([str(home / '.local/bin/pimux'), 'ip', '--once', '--all'], env=env,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert ('127.0.0.1/8' if sys.platform == 'darwin' else '192.0.2.23/24') in result.stdout
    result = subprocess.run([str(home / '.local/bin/pimux'), '__proxy'], env=env,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert 'PiMux' in result.stdout
    result = subprocess.run([str(home / '.local/bin/pimux'), 'env', 'set', 'HF_HOME', '/data/my models/$literal'],
                            env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    result = subprocess.run(['bash', '--rcfile', str(home / '.config/pimux/shell.bash'),
                             '-ic', '[[ $HF_HOME == "/data/my models/"\'$literal\' ]]'],
                            env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    for command in ('__env', 'help'):
        result = subprocess.run([str(home / '.local/bin/pimux'), command], env=env,
                                capture_output=True, text=True)
        assert result.returncode == 0 and 'PiMux' in result.stdout, result.stderr
    result = subprocess.run([str(runtime), '-c',
                             'import importlib.util; import rich, blessed; '
                             'assert importlib.util.find_spec("pytest") is None'],
                            env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('layout', ['checkout', 'installed'])
def test_shell_initializes_starship_when_only_environment_was_inherited(tmp_path, layout):
    env = dict(os.environ, HOME=str(tmp_path), STARSHIP_SHELL='bash')
    if not shutil.which('starship'):
        # Exercise the prompt hook on minimal CI images as well.
        stub = tmp_path / '.local/bin/starship'
        stub.parent.mkdir(parents=True)
        stub.write_text("""#!/bin/sh
test "$*" = "init bash" || exit 1
echo 'starship_precmd() { :; }'
echo 'PROMPT_COMMAND+=(starship_precmd)'
""")
        stub.chmod(0o755)
    rc, config = SOURCE / 'lib/bashrc', SOURCE / 'config/starship.toml'
    if layout == 'installed':
        dest = tmp_path / '.config/pimux'
        shutil.copytree(SOURCE / 'lib', dest, ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copyfile(config, dest / config.name)
        rc, config = dest / 'bashrc', dest / config.name
    env.pop('TMUX', None)
    env.pop('TMUX_PANE', None)
    env['PIMUX_PROXY_FILE'] = str(tmp_path / 'proxy')
    env['PIMUX_ENV_FILE'] = str(tmp_path / 'environment.json')
    script = '''set -e
source "$1"
declare -F starship_precmd >/dev/null
before=$(declare -p PROMPT_COMMAND)
source "$1"
[[ $(declare -p PROMPT_COMMAND) == "$before" ]]
[[ $STARSHIP_CONFIG -ef $2 ]]
'''
    result = subprocess.run(['bash', '--noprofile', '--norc', '-ic', script,
                             'test', str(rc), str(config)], env=env,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.fixture
def server(tmp_path):
    if not shutil.which("tmux"):
        pytest.skip("requires tmux")
    # Darwin AF_UNIX paths are short; pytest's descriptive paths can exceed them.
    socket_home = tempfile.TemporaryDirectory(prefix="pimux-test-", dir="/tmp")
    socket_dir = Path(socket_home.name)
    env = {k: v for k, v in os.environ.items() if k not in {"TMUX", "TMUX_PANE"}}
    env["PIMUX_HOME_VIEW"] = "local"  # This fixture exercises the local session manager.
    env["TMUX_TMPDIR"] = str(socket_dir)
    env["TERM"] = "xterm-256color"
    env["PIMUX_RUNTIME_FILE"] = str(tmp_path / "runtime.conf")
    Path(env["PIMUX_RUNTIME_FILE"]).write_text(f"{shutil.which('tmux')}\ndefault\n{shutil.which('tmux')}\n")
    env["PIMUX_LANGUAGE_FILE"] = str(tmp_path / "language")
    env['PIMUX_PINS_FILE'] = str(tmp_path / 'pinned-sessions')
    env['PIMUX_PROXY_FILE'] = str(tmp_path / 'proxy')
    env['PIMUX_ENV_FILE'] = str(tmp_path / 'environment.json')
    Path(env["PIMUX_LANGUAGE_FILE"]).write_text("zh\n")

    def tmux(*args):
        result = subprocess.run(["tmux", *args], env=env, capture_output=True, text=True)
        assert result.returncode == 0, f"tmux {args!r}: {result.stderr}"
        return result.stdout.strip()

    tmux("-f", "/dev/null", "new-session", "-d", "-s", "seed", "-c", str(tmp_path))
    try:
        yield env, tmux
    finally:
        # Only this fixture's socket is addressed; never touch the user's server.
        subprocess.run(["tmux", "kill-server"], env=env, capture_output=True)
        socket_home.cleanup()


def test_installed_config_loads_and_reload_does_not_duplicate_features(tmp_path, server):
    _, tmux = server
    home = tmp_path / 'home "$literal"'
    home.mkdir()
    result = install(home)
    assert result.returncode == 0, result.stderr
    conf = str(home / ".config/pimux/tmux.conf")
    tmux("source-file", conf)
    first = tmux("show-options", "-s", "terminal-features")
    tmux("source-file", conf)
    assert tmux("show-options", "-s", "terminal-features") == first
    # tmux accepts syntactically invalid nested formats; also evaluate the footer.
    footer = tmux("show-options", "-gqv", "status-format[1]")
    assert tmux("display-message", "-p", "-t", "=seed:", footer)
    # Loading a personal theme must preserve existing sessions and panes.
    assert tmux("list-sessions", "-F", "#{session_name}") == "seed"
    assert tmux("list-panes", "-t", "=seed", "-F", "#{pane_dead}") == "0"


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux SSH helper uses /proc and /etc/machine-id')
@pytest.mark.parametrize('ordinary', [False, True])
def test_picker_create_uses_the_installed_theme_only_on_a_new_pimux_server(server, monkeypatch, ordinary):
    import remote_workspace

    env, tmux = server
    monkeypatch.setenv('TMUX_TMPDIR', env['TMUX_TMPDIR'])
    home = Path.home()
    assert install(home).returncode == 0
    (home / '.config/pimux/language').write_text('zh\n')
    other = tmux('list-panes', '-a', '-F', '#{pid} #{pane_pid} #{prefix}')
    assert remote_workspace.server_instance('pimux') is None
    if ordinary:
        tmux('-L', 'pimux', '-f', '/dev/null', 'new-session', '-d', '-s', 'ordinary', 'sleep 60')
    try:
        for name in ('实验 一', 'experiment two'):
            sid = remote_workspace.perform(dict(operation='create', socket='pimux', name=name,
                                                instance=remote_workspace.server_instance('pimux')))
            assert re.fullmatch(r'\$\d+', sid)
            status = tmux('-L', 'pimux', 'display', '-p', '-t', sid + ':',
                          '#{session_name} #{prefix} #{@pimux_language}')
            assert status == name + (' C-b' if ordinary else ' C-a zh')
            hints = tmux('-L', 'pimux', 'show', '-gqv', '@pimux_hint_side')
            assert not hints if ordinary else '左右分屏' in hints
        assert tmux('list-panes', '-a', '-F', '#{pid} #{pane_pid} #{prefix}') == other
    finally:
        subprocess.run(['tmux', '-L', 'pimux', 'kill-server'], env=env, capture_output=True)


@pytest.mark.parametrize("width", [40, 80, 160])
@pytest.mark.parametrize("language,detach", [("en", "detach"), ("zh", "离开")])
def test_status_footer_shows_direct_actions_and_preserves_context(tmp_path, server, width, language, detach):
    env, tmux = server
    directory = tmp_path / ("project-" * 30 if language == "en" else "项目目录" * 20)
    directory.mkdir()
    # A long ASCII/CJK path exercises the footer's displayed-width reservation.
    tmux("respawn-pane", "-k", "-t", "=seed:", "-c", str(directory), "sleep", "60")
    tmux("source-file", str(SOURCE / "config/tmux.conf"))
    tmux("set-option", "-g", "@pimux_language", language)
    tmux("set-option", "-g", "status-right", "")
    pane = tmux("display-message", "-p", "-t", "=seed:", "#{pane_id}")
    pid = tmux("display-message", "-p", "-t", pane, "#{pane_pid}")
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, width, 0, 0))
    client = subprocess.Popen(["tmux", "attach-session", "-t", "=seed"], env=env,
                              stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    output = bytearray()

    def wait_for(condition):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if condition():
                return
            if select.select([master], [], [], .05)[0]:
                output.extend(os.read(master, 65536))
        pytest.fail(output.decode(errors="replace")[-1500:])

    def rendered(option):
        return re.sub(r"#\[[^]]*\]", "", tmux("list-clients", "-F", f"#{{E:{option}}}"))

    def footer_width():
        return int(tmux("list-clients", "-F", "#{w:#{E:status-format[1]}}"))

    try:
        wait_for(lambda: tmux("list-clients", "-F", "#{session_name}") == "seed")
        assert tmux("list-clients", "-F", "#{client_width}") == str(width)
        if width >= 80:
            machine = tmux("list-clients", "-F", "#{q|h|;=/12/…:host_short}")
            tmux("set-environment", "-t", "seed", "SSH_CONNECTION", "192.0.2.1 4242 192.0.2.2 22")
            assert "SSH " + machine + " / seed" in rendered("status-left")
            tmux("set-environment", "-t", "seed", "-r", "SSH_CONNECTION")
            local = "Local" if language == "en" else "本机"
            assert local + " " + machine + " / seed" in rendered("status-left")
        normal = rendered("@pimux_hint_normal")
        assert normal.startswith("Ctrl-a") and f"d {detach}" in normal
        assert all(key in normal for key in (" v ", " - "))
        if width >= 80:
            for label in (("Split →", "Split ↓", "Zoom", "List", "More") if language == "en"
                          else ("左右分屏", "上下分屏", "放大", "会话", "更多")):
                assert label in normal
        if width >= 100:
            assert "g GPU" in normal and " c " in normal
        footer = rendered("status-format[1]")
        assert footer.endswith(normal)
        assert str(directory) not in footer
        assert directory.name[-5:] in footer
        assert 0 < footer_width() <= width
        for _ in range(2):
            os.write(master, b"\x01")
            wait_for(lambda: tmux("list-clients", "-F", "#{client_prefix}") == "1")
            prefix = rendered("status-format[1]")
            assert prefix != footer and "Ctrl-a" in prefix
            for key in ("c ", ", ", "x ", "Esc"):
                assert key in prefix
            assert 0 < footer_width() <= width
            os.write(master, b"\x1b")
            wait_for(lambda: tmux("list-clients", "-F", "#{client_prefix}") == "0")
            assert rendered("status-format[1]") == footer

        # Contextual mode hints take precedence over the action bar.
        tmux("copy-mode", "-t", pane)
        assert "[COPY]" in rendered("status-format[1]")
        assert 'range=user|pm-' not in tmux('list-clients', '-F', '#{E:status-format[1]}')
        tmux("send-keys", "-t", pane, "-X", "cancel")
        assert rendered("status-format[1]") == footer
        os.write(master, b"\x01d")
        wait_for(lambda: client.poll() is not None)
        assert client.returncode == 0
        assert tmux("display-message", "-p", "-t", pane, "#{pane_pid} #{pane_dead}") == f"{pid} 0"
    finally:
        if client.poll() is None:
            client.terminate()
            client.wait(timeout=5)
        os.close(master)
        os.close(slave)


@pytest.mark.parametrize('language', ['en', 'zh'])
@pytest.mark.parametrize('columns', [40, 80, 160])
def test_status_footer_expands_path_and_prefix_at_supported_widths(tmp_path, server, preview_terminals, language, columns):
    env, tmux = server
    start, wait_for = preview_terminals
    cwd = tmp_path / 'TQ7' if columns == 80 else tmp_path / 'terminal path TQ7'
    cwd.mkdir()
    tmux('source-file', str(SOURCE / 'config/tmux.conf'))
    tmux('set-option', '-g', '@pimux_language', language)
    tmux('set-option', '-g', 'status-left', 'COMPAT-READY')
    window, pane = tmux('new-window', '-t', 'seed', '-c', str(cwd), '-P', '-F',
                        '#{window_id} #{pane_id}', 'sleep 60').split()
    before = tmux('list-panes', '-a', '-F', '#{pane_id}:#{pane_pid}:#{pane_dead}')
    client = start(['tmux', 'attach-session', '-t', 'seed'], env)
    fcntl.ioctl(client[2], termios.TIOCSWINSZ, struct.pack('HHHH', 32, columns, 0, 0))
    wait_for(lambda: b'COMPAT-READY' in client[3])
    wait_for(lambda: tmux('list-clients', '-F', '#{client_width}') == str(columns))

    def footer():
        return tmux('list-clients', '-F', '#{E:status-format[1]}')

    normal = footer()
    assert 'TQ7' in normal, normal
    if columns == 80:
        assert '…/TQ7' in normal
        tmux('set-environment', '-t', 'seed', 'HOME', str(tmp_path.resolve()))
        assert '~/TQ7' in footer()
        tmux('set-environment', '-t', 'seed', 'HOME', str(cwd.resolve()))
        assert tmux('list-clients', '-F', '#{E:@pimux_hint_path}') == '~'
        tmux('set-environment', '-t', 'seed', 'HOME', env['HOME'])
    assert 'Ctrl-a' in normal and ('detach' if language == 'en' else '离开') in normal
    os.write(client[1], b'\x01')
    wait_for(lambda: tmux('list-clients', '-F', '#{client_prefix}') == '1')
    prefix = footer()
    assert 'Ctrl-a' in prefix and 'Esc' in prefix, prefix
    os.write(client[1], b'\x1b')
    wait_for(lambda: tmux('list-clients', '-F', '#{client_prefix}') == '0')
    assert 'TQ7' in footer()
    assert tmux('display-message', '-p', '-t', 'seed:', '#{window_id}:#{pane_id}') == f'{window}:{pane}'
    assert tmux('list-panes', '-a', '-F', '#{pane_id}:#{pane_pid}:#{pane_dead}') == before


def test_concurrent_create_exact_name_and_preserve_existing_window(tmp_path, server):
    env, tmux = server
    cwd = tmp_path / "project 'quoted'; literal"
    cwd.mkdir()
    # Leave attachment out of this lifecycle regression, retaining real tmux calls.
    call = '''source "$1"
require_terminal() { :; }
tmux() {
    if [[ $1 == attach-session ]]; then return; fi
    command tmux "$@"
}
ensure_session "$2"
'''
    args = ["bash", "-c", call, "test", str(SOURCE / "bin/pimux"), "agents"]
    calls = [subprocess.Popen(args, cwd=cwd, env=env, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
             for _ in range(4)]
    for process in calls:
        output, error = process.communicate(timeout=10)
        assert process.returncode == 0, output + error
    assert tmux("list-sessions", "-F", "#{session_name}").splitlines().count("agents") == 1
    assert tmux("display-message", "-p", "-t", "=agents:", "#{pane_current_path}") == str(cwd)
    tmux("new-window", "-t", "=agents:", "-n", "review", "-c", str(cwd))
    window = tmux("display-message", "-p", "-t", "=agents:", "#{window_id}")
    subprocess.run(args, env=env, cwd=tmp_path, check=True)
    assert tmux("display-message", "-p", "-t", "=agents:", "#{window_id}") == window
    # Prefix matches must not cause attachment to a different session.
    subprocess.run([*args[:-1], "agent"], env=env, cwd=tmp_path, check=True)
    assert tmux("display-message", "-p", "-t", "=agent:", "#{session_name}") == "agent"


def test_noninteractive_entry_is_read_only(server):
    env, tmux = server
    result = subprocess.run([str(SOURCE / "bin/pimux"), "-n", "new-project"], env=env,
                            text=True, capture_output=True)
    assert result.returncode != 0
    assert tmux("list-sessions", "-F", "#{session_name}") == "seed"


def test_background_tmux_manages_exact_windows_without_a_terminal(tmp_path, server):
    env, tmux = server
    before = tmux("list-panes", "-a", "-F", "#{pane_id} #{pane_pid}")
    focus_format = "#{window_id} #{pane_id} #{pane_mode}"
    focus_before = tmux("display-message", "-p", "-t", "=seed:", focus_format)
    directory = tmp_path / "experiment 'quoted'; $literal"
    directory.mkdir()

    def call(*args):
        return subprocess.run([str(SOURCE / "bin/pimux"), "tmux", *args], env=env,
                              text=True, capture_output=True)

    assert call().returncode == 2
    created = call("new-window", "-d", "-t", "=seed:", "-n", "experiment 'one'; $literal",
                   "-c", str(directory), "-P", "-F", "#{window_id} #{pane_id}",
                   "sh", "-c", "printf '%s\\n' 'background output'; exec sleep 60")
    assert created.returncode == 0, created.stderr
    window, pane = created.stdout.strip().split()
    assert window.startswith("@") and pane.startswith("%")
    pid = tmux("display-message", "-p", "-t", pane, "#{pane_pid}")
    if sys.platform == 'darwin':
        observed = subprocess.check_output(['/usr/sbin/lsof', '-a', '-p', pid, '-d', 'cwd', '-Fn'], text=True)
        assert f'n{directory}\n' in observed
    else:
        assert Path(f"/proc/{pid}/cwd").readlink() == directory
    renamed = call("rename-window", "-t", window, "evaluation 'two'")
    assert renamed.returncode == 0, renamed.stderr
    metadata = call("display-message", "-p", "-t", pane, "#{window_id}\t#{window_name}")
    assert metadata.stdout == f"{window}\tevaluation 'two'\n"
    assert not metadata.stderr
    # Inspecting a background terminal must not attach, select it or enter copy mode.
    # Compare the native capture result rather than assuming tmux's whitespace.
    capture_args = ("capture-pane", "-p", "-t", pane, "-S", "-100")
    deadline = time.monotonic() + 5
    while "background output" not in tmux(*capture_args) and time.monotonic() < deadline:
        time.sleep(.05)
    native_capture = subprocess.run(["tmux", *capture_args], env=env,
                                    text=True, capture_output=True)
    capture = call(*capture_args)
    assert "background output" in capture.stdout
    assert (capture.returncode, capture.stdout, capture.stderr) == (
        native_capture.returncode, native_capture.stdout, native_capture.stderr)
    assert tmux("display-message", "-p", "-t", "=seed:", focus_format) == focus_before
    assert not tmux("display-message", "-p", "-t", pane, "#{pane_mode}")
    assert tmux("display-message", "-p", "-t", pane, "#{pane_pid}") == pid
    native_error = subprocess.run(["tmux", "list-panes", "-t", "@999999999"], env=env,
                                  text=True, capture_output=True)
    error = call("list-panes", "-t", "@999999999")
    assert error.returncode == native_error.returncode != 0
    assert (error.stdout, error.stderr) == (native_error.stdout, native_error.stderr)
    closed = call("kill-window", "-t", window)
    assert closed.returncode == 0, closed.stderr
    assert tmux("list-panes", "-a", "-F", "#{pane_id} #{pane_pid}") == before


@pytest.mark.parametrize('signum', [signal.SIGINT, signal.SIGTERM])
def test_native_passthrough_cancellation_matches_tmux(server, signum):
    env, tmux = server
    results = []
    before = tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}')
    for index, prefix in enumerate((['tmux'], [str(SOURCE / 'bin/pimux'), 'tmux'])):
        channel = f'held-by-test-{index}'
        tmux('wait-for', '-L', channel)
        process = subprocess.Popen([*prefix, 'display-message', '-p', 'native-ready', ';',
                                    'wait-for', '-L', channel], env=env,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            assert select.select([process.stdout], [], [], 5)[0]
            assert process.stdout.readline() == b'native-ready\n'
            process.send_signal(signum)
            if signum == signal.SIGINT:
                # Native tmux ignores SIGINT once initialized; release both
                # calls identically instead of asserting an early-startup race.
                tmux('wait-for', '-U', channel)
            out, error = process.communicate(timeout=5)
            results.append((process.returncode, out, error))
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=3)
    assert results[0] == results[1]
    assert tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}') == before


@pytest.mark.parametrize("close_original", [False, True])
def test_independent_view_shares_programs_and_preserves_last_reference(tmp_path, server, close_original):
    env, tmux = server
    tmux("source-file", str(SOURCE / "config/tmux.conf"))
    tmux("set-option", "-g", "@pimux_launcher", str(SOURCE / "bin/pimux"))
    original = tmux("display-message", "-p", "-t", "=seed:", "#{window_id}")
    original_pane = tmux("list-panes", "-t", "=seed:", "-F", "#{pane_id} #{pane_pid}")
    cwd = tmp_path / "project" / "leaf"
    cwd.mkdir(parents=True)
    second = tmux("new-window", "-d", "-t", "=seed:", "-n", "review", "-c", str(cwd), "-P", "-F", "#{window_id}")
    clients = []
    output = bytearray()

    def start(*args):
        master, slave = os.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 160, 0, 0))
        process = subprocess.Popen([str(SOURCE / "bin/pimux"), *args], env=env,
                                   stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        clients.append((process, master, slave))
        return process, master

    def wait_for(condition):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if condition():
                return
            for fd in select.select([item[1] for item in clients], [], [], 0.05)[0]:
                output.extend(os.read(fd, 65536))
        pytest.fail(output.decode(errors="replace")[-1500:])

    try:
        first_client, first_tty = start("-n", "seed")
        wait_for(lambda: bool(tmux("list-clients", "-F", "#{session_id}")))
        first_view = tmux("list-clients", "-F", "#{session_id}")
        view_client, view_tty = start("-n", "seed")
        wait_for(lambda: len(tmux("list-clients", "-F", "#{session_id}").splitlines()) == 2)
        view = next(line.split()[0] for line in tmux(
            "list-sessions", "-F", "#{session_id} #{@pimux_view}"
        ).splitlines() if line.endswith(" seed") and line.split()[0] != first_view)
        tmux("select-window", "-t", f"{view}:{second}")
        assert tmux("display-message", "-p", "-t", "=seed:", "#{window_id}") == original
        assert tmux("display-message", "-p", "-t", f"{view}:", "#{window_id}") == second
        listing = subprocess.check_output([str(SOURCE / "bin/pimux"), "ls"], env=env, text=True)
        assert len(listing.splitlines()) == 2 and "~view-" not in listing
        caller_env = {**env, "TMUX_PANE": original_pane.split()[0]}
        caller = subprocess.run(["bash", "-c", 'source "$1"; current_client', "test", str(SOURCE / "bin/pimux")],
                                env=caller_env, capture_output=True, text=True)
        assert caller.returncode == 0
        assert caller.stdout.strip() == tmux("list-clients", "-t", first_view, "-F", "#{client_name}")
        tmux("select-window", "-t", f"{view}:{original}")
        ambiguous = subprocess.run(["bash", "-c", 'source "$1"; current_client', "test", str(SOURCE / "bin/pimux")],
                                   env=caller_env, capture_output=True, text=True)
        assert ambiguous.returncode != 0
        tmux("select-window", "-t", f"{view}:{second}")

        # Entering another session through the menu must keep this client's view
        # independent; opening the manager must not put a shared pane into a mode.
        tmux("new-session", "-d", "-s", "target")
        client_name = tmux("list-clients", "-t", view, "-F", "#{client_name}")
        output.clear()
        os.write(view_tty, b"\x01h")
        wait_for(lambda: "工作终端".encode() in output)
        os.write(view_tty, b"s")
        wait_for(lambda: "会话管理".encode() in output)
        assert not tmux("display-message", "-p", "-t", f"{first_view}:", "#{pane_mode}")
        os.write(view_tty, b"\x1b[B\r")
        wait_for(lambda: "target" in tmux("list-clients", "-F", "#{@pimux_view}"))
        assert tmux("display-message", "-p", "-t", f"{first_view}:", "#{window_id}") == original
        wait_for(lambda: "__manager" not in tmux("show-messages", "-J"))
        os.write(view_tty, b"\x01L")
        wait_for(lambda: tmux("list-clients", "-F", "#{@pimux_view}").splitlines() == ["seed", "seed"])
        view = next(line.split()[1] for line in tmux(
            "list-clients", "-F", "#{client_name} #{session_id}"
        ).splitlines() if line.split()[0] == client_name)
        tmux("kill-session", "-t", "=target")
        tmux("rename-window", "-t", f"{view}:{second}", "shared")
        assert tmux("display-message", "-p", "-t", f"=seed:{second}", "#{window_name}") == "shared"
        tmux("kill-window", "-t", f"{view}:{second}")
        assert tmux("list-windows", "-t", "=seed", "-F", "#{window_id}") == original
        assert tmux("list-windows", "-t", view, "-F", "#{window_id}") == original

        os.write(first_tty, b"\x01d")
        wait_for(lambda: first_client.poll() is not None)
        if close_original:
            tmux("kill-session", "-t", "=seed")
        os.write(view_tty, b"\x01d")
        wait_for(lambda: view_client.poll() is not None)
        assert first_client.returncode == view_client.returncode == 0
        # With the original gone, leaving the final view must still keep its shell.
        remaining = view if close_original else "=seed"
        assert tmux("list-panes", "-t", remaining, "-F", "#{pane_id} #{pane_pid}") == original_pane
        assert len(tmux("list-sessions", "-F", "#{session_id}").splitlines()) == 1
    finally:
        for process, master, slave in clients:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                wait_terminal(process, master, timeout=5)
            os.close(master)
            os.close(slave)


def test_runtime_routes_new_and_system_servers_separately(server):
    env, tmux = server
    runtime = Path(env["PIMUX_RUNTIME_FILE"])
    runtime.write_text(f"{shutil.which('tmux')}\npimux-3.8\n{shutil.which('tmux')}\n")
    tmux("-L", "pimux-3.8", "-f", "/dev/null", "new-session", "-d", "-s", "fresh")
    try:
        # A read-only command from an old pane must still address the selected server.
        env["TMUX"] = tmux("display-message", "-p", "#{socket_path},#{pid},0")
        env["TMUX_PANE"] = "%9999"
        fresh = subprocess.run([str(SOURCE / "bin/pimux"), "ls"], env=env,
                               text=True, capture_output=True, check=True)
        old = subprocess.run([str(SOURCE / "bin/pimux"), "--system", "ls"], env=env,
                             text=True, capture_output=True, check=True)
        assert "fresh" in fresh.stdout and "seed" not in fresh.stdout
        assert "seed" in old.stdout and "fresh" not in old.stdout
        for flags, expected in (([], "fresh"), (["--system"], "seed")):
            background = subprocess.run(
                [str(SOURCE / "bin/pimux"), *flags, "tmux", "list-sessions", "-F", "#{session_name}"],
                env=env, text=True, capture_output=True, check=True,
            )
            assert background.stdout.strip() == expected
        diagnostics = subprocess.run([str(SOURCE / "bin/pimux"), "doctor"], env=env,
                                     text=True, capture_output=True, check=True)
        pid = tmux("-L", "pimux-3.8", "display-message", "-p", "#{pid}")
        assert f"PID {pid}" in diagnostics.stdout
        # Theme updates must reach pimux on both servers, leaving other sessions alone.
        tmux("new-session", "-d", "-s", "personal")
        tmux("set-option", "-t", "personal", "status-right", "personal status")
        personal_options = tmux("show-options", "-t", "personal")
        for options, session in (([], "seed"), (["-L", "pimux-3.8"], "fresh")):
            tmux(*options, "set-option", "-t", session, "@pimux_launcher", str(SOURCE / "bin/pimux"))
            tmux(*options, "set-option", "-t", session, "status-right", "")
        managed_env = dict(env, TMUX_PANE=tmux("display-message", "-p", "-t", "=seed:", "#{pane_id}"))
        background = subprocess.run(
            [str(SOURCE / "bin/pimux"), "tmux", "display-message", "-p", "#{socket_path}"],
            env=managed_env, text=True, capture_output=True, check=True,
        )
        assert background.stdout.strip() == env["TMUX"].split(",", 1)[0]
        before = tmux("list-panes", "-a", "-F", "#{pane_id} #{pane_pid}")
        subprocess.run(
            ["bash", "-c", 'source "$1"; configure_runtime true; reload_config',
             "test", str(SOURCE / "bin/pimux")], env=env, check=True, capture_output=True,
        )
        for options, session in (([], "seed"), (["-L", "pimux-3.8"], "fresh")):
            assert "__gpu-status" in tmux(*options, "show-options", "-qv", "-t", session, "status-right")
            assert "split-window -h" in tmux(*options, "list-keys", "-T", "prefix", "v")
            pane = tmux(*options, "display-message", "-p", "-t", session, "#{pane_id}")
            tmux(*options, "set-option", "-p", "-t", pane, "@pimux_command_status", "7")
            assert "#[reverse]" in tmux(*options, "display-message", "-p", "-t", session, "#{E:status-format[0]}")
        assert tmux("show-options", "-qv", "-t", "personal", "status-right") == "personal status"
        assert tmux("show-options", "-t", "personal") == personal_options
        assert tmux("list-panes", "-a", "-F", "#{pane_id} #{pane_pid}") == before
    finally:
        tmux("-L", "pimux-3.8", "kill-server")


def test_shared_server_reload_and_short_command_preserve_other_sessions(server):
    env, tmux = server
    # Explicit personal preference: native tmux defaults differ by version.
    tmux('set-option', '-g', 'mouse', 'off')
    Path(env['PIMUX_RUNTIME_FILE']).write_text(
        f"{shutil.which('tmux')}\npimux\n{shutil.which('tmux')}\n"
    )
    tmux('new-session', '-d', '-s', 'personal')
    tmux('set-option', '-t', 'seed', '@pimux_launcher', str(SOURCE / 'bin/pimux'))
    tmux('bind-key', '-r', 'g', 'set-option', '@original_gpu_key', 'used')
    tmux('bind-key', 'v', 'set-option', '@original_split_key', 'used')
    tmux('bind-key', '｜', 'set-option', '@original_fullwidth_split_key', 'used')
    tmux('bind-key', '-n', 'MouseUp1Status', 'set-option', '@original_status_click', 'used')
    status_key = tmux('list-keys', '-T', 'root', 'MouseUp1Status')
    tmux('unbind-key', 'h')
    global_before = tmux('show-options', '-g')
    personal_before = tmux('show-options', '-t', 'personal')
    panes_before = tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}')
    env['TMUX'] = tmux('display-message', '-p', '-t', 'seed', '#{socket_path},#{pid},0')
    env['TMUX_PANE'] = tmux('display-message', '-p', '-t', 'seed', '#{pane_id}')
    # No --system is needed inside a managed workspace on the older server.
    listing = subprocess.run([str(SOURCE / 'bin/pimux'), 'ls'], env=env,
                             capture_output=True, text=True, check=True)
    assert 'seed' in listing.stdout and 'personal' in listing.stdout
    for _ in range(2):
        subprocess.run([str(SOURCE / 'bin/pimux'), 'reload'], env=env,
                       capture_output=True, text=True, check=True)
        assert tmux('show-options', '-gqv', '@pimux_fallback_gpu') == 'set-option @original_gpu_key used'
        assert tmux('show-options', '-gqv', '@pimux_fallback_menu') == ''
    globals_after = '\n'.join(line for line in tmux('show-options', '-g').splitlines()
                              if not line.startswith('@pimux_fallback_'))
    assert globals_after == global_before
    assert tmux('show-options', '-t', 'personal') == personal_before
    assert tmux('show-options', '-qv', '-t', 'seed', 'prefix') == 'C-a'
    assert tmux('show-options', '-qv', '-t', 'seed', 'mouse') == 'on'
    assert tmux('show-options', '-Aqv', '-t', 'personal', 'mouse') == 'off'
    assert tmux('show-options', '-qv', '-t', 'seed', 'status-interval') == '5'
    assert tmux('list-keys', '-T', 'root', 'MouseUp1Status') == status_key
    assert 'range=user|pm-' not in tmux('display-message', '-p', '-t', 'seed', '#{E:status-format[1]}')
    assert tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}') == panes_before

    # The same physical keys retain their original behavior in an ordinary session.
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 30, 140, 0, 0))
    client_env = {key: value for key, value in env.items() if key not in ('TMUX', 'TMUX_PANE')}
    client = subprocess.Popen(['tmux', 'attach-session', '-t', 'personal'], env=client_env,
                              stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    try:
        output = bytearray()

        def drain():
            if select.select([master], [], [], .05)[0]:
                output.extend(os.read(master, 65536))

        deadline = time.monotonic() + 5
        while b'personal' not in output and time.monotonic() < deadline:
            drain()
        assert b'personal' in output, output
        for key, option in ((b'v', '@original_split_key'), ('｜'.encode(), '@original_fullwidth_split_key')):
            os.write(master, b'\x02')
            deadline = time.monotonic() + 5
            while tmux('list-clients', '-F', '#{client_prefix}') != '1' and time.monotonic() < deadline:
                drain()
            assert tmux('list-clients', '-F', '#{client_prefix}') == '1'
            os.write(master, key)
            deadline = time.monotonic() + 5
            while tmux('show-options', '-qv', '-t', 'personal', option) != 'used' and time.monotonic() < deadline:
                drain()
            assert tmux('show-options', '-qv', '-t', 'personal', option) == 'used', (
                tmux('list-keys', '-T', 'prefix', key.decode()),
                tmux('list-sessions', '-F', '#{session_name}:#{@pimux_launcher}'),
            )
        os.write(master, b'\x02')
        deadline = time.monotonic() + 5
        while tmux('list-clients', '-F', '#{client_prefix}') != '1' and time.monotonic() < deadline:
            drain()
        assert tmux('list-clients', '-F', '#{client_prefix}') == '1'
        os.write(master, b'g')
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if tmux('show-options', '-qv', '-t', 'personal', '@original_gpu_key') == 'used':
                break
            drain()
        assert tmux('show-options', '-qv', '-t', 'personal', '@original_gpu_key') == 'used', (
            tmux('show-options', '-Aqv', '-t', 'personal', 'prefix'),
            tmux('list-clients', '-F', '#{session_name} #{client_key_table} #{client_prefix}'),
            tmux('list-keys', '-T', 'prefix', 'g'),
            tmux('list-sessions', '-F', '#{session_name}:#{@original_gpu_key}'),
        )
    finally:
        os.killpg(client.pid, signal.SIGTERM)
        wait_terminal(client, master, timeout=5)
        os.close(master)
        os.close(slave)


@pytest.mark.parametrize('columns,language', [(40, 'en'), (80, 'zh'), (112, 'en')])
def test_footer_clicks_split_the_right_client_and_leave_processes_running(
        tmp_path, server, preview_terminals, nvidia_gpu_source, columns, language):
    from rich.cells import cell_len

    env, tmux = server
    start, wait_for = preview_terminals
    cwd = tmp_path / 'project 研究 #1'
    cwd.mkdir()
    tmux('respawn-pane', '-k', '-t', '=seed:', '-c', str(cwd), 'sleep 90')
    native = tmux('list-keys', '-T', 'root', 'MouseDown1Status')
    for _ in range(2):
        tmux('source-file', str(SOURCE / 'config/tmux.conf'))
    assert tmux('list-keys', '-T', 'root', 'MouseDown1Status') == native
    if not tmux('show-options', '-gqv', '@pimux_toolbar'):
        pytest.skip('user-defined status ranges require tmux 3.4 or later')
    tmux('set', '-g', 'default-command', 'sleep 90')
    tmux('set', '-g', '@pimux_language', language)
    Path(env['PIMUX_LANGUAGE_FILE']).write_text(language + '\n')
    tmux('set', '-g', '@pimux_launcher', str(nvidia_gpu_source / 'bin/pimux'))
    tmux('set', '-g', 'status-right', '')
    tmux('set', '-g', 'status-left', 'READY-#S ')
    tmux('new-session', '-d', '-s', 'peer', 'sleep 90')
    before = set(tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}').splitlines())
    first = start(['tmux', 'attach-session', '-t', 'seed'], env)
    fcntl.ioctl(first[2], termios.TIOCSWINSZ, struct.pack('HHHH', 24, columns, 0, 0))
    wait_for(lambda: b'READY-seed' in first[3] and tmux('list-clients', '-F', '#{client_width}') == str(columns))
    peer = start(['tmux', 'attach-session', '-t', 'peer'], env)
    wait_for(lambda: b'READY-peer' in peer[3])

    def state(fmt):
        return tmux('list-clients', '-f', '#{==:#{session_name},seed}', '-F', fmt)

    def click(key):
        # Read the actual localized cell widths, including wide labels.
        rendered = state('#{E:@pimux_hint_normal}')
        bar = re.sub(r'#\[[^]]*\]', '', rendered)
        index = bar.index(' ' + key + ' ') + 1
        col = columns - int(state('#{w:#{E:@pimux_hint_normal}}')) + cell_len(bar[:index]) + 1
        assert 0 < col <= columns
        os.write(first[1], f'\x1b[<0;{col};24M\x1b[<0;{col};24m'.encode())

    click('v')
    wait_for(lambda: state('#{window_panes}') == '2')
    assert int(state('#{pane_left}')) > 0 and state('#{pane_top}') == '0'
    assert Path(state('#{pane_current_path}')).samefile(cwd)
    click('-')
    wait_for(lambda: state('#{window_panes}') == '3')
    assert int(state('#{pane_left}')) > 0 and int(state('#{pane_top}')) > 0
    assert Path(state('#{pane_current_path}')).samefile(cwd)
    if columns >= 80:
        click('z')
        wait_for(lambda: state('#{window_zoomed_flag}') == '1')
        assert ('还原' if language == 'zh' else 'Back') in state('#{E:status-format[1]}')
        click('z')
        wait_for(lambda: state('#{window_zoomed_flag}') == '0')
    if columns == 80:
        for action, title in [('s', '会话管理'), ('h', '工作终端')]:
            first[3].clear()
            click(action)
            wait_for(lambda: title.encode() in first[3])
            assert title.encode() not in peer[3]
            first[3].clear()
            os.write(first[1], b'q')
            wait_for(lambda: b'READY-seed' in first[3])
    if columns >= 100:
        first[3].clear()
        click('g')
        wait_for(lambda: 'PiMux · GPU'.encode() in first[3])
        assert 'PiMux · GPU'.encode() not in peer[3]
        first[3].clear()
        os.write(first[1], b'q')
        wait_for(lambda: b'READY-seed' in first[3])
        click('c')
        wait_for(lambda: state('#{session_windows}') == '2')
        assert state('#{window_name}') == 'shell' and Path(state('#{pane_current_path}')).samefile(cwd)
    click('d')
    wait_for(lambda: first[0].poll() is not None)
    assert first[0].returncode == 0 and peer[0].poll() is None
    assert tmux('list-clients', '-F', '#{session_name} #{window_panes}') == 'peer 1'
    assert before <= set(tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}').splitlines())


@pytest.mark.parametrize('pipe_key', ['|', '｜'], ids=['ascii', 'fullwidth'])
def test_nested_splits_work_with_letter_pipe_and_menu_shortcuts(server, pipe_key):
    env, tmux = server
    tmux('set-environment', '-g', 'PIMUX_RUNTIME_FILE', env['PIMUX_RUNTIME_FILE'])
    tmux('set-environment', '-g', 'PIMUX_LANGUAGE_FILE', env['PIMUX_LANGUAGE_FILE'])
    before = set(tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}').splitlines())
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 36, 120, 0, 0))
    client = subprocess.Popen([str(SOURCE / 'bin/pimux'), '-n', 'seed'], env=env,
                              stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    output = bytearray()

    def wait_for(condition):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if condition():
                return
            if select.select([master], [], [], .04)[0]:
                output.extend(os.read(master, 65536))
        pytest.fail(output.decode(errors='replace')[-1500:])

    def panes():
        return tmux('list-panes', '-t', 'seed', '-F', '#{pane_id}').splitlines()

    def prefix(key):
        os.write(master, b'\x01')
        wait_for(lambda: tmux('list-clients', '-F', '#{client_prefix}') == '1')
        os.write(master, key)

    try:
        wait_for(lambda: '离开'.encode() in output)
        prefix(b'-')
        wait_for(lambda: len(panes()) == 2)
        parent = tmux('list-clients', '-F', '#{pane_id}')
        parent_width, parent_height, parent_top = map(int, tmux(
            'display-message', '-p', '-t', parent, '#{pane_width} #{pane_height} #{pane_top}').split())
        prefix(b'v')
        wait_for(lambda: len(panes()) == 3)
        pieces = [list(map(int, row.split())) for row in tmux(
            'list-panes', '-t', 'seed', '-F', '#{pane_width} #{pane_height} #{pane_top}').splitlines()]
        nested = [row for row in pieces if row[2] == parent_top]
        assert len(nested) == 2 and all(row[1] == parent_height for row in nested)
        assert sum(row[0] for row in nested) + 1 == parent_width
        prefix(b'-')
        wait_for(lambda: len(panes()) == 4)
        prefix(pipe_key.encode())
        wait_for(lambda: len(panes()) == 5)
        output.clear()
        prefix(b'h')
        wait_for(lambda: '工作终端'.encode() in output)
        os.write(master, pipe_key.encode())
        wait_for(lambda: len(panes()) == 6)
        assert before <= set(tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}').splitlines())
    finally:
        subprocess.run(['tmux', 'detach-client', '-t', os.ttyname(slave)], env=env, capture_output=True)
        wait_terminal(client, master, timeout=5)
        os.close(master)
        os.close(slave)


def test_cross_server_entry_refuses_before_creating_session(server):
    env, tmux = server
    Path(env["PIMUX_RUNTIME_FILE"]).write_text(
        f"{shutil.which('tmux')}\npimux-3.8\n{shutil.which('tmux')}\n"
    )
    env["TMUX"] = tmux("display-message", "-p", "#{socket_path},#{pid},0")
    env["TMUX_PANE"] = "%0"
    master, slave = os.openpty()
    try:
        result = subprocess.run([str(SOURCE / "bin/pimux"), "-n", "agents"], env=env,
                                stdin=slave, stdout=slave, stderr=subprocess.PIPE,
                                text=True, timeout=5)
        assert result.returncode != 0
        assert "Ctrl-a d" in result.stderr
        assert tmux("list-sessions", "-F", "#{session_name}") == "seed"
        untouched = subprocess.run(["tmux", "-L", "pimux-3.8", "list-sessions"],
                                   env=env, capture_output=True)
        assert untouched.returncode != 0
    finally:
        os.close(master)
        os.close(slave)


@pytest.mark.parametrize("has_other_session", [True, False])
def test_manager_can_close_its_own_session(server, has_other_session):
    env, tmux = server
    tmux("source-file", str(SOURCE / "config/tmux.conf"))
    tmux("set-option", "-g", "@pimux_launcher", str(SOURCE / "bin/pimux"))
    kept_pane = tmux("list-panes", "-t", "=seed:", "-F", "#{pane_id} #{pane_pid}")
    tmux("new-session", "-d", "-s", "self")
    if not has_other_session:
        tmux("kill-session", "-t", "=seed")
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 120, 0, 0))
    client = subprocess.Popen([str(SOURCE / "bin/pimux"), "-n", "self"], env=env, stdin=slave,
                              stdout=slave, stderr=slave, start_new_session=True)
    peer_master, peer_slave = os.openpty()
    fcntl.ioctl(peer_slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 120, 0, 0))
    peer = subprocess.Popen([str(SOURCE / "bin/pimux"), "-n", "self"], env=env, stdin=peer_slave,
                            stdout=peer_slave, stderr=peer_slave, start_new_session=True)
    output = bytearray()

    def wait_for(condition):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if condition():
                return
            for fd in select.select([master, peer_master], [], [], 0.05)[0]:
                data = os.read(fd, 65536)
                if fd == master:
                    output.extend(data)
        pytest.fail(output.decode(errors="replace")[-2000:])

    try:
        wait_for(lambda: len(tmux("list-clients", "-F", "#{session_name}").splitlines()) == 2)
        os.write(master, b"\x01s")
        wait_for(lambda: "会话管理".encode() in output)
        os.write(master, b"x")
        prompt = "关闭会话 self".encode()
        wait_for(lambda: prompt in output)
        os.write(master, b"n")
        tmux("has-session", "-t", "=self")
        output.clear()
        os.write(master, b"x")
        wait_for(lambda: prompt in output)
        os.write(master, b"y")
        wait_for(lambda: client.poll() is not None)
        assert client.returncode == 0, output.decode(errors="replace")[-1000:]
        wait_for(lambda: peer.poll() is not None)
        assert peer.returncode == 0
        if has_other_session:
            assert tmux("list-sessions", "-F", "#{session_name}") == "seed"
            assert tmux("list-panes", "-t", "=seed:", "-F", "#{pane_id} #{pane_pid}") == kept_pane
    finally:
        if client.poll() is None:
            os.killpg(client.pid, signal.SIGTERM)
            wait_terminal(client, master, timeout=5)
        os.close(master)
        os.close(slave)
        if peer.poll() is None:
            os.killpg(peer.pid, signal.SIGTERM)
            wait_terminal(peer, peer_master, timeout=5)
        os.close(peer_master)
        os.close(peer_slave)


@pytest.mark.parametrize('use_suggested_name', [False, True])
def test_empty_manager_creates_only_on_request_and_help_is_read_only(tmp_path, server, use_suggested_name):
    env, tmux = server
    project = tmp_path / 'experiment.v2'
    project.mkdir()
    expected = 'experiment-v2' if use_suggested_name else 'ls'
    tmux("kill-server")
    for args in (["-h"], ["ls"]):
        result = subprocess.run([str(SOURCE / "bin/pimux"), *args], env=env, text=True, capture_output=True)
        assert result.returncode == 0
    unknown = subprocess.run([str(SOURCE / "bin/pimux"), "arbitrary-name"], env=env, capture_output=True)
    assert unknown.returncode == 2
    assert subprocess.run(["tmux", "list-sessions"], env=env, capture_output=True).returncode != 0
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 120, 0, 0))
    client = subprocess.Popen([str(SOURCE / "bin/pimux")], env=env, stdin=slave,
                              stdout=slave, stderr=slave, start_new_session=True, cwd=project)
    output = bytearray()

    def wait_for(text):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if text.encode() in output:
                return
            if select.select([master], [], [], 0.05)[0]:
                output.extend(os.read(master, 65536))
        pytest.fail(output.decode(errors="replace")[-1500:])

    try:
        wait_for("会话管理")
        wait_for("暂无会话")
        assert "▌ + 新建会话".encode() in output and "本机".encode() in output
        assert subprocess.run(["tmux", "list-sessions"], env=env, capture_output=True).returncode != 0
        output.clear()
        os.write(master, b"\r")
        wait_for("会话名称")
        wait_for("experiment-v2")
        output.clear()
        os.write(master, b"\x15\r")
        wait_for("暂无会话")
        assert subprocess.run(["tmux", "list-sessions"], env=env, capture_output=True).returncode != 0
        output.clear()
        os.write(master, b"n")
        wait_for("会话名称")
        wait_for("experiment-v2")
        os.write(master, b"\x15bad.name\r")
        wait_for("不能")
        assert subprocess.run(["tmux", "list-sessions"], env=env, capture_output=True).returncode != 0
        output.clear()
        os.write(master, b"n")
        wait_for("会话名称")
        wait_for("experiment-v2")
        os.write(master, b"\r" if use_suggested_name else b"\x15ls\r")
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            result = subprocess.run(["tmux", "list-clients", "-F", "#{@pimux_view}"],
                                    env=env, capture_output=True, text=True)
            if result.stdout.strip() == expected:
                break
            if select.select([master], [], [], .05)[0]:
                output.extend(os.read(master, 65536))
        else:
            pytest.fail(output.decode(errors="replace")[-1500:])
        os.write(master, b"\x01d")
        assert wait_terminal(client, master, timeout=8) == 0
        assert tmux("list-sessions", "-F", "#{session_name}") == expected
        assert tmux('display-message', '-p', '-t', f'={expected}:', '#{pane_current_path}') == str(project)
        listing = subprocess.check_output([str(SOURCE / "bin/pimux"), "ls"], env=env, text=True)
        assert f"{expected}  " in listing and "~view-" not in listing
    finally:
        if client.poll() is None:
            os.killpg(client.pid, signal.SIGTERM)
            wait_terminal(client, master, timeout=5)
        os.close(master)
        os.close(slave)


def test_language_menu_persists_and_syncs_only_pimux_across_servers(server):
    env, tmux = server
    preference = Path(env["PIMUX_LANGUAGE_FILE"])
    preference.unlink()
    Path(env["PIMUX_RUNTIME_FILE"]).write_text(f"{shutil.which('tmux')}\nparallel\n{shutil.which('tmux')}\n")
    tmux("source-file", str(SOURCE / "config/tmux.conf"))
    tmux("new-session", "-d", "-s", "untouched")
    untouched = tmux("display-message", "-p", "-t", "=untouched:", "#{session_id}")
    tmux("set-option", "-t", untouched, "@pimux_launcher", "")
    original_options = tmux("show-options", "-t", untouched)
    tmux("-L", "parallel", "-f", "/dev/null", "new-session", "-d", "-s", "fresh")
    tmux("-L", "parallel", "source-file", str(SOURCE / "config/tmux.conf"))
    before = {socket: tmux("-L", socket, "list-panes", "-a", "-F", "#{pane_id} #{pane_pid}")
              for socket in ["default", "parallel"]}
    clients = []
    outputs = {}

    def start(*args):
        master, slave = os.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
        process = subprocess.Popen([str(SOURCE / "bin/pimux"), *args], env=env, stdin=slave,
                                   stdout=slave, stderr=slave, start_new_session=True)
        clients.append((process, master, slave))
        outputs[master] = bytearray()
        return process, master

    def wait_for(condition):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if condition():
                return
            for fd in select.select(list(outputs), [], [], 0.05)[0]:
                outputs[fd].extend(os.read(fd, 65536))
        pytest.fail("\n".join(data.decode(errors="replace")[-1200:] for data in outputs.values()))

    def change_language(tty, key, title):
        outputs[tty].clear()
        os.write(tty, b"\x01h")
        wait_for(lambda: title.encode() in outputs[tty])
        outputs[tty].clear()
        os.write(tty, b"l")
        wait_for(lambda: b"English" in outputs[tty] and "简体中文".encode() in outputs[tty])
        outputs[tty].clear()
        os.write(tty, key)

    try:
        help_text = subprocess.check_output([str(SOURCE / "bin/pimux"), "-h"], env=env, text=True)
        assert "Personal terminal" in help_text and not preference.exists()
        first, first_tty = start("--system", "-n", "seed")
        second, second_tty = start("-n", "fresh")
        wait_for(lambda: bool(tmux("list-clients", "-F", "#{session_id}")) and
                        bool(tmux("-L", "parallel", "list-clients", "-F", "#{session_id}")))
        assert "detach" in tmux("list-clients", "-F", "#{E:status-format[1]}")
        change_language(first_tty, b"z", "Work terminal")
        wait_for(lambda: preference.exists() and preference.read_text() == "zh\n" and
                        tmux("-L", "parallel", "list-clients", "-F", "#{@pimux_language}") == "zh")
        wait_for(lambda: "工作终端".encode() in outputs[first_tty])
        assert "离开" in tmux("list-clients", "-F", "#{E:status-format[1]}")
        assert tmux("show-options", "-t", untouched) == original_options
        for socket in ["default", "parallel"]:
            # Extra views link the same panes; all original programs must remain.
            assert set(before[socket].splitlines()) == set(tmux(
                "-L", socket, "list-panes", "-a", "-F", "#{pane_id} #{pane_pid}"
            ).splitlines())
        assert "个人工作终端" in subprocess.check_output([str(SOURCE / "bin/pimux"), "-h"], env=env, text=True)
        os.write(first_tty, b"\x1b")
        wait_for(lambda: "__client" not in tmux("show-messages", "-J"))
        os.write(first_tty, b"\x01/")
        # The header identifies the help screen; binding rows may be below the fold.
        wait_for(lambda: "PiMux · 使用帮助".encode() in outputs[first_tty])
        assert not tmux("list-clients", "-F", "#{pane_mode}")
        os.write(first_tty, b"q")
        wait_for(lambda: "__help" not in tmux("show-messages", "-J"))
        for process, tty in [(first, first_tty), (second, second_tty)]:
            os.write(tty, b"\x01d")
            wait_for(lambda: process.poll() is not None)
            assert process.returncode == 0
        # A restarted server must use the saved language on the next connection.
        server_pid = tmux("-L", "parallel", "display-message", "-p", "#{pid}")
        tmux("-L", "parallel", "kill-server")
        wait_server_exit(server_pid)
        tmux("-L", "parallel", "-f", "/dev/null", "new-session", "-d", "-s", "fresh")
        tmux("-L", "parallel", "source-file", str(SOURCE / "config/tmux.conf"))
        third, third_tty = start("-n", "fresh")
        wait_for(lambda: bool(tmux("-L", "parallel", "list-clients", "-F", "#{session_id}")))
        assert tmux("-L", "parallel", "list-clients", "-F", "#{@pimux_language}") == "zh"
        change_language(third_tty, b"e", "工作终端")
        wait_for(lambda: preference.read_text() == "en\n" and
                        tmux("show-options", "-Aqv", "-t", "=seed:", "@pimux_language") == "en")
        wait_for(lambda: b"Work terminal" in outputs[third_tty])
        os.write(third_tty, b"\x1b")
        wait_for(lambda: "__client" not in tmux("-L", "parallel", "show-messages", "-J"))
        outputs[third_tty].clear()
        os.write(third_tty, b"\x01/")
        wait_for(lambda: "PiMux · Help".encode() in outputs[third_tty])
        os.write(third_tty, b"q")
        wait_for(lambda: "__help" not in tmux("-L", "parallel", "show-messages", "-J"))
        outputs[third_tty].clear()
        os.write(third_tty, b"\x01h")
        wait_for(lambda: b"Work terminal" in outputs[third_tty])
        os.write(third_tty, b"s")
        wait_for(lambda: b"Session manager" in outputs[third_tty])
        os.write(third_tty, b"x")
        wait_for(lambda: b"Close session fresh and ALL its windows" in outputs[third_tty])
        os.write(third_tty, b"nq")
        wait_for(lambda: "__manager" not in tmux("-L", "parallel", "show-messages", "-J"))
        tmux("-L", "parallel", "has-session", "-t", "=fresh")
        assert tmux("show-options", "-t", untouched) == original_options
    finally:
        for process, master, slave in clients:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                wait_terminal(process, master, timeout=5)
            os.close(master)
            os.close(slave)
        subprocess.run(["tmux", "-L", "parallel", "kill-server"], env=env, capture_output=True)


def test_default_runtime_isolates_system_server(tmp_path, server):
    env, tmux = server
    env = {**env, 'PIMUX_RUNTIME_FILE': str(tmp_path / 'absent-runtime')}
    before = tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}')
    before_theme = tmux('show-options', '-gqv', 'status-right')
    try:
        subprocess.run(
            ['bash', '-c', 'source "$1"; configure_runtime; tmux new-session -d -s isolated',
             'test', str(SOURCE / 'bin/pimux')], env=env, check=True, capture_output=True,
        )
        assert tmux('-L', 'pimux', 'list-sessions', '-F', '#{session_name}') == 'isolated'
        assert tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}') == before
        assert tmux('show-options', '-gqv', 'status-right') == before_theme
    finally:
        subprocess.run(['tmux', '-L', 'pimux', 'kill-server'], env=env, capture_output=True)


def test_search_gpu_popup_and_reload_preserve_running_panes(tmp_path, server, nvidia_gpu_source):
    env, tmux = server
    bindir = tmp_path / 'bin'
    bindir.mkdir()
    smi = bindir / 'nvidia-smi'
    smi.write_text('#!/bin/sh\ncase "$1" in --query-gpu=index,name,*) echo "0, GPU-MOCK, 50, 4096, 8192, 50, 100, 250";; -i) echo "1234, demo-process, 4096";; *) echo "0, 50, 4096";; esac\n')
    smi.chmod(0o755)
    ss = bindir / 'ss'
    ss.write_text('#!/bin/sh\necho \'LISTEN 0 128 127.0.0.1:8888 0.0.0.0:* users:(("demo",pid=2147483647,fd=3))\'\n')
    ss.chmod(0o755)
    env['PATH'] = f'{bindir}:{env["PATH"]}'
    tmux('set-environment', '-g', 'PATH', env['PATH'])
    tmux('set-environment', '-g', 'PIMUX_RUNTIME_FILE', env['PIMUX_RUNTIME_FILE'])
    tmux('set-environment', '-g', 'PIMUX_LANGUAGE_FILE', env['PIMUX_LANGUAGE_FILE'])
    tmux('source-file', str(nvidia_gpu_source / 'config/tmux.conf'))
    tmux('set-option', '-g', '@pimux_launcher', str(nvidia_gpu_source / 'bin/pimux'))
    # Literal brackets must not become a pattern; hidden windows are searchable.
    wanted = tmux('new-window', '-d', '-t', 'seed', '-n', 'Train[Fast]', '-P', '-F', '#{window_id}', 'sleep 60')
    before = tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}')
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 32, 140, 0, 0))
    client = subprocess.Popen([str(nvidia_gpu_source / 'bin/pimux'), '-n', 'seed'], env=env,
                              stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    output = bytearray()

    def wait_for(condition):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if condition():
                return
            if select.select([master], [], [], .05)[0]:
                output.extend(os.read(master, 65536))
        pytest.fail(output.decode(errors='replace')[-2000:])

    try:
        wait_for(lambda: bool(tmux('list-clients', '-F', '#{session_id}')))
        view = tmux('list-clients', '-F', '#{session_id}')
        os.write(master, b'\x01s')
        wait_for(lambda: '会话管理'.encode() in output)
        # Reach IP through the tree; keep the other direct tool shortcuts covered.
        from navigation import entries
        tree = [entry.identity for entry in entries('home')]
        down = b'\x1b[B' * (tree.index('ip') - tree.index('manager'))
        for key, marker in [(b'e', '默认设置'.encode()), (b'o', 'PiMux 设置'.encode()), (b'g', b'GPU 0'),
                            (b't', 'TCP 端口'.encode()), (b'\t' + down + b'\r', 'IP 与网络'.encode()), (b'?', '快捷键'.encode())]:
            output.clear()
            os.write(master, key)
            wait_for(lambda: marker in output)
            assert not tmux('display-message', '-p', '-t', f'{view}:', '#{pane_mode}')
            output.clear()
            os.write(master, b'q')
            wait_for(lambda: '会话管理'.encode() in output)
        os.write(master, b'/missing-query')
        wait_for(lambda: '没有匹配'.encode() in output)
        os.write(master, b'\x1b')
        output.clear()
        os.write(master, b'/train[')
        wait_for(lambda: b'Train[Fast]' in output)
        os.write(master, b'\x1b')
        output.clear()
        os.write(master, b'/sleep')
        wait_for(lambda: b'Train[Fast]' in output and b'[sleep]' in output)
        os.write(master, b'\r')
        wait_for(lambda: tmux('display-message', '-p', '-t', f'{view}:', '#{window_id}') == wanted)
        wait_for(lambda: '__manager' not in tmux('show-messages', '-J'))
        output.clear()
        os.write(master, b'\x01g')
        wait_for(lambda: b'GPU 0' in output)
        os.write(master, b'd')
        wait_for(lambda: b'GPU-MOCK' in output and b'demo-process' in output)
        assert tmux('display-message', '-p', '-t', f'{view}:', '#{window_id}') == wanted
        assert not tmux('display-message', '-p', '-t', f'{view}:', '#{pane_mode}'), tmux('capture-pane', '-p', '-t', f'{view}:')
        os.write(master, b'q')
        wait_for(lambda: '__gpu' not in tmux('show-messages', '-J'))
        output.clear()
        os.write(master, b'\x01w')
        wait_for(lambda: '会话管理'.encode() in output)
        output.clear()
        os.write(master, b'd')
        wait_for(lambda: '窗口预览'.encode() in output and b'sleep' in output)
        assert tmux('display-message', '-p', '-t', f'{view}:', '#{window_id}') == wanted
        assert not tmux('display-message', '-p', '-t', f'{view}:', '#{pane_mode}')
        output.clear()
        os.write(master, b'q')
        wait_for(lambda: '会话管理'.encode() in output)
        os.write(master, b'q')
        wait_for(lambda: '__manager' not in tmux('show-messages', '-J'))
        output.clear()
        os.write(master, b'\x01P')
        wait_for(lambda: '完整目录路径'.encode() in output)
        os.write(master, b'q')
        wait_for(lambda: '__path' not in tmux('show-messages', '-J'))
        tmux('set-option', '-t', view, 'status-interval', '17')
        os.write(master, b'\x01r')
        wait_for(lambda: tmux('show-options', '-qv', '-t', view, 'status-interval') == '5')
        after = set(tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}').splitlines())
        assert after == set(before.splitlines())
        os.write(master, b'\x01d')
        assert wait_terminal(client, master, timeout=5) == 0
    finally:
        if client.poll() is None:
            os.killpg(client.pid, signal.SIGTERM)
            wait_terminal(client, master, timeout=5)
        os.close(master)
        os.close(slave)


def test_uninstall_preserves_settings_and_refuses_unrelated_files(tmp_path):
    assert install(tmp_path).returncode == 0
    launcher = tmp_path / '.local/bin/pimux'
    theme = tmp_path / '.config/pimux/tmux.conf'
    before = theme.read_bytes()
    command = ['bash', '-c', 'source "$1"; uninstall_launcher "$2"', 'test',
               str(SOURCE / 'scripts/uninstall.sh'), str(tmp_path)]
    subprocess.run(command, check=True, capture_output=True)
    assert not launcher.exists()
    assert theme.read_bytes() == before
    launcher.write_text('# personal tool\n')
    assert subprocess.run(command, capture_output=True).returncode != 0
    assert launcher.read_text() == '# personal tool\n'


@pytest.mark.parametrize("columns", [70, 110])
def test_manager_mouse_expands_scrolls_and_opens_search_result(server, columns):
    env, tmux = server
    wanted = ''
    for index in range(1, 16):
        window = tmux('new-window', '-d', '-t', 'seed', '-n', f'mouse-{index:02}', '-P', '-F', '#{window_id}')
        if index == 12:
            wanted = window
    before = tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}')
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 14, columns, 0, 0))
    original_terminal = termios.tcgetattr(slave)
    script = '''source "$1"
configure_runtime
load_manager
connect_session() { printf '\\nOPEN:%s:%s\\n' "$1" "$2"; }
manager
'''
    process = subprocess.Popen(['bash', '-c', script, 'test', str(SOURCE / 'bin/pimux')],
                               env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    output = bytearray()
    pane_x = 2
    item_x = pane_x + 8

    def wait_for(value):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if value in output:
                return
            if select.select([master], [], [], .05)[0]:
                output.extend(os.read(master, 65536))
        pytest.fail(output.decode(errors='replace')[-2000:])

    try:
        wait_for(b'seed')
        os.write(master, f'\x1b[<0;{pane_x};4M\x1b[<0;{pane_x};4m'.encode())
        wait_for(b'mouse-04')
        output.clear()
        os.write(master, f'\x1b[<65;{item_x};5M'.encode())
        wait_for(b'mouse-07')
        os.write(master, b'/mouse-92')
        wait_for('没有匹配'.encode())
        output.clear()
        # Home/End, Delete and insertion edit the middle of the search.
        os.write(master, b'\x1b[H\x1b[3~m\x1b[F\x1b[D\x1b[D\x1b[3~1')
        wait_for(b'mouse-12')
        output.clear()
        # Ctrl-U clears the whole query, even with the cursor before its end.
        os.write(master, b'\x15mouse-12\x1b[D\x7f1')
        wait_for(b'mouse-12')
        output.clear()
        # Release and out-of-list clicks must not enter or corrupt the filter.
        os.write(master, f'\x1b[<0;{item_x};4m\x1b[<0;{item_x};1M'.encode())
        wait_for(b'mouse-12')
        assert b'OPEN:' not in output
        os.write(master, f'\x1b[<0;{item_x};4M'.encode())
        wait_for(f'OPEN:$0:{wanted}'.encode())
        assert wait_terminal(process, master, timeout=5) == 0
        assert termios.tcgetattr(master) == original_terminal
        assert b'\x1b[?1000l\x1b[?1006l' in output
        assert tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}') == before
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            wait_terminal(process, master, timeout=5)
        os.close(master)
        os.close(slave)


@pytest.mark.parametrize('exit_with', ['q', 'signal'])
def test_gpu_mouse_wheel_scrolls_and_restores_terminal(tmp_path, server, exit_with, nvidia_gpu_source):
    import re

    env, _ = server
    env['NO_COLOR'] = '1'  # Disabling colors must not disable mouse input.
    env.pop('TERM_PROGRAM', None)
    env.pop('TERM_PROGRAM_VERSION', None)
    bindir = tmp_path / 'gpu-bin'
    bindir.mkdir()
    smi = bindir / 'nvidia-smi'
    smi.write_text('#!/bin/sh\nseq -f "%g, GPU-MOCK, 50, 1024, 8192, 50, 100, 250" 0 39\n')
    smi.chmod(0o755)
    env['PATH'] = f'{bindir}:{env["PATH"]}'
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 20, 110, 0, 0))
    original_terminal = termios.tcgetattr(slave)
    process = subprocess.Popen([str(nvidia_gpu_source / 'bin/pimux'), '__gpu'], env=env,
                               stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    output = bytearray()
    queries = bytearray()

    def wait_for(value):
        nonlocal queries
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if value in output:
                return
            if select.select([master], [], [], .05)[0]:
                data = os.read(master, 65536)
                output.extend(data)
                # Support terminal discovery, including requests split across reads.
                queries.extend(data)
                consumed = 0
                for match in re.finditer(rb'\x1b(?:P\+q([0-9A-Fa-f;]+)\x1b\\|\[6n|\[>q|\[\?(1000|1006)\$p)', queries):
                    if match.group(1):
                        reply = b'\x1bP0+r' + match.group(1) + b'\x1b\\'
                    elif match.group(2):
                        reply = b'\x1b[?' + match.group(2) + b';2$y'
                    elif match[0] == b'\x1b[6n':
                        reply = b'\x1b[1;1R'
                    else:
                        reply = b'\x1bP>|XTerm(400)\x1b\\'
                    os.write(master, reply)
                    consumed = match.end()
                queries = queries[consumed:][-128:]
        pytest.fail(output.decode(errors='replace')[-2000:])

    try:
        wait_for(b'GPU15')
        assert b'GPU16' not in output
        # Each wheel step selects the next row; crossing the page reveals more cards.
        output.clear()
        os.write(master, b'\x1b[<65;10;5M' * 4)
        wait_for(b'GPU16')
        output.clear()
        os.write(master, b'\x1b[<64;10;5M')
        wait_for(b'GPU 0')
        if exit_with == 'q':
            os.write(master, b'q')
        else:
            process.send_signal(signal.SIGTERM)
        wait_for(b'\x1b[?1049l')
        assert wait_terminal(process, master, timeout=5, output=output) == 0
        while select.select([master], [], [], 0)[0]:
            data = os.read(master, 65536)
            if not data:
                break
            output.extend(data)
        reset_modes = {mode for modes in re.findall(rb'\x1b\[\?([0-9;]+)l', output)
                       for mode in modes.split(b';')}
        assert {b'1000', b'1006'} <= reset_modes
        assert termios.tcgetattr(master) == original_terminal
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            wait_terminal(process, master, timeout=5)
        os.close(master)
        os.close(slave)


@pytest.mark.parametrize('download_status', [0, 22])
def test_update_runs_only_successfully_downloaded_installer(tmp_path, download_status):
    curl = tmp_path / 'curl'
    curl.write_text('''#!/usr/bin/env bash
while (( $# )); do
    if [[ $1 == -o ]]; then destination=$2; break; fi
    shift
done
printf '%s' "$destination" > "$UPDATE_DOWNLOAD_LOG"
printf 'printf "UPDATE_EXECUTED\\\\n"\\n' > "$destination"
exit "$UPDATE_DOWNLOAD_STATUS"
''')
    curl.chmod(0o755)
    log = tmp_path / 'download-path'
    env = dict(os.environ, PATH=f'{tmp_path}:{os.environ["PATH"]}',
               UPDATE_DOWNLOAD_LOG=str(log), UPDATE_DOWNLOAD_STATUS=str(download_status))
    # Only release installations should run the Linux release updater.
    home = tmp_path / 'release-home'
    home.mkdir()
    assert install(home).returncode == 0
    env['HOME'] = str(home)
    (home / '.config/pimux/install-source').write_text('# pimux-managed: install source\nrelease\n\n')
    result = subprocess.run([str(home / '.local/bin/pimux'), 'update'], env=env,
                            capture_output=True, text=True)
    if sys.platform == 'darwin':
        assert result.returncode == 2
        assert 'source preview' in result.stderr
        assert 'UPDATE_EXECUTED' not in result.stdout and not log.exists()
        return
    assert result.returncode == download_status
    assert ('UPDATE_EXECUTED' in result.stdout) == (download_status == 0)
    assert not Path(log.read_text()).exists()


def test_mouse_click_passes_through_tmux_popup_to_manager(tmp_path, server):
    env, tmux = server
    tmux('source-file', str(SOURCE / 'config/tmux.conf'))
    tmux('set-option', '-g', '@pimux_launcher', str(SOURCE / 'bin/pimux'))
    tmux('set-environment', '-g', 'PIMUX_RUNTIME_FILE', env['PIMUX_RUNTIME_FILE'])
    tmux('set-environment', '-g', 'PIMUX_LANGUAGE_FILE', env['PIMUX_LANGUAGE_FILE'])
    original = tmux('display-message', '-p', '-t', 'seed', '#{window_id}')
    wanted = tmux('new-window', '-d', '-t', 'seed', '-n', 'mouse-target', '-P', '-F', '#{window_id}')
    directory = tmp_path / 'pane-target'
    directory.mkdir()
    wanted_pane = tmux('split-window', '-d', '-t', wanted, '-c', str(directory), '-P', '-F', '#{pane_id}', 'sleep 60')
    panes_before = set(tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}').splitlines())
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 30, 120, 0, 0))
    client = subprocess.Popen(['tmux', 'attach-session', '-t', 'seed'], env=env,
                              stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    output = bytearray()
    popup = None

    def wait_for(condition):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if condition():
                return
            if select.select([master], [], [], .05)[0]:
                output.extend(os.read(master, 65536))
        pytest.fail(output.decode(errors='replace')[-2000:])

    try:
        tty = os.ttyname(slave)
        wait_for(lambda: tty in tmux('list-clients', '-F', '#{client_name}'))
        socket = tmux('display-message', '-p', '#{socket_path}')
        # Fix the popup position so the terminal click has known screen coordinates.
        import shlex
        command = shlex.join([str(SOURCE / 'bin/pimux'), '__manager', socket, tty, 'windows'])
        popup = subprocess.Popen(['tmux', 'display-popup', '-E', '-c', tty,
                                  '-x', '0', '-y', '0', '-w', '100', '-h', '26', command], env=env)
        wait_for(lambda: '会话管理'.encode() in output)
        output.clear()
        os.write(master, b'/pane-target')
        wait_for(lambda: b'mouse-target' in output and b'[1/1]' in output)
        output.clear()
        # Click the level header to replace the list with the menu.
        os.write(master, b'\x1b[<0;10;4M\x1b[<0;10;4m')
        wait_for(lambda: '菜单'.encode() in output and '调整分屏'.encode() in output)
        output.clear()
        os.write(master, b'\x1b[<0;10;9M\x1b[<0;10;9m')
        wait_for(lambda: 'PiMux · 调整分屏'.encode() in output)
        os.write(master, b'h')
        wait_for(lambda: len(set(tmux('list-panes', '-t', wanted, '-F', '#{pane_height}').splitlines())) == 1)
        before_width = int(tmux('display-message', '-p', '-t', wanted_pane, '#{pane_width}'))
        os.write(master, b'r\x1b[C\x1b[C')
        wait_for(lambda: abs(int(tmux('display-message', '-p', '-t', wanted_pane, '#{pane_width}')) - before_width) == 4)
        output.clear()
        os.write(master, b'\rq')
        wait_for(lambda: '会话管理'.encode() in output and '菜单'.encode() in output)
        output.clear()
        # The menu tree starts on popup row 5, below the border and three heading rows.
        from navigation import entries
        row = 5 + [entry.identity for entry in entries('home')].index('ip')
        os.write(master, f'\x1b[<0;10;{row}M\x1b[<0;10;{row}m'.encode())
        wait_for(lambda: 'IP 与网络'.encode() in output)
        output.clear()
        os.write(master, b'q')
        wait_for(lambda: '会话管理'.encode() in output and '菜单'.encode() in output)
        output.clear()
        os.write(master, b'\x1b[<0;10;4M\x1b[<0;10;4m')
        wait_for(lambda: b'mouse-target' in output and b'[1/1]' in output)
        os.write(master, b'\x1b[<0;46;5M\x1b[<0;46;5m')
        wait_for(lambda: tmux('list-clients', '-F', '#{window_id}') == wanted)
        assert wait_terminal(popup, master, timeout=5) == 0
        assert tmux('list-clients', '-F', '#{pane_id}') == wanted_pane
        assert set(tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}').splitlines()) == panes_before
        assert tmux('display-message', '-p', '-t', '=seed:', '#{window_id}') == original
        os.write(master, b'\x01d')
        assert wait_terminal(client, master, timeout=5) == 0
    finally:
        if client.poll() is None:
            os.killpg(client.pid, signal.SIGTERM)
            wait_terminal(client, master, timeout=5)
        if popup is not None and popup.poll() is None:
            popup.terminate()
            wait_terminal(popup, master, timeout=5)
        os.close(master)
        os.close(slave)


def test_manager_closes_only_the_selected_pane_after_confirmation(tmp_path, server):
    env, tmux = server
    directory = tmp_path / 'close-this-pane'
    directory.mkdir()
    target = tmux('split-window', '-d', '-t', 'seed', '-c', str(directory), '-P', '-F', '#{pane_id}', 'sleep 120')
    before = set(tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}').splitlines())
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 110, 0, 0))
    process = subprocess.Popen([str(SOURCE / 'bin/pimux')], env=env,
                               stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    output = bytearray()

    def wait_for(condition):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if condition():
                return
            if select.select([master], [], [], .05)[0]:
                output.extend(os.read(master, 65536))
        pytest.fail(output.decode(errors='replace')[-1500:])

    try:
        wait_for(lambda: b'seed' in output)
        output.clear()
        os.write(master, b'/close-this-pane')
        wait_for(lambda: b'[1/1]' in output)
        output.clear()
        os.write(master, b'\t\tx')
        wait_for(lambda: '关闭分屏'.encode() in output)
        assert set(tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}').splitlines()) == before
        os.write(master, b'y')
        wait_for(lambda: target not in tmux('list-panes', '-a', '-F', '#{pane_id}').splitlines())
        assert set(tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}').splitlines()) == {
            row for row in before if not row.startswith(target + ' ')}
        os.write(master, b'q')
        assert wait_terminal(process, master, timeout=5) == 0
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            wait_terminal(process, master, timeout=5)
        os.close(master)
        os.close(slave)


def test_layout_controls_preserve_processes_and_never_retarget_a_closed_pane(server):
    from layout_ui import Layout

    _, tmux = server
    seed = tmux('list-panes', '-t', 'seed', '-F', '#{pane_id} #{pane_pid}')
    window, first = tmux('new-window', '-d', '-t', 'seed', '-P', '-F', '#{window_id} #{pane_id}', 'sleep 120').split()
    tmux('resize-window', '-t', window, '-x', '120', '-y', '36')
    for _ in range(2):
        tmux('split-window', '-d', '-t', first, 'sleep 120')
    processes = set(tmux('list-panes', '-t', window, '-F', '#{pane_id} #{pane_pid}').splitlines())
    active = tmux('display-message', '-p', '-t', window, '#{pane_id}')
    view = Layout(shutil.which('tmux'), tmux('display-message', '-p', '#{socket_path}'), first)
    assert view.refresh() and len(view.panes) == 3
    view.on_key('h')
    assert max(pane.width for pane in view.panes) - min(pane.width for pane in view.panes) <= 1
    assert len({pane.height for pane in view.panes}) == 1
    view.on_key('v')
    assert max(pane.height for pane in view.panes) - min(pane.height for pane in view.panes) <= 1
    assert len({pane.width for pane in view.panes}) == 1
    view.on_key('t')
    positions = tmux('list-panes', '-t', window, '-F', '#{pane_left} #{pane_top}').splitlines()
    assert len({row.split()[0] for row in positions}) > 1
    assert len({row.split()[1] for row in positions}) > 1
    before_index = view.panes[1].index
    view.on_key('n')
    assert next(pane.index for pane in view.panes if pane.identity == first) == before_index
    assert tmux('display-message', '-p', '-t', window, '#{pane_id}') == active
    view.on_key('h')
    width = next(pane.width for pane in view.panes if pane.identity == first)
    view.on_key('r')
    assert view.resizing
    view.on_key('KEY_RIGHT')
    view.on_key('KEY_RIGHT')
    assert abs(next(pane.width for pane in view.panes if pane.identity == first) - width) == 4
    assert not view.on_key('KEY_ESCAPE') and not view.resizing
    view.on_key('KEY_TAB')
    assert view.pane != first
    assert set(tmux('list-panes', '-t', window, '-F', '#{pane_id} #{pane_pid}').splitlines()) == processes
    tmux('kill-pane', '-t', view.pane)
    before_layout = tmux('display-message', '-p', '-t', window, '#{window_layout}')
    view.on_key('v')
    assert view.failed and not view.panes
    assert tmux('display-message', '-p', '-t', window, '#{window_layout}') == before_layout
    assert tmux('list-panes', '-t', 'seed:0', '-F', '#{pane_id} #{pane_pid}') == seed
    assert view.on_key('q')


def test_proxy_shell_apply_disable_restore_and_validation(tmp_path):
    proxy_file = tmp_path / 'proxy'
    env = {key: value for key, value in os.environ.items()
           if key.lower() not in ('http_proxy', 'https_proxy', 'all_proxy') and key not in ('TMUX', 'TMUX_PANE')}
    env.update(PATH=f'{SOURCE / "bin"}:{env["PATH"]}', PIMUX_PROXY_FILE=str(proxy_file),
               HTTP_PROXY='http://inherited.example:8080', no_proxy='localhost,127.0.0.1')
    script = r'''set -e
source "$1/lib/ui.bash"
source "$1/lib/proxy.bash"
existing_hook() { :; }
PROMPT_COMMAND=(existing_hook)
pimux_proxy_shell_init
pimux_proxy_shell_init
[[ ${#PROMPT_COMMAND[@]} == 2 ]]
[[ $HTTP_PROXY == http://inherited.example:8080 && ! -v http_proxy ]]
export http_proxy=http://manual.example:8080
pimux_proxy_prompt
[[ $http_proxy == http://manual.example:8080 ]]
pimux proxy set 'http://user:private-password@127.0.0.1:7890'
[[ $http_proxy == "$HTTP_PROXY" && $https_proxy == "$http_proxy" && $ALL_PROXY == "$http_proxy" ]]
# Loopback bypasses the proxy; the inherited bypass entries are kept, without duplicates.
[[ $no_proxy == localhost,127.0.0.1,::1 && $NO_PROXY == localhost,127.0.0.1,::1 ]]
pimux proxy on
[[ $no_proxy == localhost,127.0.0.1,::1 ]]
pimux proxy
pimux proxy off
[[ ! -v http_proxy && ! -v HTTP_PROXY && ! -v https_proxy && ! -v HTTPS_PROXY && ! -v ALL_PROXY && ! -v all_proxy ]]
[[ $no_proxy == localhost,127.0.0.1,::1 ]]  # bypass rules are left as they are
export no_proxy=intranet.example  # e.g. set through `pimux env`
pimux proxy on
[[ $no_proxy == intranet.example,localhost,127.0.0.1,::1 ]]  # kept, loopback added
pimux proxy on
[[ $https_proxy == http://user:private-password@127.0.0.1:7890 ]]
export http_proxy=http://manual.example:9999
pimux_proxy_prompt
[[ $http_proxy == http://manual.example:9999 ]]
pimux proxy on
[[ $http_proxy == http://user:private-password@127.0.0.1:7890 ]]
pimux proxy reset
[[ $HTTP_PROXY == http://inherited.example:8080 && ! -v http_proxy ]]
# A change from another terminal is applied at this shell's next prompt.
command pimux proxy set socks5h://127.0.0.1:7890
[[ ! -v http_proxy ]]
set +e
false
pimux_proxy_prompt
status=$?
set -e
[[ $status == 1 && $all_proxy == socks5h://127.0.0.1:7890 ]]
if pimux proxy set $'http://bad\naddress'; then exit 9; fi
[[ $all_proxy == socks5h://127.0.0.1:7890 ]]
# A fresh shell gets the preference without manual configuration.
bash -c 'source "$1"; pimux_proxy_shell_init; [[ $https_proxy == socks5h://127.0.0.1:7890 ]]' test "$1/lib/proxy.bash"
NO_PROXY=intranet.example bash -c 'source "$1"; pimux_proxy_shell_init; [[ $NO_PROXY == intranet.example,localhost,127.0.0.1,::1 ]]' test "$1/lib/proxy.bash"
# Settings remain editable even if an interrupted/manual edit left invalid data.
printf 'broken\n' > "$PIMUX_PROXY_FILE"
pimux proxy set http://127.0.0.1:8888
[[ $https_proxy == http://127.0.0.1:8888 ]]
'''
    result = subprocess.run(['bash', '-c', script, 'test', str(SOURCE)],
                            env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert 'private-password' not in result.stdout + result.stderr
    assert '***@127.0.0.1:7890' in result.stdout
    assert proxy_file.read_text() == 'on\nhttp://127.0.0.1:8888\n'
    assert proxy_file.stat().st_mode & 0o777 == 0o600


def test_pins_persist_share_views_isolate_servers_and_keep_selection(tmp_path, server):
    env, tmux = server
    alpha = tmux('new-session', '-d', '-s', 'alpha project', '-P', '-F', '#{session_id}')
    zeta = tmux('new-session', '-d', '-s', 'zeta', '-P', '-F', '#{session_id}')
    view = tmux('new-session', '-d', '-t', zeta, '-s', 'zeta-view', '-P', '-F', '#{session_id}')
    tmux('set-option', '-t', view, '@pimux_origin', zeta)
    prefix = ['bash', '-c', 'source "$1"; configure_runtime; load_manager; "$2" "${@:3}"',
              'test', str(SOURCE / 'bin/pimux')]
    processes = [subprocess.Popen([*prefix, 'toggle_session_pin', sid], env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                 for sid in (alpha, view)]
    for process in processes:
        _, error = process.communicate(timeout=5)
        assert process.returncode == 0, error
    pins = subprocess.check_output([*prefix, 'session_pin_names'], env=env, text=True)
    assert set(pins.splitlines()) == {'alpha project', 'zeta'}
    subprocess.run([*prefix, 'toggle_session_pin', alpha], env=env, check=True)
    # Preferences use names, so recreating the session preserves its pin.
    tmux('kill-session', '-t', view)
    tmux('kill-session', '-t', zeta)
    zeta = tmux('new-session', '-d', '-s', 'zeta', '-P', '-F', '#{session_id}')
    other_runtime = tmp_path / 'other-runtime'
    other_runtime.write_text(f"{shutil.which('tmux')}\nother-server\n{shutil.which('tmux')}\n")
    other_env = dict(env, PIMUX_RUNTIME_FILE=str(other_runtime))
    assert subprocess.check_output([*prefix, 'session_pin_names'], env=other_env, text=True) == ''

    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 20, 110, 0, 0))
    script = '''source "$1"
configure_runtime
load_manager
connect_session() { printf '\\nOPEN:%s\\n' "$1"; }
manager
'''
    process = subprocess.Popen(['bash', '-c', script, 'test', str(SOURCE / 'bin/pimux')],
                               env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    output = bytearray()

    def wait_for(condition):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if condition():
                return
            if select.select([master], [], [], .05)[0]:
                output.extend(os.read(master, 65536))
        pytest.fail(output.decode(errors='replace')[-1500:])

    try:
        wait_for(lambda: b'alpha project' in output and b'zeta' in output)
        assert output.index(b'zeta') < output.index(b'alpha project')
        # Unpinning moves the row, but Enter must still open the same session.
        os.write(master, b'p')
        wait_for(lambda: subprocess.check_output([*prefix, 'session_pin_names'], env=env) == b'')
        os.write(master, b'\r')
        wait_for(lambda: f'OPEN:{zeta}'.encode() in output)
        assert wait_terminal(process, master, timeout=5) == 0
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            wait_terminal(process, master, timeout=5)
        os.close(master)
        os.close(slave)


@pytest.mark.parametrize("source", ["path", "path-with-newline", "ip"])
def test_copy_path_targets_only_requesting_client(tmp_path, server, source):
    import base64
    env, tmux = server
    directory = tmp_path / ('project "quoted" $literal' + ('\n' if source == 'path-with-newline' else ''))
    directory.mkdir()
    if source == "ip" and sys.platform != 'darwin':
        tools = tmp_path / "network-bin"
        tools.mkdir()
        (tools / "tmux").symlink_to(shutil.which("tmux"))
        ip = tools / "ip"
        ip.write_text("#!/bin/sh\ncase \"$*\" in *address*) echo '[{\"ifname\":\"eth0\",\"flags\":[\"UP\"],\"addr_info\":[{\"family\":\"inet\",\"local\":\"192.0.2.23\",\"prefixlen\":24}]}]';; *) echo '[]';; esac\n")
        ip.chmod(0o755)
        Path(env["PIMUX_RUNTIME_FILE"]).write_text(f"{tools / 'tmux'}\ndefault\n{tools / 'tmux'}\n")
        env["PATH"] = f'{tools}:{env["PATH"]}'
        tmux("set-environment", "-g", "PATH", env["PATH"])
    tmux('source-file', str(SOURCE / 'config/tmux.conf'))
    tmux('set-option', '-g', '@pimux_launcher', str(SOURCE / 'bin/pimux'))
    tmux('set-environment', '-g', 'PIMUX_RUNTIME_FILE', env['PIMUX_RUNTIME_FILE'])
    tmux('set-environment', '-g', 'PIMUX_PINS_FILE', env['PIMUX_PINS_FILE'])
    tmux('new-window', '-t', 'seed', '-c', str(directory))
    tmux('new-session', '-d', '-s', 'peer', '-c', str(tmp_path))
    panes = tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}')
    clients = []
    outputs = [bytearray(), bytearray()]
    try:
        for session in ('seed', 'peer'):
            master, slave = os.openpty()
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 30, 140, 0, 0))
            process = subprocess.Popen(['tmux', 'attach-session', '-t', session], env=env,
                                       stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
            clients.append((process, master, slave))

        def drain():
            readable = select.select([item[1] for item in clients], [], [], .05)[0]
            for index, (_, master, _) in enumerate(clients):
                if master in readable:
                    outputs[index].extend(os.read(master, 65536))

        def clients_rendered():
            return all(f' {session} '.encode() in output
                       for session, output in zip(('seed', 'peer'), outputs))

        deadline = time.monotonic() + 8
        # Registration can precede terminal setup; identify each rendered session
        # by its status label, independently of the contextual shortcut hints.
        while not clients_rendered() and time.monotonic() < deadline:
            drain()
        assert clients_rendered(), outputs
        if source == "ip":
            os.write(clients[0][1], b'\x01h')
            deadline = time.monotonic() + 8
            while b'PiMux' not in outputs[0] or "工作终端".encode() not in outputs[0]:
                assert time.monotonic() < deadline, outputs[0].decode(errors="replace")
                drain()
            os.write(clients[0][1], b'i')
            deadline = time.monotonic() + 8
            while 'IP 与网络'.encode() not in outputs[0]:
                assert time.monotonic() < deadline, outputs[0].decode(errors="replace")
                drain()
            if sys.platform == 'darwin':
                os.write(clients[0][1], b'a/lo0\r')
            address = b'127.0.0.1/8' if sys.platform == 'darwin' else b'192.0.2.23/24'
            while address not in outputs[0]:
                assert time.monotonic() < deadline, outputs[0].decode(errors="replace")
                drain()
            os.write(clients[0][1], b'y')
        else:
            os.write(clients[0][1], b'\x01y')
        expected = ("127.0.0.1" if sys.platform == 'darwin' else "192.0.2.23") if source == "ip" else str(directory)
        encoded = base64.b64encode(expected.encode())
        deadline = time.monotonic() + 8
        while encoded not in outputs[0] and time.monotonic() < deadline:
            drain()
        assert subprocess.check_output(['tmux', 'save-buffer', '-'], env=env) == expected.encode()
        assert encoded in outputs[0] and b']52;' in outputs[0], outputs[0].decode(errors='replace')
        drain()
        assert encoded not in outputs[1]
        assert tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}') == panes
    finally:
        for process, master, slave in clients:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                wait_terminal(process, master, timeout=5)
            os.close(master)
            os.close(slave)


def test_proxy_panel_sets_disables_and_restores_preferences(tmp_path):
    import re

    file = tmp_path / 'proxy'
    language = tmp_path / 'language'
    language.write_text('en\n')
    env = dict(os.environ, PIMUX_PROXY_FILE=str(file), TERM='xterm-256color',
               PIMUX_LANGUAGE_FILE=str(language), NO_COLOR='1')
    env.pop('TERM_PROGRAM', None)
    env.pop('TERM_PROGRAM_VERSION', None)
    env.pop('TMUX', None)
    env.pop('TMUX_PANE', None)
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 26, 120, 0, 0))
    process = subprocess.Popen([str(SOURCE / 'bin/pimux'), 'proxy'], env=env,
                               stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    output = bytearray()
    queries = bytearray()

    def wait_for(condition):
        nonlocal queries
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if condition():
                return
            if select.select([master], [], [], .05)[0]:
                data = os.read(master, 65536)
                output.extend(data)
                queries.extend(data)
                consumed = 0
                for match in re.finditer(rb'\x1b(?:P\+q([0-9A-Fa-f;]+)\x1b\\|\[6n|\[>q|\[\?(1000|1006)\$p)', queries):
                    if match.group(1):
                        reply = b'\x1bP0+r' + match.group(1) + b'\x1b\\'
                    elif match.group(2):
                        reply = b'\x1b[?' + match.group(2) + b';2$y'
                    elif match[0] == b'\x1b[6n':
                        reply = b'\x1b[1;1R'
                    else:
                        reply = b'\x1bP>|XTerm(400)\x1b\\'
                    os.write(master, reply)
                    consumed = match.end()
                queries = queries[consumed:][-128:]
        pytest.fail(output.decode(errors='replace')[-1500:])

    try:
        wait_for(lambda: b'Set up a proxy' in output)
        os.write(master, b'e')
        wait_for(lambda: b'Proxy address' in output)
        os.write(master, b'\x15http://127.0.0.1:8088\r')
        wait_for(lambda: file.exists() and file.read_text() == 'on\nhttp://127.0.0.1:8088\n')
        os.write(master, b'd')
        wait_for(lambda: file.read_text() == 'off\nhttp://127.0.0.1:8088\n')
        os.write(master, b'o')
        wait_for(lambda: file.read_text() == 'on\nhttp://127.0.0.1:8088\n')
        os.write(master, b'i')
        wait_for(lambda: file.read_text() == 'inherit\nhttp://127.0.0.1:8088\n')
        os.write(master, b'q')
        assert wait_terminal(process, master, timeout=5) == 0
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            wait_terminal(process, master, timeout=5)
        os.close(master)
        os.close(slave)


def test_upgrade_backs_up_only_managed_files_edited_since_install(tmp_path):
    home = tmp_path / 'home'
    home.mkdir()
    assert install(home).returncode == 0
    config = home / '.config/pimux'
    manifest = config / 'installed.cksum'
    assert str(config / 'disk.py') in manifest.read_text()

    def recorded(*names):
        # Stand in for files a previous release wrote and recorded.
        lines = [line for line in manifest.read_text().splitlines()
                 if line.split('\t', 1)[1] not in {str(config / name) for name in names}]
        for name in names:
            (config / name).write_text(f'# pimux-managed: previous release of {name}\n')
            checksum = subprocess.run(['cksum'], stdin=(config / name).open('rb'),
                                      capture_output=True, text=True, check=True).stdout.strip()
            lines.append(f'{checksum}\t{config / name}')
        manifest.write_text('\n'.join(lines) + '\n')

    recorded('gpu.py', 'tmux.conf')
    (config / 'ports.py').write_text('# pimux-managed: edited by hand\n')
    result = install(home)
    assert result.returncode == 0, result.stderr
    assert sorted(path.name.split('.pimux-backup.')[0] for path in config.glob('*.pimux-backup.*')) == ['ports.py']
    for name, source in (('gpu.py', 'lib/gpu.py'), ('tmux.conf', 'config/tmux.conf'), ('ports.py', 'lib/ports.py')):
        assert (config / name).read_bytes() == (SOURCE / source).read_bytes()
    # Without a record the installer cannot tell an old copy from an edit.
    manifest.unlink()
    (config / 'gpu.py').write_text('# pimux-managed: unknown origin\n')
    assert install(home).returncode == 0
    assert len(list(config.glob('gpu.py.pimux-backup.*'))) == 1


def pane_modes(tmux, pane):
    return tmux('display-message', '-p', '-t', pane, '#{mouse_any_flag}#{mouse_sgr_flag}#{alternate_on}')


def wait_until(condition, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


def test_prompt_turns_off_mouse_reporting_left_by_a_program_and_keeps_exit_status(server):
    _, tmux = server
    import shlex
    pane = tmux('display-message', '-p', '-t', '=seed:', '#{pane_id}')
    tmux('respawn-pane', '-k', '-t', pane, shlex.join(['bash', '--rcfile', str(SOURCE / 'lib/shell.bash'), '-i']))
    # A program that enables any-motion SGR reports and exits without restoring them.
    tmux('send-keys', '-t', pane, "printf '\\033[?1003h\\033[?1006h'; false", 'Enter')
    assert wait_until(lambda: tmux('show-options', '-pqv', '-t', pane, '@pimux_command_status') == '1'
                      and pane_modes(tmux, pane)[:2] == '00'), (pane_modes(tmux, pane), tmux('capture-pane', '-p', '-t', pane))


def test_reset_terminal_restores_only_a_shell_prompt(tmp_path, server):
    env, tmux = server
    pane = tmux('display-message', '-p', '-t', '=seed:', '#{pane_id}')
    # A shell without PiMux's prompt hook, like one started before an upgrade.
    tmux('respawn-pane', '-k', '-t', pane, 'bash --norc --noprofile -i')
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 30, 100, 0, 0))
    client = subprocess.Popen(['tmux', 'attach-session', '-t', '=seed'], env=env,
                              stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    try:
        assert wait_until(lambda: bool(tmux('list-clients', '-F', '#{client_name}')))
        socket_path = tmux('display-message', '-p', '#{socket_path}')
        name = tmux('list-clients', '-F', '#{client_name}')

        def reset():
            subprocess.run([str(SOURCE / 'bin/pimux'), '__client', socket_path, name, 'reset-terminal'],
                           env=env, check=True, capture_output=True)

        tmux('send-keys', '-t', pane, "printf '\\033[?1003h\\033[?1006h\\033[?1049h'", 'Enter')
        assert wait_until(lambda: pane_modes(tmux, pane) == '111')
        reset()
        assert wait_until(lambda: pane_modes(tmux, pane) == '000'), pane_modes(tmux, pane)
        tmux('respawn-pane', '-k', '-t', pane, "printf '\\033[?1003h'; exec sleep 60")
        assert wait_until(lambda: pane_modes(tmux, pane)[0] == '1')
        reset()
        time.sleep(0.5)
        assert pane_modes(tmux, pane)[0] == '1'
        assert tmux('display-message', '-p', '-t', pane, '#{pane_current_command}') == 'sleep'
    finally:
        os.killpg(client.pid, signal.SIGTERM)
        wait_terminal(client, master, timeout=5)
        os.close(master)
        os.close(slave)


def test_release_remote_view_checks_owner_and_keeps_last_surviving_windows(server, tmp_path, monkeypatch):
    from remote_workspace import release_view
    env, tmux = server
    monkeypatch.setenv('TMUX_TMPDIR', env['TMUX_TMPDIR'])
    # Verify the process boundary before forwarding to the actual tmux server.
    # A second hangup from sshd must not kill a cleanup already in progress.
    shim = tmp_path / 'tmux'
    shim.write_text(f"""#!/usr/bin/env python3
import os, signal, sys
assert os.getsid(0) == os.getpid()
assert os.path.samestat(os.fstat(0), os.stat(os.devnull))
assert signal.SIGHUP in signal.pthread_sigmask(signal.SIG_BLOCK, [])
os.execv({shutil.which('tmux')!r}, sys.argv)
""")
    shim.chmod(0o755)
    monkeypatch.setenv('PATH', str(tmp_path) + os.pathsep + env['PATH'])
    root, pid, process = tmux('display-message', '-p', '-t', '=seed:',
                              '#{session_id} #{pid} #{pane_pid}').split()
    tag = 'pimux-ssh-1234567890abcdef'

    def create():
        tmux('new-session', '-d', '-t', root, '-s', tag)
        tmux('set-option', '-t', tag, '@pimux_view', tag)
        tmux('set-option', '-t', tag, '@pimux_origin', root)

    create()
    release_view('default', int(pid) + 1, root, tag)
    release_view('default', int(pid), '$99', tag)
    assert tmux('display-message', '-p', '-t', tag + ':', '#{pane_pid}') == process
    tmux('set-option', '-t', tag, '@pimux_view', 'someone-else')
    release_view('default', int(pid), root, tag)
    assert tmux('display-message', '-p', '-t', tag + ':', '#{pane_pid}') == process
    tmux('set-option', '-t', tag, '@pimux_view', tag)
    release_view('default', int(pid), root, tag)
    assert tmux('list-sessions', '-F', '#{session_name}') == 'seed'
    create()
    tmux('kill-session', '-t', root)
    release_view('default', int(pid), root, tag)
    assert tmux('list-sessions', '-F', '#{session_name}') == tag
    assert tmux('display-message', '-p', '-t', tag + ':', '#{pane_pid}') == process


def test_orphan_views_are_closed_without_touching_fresh_views_or_sessions(server):
    env, tmux = server
    root = tmux('display-message', '-p', '-t', '=seed:', '#{session_id}')
    views = []
    for name in ('seed~view-1', 'seed~view-2'):
        view = tmux('new-session', '-d', '-t', root, '-s', name, '-P', '-F', '#{session_id}')
        tmux('set-option', '-t', view, '@pimux_view', 'seed')
        tmux('set-option', '-t', view, '@pimux_origin', root)
        views.append(view)
    tmux('new-session', '-d', '-s', 'plain')
    created = int(tmux('display-message', '-p', '-t', views[0] + ':', '#{session_created}'))
    sweep = ['bash', '-c', 'fake_now=$2; source "$1"; configure_runtime; date() { printf "%s\\n" "$fake_now"; }; '
             'sweep_orphan_views', 'test', str(SOURCE / 'bin/pimux')]
    subprocess.run([*sweep, str(created + 30)], env=env, check=True, capture_output=True)
    assert len(tmux('list-sessions', '-F', '#{session_id}').splitlines()) == 4
    subprocess.run([*sweep, str(created + 120)], env=env, check=True, capture_output=True)
    remaining = tmux('list-sessions', '-F', '#{session_name}').splitlines()
    assert sorted(remaining) == ['plain', 'seed']
    assert tmux('list-panes', '-t', '=seed', '-F', '#{pane_dead}') == '0'


def test_installed_shell_applies_proxy_without_extra_setup(tmp_path):
    result = install(tmp_path)
    assert result.returncode == 0, result.stderr
    env = dict(os.environ, HOME=str(tmp_path), PIMUX_PROXY_FILE=str(tmp_path / '.config/pimux/proxy'))
    env.pop('TMUX', None)
    env.pop('TMUX_PANE', None)
    launcher = tmp_path / '.local/bin/pimux'
    subprocess.run([str(launcher), 'proxy', 'set', 'http://127.0.0.1:8089'], env=env,
                   check=True, capture_output=True)
    script = '''set -e
[[ $(type -t pimux) == function ]]
[[ $http_proxy == http://127.0.0.1:8089 && $https_proxy == "$http_proxy" ]]
pimux proxy off
[[ ! -v http_proxy && ! -v HTTP_PROXY ]]
pimux proxy on
[[ $http_proxy == http://127.0.0.1:8089 ]]
'''
    result = subprocess.run(['bash', '--rcfile', str(tmp_path / '.config/pimux/shell.bash'),
                             '-ic', script], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_proxy_indicator_tracks_the_pane_and_manual_exports(server):
    env, tmux = server
    tmux('source-file', str(SOURCE / 'config/tmux.conf'))
    pane = tmux('display-message', '-p', '-t', 'seed', '#{pane_id}')
    other = tmux('split-window', '-d', '-t', pane, '-P', '-F', '#{pane_id}')
    shell_env = {key: value for key, value in env.items()
                 if key.lower() not in ('http_proxy', 'https_proxy', 'all_proxy')}
    shell_env.update(TMUX=tmux('display-message', '-p', '#{socket_path},#{pid},0'), TMUX_PANE=pane)
    script = '''set -e
source "$1/lib/proxy.bash"
pimux_proxy_shell_init
[[ $(command tmux show-options -pqv -t "$TMUX_PANE" @pimux_proxy_status) == off ]]
export https_proxy=http://127.0.0.1:7890
pimux_proxy_prompt
[[ $(command tmux show-options -pqv -t "$TMUX_PANE" @pimux_proxy_status) == on ]]
unset https_proxy
pimux_proxy_prompt
[[ $(command tmux show-options -pqv -t "$TMUX_PANE" @pimux_proxy_status) == off ]]
'''
    result = subprocess.run(['bash', '-c', script, 'test', str(SOURCE)], env=shell_env,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert tmux('show-options', '-pqv', '-t', other, '@pimux_proxy_status') == ''
    # Exclude the asynchronous GPU command so its loading text cannot mask spacing.
    right = tmux('show-options', '-gqv', 'status-right').removesuffix('#(#{q:@pimux_launcher} __gpu-status)')
    tmux('set-option', '-p', '-t', other, '@pimux_proxy_status', 'on')
    off_render = tmux('display-message', '-p', '-t', pane, right)
    on_render = tmux('display-message', '-p', '-t', other, right)
    assert off_render != on_render
    assert '⛓︎' in on_render
    assert off_render == ''
    assert '#{?' not in on_render

def test_window_preview_reports_exit_code_and_preserves_panes(server):
    import window_details

    env, tmux = server
    # Keep the process alive until tmux has finished registering its pane.
    tmux('set-window-option', '-g', 'remain-on-exit', 'on')
    target = tmux('new-window', '-d', '-t', 'seed', '-n', 'exited-preview', '-P', '-F', '#{window_id}',
                  'printf "preview-output\\n"; read -r ready; exit 7')
    tmux('send-keys', '-t', target, 'Enter')
    deadline = time.monotonic() + 3
    while tmux('display-message', '-p', '-t', target, '#{pane_dead}') != '1' and time.monotonic() < deadline:
        time.sleep(.03)
    before = tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid} #{pane_dead}')
    status_before = tmux('display-message', '-p', '-t', target, '#{pane_dead_status}')
    blocks = window_details.window_blocks(shutil.which('tmux'), tmux('display-message', '-p', '#{socket_path}'), target)
    content = '\n'.join(line.plain for block in blocks for line in block)
    status_after = tmux('display-message', '-p', '-t', target, '#{pane_dead_status}')
    # Match the native field, including unavailable status or a late collection.
    assert any(f'exit {code or "?"}' in content for code in (status_before, status_after)), tmux(
        'display-message', '-p', '-t', target,
        'dead=#{pane_dead} status=#{pane_dead_status} signal=#{pane_dead_signal} command=#{pane_start_command}')
    assert 'preview-output' in content
    assert tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid} #{pane_dead}') == before


def test_command_failures_mark_only_the_window_number_and_preserve_shell_status(tmp_path, server):
    import window_details

    env, tmux = server
    tmux('source-file', str(SOURCE / 'config/tmux.conf'))
    rc = tmp_path / 'command-status.bash'
    rc.write_text(f'''source "{SOURCE / 'lib/bashrc'}"
pimux_command_status_init
PROMPT_COMMAND+=('PS1="__PIMUX_READY__> "')
''')
    window, first = tmux('new-window', '-d', '-t', 'seed', '-n', 'commands', '-P', '-F',
                         '#{window_id} #{pane_id}', 'bash', '--noprofile', '--rcfile', str(rc), '-i').split()
    second = tmux('split-window', '-d', '-t', first, '-P', '-F', '#{pane_id}',
                  'bash', '--noprofile', '--rcfile', str(rc), '-i')

    def wait_for(condition):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if condition():
                return
            time.sleep(.03)
        pytest.fail(tmux('capture-pane', '-p', '-t', first) + tmux('capture-pane', '-p', '-t', second))

    def status(pane):
        return tmux('show-options', '-pqv', '-t', pane, '@pimux_command_status')

    def output(pane):
        return tmux('capture-pane', '-p', '-t', pane, '-S', '-100')

    def command(pane, value):
        prompts = output(pane).count('__PIMUX_READY__>')
        tmux('send-keys', '-t', pane, '-l', value)
        tmux('send-keys', '-t', pane, 'Enter')
        wait_for(lambda: output(pane).count('__PIMUX_READY__>') > prompts)

    def highlighted():
        number = tmux('display-message', '-p', '-t', first, '#{window_index}')
        for key in ('window-status-format', 'window-status-current-format'):
            label = tmux('display-message', '-p', '-t', first, '#{E:' + key + '}')
            assert ('#[bold]#[reverse]' + number + '#[nobold]#[noreverse]') in label

    wait_for(lambda: status(first) == '0' and status(second) == '0' and
             '__PIMUX_READY__>' in output(first) and '__PIMUX_READY__>' in output(second))
    command(first, 'false')
    assert status(first) == '1'
    highlighted()
    assert '#[reverse]' not in tmux('display-message', '-p', '-t', 'seed:0', '#{E:window-status-format}')
    command(first, '')  # Empty input must retain the failed command's status.
    assert status(first) == '1'
    command(first, 'printf "preserved=%s pipes=%s\\n" "$?" "${PIPESTATUS[*]}"')
    assert 'preserved=1 pipes=1' in output(first) and status(first) == '0'
    command(first, 'false | true')
    command(first, 'printf "pipeline=%s\\n" "${PIPESTATUS[*]}"')
    assert 'pipeline=1 0' in output(first) and status(first) == '0'
    command(first, 'set -o pipefail; false | true')
    assert status(first) == '1'
    command(second, "bash -c 'exit 7'")
    command(first, 'true')
    highlighted()  # Success in one pane must not erase another pane's failure.
    blocks = window_details.window_blocks(shutil.which('tmux'), tmux('display-message', '-p', '#{socket_path}'), window)
    assert 'exit 7' in '\n'.join(line.plain for block in blocks for line in block)
    command(second, 'true')
    assert '#[reverse]' not in tmux('display-message', '-p', '-t', first, '#{E:window-status-format}')
    prompts = output(first).count('__PIMUX_READY__>')
    tmux('send-keys', '-t', first, 'sleep 30', 'Enter')
    wait_for(lambda: tmux('display-message', '-p', '-t', first, '#{pane_current_command}') == 'sleep')
    tmux('send-keys', '-t', first, 'C-c')
    wait_for(lambda: output(first).count('__PIMUX_READY__>') > prompts)
    assert status(first) == '0'
    command(second, 'false')
    tmux('kill-pane', '-t', second)
    assert '#[reverse]' not in tmux('display-message', '-p', '-t', first, '#{E:window-status-format}')

def test_proxy_icon_detects_legacy_foreground_process_without_restarting_it(server):
    env, tmux = server
    tmux('source-file', str(SOURCE / 'config/tmux.conf'))
    tmux('set-option', '-t', 'seed', '@pimux_launcher', str(SOURCE / 'bin/pimux'))
    # Keep the test independent of NVIDIA availability and asynchronous GPU output.
    right = tmux('show-options', '-gqv', 'status-right').removesuffix('#(#{q:@pimux_launcher} __gpu-status)') + 'cards'
    tmux('set-option', '-t', 'seed', 'status-right', right)
    pane = tmux('new-window', '-t', 'seed', '-P', '-F', '#{pane_id}',
                'env -u http_proxy -u https_proxy -u all_proxy -u HTTP_PROXY -u ALL_PROXY '
                'HTTPS_PROXY=http://test-user:private-test-secret@127.0.0.1:7890 sleep 60')
    assert tmux('show-options', '-pqv', '-t', pane, '@pimux_proxy_status') == ''
    pid = tmux('display-message', '-p', '-t', pane, '#{pane_pid}')
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 110, 0, 0))
    client = subprocess.Popen(['tmux', 'attach-session', '-t', 'seed'], env=env,
                              stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    output = bytearray()
    try:
        deadline = time.monotonic() + 8
        ready = b'cards' if sys.platform == 'darwin' else '⛓'.encode()
        while ready not in output and time.monotonic() < deadline:
            if select.select([master], [], [], .05)[0]:
                output.extend(os.read(master, 65536))
        if sys.platform == 'darwin':
            # macOS has no /proc environment adapter; retain an honest unknown
            # state for legacy panes, and never restart or inspect credentials.
            from proxy_status import process_proxy_state
            assert process_proxy_state(pid) == ''
            assert '⛓'.encode() not in output
        else:
            assert '⛓'.encode() in output, output.decode(errors='replace')[-1000:]
        assert b'private-test-secret' not in output
        assert b'cards' in output
        # A shell report takes precedence over the process startup environment.
        tmux('set-option', '-p', '-t', pane, '@pimux_proxy_status', 'off')
        rendered = tmux('display-message', '-p', '-t', pane, '#{E:status-right}')
        assert '⛓' not in rendered and rendered == 'cards'
        assert tmux('display-message', '-p', '-t', pane, '#{pane_pid}') == pid
        assert tmux('display-message', '-p', '-t', pane, '#{pane_dead}') == '0'
    finally:
        if client.poll() is None:
            os.killpg(client.pid, signal.SIGTERM)
            wait_terminal(client, master, timeout=5)
        os.close(master)
        os.close(slave)

def test_close_pane_confirms_and_targets_only_the_selected_split(server):
    env, tmux = server
    tmux('source-file', str(SOURCE / 'config/tmux.conf'))
    tmux('set-option', '-g', '@pimux_launcher', str(SOURCE / 'bin/pimux'))
    survivor = tmux('display-message', '-p', '-t', 'seed:', '#{pane_id}')
    survivor_pid = tmux('display-message', '-p', '-t', survivor, '#{pane_pid}')
    closing = tmux('split-window', '-h', '-t', 'seed:', '-P', '-F', '#{pane_id}', 'sleep 60')
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 30, 120, 0, 0))
    client = subprocess.Popen([str(SOURCE / 'bin/pimux'), '-n', 'seed'], env=env,
                              stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    output = bytearray()
    def wait_for(condition):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if condition():
                return
            if select.select([master], [], [], .05)[0]:
                output.extend(os.read(master, 65536))
        pytest.fail(output.decode(errors='replace')[-1500:])
    def prefix(key):
        os.write(master, b'\x01')
        wait_for(lambda: tmux('list-clients', '-F', '#{client_prefix}') == '1')
        os.write(master, key)
    try:
        wait_for(lambda: b'Ctrl-a' in output)
        prefix(b'x')
        wait_for(lambda: '关闭当前分屏'.encode() in output)
        output.clear()
        os.write(master, b'n')
        wait_for(lambda: b'Ctrl-a' in output)
        assert closing in tmux('list-panes', '-t', 'seed:', '-F', '#{pane_id}').splitlines()
        output.clear()
        prefix(b'x')
        wait_for(lambda: '关闭当前分屏'.encode() in output)
        os.write(master, b'y')
        wait_for(lambda: tmux('list-panes', '-t', 'seed:', '-F', '#{pane_id}') == survivor)
        assert tmux('display-message', '-p', '-t', survivor, '#{pane_pid}') == survivor_pid
        prefix(b'd')
        assert wait_terminal(client, master, timeout=5) == 0
    finally:
        if client.poll() is None:
            os.killpg(client.pid, signal.SIGTERM)
            wait_terminal(client, master, timeout=5)
        os.close(master)
        os.close(slave)


def native_pane_field(env, pane, field):
    # The server fixture strips whitespace; paths must lose only tmux's record LF.
    result = subprocess.run(['tmux', 'display-message', '-p', '-t', pane, '#{' + field + '}'],
                            env=env, capture_output=True, text=True, check=True)
    return result.stdout.removesuffix('\n')


@pytest.fixture
def preview_terminals():
    clients = []

    def start(command, env):
        master, slave = os.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 32, 160, 0, 0))
        process = subprocess.Popen(command, env=env, stdin=slave, stdout=slave, stderr=slave,
                                   start_new_session=True)
        client = (process, master, slave, bytearray())
        clients.append(client)
        return client

    def wait_for(condition):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if condition():
                return
            for fd in select.select([client[1] for client in clients], [], [], .03)[0]:
                client = next(client for client in clients if client[1] == fd)
                client[3].extend(os.read(fd, 65536))
        pytest.fail('\n'.join(client[3].decode(errors='replace')[-2000:] for client in clients)
                    or 'Timed out waiting for native pane state')

    try:
        yield start, wait_for
    finally:
        for process, master, slave, _ in clients:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                wait_terminal(process, master, timeout=5)
            os.close(master)
            os.close(slave)


@pytest.mark.parametrize('exited', [False, True], ids=['live', 'retained-exit'])
def test_window_preview_handles_real_multiline_cwd(tmp_path, server, preview_terminals, monkeypatch, exited):
    import window_details
    from inspect_ui import text

    env, tmux = server
    _, wait_for = preview_terminals
    monkeypatch.setenv('PIMUX_LANGUAGE', 'en')
    cwd = tmp_path / 'tab\tline\nleaf\\研究  '
    cwd.mkdir()
    tmux('set-window-option', '-g', 'remain-on-exit', 'on')
    window, pane = tmux('new-window', '-d', '-t', 'seed', '-c', str(cwd), '-P', '-F',
                        '#{window_id} #{pane_id}', 'bash', '-c',
                        'printf "preview-output\\n"; read -r ready; exit 7').split()
    other = tmux('split-window', '-d', '-t', pane, '-c', str(tmp_path), '-P', '-F', '#{pane_id}', 'sleep', '60')
    wait_for(lambda: 'preview-output' in tmux('capture-pane', '-p', '-t', pane))
    assert native_pane_field(env, pane, 'pane_current_path') == str(cwd)
    tmux('set-option', '-p', '-t', pane, '@pimux_command_status', '7')
    if exited:
        tmux('send-keys', '-t', pane, 'Enter')
        try:
            wait_for(lambda: tmux('display-message', '-p', '-t', pane, '#{pane_dead}:#{pane_dead_status}') == '1:7')
        except pytest.fail.Exception as failure:
            # Inspect only after the original deadline; never signal or retry the pane.
            diagnostics = [str(failure)]
            fields = ('pane_dead', 'pane_dead_status', 'pane_dead_signal',
                      'pane_pid', 'pid', 'pane_current_command', 'pane_input_off')
            snapshot = ''
            for label, args in (
                ('pane state', ('display-message', '-p', '-t', pane,
                                '\n'.join(name + '=#{' + name + '}' for name in fields))),
                ('capture-pane', ('capture-pane', '-p', '-t', pane)),
            ):
                try:
                    result = subprocess.run(['tmux', *args], env=env, capture_output=True,
                                            text=True, timeout=3)
                    diagnostics.append(f'{label} (returncode={result.returncode}):\n'
                                       f'{result.stdout}\nstderr: {result.stderr}')
                    if label == 'pane state' and result.returncode == 0:
                        snapshot = result.stdout
                except (OSError, subprocess.SubprocessError) as error:
                    diagnostics.append(f'{label}: {error!r}')
            pid = next((line.removeprefix('pane_pid=') for line in snapshot.splitlines()
                        if line.startswith('pane_pid=')), '')
            if pid.isascii() and pid.isdigit():
                for name in ('status', 'stat', 'wchan'):
                    path = Path('/proc') / pid / name
                    try:
                        content = path.read_text()
                        diagnostics.append(f'{path}:\n{content}')
                        if name == 'stat':
                            # Linux stat fields follow the final ')' of the command name.
                            values = content.rsplit(')', 1)[-1].split()
                            if len(values) >= 50:
                                diagnostics.append('proc stat parsed: '
                                                   f'state={values[0]} ppid={values[1]} '
                                                   f'exit_code={values[49]}')
                    except OSError as error:
                        diagnostics.append(f'{path}: {error!r}')
            else:
                diagnostics.append('No valid pane PID available for /proc diagnostics')
            pytest.fail('\n'.join(diagnostics), pytrace=False)
    native_cwd = native_pane_field(env, pane, 'pane_current_path')
    before = tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid} #{pane_dead}')
    blocks = window_details.window_blocks(shutil.which('tmux'), tmux('display-message', '-p', '#{socket_path}'), window)
    assert len(blocks) == 2
    assert [block[0].plain.split(' · ')[0] for block in blocks] == [pane, other]
    assert 'exit 7' in blocks[0][1].plain
    assert blocks[0][2].plain == text('Cwd: ' + (native_cwd or 'unavailable')).plain
    assert 'preview-output' in '\n'.join(line.plain for line in blocks[0])
    assert tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid} #{pane_dead}') == before


def test_window_preview_uses_real_foreground_cwd(tmp_path, server, preview_terminals, monkeypatch):
    import shlex
    import sys
    import window_details

    env, tmux = server
    _, wait_for = preview_terminals
    monkeypatch.setenv('PIMUX_LANGUAGE', 'en')
    parent, child = tmp_path / 'parent', tmp_path / 'child\\研究  '
    parent.mkdir()
    child.mkdir()
    rc = tmp_path / 'parent.bash'
    rc.write_text("PS1='__PARENT_READY__> '\n")
    window, pane = tmux('new-window', '-d', '-t', 'seed', '-c', str(parent), '-P', '-F',
                        '#{window_id} #{pane_id}', 'bash', '--noprofile', '--rcfile', str(rc), '-i').split()
    wait_for(lambda: '__PARENT_READY__>' in tmux('capture-pane', '-p', '-t', pane))
    shell_pid = tmux('display-message', '-p', '-t', pane, '#{pane_pid}')
    command = shlex.join([sys.executable, '-c', 'import os, sys; os.chdir(sys.argv[1]); input()', str(child)])
    tmux('send-keys', '-t', pane, '-l', command)
    tmux('send-keys', '-t', pane, 'Enter')
    wait_for(lambda: native_pane_field(env, pane, 'pane_current_path') == str(child))
    if sys.platform == 'darwin':
        from host_runtime import process_cwd
        assert Path(process_cwd(shell_pid)) == parent
    else:
        assert Path(f'/proc/{shell_pid}/cwd').readlink() == parent
    blocks = window_details.window_blocks(shutil.which('tmux'), tmux('display-message', '-p', '#{socket_path}'), window)
    assert blocks[0][2].plain == 'Cwd: ' + str(child)
    assert tmux('display-message', '-p', '-t', pane, '#{pane_pid}:#{pane_dead}') == shell_pid + ':0'


@pytest.mark.parametrize('search', [True, False], ids=['search', 'expanded-window'])
def test_manager_targets_exact_window_and_pane_with_control_characters(tmp_path, server, preview_terminals, search):
    env, tmux = server
    start, wait_for = preview_terminals
    cwd = tmp_path / 'prefix\nunique-tail\\研究  '
    cwd.mkdir()
    window_name = 'wanted\twindow\nname'
    version = tuple(map(int, re.search(r'(\d+)\.(\d+)', tmux('-V')).groups()))
    if version >= (3, 8):
        # tmux 3.8 cmd-new-window/check_name rejects control bytes. Verify that
        # native boundary instead of demanding a window tmux cannot create.
        # Linux 3.4 still exercises control bytes in both the name and cwd.
        original_windows = tmux('list-windows', '-a', '-F', '#{window_id}')
        rejected = subprocess.run(['tmux', 'new-window', '-d', '-t', 'seed', '-n', window_name],
                                  env=env, capture_output=True, text=True)
        assert rejected.returncode == 1 and 'invalid window name:' in rejected.stderr, rejected.stderr
        assert tmux('list-windows', '-a', '-F', '#{window_id}') == original_windows
        window_name = 'wanted window name'
    window, pane = tmux('new-window', '-d', '-t', 'seed', '-n', window_name, '-c', str(cwd),
                        '-P', '-F', '#{window_id} #{pane_id}', 'sleep', '60').split()
    session = tmux('display-message', '-p', '-t', pane, '#{session_id}')
    assert native_pane_field(env, pane, 'pane_current_path') == str(cwd)
    before = tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}')
    script = '''source "$1"
configure_runtime
load_manager
connect_session() { printf '\\nOPEN:%s:%s:%s\\n' "$1" "$2" "$4"; }
manager
'''
    process, master, _, output = start(['bash', '-c', script, 'test', str(SOURCE / 'bin/pimux')], env)
    wait_for(lambda: '会话管理'.encode() in output)
    output.clear()
    if search:
        os.write(master, b'/unique-tail')

        def query_is_rendered():
            lines = bytes(output).rsplit(b'\x1b[H', 1)[-1].splitlines()
            return len(lines) > 1 and '会话管理'.encode() in lines[0] and b'unique-tail' in lines[1]

        wait_for(query_is_rendered)
    else:
        os.write(master, b'\x1b[C')
        wait_for(lambda: b'wanted window name' in output)
        os.write(master, b'\x1b[B\x1b[B')
    os.write(master, b'\r')
    wait_for(lambda: f'OPEN:{session}:{window}:{pane if search else ""}'.encode() in output)
    assert wait_terminal(process, master, timeout=5) == 0
    assert tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid}') == before


def test_window_preview_popup_preserves_two_attached_clients(tmp_path, server, preview_terminals):
    env, tmux = server
    start, wait_for = preview_terminals
    tmux('source-file', str(SOURCE / 'config/tmux.conf'))
    tmux('set-option', '-g', '@pimux_launcher', str(SOURCE / 'bin/pimux'))
    for name in ('PIMUX_RUNTIME_FILE', 'PIMUX_LANGUAGE_FILE'):
        tmux('set-environment', '-g', name, env[name])
    original, original_pane = tmux('display-message', '-p', '-t', 'seed:', '#{window_id} #{pane_id}').split()
    tmux('split-window', '-d', '-t', original_pane, 'sleep', '60')
    received = tmp_path / 'received'
    receiver_window, receiver = tmux(
        'new-window', '-d', '-t', 'seed', '-n', 'input-receiver', '-P', '-F', '#{window_id} #{pane_id}',
        'bash', '-c', 'while IFS= read -r line; do printf "%s\\n" "$line" >> "$1"; done',
        'receiver', str(received)).split()
    first = start([str(SOURCE / 'bin/pimux'), '-n', 'seed'], env)
    wait_for(lambda: len(tmux('list-clients', '-F', '#{session_id}').splitlines()) == 1)
    first_view = tmux('list-clients', '-F', '#{session_id}')
    second = start([str(SOURCE / 'bin/pimux'), '-n', 'seed'], env)
    wait_for(lambda: len(tmux('list-clients', '-F', '#{session_id}').splitlines()) == 2)
    views = tmux('list-clients', '-F', '#{session_id}').splitlines()
    second_view = next(view for view in views if view != first_view)
    tmux('select-window', '-t', f'{first_view}:{original}')
    tmux('select-window', '-t', f'{second_view}:{receiver_window}')
    tmux('select-pane', '-t', original_pane)
    tmux('copy-mode', '-t', original_pane)

    def clients():
        return sorted(tmux('list-clients', '-F', '#{client_name} #{session_id} #{window_id} #{pane_id} #{pane_mode}').splitlines())

    before_clients = clients()
    before_panes = tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid} #{pane_dead} #{pane_mode}')
    before_output = tmux('capture-pane', '-p', '-t', original_pane)
    assert tmux('display-message', '-p', '-t', original_pane, '#{pane_mode}') == 'copy-mode'
    os.write(first[1], b'\x01w')
    wait_for(lambda: '会话管理'.encode() in first[3])
    first[3].clear()
    os.write(first[1], b'd')
    wait_for(lambda: '窗口预览'.encode() in first[3])
    assert clients() == before_clients
    assert tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid} #{pane_dead} #{pane_mode}') == before_panes
    os.write(second[1], b'second-client-input\r')
    wait_for(lambda: received.exists() and received.read_text() == 'second-client-input\n')
    assert tmux('display-message', '-p', '-t', receiver, '#{pane_dead}') == '0'
    assert tmux('capture-pane', '-p', '-t', original_pane) == before_output
    first[3].clear()
    os.write(first[1], b'q')
    wait_for(lambda: '会话管理'.encode() in first[3])
    os.write(first[1], b'q')
    wait_for(lambda: '__manager' not in tmux('show-messages', '-J'))
    assert clients() == before_clients
    assert tmux('list-panes', '-a', '-F', '#{pane_id} #{pane_pid} #{pane_dead} #{pane_mode}') == before_panes


@pytest.mark.parametrize('replaced', [False, True])
def test_install_preserves_running_server_when_binary_differs_or_was_upgraded(tmp_path, server, preview_terminals, replaced):
    import shlex

    env, tmux = server
    start, wait_for = preview_terminals
    home = tmp_path / 'installed-home'
    home.mkdir()
    assert install(home).returncode == 0
    tmux('set-option', '-g', 'status-left', 'INSKEEP')
    tmux('new-session', '-d', '-s', 'other', 'sleep 60')
    first = start(['tmux', 'attach-session', '-t', 'seed'], env)
    second = start(['tmux', 'attach-session', '-t', 'other'], env)
    wait_for(lambda: b'INSKEEP' in first[3] and b'INSKEEP' in second[3])
    before = (
        tmux('list-panes', '-a', '-F', '#{pane_id}:#{pane_pid}:#{pane_dead}:#{pane_in_mode}'),
        tmux('list-clients', '-F', '#{client_name}:#{session_id}:#{window_id}:#{pane_id}'),
        tmux('show-options', '-gqv', 'status-left'),
    )
    wrapper = tmp_path / 'selected-tmux'
    disk_version = tmux('-V') if replaced else 'tmux 9.0'
    wrapper.write_text(f'#!/bin/bash\nif [[ $1 == -V ]]; then echo {shlex.quote(disk_version)}; else exec {shlex.quote(shutil.which("tmux"))} "$@"; fi\n')
    wrapper.chmod(0o755)
    Path(env['PIMUX_RUNTIME_FILE']).write_text(f'{wrapper}\ndefault\n{shutil.which("tmux")}\n')
    result = subprocess.run(
        ['bash', '-c', 'source "$1"; configure_runtime; PIMUX_TMUX_REPLACED=$2; reload_compatible_runtime',
         'test', str(SOURCE / 'scripts/setup-tmux.sh'), str(replaced).lower()],
        env={**env, 'HOME': str(home)}, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'Existing server kept unchanged' in result.stdout
    assert before == (
        tmux('list-panes', '-a', '-F', '#{pane_id}:#{pane_pid}:#{pane_dead}:#{pane_in_mode}'),
        tmux('list-clients', '-F', '#{client_name}:#{session_id}:#{window_id}:#{pane_id}'),
        tmux('show-options', '-gqv', 'status-left'),
    )
    assert first[0].poll() is None and second[0].poll() is None


def test_install_checks_new_runtime_module_before_replacing_launcher(tmp_path):
    home = tmp_path / 'home'
    home.mkdir()
    assert install(home).returncode == 0
    launcher = home / '.local/bin/pimux'
    old_launcher = '#!/bin/bash\n# pimux-managed: previous launcher\necho previous\n'
    launcher.write_text(old_launcher)
    helper = home / '.config/pimux/tmux_compat.bash'
    helper.write_text('# unrelated user file\n')
    result = install(home)
    assert result.returncode != 0
    assert launcher.read_text() == old_launcher
    assert helper.read_text() == '# unrelated user file\n'


def test_install_reload_preserves_other_server_and_its_attached_client(tmp_path, server, preview_terminals):
    import shlex

    env, tmux = server
    start, wait_for = preview_terminals
    home = tmp_path / 'home'
    home.mkdir()
    assert install(home).returncode == 0
    tmux('set-option', '-g', 'status-left', 'I-OLD')
    tmux('set-option', '-t', 'seed', '@pimux_launcher', str(home / '.local/bin/pimux'))
    tmux('-L', 'install-main', '-f', '/dev/null', 'new-session', '-d', '-s', 'fresh', 'sleep 60')
    try:
        tmux('-L', 'install-main', 'set-option', '-g', 'status-left', 'I-MAIN')
        tmux('-L', 'install-main', 'set-option', '-t', 'fresh', '@pimux_launcher', str(home / '.local/bin/pimux'))
        old_client = start(['tmux', 'attach-session', '-t', 'seed'], env)
        primary_client = start(['tmux', '-L', 'install-main', 'attach-session', '-t', 'fresh'], env)
        wait_for(lambda: b'I-OLD' in old_client[3] and b'I-MAIN' in primary_client[3])
        old_settings = (tmux('show-options', '-g'), tmux('show-options', '-t', 'seed'), tmux('list-keys'))

        def programs_and_clients(options):
            return (
                tmux(*options, 'list-panes', '-a', '-F', '#{pane_id}:#{pane_pid}:#{pane_dead}:#{pane_in_mode}'),
                tmux(*options, 'list-clients', '-F', '#{client_name}:#{session_id}:#{window_id}:#{pane_id}'),
            )

        before = [programs_and_clients(options) for options in ([], ['-L', 'install-main'])]
        Path(env['PIMUX_RUNTIME_FILE']).write_text(f"{shutil.which('tmux')}\ninstall-main\n{shutil.which('tmux')}\n")
        inherited = dict(env, HOME=str(home),
                         TMUX=tmux('display-message', '-p', '#{socket_path},#{pid},0'),
                         TMUX_PANE=tmux('display-message', '-p', '-t', 'seed', '#{pane_id}'))
        result = subprocess.run(
            ['bash', '-c', 'source "$1"; configure_runtime; reload_compatible_runtime',
             'test', str(SOURCE / 'scripts/setup-tmux.sh')],
            env=inherited, capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert tmux('-L', 'install-main', 'show-options', '-gqv', '@pimux_theme')
        assert tmux('-L', 'install-main', 'show-options', '-qv', '-t', 'fresh', '@pimux_launcher') == str(home / '.local/bin/pimux')
        # The installer removes its checkout on exit. Splitting an already
        # running session must still start the installed interactive shell.
        default = tmux('-L', 'install-main', 'show-options', '-qv', '-t', 'fresh', 'default-command')
        assert shlex.split(default)[-3:] == ['--rcfile', str(home / '.config/pimux/shell.bash'), '-i']
        assert old_settings == (tmux('show-options', '-g'), tmux('show-options', '-t', 'seed'), tmux('list-keys'))
        assert before == [programs_and_clients(options) for options in ([], ['-L', 'install-main'])]
        assert old_client[0].poll() is None and primary_client[0].poll() is None
    finally:
        tmux('-L', 'install-main', 'kill-server')


@pytest.mark.parametrize('platform', ['linux', 'darwin'])
@pytest.mark.parametrize('native_cwd', ['', '/work/foreground\n研究  '])
@pytest.mark.parametrize('dead', [False, True])
def test_window_preview_process_cwd_fallback_is_platform_specific(monkeypatch, platform, native_cwd, dead):
    import window_details
    from inspect_ui import text

    calls = []

    def run(command, **kwargs):
        if 'list-panes' in command:
            output = f'%1\t101\t{int(dead)}\t0\n'
        elif 'display-message' in command:
            output = {'#{pane_current_command}': 'bash', '#{pane_current_path}': native_cwd,
                      '#{@pimux_command_status}': '0'}[command[-1]] + '\n'
        else:
            assert 'capture-pane' in command
            output = 'recent output\n'
        return subprocess.CompletedProcess(command, 0, output.encode(), b'')

    def mac_cwd(pid):
        calls.append(('darwin', pid))
        return '/work/fallback'

    def linux_cwd(path):
        calls.append(('linux', str(path)))
        return Path('/work/fallback')

    monkeypatch.setenv('PIMUX_LANGUAGE', 'en')
    monkeypatch.setattr(window_details.sys, 'platform', platform)
    monkeypatch.setattr(window_details.subprocess, 'run', run)
    monkeypatch.setattr(window_details, 'process_cwd', mac_cwd)
    monkeypatch.setattr(window_details.Path, 'readlink', linux_cwd)
    blocks = window_details.window_blocks('tmux', '/test/socket', '@1')
    expected = native_cwd or ('unavailable' if dead else '/work/fallback')
    assert blocks[0][2].plain == text('Cwd: ' + expected).plain
    expected_calls = [] if native_cwd or dead else [
        (platform, '101' if platform == 'darwin' else '/proc/101/cwd')]
    assert calls == expected_calls


def test_remote_servers_popup_returns_to_the_same_local_pane(server, preview_terminals):
    env, tmux = server
    start, wait_for = preview_terminals
    ssh_config = Path(env['HOME']) / '.ssh/config'
    ssh_config.parent.mkdir(mode=0o700, exist_ok=True)
    ssh_config.write_text('Host dashboard-fixture\n HostName fixture.invalid\n')
    process, master, _, output = start([str(SOURCE / 'bin/pimux'), '-n', 'seed'], env)
    wait_for(lambda: '离开'.encode() in output)
    selected = tmux('list-clients', '-F', '#{pane_id} #{pane_pid}')
    os.write(master, b'\x01h')
    wait_for(lambda: '工作终端'.encode() in output)
    os.write(master, b'b')
    wait_for(lambda: b'dashboard-fixture' in output)
    output.clear()
    os.write(master, b'q')
    wait_for(lambda: '离开'.encode() in output)
    assert tmux('list-clients', '-F', '#{pane_id} #{pane_pid}') == selected
    os.write(master, b'\x01d')
    assert wait_terminal(process, master) == 0


def test_pane_inventory_is_read_only_filterable_and_hides_only_live_views(server, tmp_path):
    env, tmux = server

    def inventory(*options):
        raw = subprocess.check_output([str(SOURCE / "bin/pimux"), "ls", "--json", *options], env=env)
        assert b"private scrollback" not in raw
        return json.loads(raw)

    source = tmux("display-message", "-p", "-t", "=seed:", "#{session_id}")
    path = tmp_path / "space\n训练-data  "
    path.mkdir()
    window, pane = tmux("new-window", "-d", "-t", source, "-n", "baseline", "-c", str(path),
                        "-P", "-F", "#{window_id} #{pane_id}", "printf 'private scrollback'; sleep 120").split()
    other = tmux("split-window", "-d", "-t", pane, "-P", "-F", "#{pane_id}", "sleep 120")
    view = tmux("new-session", "-d", "-s", "view", "-t", source, "-P", "-F", "#{session_id}")
    tmux("set-option", "-t", view, "@pimux_origin", source)
    tmux("set-option", "-t", view, "@pimux_view", "seed")
    fields = "#{session_id} #{window_id} #{pane_id} #{pane_pid} #{window_active} #{pane_active}"
    before = tmux("list-panes", "-a", "-F", fields)
    result = inventory()
    assert result["version"] == 1 and result["server_pid"] == int(tmux("display-message", "-p", "#{pid}"))
    assert result["socket"] == str(Path(tmux("display-message", "-p", "#{socket_path}")).resolve())
    assert len(result["panes"]) == 3
    assert {item["session_id"] for item in result["panes"]} == {source}
    item, = inventory("训练-data BaSeLiNe")["panes"]
    assert (item["window_id"], item["pane_id"], item["active"]) == (window, pane, True)
    assert item["path"].endswith("space 训练-data  ")
    location = f"{item['window_index']}.{item['pane_index']}"
    assert inventory("baseline " + location)["panes"] == [item]
    listing = subprocess.check_output([str(SOURCE / "bin/pimux"), "ls", "BaSeLiNe"], env=env, text=True)
    assert "2 panes" in listing and "训练-data" in listing and len(listing.splitlines()) == 1
    assert inventory(other)["panes"][0]["active"] is False
    assert inventory("does-not-match")["panes"] == []
    assert tmux("list-panes", "-a", "-F", fields) == before
    tmux("kill-session", "-t", source)
    assert {item["session_id"] for item in inventory()["panes"]} == {view}
    replacement = tmux("new-session", "-d", "-s", "seed", "-P", "-F", "#{session_id}")
    assert {row["session_id"] for row in inventory()["panes"]} == {view, replacement}
    assert len(subprocess.check_output([str(SOURCE / "bin/pimux"), "ls"], env=env).splitlines()) == 3
    pid = tmux("display-message", "-p", "#{pid}")
    script = 'source "$1"; configure_runtime; load_manager; manager_close "$2" "$3" "" ""'
    subprocess.run(["bash", "-c", script, "test", str(SOURCE / "bin/pimux"), pid, replacement],
                   env=env, capture_output=True, check=True)
    assert tmux("list-sessions", "-F", "#{session_id}") == view
    tmux("kill-server")
    empty = inventory()
    assert empty["server_pid"] is None and empty["panes"] == []
    assert subprocess.run(["tmux", "list-sessions"], env=env, capture_output=True).returncode != 0


def test_manager_rechecks_target_after_confirmation(server, preview_terminals):
    env, tmux = server
    start, wait_for = preview_terminals
    pane = tmux("new-window", "-d", "-t", "seed", "-n", "move-me", "-P", "-F", "#{pane_id}", "sleep 120")
    destination = tmux("display-message", "-p", "-t", "seed:", "#{pane_id}")
    process, master, _, output = start([str(SOURCE / "bin/pimux"), "local"], env)
    wait_for(lambda: "会话管理".encode() in output)
    os.write(master, b"/move-me\t\tx")
    wait_for(lambda: "关闭分屏".encode() in output)
    tmux("join-pane", "-d", "-s", pane, "-t", destination)
    before = tmux("list-panes", "-a", "-F", "#{window_id}:#{pane_id}:#{pane_pid}")
    os.write(master, b"y")
    wait_for(lambda: "目标已改变".encode() in output)
    assert tmux("list-panes", "-a", "-F", "#{window_id}:#{pane_id}:#{pane_pid}") == before
    os.write(master, b"q")
    assert wait_terminal(process, master) == 0


def test_manager_cannot_close_reused_ids_on_restarted_server(server):
    env, tmux = server
    old = tmux("display-message", "-p", "#{pid}")
    sid = tmux("display-message", "-p", "#{session_id}")
    tmux("kill-server")
    wait_server_exit(old)
    tmux("-f", "/dev/null", "new-session", "-d", "-s", "replacement")
    assert tmux("display-message", "-p", "#{pid}") != old
    assert tmux("display-message", "-p", "#{session_id}") == sid
    script = 'source "$1"; configure_runtime; load_manager; manager_close "$2" "$3" "" ""'
    rejected = subprocess.run(["bash", "-c", script, "test", str(SOURCE / "bin/pimux"), old, sid],
                              env=env, capture_output=True)
    assert rejected.returncode != 0
    assert tmux("list-sessions", "-F", "#{session_name}") == "replacement"


def test_quick_actions_use_keyboard_without_waiting_for_terminal_probes(server, preview_terminals):
    env, tmux = server
    env.pop("TERM_PROGRAM", None)
    env.pop("TERM_PROGRAM_VERSION", None)
    env["NO_COLOR"] = "1"
    start, wait_for = preview_terminals
    before = tmux("list-panes", "-a", "-F", "#{pane_id}:#{pane_pid}")
    process, master, _, output = start([str(SOURCE / "bin/pimux"), "local"], env)
    wait_for(lambda: "会话管理".encode() in output)
    os.write(master, b":")
    wait_for(lambda: "查找操作".encode() in output)
    os.write(master, "网络 远程\r".encode())
    wait_for(lambda: "首页".encode() in output.rsplit(b"\x1b[?1049h", 1)[-1]
             and "手动添加服务器".encode() in output)
    # This PTY deliberately never responds to discovery. Waiting on it would
    # delay first paint or swallow keys sent while opening a tool.
    assert not any(seq in output for seq in (b"\x1bP+q", b"\x1b[>q", b"\x1b[6n", b"\x1b[?1006$p"))
    output.clear()
    os.write(master, b"q")
    wait_for(lambda: "会话管理".encode() in output)
    os.write(master, b"q")
    assert wait_terminal(process, master) == 0
    assert tmux("list-panes", "-a", "-F", "#{pane_id}:#{pane_pid}") == before


def test_home_preference_language_and_local_return_without_nested_managers(server, preview_terminals):
    env, tmux = server
    env.pop("PIMUX_HOME_VIEW")
    start, wait_for = preview_terminals
    launcher = str(SOURCE / 'bin/pimux')

    def run(*args, status=0):
        result = subprocess.run([launcher, *args], env=env, text=True, capture_output=True, timeout=5)
        assert result.returncode == status, result.stderr
        return result.stdout.strip()

    before = tmux("list-panes", "-a", "-F", "#{pane_id}:#{pane_pid}")
    assert run('home') == 'auto'
    assert run('home', 'servers') == 'servers'
    run('home', 'unexpected', status=2)
    assert run('home') == 'servers'
    assert run('language', 'en') == 'en'
    run('language', 'wrong', status=2)
    assert run('language') == 'en'
    process, master, _, output = start([launcher], env)
    wait_for(lambda: b'Home' in output and b'Add server' in output and '▌'.encode() in output)
    output.clear()
    os.write(master, b'\x10')
    wait_for(lambda: b'Find an action' in output)
    output.clear()
    os.write(master, '快捷键\r'.encode())
    wait_for(lambda: b'Keyboard shortcuts' in output)
    output.clear()
    os.write(master, b'q')
    wait_for(lambda: b'Home' in output and b'Add server' in output and '▌'.encode() in output)
    output.clear()
    os.write(master, b'L')
    wait_for(lambda: '首页'.encode() in output and '手动添加服务器'.encode() in output)
    assert run('language') == 'zh'
    output.clear()
    os.write(master, b'\t')
    wait_for(lambda: '会话管理'.encode() in output)
    for _ in range(2):
        output.clear()
        os.write(master, b'b')
        wait_for(lambda: '首页'.encode() in output and '手动添加服务器'.encode() in output)
        output.clear()
        os.write(master, b'\t')
        wait_for(lambda: '会话管理'.encode() in output and '本机'.encode() in output)
    output.clear()
    os.write(master, b'q')
    wait_for(lambda: '首页'.encode() in output and '手动添加服务器'.encode() in output)
    os.write(master, b'q')
    assert wait_terminal(process, master) == 0
    assert tmux("list-panes", "-a", "-F", "#{pane_id}:#{pane_pid}") == before
    assert run('home', 'local') == 'local'
    assert run('home', 'auto') == 'auto'
    diagnostic = json.loads(run('doctor', '--json'))
    assert diagnostic['ready'] and diagnostic['language'] == 'zh'
    assert diagnostic['channel'] == 'checkout'
    assert diagnostic['home'] == ('servers' if sys.platform == 'darwin' else 'local')
    assert not any(s in str(diagnostic) for s in (env['HOME'], env['TMUX_TMPDIR'], 'seed'))


def test_source_upgrades_do_not_silently_install_a_release_and_respect_path_opt_out(tmp_path, monkeypatch):
    home = tmp_path / 'source'
    home.mkdir()
    monkeypatch.setenv('PIMUX_SKIP_PATH', '1')
    assert install(home).returncode == 0
    assert not (home / '.bashrc').exists() and not (home / '.zprofile').exists()
    launcher = home / '.local/bin/pimux'
    before = launcher.read_bytes()
    curl = tmp_path / 'curl'
    curl.write_text('#!/bin/sh\nexit 78\n')
    curl.chmod(0o755)
    env = dict(os.environ, HOME=str(home), PATH=f'{tmp_path}:{os.environ["PATH"]}')
    for binary in (launcher, SOURCE / 'bin/pimux'):
        result = subprocess.run([str(binary), 'update'], env=env, text=True, capture_output=True)
        assert result.returncode == 2 and 'setup-tmux.sh' in result.stderr
        assert launcher.read_bytes() == before
    launcher.write_text('#!/bin/bash\n# pimux-managed: previous launcher\n')
    old = launcher.read_bytes()
    conflict = home / '.config/pimux/workspace_view.py'
    conflict.write_text('unrelated local module\n')
    assert install(home).returncode != 0
    assert conflict.read_text() == 'unrelated local module\n'
    assert launcher.read_bytes() == old


def test_main_updater_preserves_install_source(tmp_path, monkeypatch):
    home = tmp_path / 'main'
    home.mkdir()
    monkeypatch.setenv('PIMUX_INSTALL_CHANNEL', 'main')
    assert install(home).returncode == 0
    curl = tmp_path / 'curl'
    curl.write_text('''#!/usr/bin/env bash
while (( $# )); do
    if [[ $1 == https://* ]]; then printf '%s\\n' "$1"; fi
    if [[ $1 == -o ]]; then destination=$2; break; fi
    shift
done
cat > "$destination" <<'END'
echo "installer $PIMUX_NO_OPEN $*"
END
''')
    curl.chmod(0o755)
    env = dict(os.environ, HOME=str(home), PATH=f'{tmp_path}:{os.environ["PATH"]}')
    result = subprocess.run([str(home / '.local/bin/pimux'), 'update'], env=env, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    if sys.platform == 'darwin':
        assert result.stdout.splitlines() == ['https://raw.githubusercontent.com/2-mo/pimux/main/install-macos.sh', 'installer 1 ']
    else:
        assert result.stdout.splitlines() == ['https://raw.githubusercontent.com/2-mo/pimux/main/install.sh', 'installer 1 --main']


def test_doctor_clipboard_payload_matches_the_visible_sample(server):
    import base64
    env, _ = server
    master, slave = os.openpty()
    try:
        proc = subprocess.Popen([str(SOURCE / 'bin/pimux'), 'doctor', '--clipboard'], env=env,
                                stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        output = bytearray()
        assert wait_terminal(proc, master, output=output) == 0
        while select.select([master], [], [], .01)[0]:
            data = os.read(master, 4096)
            if not data:
                break  # EOF remains readable on Darwin PTYs.
            output.extend(data)
        payload = re.search(rb'\x1b]52;c;([^\x07]+)\x07', output)
        assert payload and base64.b64decode(payload[1]) == b'pimux clipboard test'
    finally:
        os.close(master)
        os.close(slave)


@pytest.mark.parametrize('mode,title', [('servers', 'PiMux  /  Home'), ('local', 'Session manager')])
def test_motion_terminal_writes_only_the_marker_then_stops(server, preview_terminals, mode, title):
    env, _ = server
    Path(env['PIMUX_LANGUAGE_FILE']).write_text('en\n')
    env.update(PIMUX_HOME_VIEW=mode, PIMUX_MOTION='on')
    for name in ('SSH_TTY', 'SSH_CONNECTION'):
        env.pop(name, None)
    start, wait_for = preview_terminals
    process, master, _, output = start([str(SOURCE / 'bin/pimux')], env)
    wait_for(lambda: title.encode() in output and b'\033[H ' in output)
    # First paint and the one-cell cues may share a write. No full paints
    # or terminal queries are allowed after the original frame.
    frames = bytes(output).rsplit(b'\033[H\033[2J', 1)[-1].split(b'\033[H')
    assert title.encode() in frames[0] and len(frames) >= 3 and frames[-1] == b' '
    assert all(len(frame) < 64 and b'\n' not in frame for frame in frames[1:])
    assert not select.select([master], [], [], .25)[0]
    os.write(master, b'q')
    assert wait_terminal(process, master) == 0


def test_motion_shortcut_stays_off_across_reopen_and_accepts_early_keys(server, preview_terminals):
    env, _ = server
    env.pop('PIMUX_MOTION', None)
    env['PIMUX_HOME_VIEW'] = 'servers'
    env['PIMUX_MOTION_FILE'] = str(Path.home() / 'motion')
    for name in ('NO_COLOR', 'SSH_TTY', 'SSH_CONNECTION'):
        env.pop(name, None)
    command = [str(SOURCE / 'bin/pimux')]
    start, wait_for = preview_terminals
    process, master, _, output = start(command, env)
    wait_for(lambda: 'PiMux  /  首页'.encode() in output)
    output.clear()
    os.write(master, b'M')
    wait_for(lambda: '已关闭动效'.encode() in output)
    assert Path(env['PIMUX_MOTION_FILE']).read_text() == 'off\n'
    os.write(master, b'q')
    assert wait_terminal(process, master) == 0
    process, master, _, output = start(command, env)
    wait_for(lambda: 'PiMux  /  首页'.encode() in output)
    # A full 160x32 paint may span several PTY reads. Inspect all of them.
    end = time.monotonic() + .65
    while time.monotonic() < end:
        if select.select([master], [], [], .05)[0]:
            output.extend(os.read(master, 65536))
    assert b'\033[H' not in output.split(b'\033[H\033[2J', 1)[1]
    output.clear()
    os.write(master, b'\t')
    wait_for(lambda: '会话管理'.encode() in output)
    output.clear()
    os.write(master, b'M')
    wait_for(lambda: '已开启动效'.encode() in output)
    assert Path(env['PIMUX_MOTION_FILE']).read_text() == 'on\n'
    output.clear()
    os.write(master, b'b')
    wait_for(lambda: 'PiMux  /  首页'.encode() in output and b'\033[H ' in output)
    os.write(master, b'q')
    assert wait_terminal(process, master) == 0
    result = subprocess.run([*command, 'motion', 'auto'], env=env, capture_output=True, timeout=5, check=True)
    assert b'\033' not in result.stdout and Path(env['PIMUX_MOTION_FILE']).read_text() == 'auto\n'
