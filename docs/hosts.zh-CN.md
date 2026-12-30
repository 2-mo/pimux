# 远程服务器与会话

[English](hosts.md) · [连接路径](networking.zh-CN.md) · [快捷键](shortcuts.zh-CN.md)

Mac 上直接运行 `pimux`。两种系统都可以用 `pimux hosts manage` 打开服务器列表。先在本机浏览别名，再按需连接，离开会话后回到原列表。远端 Linux 账号需要 Python 3.10+ 和稳定的 `/etc/machine-id`。管理会话还需要 tmux 3.2+，进入会话需要服务器允许分配 PTY。仅查资源时，tmux 可选。

## 添加第一台服务器

已经在终端或 VS Code 使用 SSH 别名，可以直接运行 `pimux hosts`。否则，在自己的 `~/.ssh/config` 添加一个明确的别名。以下主机名和账号请换成管理员提供的值。

```sshconfig
Host gpu-lab
    HostName gpu.example.com
    User researcher
    Port 22
```

首次接受主机密钥前，请通过独立渠道和管理员核对指纹。用系统的 `ssh gpu-lab` 确认能登录，再退出远端 shell。PiMux 会拒绝未知或已变更的主机密钥。需要跳板时，先看 [ProxyJump 示例](networking.zh-CN.md#通过跳板机连接)。

```sh
pimux hosts
pimux hosts manage
```

按 `/` 筛选服务器，按 `Enter` 连接。下次启动会选中上次成功连接的服务器。用 `p` 置顶或取消置顶。退出搜索后按 `i` 预览连接路径，按 `?` 打开帮助。记不清按键时，按 `:` 或 `Ctrl-P` 输入「显存」「跳板」或 `gpu`，即可选择当前可用的操作。只浏览列表不会请求服务器。

## 找回正在运行的实验

1. 连上后选中会话，按 `→` 展开分屏。按 `/` 输入 `vision tail` 等关键词，可以找到当前没在前台的日志分屏。每个词都要匹配会话或同一个分屏的元数据，搜索范围不含终端输出。按 `Tab` 可选中结果，暂不进入。
2. 按 `g` 查内存和显卡，再按 `Enter` 直接进入选中的会话或分屏。只想看一眼就按 `g` 返回。比较已连接的机器用 `G`。
3. 进入后按远端 tmux 的快捷键操作。先按前缀键，松开后按 `d` 离开。原生 tmux 一般用 `Ctrl-b`，PiMux 工作区一般用 `Ctrl-a`。列表会尽可能显示实际前缀键。
4. 按 `←` 收起会话，再按一次回到服务器行。可以连接下一台，也可以在服务器行按 `d` 断开当前连接。按 `q` 退出列表并关闭这个管理器的连接。

### 找不到已有会话

在已连接的服务器行按 `s`。SSH 别名默认先看 `pimux` 套接字，普通 `tmux` 通常使用 `default`。切换只查看另一组会话，保留原有配置和服务状态。断开连接后恢复默认选择。创建同名会话前请核对主机、账号和套接字。

### 新建、拆分与关闭

连接后按 `n` 输入会话名。按 `Enter` 在后台创建，再按一次进入。选中具体分屏按 `v` 左右拆分，按 `-` 上下拆分。共享窗口的其他用户也会看到布局变化。要关闭整个会话，先选中会话行按 `x`，核对服务器、套接字、会话名和 ID，再按 `y`。这会结束所有人共享的程序。按 `Esc` 取消。

### 多开终端与慢网络

两个标签页可以同时看同一会话的不同窗口。额外的连接使用 tmux 分组视图。程序、窗口布局和同一窗口里的活动分屏仍共享，避免从两边同时往同一分屏输入。

每台打开的服务器在当前管理器中有一条独立的已验证 SSH 连接。在列表内，当前主机约每 5 秒刷新会话，其他已连接主机约每 30 秒刷新。按 `r` 主动刷新。资源快照可复用 60 秒。在尚未连接的主机上按 `g` 会明确发起一次查询。

对比页会在 60 秒后隐藏过期读数。按 `r` 重新读取，一直开着这个页面也不会连续查询 GPU。

### 网络中断后

工作会话使用 [SSH 保活机制](https://man.openbsd.org/ssh_config.5#ServerAliveInterval)，检查间隔 5 秒，允许连续 3 次未应答。短暂卡顿后可能继续使用原连接。切换网络仍然可能中断 TCP 连接。

断开后，选中服务器按 `Enter` 重新连接。在同一个管理器里，PiMux 会核对机器、账号、套接字、tmux 服务进程和目标 ID。匹配时会重新选中之前的分屏，确认后再按 `Enter` 进入。目标变更时请重新选择。退出管理器后清除这次选择。

执行操作时会校验服务器、账号、tmux 服务实例和目标 ID。网络中断后若未收到回执，请重连确认结果再决定下一步。PiMux 不会自动重放写操作。参见[休眠与切换网络后的恢复办法](troubleshooting.zh-CN.md)。

## 复用 SSH 与 VS Code 配置

```sh
pimux hosts
pimux hosts inspect gpu-lab compute-02
pimux hosts inspect gpu-lab compute-02 --json
```

第一条只在本机发现候选服务器。后两条会请求指定机器的只读快照。PiMux 会读取 `~/.ssh/config`，以及 macOS 和 Linux 上 VS Code、Code Insiders、VSCodium 的用户和配置文件设置。支持 JSONC 注释、末尾逗号、`remote.SSH.configFile`、绝对路径、`~/`、`${userHome}` 和 `${env:HOME}`。可用 `pimux hosts discover --settings /absolute/path/settings.json` 指定额外设置。无法解析的变量和相对配置路径会显示提示。

发现过程只列出明确的正向别名。会在限定范围内跟随 `Include`，以 `~/.ssh` 为基准解析相对用户路径，报告循环、缺失文件、通配符、排除规则和条件 `Match`。此时不执行 shell、`ssh -G`、`Match exec`、`ProxyCommand`，也不连接主机。发现阶段跳过身份文件和不能归类的过宽匹配。显式选择的输入先检查文件类型标记，发现私钥头就停止读取。配置检查不完整时拒绝连接。

同名别名出现在多个配置时，请在子命令前指定正确的文件。

```sh
pimux hosts --ssh-config '/absolute/path/ssh config' inspect gpu-lab
pimux hosts --ssh-config '/absolute/path/ssh config' manage
```

实际连接由系统 OpenSSH 解释 `Host`、`Include`、非执行型 `Match`、`ProxyJump`、密钥和主机信任规则。PiMux 会严格校验主机密钥，禁用自动更新、代理转发、额外本地命令和自动向 agent 或钥匙串保存密钥。拒绝自定义 `ProxyCommand` 和 `Match exec`。跳板子进程也受严格策略约束。

PiMux 把已检查的配置和引用文件暂存到私有目录，避免跳板经过带空格等特殊字符的路径时被误解析。对目标机选定专用密钥时只调整目标的临时副本，各跳板继续使用原来的已检查规则。原始文件保留，临时副本在结束、失败或取消后清理。

发现的主机 ID 由配置路径和别名确定。首次读取会核对已有 SSH 主机密钥和返回的 Linux 机器 ID，不会自动记住一个新的永久机器 ID。要强制指定机器 ID，可使用下面的显式清单。只读批量查询不弹出认证提示。终端查询可为已经验证过的指定密钥请求口令。

## 可选的显式主机清单

下面是格式示例。请用管理员核实过的值和文件路径替换占位内容。

```sh
pimux hosts add lab_a --name 'Lab A' --address 127.0.0.1 --port 2222 \
  --user fixture --node-id 0123456789abcdef0123456789abcdef \
  --known-hosts /absolute/path/verified_known_hosts --identity-file /absolute/path/test_key
pimux hosts list
pimux hosts inspect lab_a
pimux hosts inspect --all
```

`add` 只在本机原子写入 `~/.config/pimux/hosts.json`，权限 0600。版本为 1，主机 ID 和预期机器 ID 必须唯一。拒绝损坏的文件及符号链接。直接地址条目使用指定的主机信任文件和身份文件或 agent，忽略环境中的其他 SSH 配置和默认私钥搜索。私钥内容由 OpenSSH 处理。`--all` 只查询这份清单，最多 32 项。

## 快照范围与失败处理

PiMux 用固定的 SSH 命令在内存中运行只依赖标准库的 Python 代码，禁写字节码，参数通过标准输入里的 JSON 传递。服务器无需常驻采集程序。远端 shell 启动时多打印的内容可能破坏协议。

`pimux.snapshot` 第 1 版校验帧长度、请求 ID、主机、套接字、机器 ID、账号和各项数据。字段异常、重复 JSON 键、非有限数字、超限输出、前后杂音都会被拒绝。即使不同服务器上有同名会话和相同的 `$0`，仍由主机、套接字和会话 ID 区分。

- 会话只列已有名称和窗口数，不捕获输出，也不改变焦点。
- 系统资源来自 Linux 负载与 `/proc/meminfo`，不推算容器的 cgroup 配额。
- 网络显示现有接口和地址。显卡通过 NVIDIA 工具查询。缺少工具、权限不足、采集错误和可用信息分别呈现。

批量模式最多并发查询 4 台，单台超时可设 1 到 30 秒，默认 10 秒。终端模式顺序处理，避免认证提示重叠。已选身份的交互认证期限为 120 秒。连接、主机密钥、认证、协议、身份不符和超时分别报错。失败主机保留自己的错误，其他结果仍可用。连接或协议失败返回非零状态。取消时会清理本次进程组和管道。

## 预览公钥授权

已有能正常登录的账号可跳过本节。只有在你有权修改目标账号的 SSH 授权时才使用设置向导。

```sh
pimux hosts access-preview gpu-lab
pimux hosts access-preview gpu-lab --key /absolute/path/chosen_key.pub
```

预览只查找公钥文件和配置中明确的公钥伴随文件，按指纹去重。有多个候选或存在条件歧义时，用 `--key` 指定。选定后才会连接，展示实际主机、账号、机器 ID、核验过的主机密钥指纹、用户公钥指纹和拟授予的权限。它检查标准 `~/.ssh/authorized_keys`，保留已有限制，拒绝异常归属、危险权限和符号链接。列表里已有公钥也需要实际认证才能确认可用。自定义授权路径和外部策略请向管理员核实。

## 确认写入公钥

```sh
pimux hosts access-setup gpu-lab
```

向导会选中唯一适用的公钥，也可用 `--key /absolute/path/chosen_key.pub` 指定。没有公钥时由系统 `ssh-keygen` 临时生成 Ed25519 密钥，在原生提示里设置口令。确认前取消会清理临时候选，确认后才会保留到空闲的 `~/.ssh/id_ed25519` 或其下同目录的唯一文件名，私钥权限 0600。已有文件不会被覆盖，密码和口令不会写进命令参数、配置或日志。

请核对实际账号、服务器、机器 ID、主机密钥指纹、公钥指纹、新密钥保存位置和持久授权范围。没有自动确认选项。确认后会再次检查原始配置、公钥和远端授权文件摘要。遇到符号链接、硬链接、危险权限或超限文件会停止。原有限制会保留，已受限的同一把密钥不会再添加无限制副本。

写入只追加带唯一标记的一行，再关闭密码与键盘交互认证，用所选密钥新建连接核对主机密钥、机器 ID、账号和公钥指纹。即使验证失败，授权也可能已存在。为保留其他工具的并发修改，PiMux 保留文件和操作回执，撤销请与管理员协作完成。

### 中途断线与身份恢复

本机私有回执位于 `~/.local/state/pimux/enrollment/`，远端记录位于 `~/.ssh/.pimux-enrollment/`。通道中断后会先检查原操作状态，再次运行向导时也会识别待确认记录。用 `pimux hosts access-setup gpu-lab --operation ID` 明确选择原操作。原账号与 UID、节点 ID、主机密钥、配置摘要和公钥指纹都必须一致。目标变化或无法核实时保留待确认记录，不盲目追加授权。

成功验证后，PiMux 在 `~/.local/state/pimux/identities/` 保存公钥元数据和目标绑定。后续检查会复用选择，不自动尝试其他密钥。目标使用单独的临时配置和 `IdentitiesOnly=yes`，各跳板仍可有自己的身份。交互终端可提示输入已选密钥的口令，批量查询不会提示。不会自动把新密钥加入 agent 或 Mac 钥匙串。

`pimux hosts identity-reset gpu-lab` 只清除本机偏好，不连接服务器、不撤销远端授权，也不删除待确认的操作。外部 SSH 和 VS Code 设置保持原样。

### 跳板机与 Tailscale

每一跳都检查主机密钥，跳板和目标可能分别请求口令或多因素认证。通过 Tailscale 网络连接普通 OpenSSH 可以使用公钥。检测到 Tailscale SSH 策略登录或登录方式不明时，向导会拒绝写授权。详见[网络连接](networking.zh-CN.md)。

## 验证范围

SSH 测试使用两台临时 Linux 服务器，各有不同的主机密钥和机器 ID，并包含同名会话。覆盖认证、真实 ProxyJump、独立窗口、套接字切换、失败隔离、过期目标、回执丢失和密钥恢复。测试用 agent 和密钥独立隔离。Tailscale 状态用样例数据验证。真实团队网络的访问策略、物理显卡和远端 macOS 仍需分别验证。
