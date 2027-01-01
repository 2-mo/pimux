# 跳板机、Tailscale 与隧道

[English](networking.md) · [远程服务器](hosts.zh-CN.md)

每次切换办公网、校园网或手机热点后，把问题分成三步。SSH 第一跳连到谁？跳板能否到达下一台机器？应用是否还依赖另一条端口转发？能打开 shell 只说明其中一部分正常。

## 预览连接路径

选中别名按 `i`，按 `r` 刷新，按 `Esc` 返回。命令行也可以用下面两条命令。

```sh
pimux hosts route gpu-lab
pimux hosts route gpu-lab --json
```

PiMux 用本机系统 OpenSSH 的 `ssh -G` 读取已检查的配置，关闭主机名规范化。页面逐跳显示账号、主机名、端口和配置的 tmux 套接字。预览不会发起 SSH 会话或端口转发。实际连接还取决于 DNS、防火墙、主机密钥和登录策略。JSON 包含主机名和用户名，分享前请先检查。

## 通过跳板机连接

只有一台跳板时，在首页按 `a`，先填**最终要登录的服务器**。用 `Tab` 移到**跳板机与密钥**，按 `Enter` 展开，选择已有的跳板别名，或输入 `login@gateway.example.com:2222`。密钥路径用于目标机，选中的跳板别名沿用自己的 OpenSSH 配置。保存后按 `i`，核对两台机器的账号再连接。

Tailscale IP 或 MagicDNS 名称可以填在目标地址或第一跳。要看清由谁解析地址，例如实验室内网主机名可能只有跳板机能解析，Mac 本机无法直接解析。

已有 OpenSSH 工作流或需要多级跳板时，也可以在 `~/.ssh/config` 参考下面的写法。请替换示例主机、端口和账号。首次通过系统 SSH 登录前，分别向管理员核对每一跳的主机密钥指纹。

```sshconfig
Host edge
    HostName gateway.example.com
    User login
    Port 2222

Host gpu-lab
    HostName gpu.internal.example.com
    User researcher
    ProxyJump edge
```

在 PiMux 里直接选 `gpu-lab`。跳板机负责转发，目标机和跳板机可以有不同的账号和身份文件。第二台跳板可以单独写一个 `Host core` 配置块，然后在目标段使用 `ProxyJump edge,core`。PiMux 最多预览 7 个跳板加 1 个目标，并检查循环。详见 [OpenSSH 的 ProxyJump 说明](https://man.openbsd.org/ssh_config.5#ProxyJump)。

跳板出错时，先看错误提示标出了哪一跳，核对该跳的主机名、端口、主机密钥和认证方式。转发被拒绝可能说明网关不允许访问下一跳，请向管理员确认可用路径。PiMux 拒绝自定义 `ProxyCommand` 和 `Match exec`。需要时可指定一份兼容的配置文件。

```sh
pimux hosts --ssh-config "$HOME/.ssh/research.conf" manage
```

## 读懂 Tailscale 状态

预览路径时，PiMux 优先使用 PATH 中的 `tailscale` 命令，读取本机 [Tailscale 状态](https://tailscale.com/docs/reference/tailscale-cli#status)的 JSON。在 Mac 上也能找到 `/Applications` 下 [Tailscale 应用自带的命令行工具](https://tailscale.com/docs/reference/tailscale-cli?tab=macos)。只为这次命令设置 `TAILSCALE_BE_CLI=1`，避免打开图形界面。

PiMux 只匹配第一跳的 Tailscale IP、MagicDNS 名称或唯一短名。使用 `ProxyJump edge` 时，直连只代表本机到 `edge` 的这段，跳板到 GPU 服务器的路径仍需单独确认。PiMux 不保存节点清单，也不修改组网设置。

| 屏幕提示 | 怎样理解 |
| --- | --- |
| 直连 | 本机客户端报告当前有活跃连接和对端直连地址。 |
| 节点中继或 DERP 中继 | 当前流量经过中继，输入延迟可能变化。保持连接一段时间后可以再看一次。 |
| 空闲 | 当前没有活跃链路。仅看到一个中继区域无法判定实际传输路径。 |
| 节点离线 | 本机客户端报告对端离线。改 SSH 配置前，先确认目标机器和网络状态。 |
| 缺少命令、客户端停止、未匹配或名称有歧义 | 在本机检查 `tailscale status` 和第一跳实际的 `HostName`。经子网路由访问的内网地址可能没有直接匹配的节点。 |

不同客户端版本提供的字段可能不同，读不到的数据会标为未知。PiMux 不主动向节点发 ping、不扫描网段、不修改路由。参考 [Tailscale 连接类型](https://tailscale.com/docs/reference/connection-types)。

**通过 Tailscale 网络连接 OpenSSH** 时，仍由服务器上的 OpenSSH 认证。**Tailscale SSH** 使用组网的登录策略，可能需要额外审批。写入 authorized_keys 无法授予策略权限。检测到策略登录或登录方式不明时，PiMux 会拒绝写入公钥授权。请向管理员确认自己的登录方式。

## 读懂连接时间线

选中服务器按 `Enter`。如果约 300 毫秒后还在等待，选中行下方会展开时间条，`›` 跟着当前阶段移动。会话列表一就绪就能操作，不用等动效播完。矮窗口只显示最近几步。按 `Ctrl-C` 可以取消连接。

在会话列表或对应的服务器上按 `i`，就能回看最近一次连接。也可以直接点击会话列表上方的**连接耗时**。此时 `›` 标出最耗时的一段。每行共用同一条从零开始的时间轴。**SSH** 计到 PiMux 确认连接就绪，**总耗时**还包含首次读取和校验会话列表的时间。例如 SSH 用了 940 毫秒，合计 1.16 秒，那么读取会话用了 220 毫秒。

| 最长的一段 | 可以先看哪里 |
| --- | --- |
| 本地准备 | 界面准备、读取 SSH 配置、选择密钥和启动客户端都在本机完成。这段也可能包含域名解析。 |
| TCP 建连或 SSH 响应 | 检查目标端口和首跳线路。TCP 很快连上后，服务器仍可能迟迟没有发出 SSH 响应。 |
| 跳板与目标响应 | 包含全部跳板，直到目标发出首次 SSH 响应。对照配置路径和首跳的 Tailscale 状态。仅凭这一段无法判断具体哪台跳板慢。 |
| 密钥交换或登录认证 | 这两步都可能有多次网络往返。等待你确认主机指纹或输入口令的时间也会计入。 |
| 读取会话 | SSH 已就绪。可检查远端 shell 启动、Python、tmux 和机器负载。回到会话列表按 `r`，对比复用连接时的刷新速度。 |

PiMux 根据本机 OpenSSH 已经产生的事件估算分段。间隔太短的事件可能合并，无法识别的阶段统一记作 SSH。失败或取消时，只显示已观测到的部分。计时不会额外发起网络探测。当前选择器只在内存中为每台机器保留最近一次时间线，不保存口令和原始日志文本。重连会替换这条记录。再按 `i` 或 `Esc` 返回。

## 按需测量延迟

在服务器行按 `t`，测试到指定 SSH 端口的 TCP 建连时间。它会接触所选端点，不进行登录认证，跳过经跳板的路径。`pimux hosts manage --latency` 会对当前可见的直连主机启用测量。每台主机按配置在本机缓存结果 5 分钟。修改配置或其引用的文件后，再次请求测量时会忽略原来的读数。多个终端共享至少 2 秒的测量间隔。这个读数不含 DNS 和认证时间，也无法预测应用输入延迟。

## 单独保持需要的隧道

PiMux 在自己的 SSH 连接上关闭配置中的本地、反向和动态转发。详情页显示目标配置中的转发数量。多开标签页时不会反复抢占同一监听端口。需要访问笔记本服务或依赖反向代理时，要单独保持相应的隧道连接。

例如，管理员允许端口转发，而且服务器上的笔记本服务已经监听回环地址的 8888 端口时，可在本机另开一个终端，使用没有其他转发规则的专用别名。

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18888:127.0.0.1:8888 gpu-lab
```

保持该终端打开，访问 `http://127.0.0.1:18888` 并按原来的方式认证。用完在隧道终端按 `Ctrl-C` 关闭这条转发。服务器监听和本机转发需要分别检查。反向隧道 `RemoteForward` 的服务方向相反。由编辑器维持的端口转发也可能随编辑器断开而消失。

`pimux proxy` 管理本机 PiMux shell 的代理环境。已运行的远端进程保留原来的环境。`pimux ip` 展示本机网络接口，在该页面主动按 `p` 才会向 [ipify](https://www.ipify.org/) 请求公网出口地址。公网出口和 SSH 路径是两个不同的信息。
