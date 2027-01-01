"""Localised HTML shared by the landing pages and the guides."""

from html import escape

BASE = "/pimux/"
ASSETS = BASE + "assets/"
GITHUB = "https://github.com/2-mo/pimux"
ORIGIN = "https://2-mo.github.io"

NAV = {
    "quickstart": ("Quick start", "快速上手"),
    "install": ("Installation", "安装与更新"),
    "macos": ("On macOS", "在 Mac 上使用"),
    "hosts": ("Remote servers", "远程服务器"),
    "networking": ("SSH & Tailscale", "跳板机与 Tailscale"),
    "research": ("Research workflows", "科研工作流"),
    "guide": ("Local workspace", "本机工作区"),
    "agents": ("Coding agents", "编程助手"),
    "shortcuts": ("Keyboard shortcuts", "快捷键"),
    "troubleshooting": ("Troubleshooting", "常见问题"),
}
GROUPS = {
    "quickstart": ("Get started", "开始使用"),
    "hosts": ("Working in PiMux", "使用 PiMux"),
    "shortcuts": ("Reference", "参考资料"),
}


class Language:
    def __init__(self, code):
        self.code = code
        self.chinese = code == "zh"
        self.locale = self("en", "zh-CN")

    def __call__(self, en, zh):
        return zh if self.chinese else en

    def link(self, name=None):
        base = BASE + self("", "zh/")
        if name is None:
            return base
        assert name in NAV
        return base + "docs/" + ("" if name == "quickstart" else name + "/")

    def label(self, name):
        return self(*NAV[name])

    def source(self, name):
        return name + self(".md", ".zh-CN.md")


PATHS = {
    "arrow": "M4 12h16m-7-7 7 7-7 7",
    "back": "M20 12H4m7-7-7 7 7 7",
    "down": "M12 4v16m-7-7 7 7 7-7",
    "out": "M6 18 18 6M7 6h11v11",
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6",
    "menu": "M4 6h16M4 12h16M4 18h16",
    "close": "M6 6l12 12M6 18 18 6",
    "language": "M3 5h12M9 2v3M6 8c1 4 3 6 7 8M13 5c-1 6-4 10-10 13M13 21l4-11 4 11m-6.8-3h5.6",
    "servers": "M3 4h18v6H3zM3 14h18v6H3zM6.5 7H7m-.5 10H7",
    "sessions": "M4 5h16M4 12h16M4 19h16",
    "panes": "M3 4h18v16H3zM11 4v16m0-8h10",
    "memory": "M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3m-6 14v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3",
    "route": "M4 14V7m4-3h5a4 4 0 0 1 0 8h-2a4 4 0 0 0 0 8h5M7 4a3 3 0 1 1-6 0 3 3 0 1 1 6 0m16 16a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    "terminal": "m4 6 6 6-6 6m8 0h8",
}


def icon(name):
    return (f'<svg class="icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="{PATHS[name]}"/></svg>')


def brand(t):
    return (f'<a class="brand" href="{t.link()}" aria-label="PiMux {t("home", "首页")}">'
            f'<img src="{ASSETS}mark.svg" width="32" height="32" alt="">PiMux</a>')


def search(t):
    title = t("Search documentation", "搜索文档")
    return f'''<dialog class="search" id="search" aria-label="{title}">
<form method="dialog">{icon('search')}
<input type="search" id="query" placeholder="{title}" aria-label="{title}" autocomplete="off"
       role="combobox" aria-controls="results" aria-autocomplete="list" aria-expanded="true">
<button type="button" class="close" aria-label="{t("Close", "关闭")}" data-close>{icon('close')}</button></form>
<div class="search-body"><p id="feedback" role="status"></p><div id="results" role="listbox" aria-label="{title}"></div></div>
<div class="search-foot"><kbd>↑</kbd> <kbd>↓</kbd> {t("Navigate", "移动")} <kbd>Enter</kbd> {t("Open", "打开")}
<kbd>Esc</kbd> {t("Close", "关闭")}</div></dialog>'''


def page(t, name, title, description, body):
    lang = t.locale
    other = Language(t("zh", "en"))
    url = ORIGIN + t.link(name)
    docs = t.link("quickstart")
    install = t.link("install")
    region = t("Navigation", "导航")
    nav = (f'<a href="{docs}">{t("Docs", "文档")}</a>'
           f'<a href="{t.link("research")}">{t("Workflows", "科研工作流")}</a>'
           f'<a href="{t.link("shortcuts")}">{t("Shortcuts", "快捷键")}</a>')
    if name:
        nav = f'<a href="{docs}" aria-current="true">{t("Docs", "文档")}</a>'
    return f'''<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<meta name="description" content="{escape(description)}">
<meta name="theme-color" content="#faf9f5">
<link rel="canonical" href="{url}">
<link rel="alternate" hreflang="en" href="{ORIGIN}{Language("en").link(name)}">
<link rel="alternate" hreflang="zh-CN" href="{ORIGIN}{Language("zh").link(name)}">
<link rel="alternate" hreflang="x-default" href="{ORIGIN}{Language("en").link(name)}">
<meta property="og:type" content="website">
<meta property="og:title" content="{escape(title)}">
<meta property="og:description" content="{escape(description)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{ORIGIN}{ASSETS}{t("workspace.png", "workspace-zh.png")}">
<meta property="og:image:alt" content="{t("Training, logs and a shell in a PiMux workspace", "PiMux 工作区中的训练、日志和命令行")}">
<link rel="icon" href="{ASSETS}mark.svg" type="image/svg+xml">
<link rel="stylesheet" href="{ASSETS}style.css">
<script src="{ASSETS}app.js" defer></script>
</head>
<body class="{"docs" if name else "home"}" data-index="{ASSETS}search-{t.code}.json">
<a class="skip" href="#main">{t("Skip to content", "跳至正文")}</a>
<header class="mast"><div class="bar">{brand(t)}
<nav class="main-nav" aria-label="{region}">{nav}</nav>
<div class="tools">
<button class="search-open" data-search aria-haspopup="dialog" aria-label="{t("Search documentation", "搜索文档")}">
{icon("search")}<span>{t("Search", "搜索")}</span><kbd>/</kbd></button>
<a class="locale" lang="{other.locale}" hreflang="{other.locale}" href="{other.link(name)}">{icon("language")}{t("中文", "English")}</a>
<a href="{GITHUB}" class="git">GitHub {icon("out")}</a>
<details class="mobile-nav"><summary aria-label="{t("Menu", "菜单")}">{icon("menu")}</summary>
<nav aria-label="{region}">{nav}<a href="{install}">{t("Install", "安装")}</a><a href="{GITHUB}">GitHub {icon("out")}</a></nav></details>
</div></div></header>
{body}
<footer><div class="bar">{brand(t)}<span class="license"><a href="{GITHUB}/blob/main/LICENSE">Apache-2.0</a></span>
<nav aria-label="{t("More resources", "更多资源")}"><a href="{docs}">{t("Documentation", "使用文档")}</a>
<a href="{GITHUB}/blob/main/docs/CHANGELOG.md">{t("Changelog", "更新日志")}</a>
<a href="{GITHUB}/issues">{t("Issues", "反馈问题")}</a><a href="{GITHUB}">GitHub {icon("out")}</a></nav></div></footer>
{search(t)}
</body></html>
'''


def document(t, name, headings, article):
    sidebar = []
    for route in NAV:
        if route in GROUPS:
            sidebar.append(f'<p>{t(*GROUPS[route])}</p>')
        active = ' aria-current="page"' if name == route else ''
        sidebar.append(f'<a{active} href="{t.link(route)}">{t.label(route)}</a>')
    toc = [f'<a href="#{anchor}">{escape(text)}</a>' for tag, anchor, text in headings if tag == "h2"]
    routes = list(NAV)
    nav = []
    for delta, direction, label in [(-1, "back", t("Previous", "上一篇")), (1, "arrow", t("Next", "下一篇"))]:
        i = routes.index(name) + delta
        if 0 <= i < len(routes):
            target = routes[i]
            nav.append(f'<a class="{direction}" href="{t.link(target)}"><span>{icon(direction)}{label}</span>'
                       f'{t.label(target)}</a>')
    return f'''<main class="guide-layout" id="main">
<details class="side" open><summary>{icon("menu")} {t("All guides", "全部文档")} <span>{t.label(name)}</span></summary>
<nav aria-label="{t("Guides", "使用指南")}">{"".join(sidebar)}</nav></details>
<div class="guide">
<a class="crumb" href="{t.link("quickstart")}">{t("Documentation", "使用文档")}</a><span class="crumb-divider">/</span>{t.label(name)}
<article>{article}</article>
<a class="source" href="{GITHUB}/blob/main/docs/{t.source(name)}">{t("View this page on GitHub", "在 GitHub 上查看此页")}{icon("out")}</a>
<nav class="pager" aria-label="{t("Adjacent guides", "相邻文档")}">{"".join(nav)}</nav>
</div>
<aside><p>{t("On this page", "本页目录")}</p><nav aria-label="{t("On this page", "本页目录")}">{"".join(toc)}</nav></aside>
</main>'''


def demo(t):
    steps = {
        "servers": (t("Home", "首页"),
                    t("Choose this Mac or a favorite. A solid dot marks an open connection. Press <kbd>a</kbd> to add a server.",
                      "选择本机或常用服务器。实心圆点表示已连接，底色标出当前选择。按 <kbd>a</kbd> 手动添加。")),
        "sessions": (t("Sessions", "会话"),
                     t("Find your project by program or directory. Press <kbd>Enter</kbd> to attach or <kbd>→</kbd> to choose a pane.",
                       "通过程序和目录找到项目。按 <kbd>Enter</kbd> 进入会话，按 <kbd>→</kbd> 选择分屏。")),
        "panes": (t("Panes", "分屏"),
                  t("Find a command or directory with <kbd>/</kbd>. Press <kbd>v</kbd> to split beside the selected pane or <kbd>-</kbd> to split below.",
                    "按 <kbd>/</kbd> 搜命令或目录。选中分屏后，按 <kbd>v</kbd> 左右分屏，按 <kbd>-</kbd> 上下分屏。")),
        "memory": (t("GPU", "显存"),
                   t("Press <kbd>g</kbd> for one host or <kbd>G</kbd> to compare connected servers.",
                     "按 <kbd>g</kbd> 查看单机资源，按 <kbd>G</kbd> 比较已连接的服务器。")),
        "route": (t("SSH", "跳板"),
                  t("Press <kbd>i</kbd> to see which step took longest, then check the jump host and Tailscale status.",
                    "按 <kbd>i</kbd> 看哪一步最慢，同时核对跳板和 Tailscale 状态。")),
    }
    controls, panels = [], []
    for key, (title, caption) in steps.items():
        primary = key == "servers"
        files = ASSETS + f"{t.code}-{key}-"
        controls.append(f'<a id="tab-{key}" class="tab" href="#{key}">{icon(key)}{title}</a>')
        loading = 'fetchpriority="high"' if primary else 'loading="lazy"'
        default = ' data-default' if primary else ''
        panels.append(f'''<div class="stage" id="{key}"{default}><figure>
<div class="terminal">
<div class="chrome"><i></i><i></i><i></i><span>pimux</span><small>{t("Demo", "示例")}</small></div>
<div class="capture"><picture>
<source media="(max-width: 700px)" srcset="{files}small.svg">
<img src="{files}wide.svg" width="960" height="500" alt="PiMux · {title} · gpu-lab" {loading}>
</picture><span class="cue" aria-hidden="true"></span></div></div>
<figcaption>{caption}</figcaption>
</figure></div>''')
    return f'''<section class="demo switch" aria-label="{t("Product preview", "产品演示")}">
<div class="tabs">{"".join(controls)}</div>{"".join(panels)}</section>'''


def installer(t):
    brew = t.link("macos") + t("#homebrew-preview", "#homebrew-预览版")
    mac = t("Apple silicon, macOS 15+ with Git and Homebrew. ",
            "适用于 Apple 芯片、macOS 15 及以上版本。需安装 Git 和 Homebrew。")
    mac += f'<a href="{brew}">{t("Upgrade an existing Homebrew install", "升级已有的 Homebrew 预览版")}</a>'
    linux = t("Use a regular account with Git, curl and Bash. Ubuntu 24.04 is the reference environment.",
              "用普通账号运行，需要 Git、curl 和 Bash。主要验证环境是 Ubuntu 24.04。")
    tabs, panels = [], []
    for key, title, note, script, flags in [("mac", "macOS", mac, "install-macos.sh", ""),
                                             ("linux", "Linux", linux, "install.sh", " --main")]:
        tabs.append(f'<a id="tab-{key}" class="tab" href="#{key}">{title}</a>')
        command = f"curl -fsSL https://raw.githubusercontent.com/2-mo/pimux/main/{script} -o install-pimux.sh &&\n  bash install-pimux.sh{flags}"
        panels.append(f'''<div class="stage" id="{key}"><p>{note}</p>
<pre><code>{escape(command)}</code></pre></div>''')
    return f'''<section id="install" class="install">
<div class="wrap">
<div><p class="tag">{t("Installation", "安装方式")}</p>
<h2>{t("Get PiMux", "安装 PiMux")}</h2>
<p>{t("Use the current main branch for the features shown here.", "本站展示的功能来自当前 main 分支。")}</p>
<a class="text-link" href="{t.link('install')}">{t("All installation options", "全部安装方式")}{icon("arrow")}</a>
</div>
<div class="setup switch" aria-label="{t("Operating system", "选择操作系统")}">
<div class="tabs">{"".join(tabs)}</div>{"".join(panels)}
<a class="text-link" href="{t.link('quickstart')}">{t("Try your first session", "第一次进入会话")}{icon("arrow")}</a>
</div></div></section>'''


def landing(t):
    title = t("PiMux · One terminal. Every server.", "PiMux · 一个终端，管理多台服务器")
    description = t("Find a Linux server, compare free GPU memory and jump back into a running tmux pane. Open source for macOS and Linux.",
                    "在终端里选服务器、比较空闲显存，回到正在运行的 tmux 分屏。开源，支持 macOS 和 Linux。")
    lead = t("Pick a Linux host, check GPU memory and jump back into a running tmux pane. All from your terminal.",
             "选服务器，查空闲显存，<br>回到正在跑实验的 tmux 分屏。")
    headline = t("One terminal<span>.</span> <br>Every server<span>.</span>", "一个终端<span>，</span><br>管理多台服务器<span>。</span>")
    features = [
        ("hosts", t("Start with your machines", "把常用机器放在首页"),
         t("Choose this Mac or a favorite server. PiMux reads existing SSH aliases locally. You can also add an address and jump host in the terminal. Linux opens local sessions first.",
           "在 Mac 上选本机或常用服务器。PiMux 自动读取本地 SSH 别名，也能在终端里手动添加地址和跳板机。Linux 默认打开本机会话。")),
        ("networking", t("See where SSH spends time", "看清连接慢在哪一步"),
         t("Check the gateway and Tailscale path before login. Watch the timing bars as SSH connects and the session list loads.",
           "登录前先看跳板和 Tailscale 路径。连接时，时间条会显示 SSH 和读取会话分别用了多久。")),
        ("research", t("Check the next GPU", "比较各台机器的空闲显存"),
         t("Compare free memory on connected machines. Open a single host to inspect each GPU, then enter the selected session without losing your place.",
           "先看已连接机器的空闲显存，再展开单机查看每张卡。选好后从资源页直接进入会话。")),
    ]
    steps = "".join(f'''<div><span>0{i}</span>
<h3><a href="{t.link(key)}">{label}{icon("out")}</a></h3><p>{summary}</p></div>'''
                    for i, (key, label, summary) in enumerate(features, 1))
    body = f'''<main id="main">
<section class="hero">
<div class="intro">
<p class="eyebrow">{icon("terminal")}{t("Open source for macOS and Linux", "开源终端工具 · macOS 与 Linux")}</p>
<h1>{headline}</h1>
<p class="lead">{lead}</p>
<div class="buttons"><a class="primary" href="#install">{t("Install PiMux", "安装 PiMux")}{icon("down")}</a>
<a class="secondary" href="{t.link('quickstart')}">{t("Quick start", "快速上手")}{icon("arrow")}</a></div>
</div>
<div class="preview">{demo(t)}</div>
</section>
<section class="features wrap">
<h2>{t("From login to the right pane.", "从登录到找到那块分屏。")}</h2>
<div class="steps">{steps}</div>
</section>
<section class="work">
<div class="wrap">
<div class="copy"><p class="tag">{t("Inside a PiMux session", "进入 PiMux 会话后")}</p>
<h2>{t("Keep training<br>in sight.", "一边看训练，<br>一边查日志。")}</h2>
<p>{t("Click Split → in the bottom bar to open a shell beside your run, in the same directory. Keep logs in a second pane or choose a different window in each terminal tab. Detach when you leave. Your programs keep running.",
    "点底栏的「左右分屏」，直接在训练目录打开一个终端。可以在旁边看日志，也可以在两个终端标签页里分别查看不同窗口。点「离开」，任务继续运行。")}</p>
<a class="text-link" href="{t.link("research")}">{t("Follow a research workflow", "查看科研工作流")}{icon("arrow")}</a></div>
<figure><a href="{ASSETS}{t("workspace.png", "workspace-zh.png")}" aria-label="{t("View full-size workspace example", "查看工作区示例原图")}">
<img src="{ASSETS}{t("workspace.png", "workspace-zh.png")}" width="1413" height="638" loading="lazy"
alt="{t("A PiMux example with a training pane, log viewer and project shell", "PiMux 示例，训练、日志和项目命令行分屏展示")}"></a>
<figcaption>{t("Click to enlarge the demo. Actions require a PiMux-managed tmux 3.4+ server and mouse reporting.",
               "点击可放大示例图。底栏操作需要 PiMux 管理的 tmux 3.4 及以上版本，终端需允许鼠标上报。")}</figcaption></figure>
</div></section>
{installer(t)}
</main>'''
    return title, description, body
