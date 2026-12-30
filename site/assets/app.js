(() => {
  "use strict";
  const t = (en, zh) => document.documentElement.lang === "zh-CN" ? zh : en;
  const all = (selector, root = document) => [...root.querySelectorAll(selector)];
  const menu = document.querySelector(".mobile-nav");
  const sidebar = document.querySelector(".side");
  const compact = matchMedia("(max-width: 830px)");
  function adapt() {
    if (sidebar) sidebar.open = !compact.matches;
    menu.open = false;
  }
  adapt();
  compact.addEventListener("change", adapt);
  document.addEventListener("click", event => {
    if (!menu.contains(event.target)) menu.open = false;
  });

  // Each group works as ordinary anchors without JavaScript.
  all(".switch").forEach(group => {
    const tabs = all(".tab", group);
    const panels = all(".stage", group);
    const list = group.querySelector(".tabs");
    list.setAttribute("role", "tablist");
    list.setAttribute("aria-label", group.getAttribute("aria-label"));
    function show(index) {
      tabs.forEach((tab, i) => {
        tab.setAttribute("aria-selected", i === index);
        tab.tabIndex = i === index ? 0 : -1;
        panels[i].hidden = i !== index;
      });
    }
    tabs.forEach((tab, i) => {
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-controls", panels[i].id);
      panels[i].setAttribute("role", "tabpanel");
      panels[i].setAttribute("aria-labelledby", tab.id);
      panels[i].tabIndex = 0;
      tab.addEventListener("click", event => {
        event.preventDefault();
        show(i);
      });
      tab.addEventListener("keydown", event => {
        const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1, " ": i }[event.key];
        if (typeof next !== "number") return;
        event.preventDefault();
        const pos = (next + tabs.length) % tabs.length;
        show(pos);
        tabs[pos].focus();
      });
    });
    let first = panels.findIndex(panel => panel.hasAttribute("data-default"));
    if (group.classList.contains("setup")) {
      first = /Linux/.test(navigator.platform) && !/Android/.test(navigator.userAgent) ? 1 : 0;
    }
    show(Math.max(0, first));
    group.classList.add("enhanced");
    function reveal() {
      const index = panels.findIndex(panel => "#" + panel.id === location.hash);
      if (index < 0) return;
      show(index);
      group.scrollIntoView({ block: "start" });
    }
    reveal();
    window.addEventListener("hashchange", reveal);
  });

  all("pre").forEach(pre => {
    const code = pre.querySelector("code");
    if (!code) return;
    const block = document.createElement("div");
    block.className = "snippet";
    pre.before(block);
    block.append(pre);
    const button = document.createElement("button");
    button.className = "copy-code";
    const copy = t("Copy", "复制");
    button.textContent = copy;
    button.setAttribute("aria-live", "polite");
    block.append(button);
    let timer;
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(code.textContent.trimEnd());
        button.textContent = t("Copied", "已复制");
      } catch {
        const selection = getSelection();
        selection.selectAllChildren(code);
        button.textContent = t("Use Ctrl/Cmd + C", "请按 Ctrl/Cmd + C");
      }
      clearTimeout(timer);
      timer = setTimeout(() => { button.textContent = copy; }, 2100);
    });
  });

  const dialog = document.querySelector("#search");
  const query = document.querySelector("#query");
  const results = document.querySelector("#results");
  const feedback = document.querySelector("#feedback");
  let data, loading, selected;
  const fold = text => text.normalize("NFKC").toLowerCase();
  function highlight(i) {
    if (!results.children.length) return;
    selected = (i + results.children.length) % results.children.length;
    const target = results.children[selected];
    for (const row of results.children) row.setAttribute("aria-selected", row === target);
    query.setAttribute("aria-activedescendant", target.id);
    target.scrollIntoView({ block: "nearest" });
  }
  function render() {
    if (!data) return;
    results.replaceChildren();
    query.removeAttribute("aria-activedescendant");
    const terms = fold(query.value.trim()).split(/\s+/).filter(Boolean);
    const scores = data.map(item => {
      let score = terms.length && !item.url.includes("#") ? 1 : 0;
      for (const word of terms) {
        if (!item.index.includes(word)) return null;
        if (fold(item.title).includes(word)) score += 8;
        if (fold(item.page).includes(word)) score += 3;
        if (fold(item.text).includes(word)) score += 1;
      }
      return { item, score };
    }).filter(Boolean).filter(row => terms.length || !row.item.url.includes("#"))
      .sort((a, b) => b.score - a.score);
    feedback.textContent = !terms.length ? t("Guides", "使用指南")
      : scores.length ? t(`${scores.length} results`, `${scores.length} 条结果`)
        : t("No results. Try “GPU”, “SSH” or “shortcuts”.", "没有找到结果。可试试「显存」「SSH」或「快捷键」。");
    for (const { item } of scores) {
      const link = document.createElement("a");
      link.id = "result-" + results.children.length;
      link.href = item.url;
      link.setAttribute("role", "option");
      link.tabIndex = -1;
      const title = document.createElement("strong");
      title.textContent = item.title;
      const excerpt = document.createElement("span");
      const position = terms.map(term => fold(item.text).indexOf(term)).find(i => i >= 0) || 0;
      const start = Math.max(0, position - 20);
      excerpt.textContent = item.page + " · " + (start ? "…" : "") + item.text.slice(start, start + 110);
      link.append(title, excerpt);
      link.addEventListener("click", () => dialog.close());
      results.append(link);
    }
    highlight(0);
  }
  async function openSearch() {
    if (dialog.open) return;
    menu.open = false;
    dialog.showModal();
    query.value = "";
    query.focus();
    if (!data) {
      feedback.textContent = t("Loading guides…", "正在加载指南…");
      try {
        loading ??= fetch(document.body.dataset.index).then(response => {
          if (!response.ok) throw new Error();
          return response.json();
        });
        const entries = await loading;
        data = entries.map(item => ({ ...item, index: fold([item.page, item.title, item.text].join(" ")) }));
      } catch {
        loading = undefined;
        feedback.textContent = t("Could not load search. Use the guides in the menu.", "搜索暂时不可用，请使用菜单中的文档。");
        return;
      }
    }
    render();
  }
  document.querySelector("[data-search]").addEventListener("click", openSearch);
  dialog.querySelector("[data-close]").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", event => {
    if (event.target === dialog) dialog.close();
  });
  dialog.querySelector("form").addEventListener("submit", event => event.preventDefault());
  query.addEventListener("input", render);
  query.addEventListener("keydown", event => {
    if (event.isComposing) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      highlight(selected + (event.key === "ArrowDown" ? 1 : -1));
    } else if (event.key === "Enter") {
      event.preventDefault();
      results.children[selected]?.click();
    } else if (event.key === "Escape") {
      event.preventDefault();
      dialog.close();
    }
  });
  document.addEventListener("keydown", event => {
    if (event.defaultPrevented || event.isComposing || dialog.open) return;
    if (event.key === "Escape") {
      menu.open = false;
      if (compact.matches && sidebar) sidebar.open = false;
    }
    if (event.target.closest("input, textarea, [contenteditable]")) return;
    if ((event.key === "/" && !event.altKey && !event.ctrlKey && !event.metaKey) ||
        (event.key.toLowerCase() === "k" && (event.ctrlKey || event.metaKey))) {
      event.preventDefault();
      openSearch();
    }
  });
  const toc = all("aside a");
  if (toc.length) {
    const sections = all("article h2");
    function current() {
      let index = 0;
      sections.forEach((section, i) => {
        if (section.getBoundingClientRect().top < 126) index = i;
      });
      toc.forEach((link, i) => {
        if (i === index) link.setAttribute("aria-current", "location");
        else link.removeAttribute("aria-current");
      });
    }
    current();
    window.addEventListener("scroll", current, { passive: true });
  }
})();
