# 常见问题与排查

[English](troubleshooting.md) · [安装与更新](install.zh-CN.md)

先在 tmux 外开一个新终端。排查过程中保留已有会话。

```sh
command -v pimux
pimux doctor
pimux doctor --json
```

普通诊断输出包含本机路径和终端详情。JSON 摘要省略主机名、路径和环境变量值。提交问题前先核对版本、安装来源、提交号、启动页、tmux 支持和终端描述。

## 找不到命令或首页与预期不同

脚本安装后请开新终端，或先执行 `export PATH="$HOME/.local/bin:$PATH"`。用 `type -a pimux` 检查是否有多个同名入口。Homebrew 用户可用 `brew info 2-mo/pimux/pimux-preview` 核对软件源和配方修订号。部分旧版本显示的版本号很相似，参见[按安装渠道升级](install.zh-CN.md#升级时保留任务)。

`pimux home auto` 恢复平台默认首页。`pimux hosts manage` 直接打开服务器，`pimux local` 直接打开本机管理器。确认是否设置了 `PIMUX_HOME_VIEW`。在 PiMux 工作区内，`pimux` 打开当前工作区的管理器。

## 没有别名或出现同名主机

在首页按 `a` [手动添加地址](hosts.zh-CN.md#添加第一台服务器)，不必编辑 SSH 文件。按 `H` 检查隐藏列表，或按 `r` 刷新本地配置。**SSH 自动识别**表示本机配置里的候选项，**已连接**表示当前已建立 SSH 连接。遇到相似名称，按 `i` 核对最终地址和账号。

```sh
pimux hosts discover
pimux hosts --ssh-config "$HOME/.ssh/config" manage
```

`Host gpu-lab` 这样的明确条目才能作为选择目标。单独的通配符没有指定目标地址。检查发现提示里是否有缺失的引用文件、VS Code 自定义设置或重名别名。多份配置使用同名别名时可以明确选定一份。详见[服务器发现](hosts.zh-CN.md#复用-ssh-与-vs-code-配置)。

## SSH 失败或反复要求认证

- 按 `i` 或运行 `pimux hosts route gpu-lab`，核对出错的那一跳、用户名和端口。用相同的别名与配置验证系统 SSH。
- **主机密钥未知或变更**。请先通过管理员核对指纹，保留主机密钥检查。更换服务器或修改别名后，请再次核对目标。
- **认证被拒绝**。分别检查每一跳的账号和身份。交互查询与批量模式的提示行为不同。按管理要求使用 SSH agent 或[可选公钥向导](hosts.zh-CN.md#预览公钥授权)。PiMux 保存的身份选择绑定到特定目标。
- **超时或中继**。切换 Wi-Fi 或 VPN 后，分别检查 [Tailscale 第一跳](networking.zh-CN.md#读懂-tailscale-状态)、网关和目标机。TCP 延迟有读数不代表登录成功。
- **协议报错**。在 Linux 目标机确认 `python3 --version` 和 `tmux -V`。非交互 shell 启动时向标准输出打印横幅或提示会干扰协议。进入会话还需要允许分配 PTY。

## 已经连接却找不到任务

按 `i` 看登录账号和当前套接字。按 `←` 回到主机行，按 `s` 切换套接字，按 `r` 刷新列表。在该 Linux 主机的 shell 中也可以用以下只读命令分别查看。

```sh
tmux -L pimux list-sessions
tmux -L default list-sessions
```

其中一组没有运行中的服务很常见。新建任务前，先核对项目路径和调度器里的作业状态。如果创建、拆分或关闭时没有收到回执，请先重连确认结果。管理器不会自动重复写操作。

## 看不到显卡或数据有延迟

按 `g` 查看时间戳，再按 `r` 刷新。具备权限时可在目标机上运行 `nvidia-smi`。工具缺失、驱动限制和设备可见性都可能影响结果。Mac 上的 `pimux gpu` 显示本机硬件。`G` 只比较已连接的 Linux 主机。快照不预留资源。

## 能登录但打不开笔记本服务

PiMux 不启动 SSH 配置中的端口转发。先确认远端服务仍在监听，查看本机端口被哪个进程占用，再恢复[独立隧道](networking.zh-CN.md#单独保持需要的隧道)。也检查编辑器连接是否还在。保存 shell 代理无法重新打开隧道。

## 终端动效

切换页面时，标题旁的标记会短暂亮起。读取资源、统计目录大小时，它会随任务运行，后台检查会话时保持静止。终端刷新慢时，可以到首页按 `M` 关闭，也可以在命令行设置。

| 命令 | 效果 |
| --- | --- |
| `pimux motion off` | 关闭动效，保留进度文字和选中行高亮。 |
| `pimux motion auto` | 恢复默认。设置了 `NO_COLOR` 或终端禁用颜色时关闭动效。 |
| `pimux motion on` | 允许在关闭颜色时使用动效。 |

运行 `pimux motion` 查看当前偏好。命令行修改后，重新打开页面即可生效。设置保存在 `~/.config/pimux/motion`。只想临时关闭一次，运行 `PIMUX_MOTION=off pimux`。环境变量优先于已保存的偏好和 `M`。输出重定向或 `TERM=dumb` 时始终保持静止。

## 空白画面、剪贴板或颜色异常

试用 `pimux theme light`、`pimux theme dark` 或 `pimux theme auto`，然后重新打开页面。检查 `infocmp tmux-256color`。如果全屏应用崩溃后留下鼠标报告模式，可以在 shell 提示符处用**工作区 → 重置鼠标和屏幕模式**。运行 `pimux doctor --clipboard` 会发送测试文本，粘贴到本机编辑器检查 OSC 52 支持。按 `Ctrl-a` 再按 `]` 仍可粘贴 tmux 缓冲区。

## 提交有用的错误报告

[提交问题](https://github.com/2-mo/pimux/issues/new)时请给出最短复现步骤、系统、终端应用、终端尺寸、预期结果和 `pimux doctor --json` 的输出。遇到卡顿时，补充标签页数、主机数、会话数和是否在连接前就发生。公开前先检查内容，避免粘贴私钥、令牌、地址、SSH 配置、Tailscale 节点清单或实验日志。
