(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  const conversation = $("#conversation");
  const emptyState = $("#empty-state");
  const stream = $("#message-stream");
  const composer = $("#composer");
  const input = $("#query-input");
  const sendButton = $("#send-button");
  const stopButton = $("#stop-button");
  const scrollLatestButton = $("#scroll-latest");
  const composerNote = $("#composer-note");
  const charCount = $("#char-count");
  const connectionPill = $("#connection-pill");
  const toastEl = $("#toast");
  const workflow = $("#workflow");
  const runtimeWarning = $("#runtime-warning");
  const recentReports = $("#recent-reports");
  const reportCount = $("#report-count");
  const reportModal = $("#report-modal");
  const reportModalScroll = $("#report-modal-scroll");
  const reportModalTitle = $("#report-modal-title");
  const reportModalMeta = $("#report-modal-meta");
  const reportModalBody = $("#report-modal-body");
  const modalCloseButton = $("#modal-close-button");
  const modalCopyButton = $("#modal-copy-button");
  const modalDownloadButton = $("#modal-download-button");

  const SESSION_KEY = "deep-research-session-v2";
  const STAGES = ["scope", "research", "write"];
  const MAX_INPUT = 8000;

  const state = {
    sessionId: localStorage.getItem(SESSION_KEY) || makeId(),
    ws: null,
    connected: false,
    connecting: false,
    busy: false,
    cancelling: false,
    completed: false,
    blocked: false,
    config: null,
    activity: null,
    researchBrief: "",
    report: "",
    savedFile: null,
    stage: "scope",
    modal: null,
  };

  let toastTimer = null;
  let outlineSequence = 0;
  let scrollUpdateFrame = null;

  function makeId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (char) => {
      const random = (Math.random() * 16) | 0;
      const value = char === "x" ? random : (random & 0x3) | 0x8;
      return value.toString(16);
    });
  }

  function escapeHtml(value) {
    return String(value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function renderMarkdown(text) {
    if (window.marked && typeof window.marked.parse === "function") {
      const html = window.marked.parse(text, { gfm: true, breaks: true });
      return window.DOMPurify ? window.DOMPurify.sanitize(html) : html;
    }
    return escapeHtml(text).replaceAll("\n", "<br>");
  }

  function styleLinks(container) {
    $$("a", container).forEach((anchor) => {
      anchor.setAttribute("target", "_blank");
      anchor.setAttribute("rel", "noopener noreferrer");
    });
  }

  function formatDuration(seconds) {
    const total = Math.max(0, Math.round(Number(seconds) || 0));
    if (total < 60) return `${total} 秒`;
    const minutes = Math.floor(total / 60);
    const rest = total % 60;
    return rest ? `${minutes} 分 ${rest} 秒` : `${minutes} 分钟`;
  }

  function formatClock(seconds) {
    const total = Math.max(0, Math.floor(seconds));
    const minutes = String(Math.floor(total / 60)).padStart(2, "0");
    const rest = String(total % 60).padStart(2, "0");
    return `${minutes}:${rest}`;
  }

  function formatDate(value) {
    if (!value) return "";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    return date.toLocaleString("zh-CN", {
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function showToast(message) {
    toastEl.textContent = message;
    toastEl.classList.add("is-visible");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
      toastEl.classList.remove("is-visible");
    }, 3600);
  }

  function distanceFromBottom() {
    return Math.max(
      0,
      conversation.scrollHeight - conversation.scrollTop - conversation.clientHeight
    );
  }

  function nearBottom() {
    return distanceFromBottom() < 260;
  }

  function showScrollLatest(fresh = false) {
    const show = stream.childElementCount > 0 && distanceFromBottom() > 360;
    scrollLatestButton.classList.toggle("hidden", !show);
    if (!show) {
      scrollLatestButton.classList.remove("has-fresh");
      return;
    }
    if (fresh) scrollLatestButton.classList.add("has-fresh");
  }

  function markScrollFresh() {
    if (distanceFromBottom() > 360) {
      scrollLatestButton.classList.remove("hidden");
      scrollLatestButton.classList.add("has-fresh");
    }
  }

  function scrollToBottom(force = false) {
    if (!force && !nearBottom()) return;
    if (force) {
      scrollLatestButton.classList.add("hidden");
      scrollLatestButton.classList.remove("has-fresh");
    }
    window.requestAnimationFrame(() => {
      conversation.scrollTo({ top: conversation.scrollHeight, behavior: "smooth" });
    });
  }

  function updateEmptyState() {
    emptyState.classList.toggle("hidden", stream.childElementCount > 0);
  }

  function setPill(kind, label) {
    connectionPill.className = `status-pill is-${kind}`;
    const text = connectionPill.querySelector("span");
    if (text) text.textContent = label;
  }

  function updateComposer() {
    const disabled = !state.connected || state.busy || state.completed || state.blocked;
    input.disabled = disabled;
    sendButton.disabled = disabled;

    const stopVisible = state.busy && state.connected;
    stopButton.classList.toggle("hidden", !stopVisible);
    stopButton.disabled = state.cancelling;
    stopButton.classList.toggle("is-cancelling", state.cancelling);
    stopButton.setAttribute(
      "aria-label",
      state.cancelling ? "正在停止研究" : "停止研究"
    );
    sendButton.classList.toggle("hidden", state.busy && state.connected);

    let note = "先界定范围 · 再并行研究 · 最后撰写报告";
    if (state.connecting && !state.connected) {
      note = "正在连接研究服务…";
    } else if (!state.connected) {
      note = "连接已断开，点击右上角状态重新连接。";
    } else if (state.busy) {
      note = state.cancelling
        ? "正在停止研究，等待当前步骤安全结束…"
        : "研究进行中… 点击方形按钮或按 Esc 可停止。";
    } else if (state.completed) {
      note = "本轮研究已完成，点击“新建研究”继续。";
    } else if (state.blocked) {
      note = "上一轮研究未完成，请点击“新建研究”重新开始。";
    }
    composerNote.textContent = note;
  }

  function updateStepper(stage, mode = "running") {
    const currentIndex = STAGES.indexOf(stage);
    $$("li", workflow).forEach((item, index) => {
      item.classList.remove("is-active", "is-done", "is-question");
      if (mode === "complete") {
        item.classList.add("is-done");
        return;
      }
      if (currentIndex < 0) return;
      if (index < currentIndex) {
        item.classList.add("is-done");
      } else if (index === currentIndex) {
        item.classList.add(mode === "question" ? "is-question" : "is-active");
      }
    });
  }

  function resetStepper() {
    $$("li", workflow).forEach((item) => {
      item.classList.remove("is-active", "is-done", "is-question");
    });
  }

  function updateRuntime(config) {
    if (!config) return;
    state.config = config;
    const modelLabel = $("#model-label");
    const searchLabel = $("#search-label");
    const modeLabel = $("#mode-label");

    modelLabel.textContent = config.main_model || "—";
    modelLabel.title = [
      `主模型: ${config.main_model}`,
      `快速模型: ${config.fast_model}`,
      `撰写模型: ${config.writer_model}`,
    ].join("\n");

    const provider = String(config.search_provider || "").toLowerCase();
    searchLabel.textContent =
      provider === "tavily" ? "Tavily" : provider === "duckduckgo" ? "DuckDuckGo · 免密" : provider || "—";
    searchLabel.title = `搜索引擎: ${provider}`;

    const modes = {
      function_calling: "Function Calling",
      json_schema: "JSON Schema",
      json_mode: "JSON Mode",
      auto: "自动",
    };
    modeLabel.textContent = modes[config.structured_output_mode] || config.structured_output_mode || "—";
    modeLabel.title = `结构化输出: ${config.structured_output_mode}`;

    const warnings = Array.isArray(config.warnings) ? config.warnings : [];
    runtimeWarning.textContent = "";
    if (warnings.length) {
      runtimeWarning.classList.remove("hidden");
      warnings.slice(0, 3).forEach((warning) => {
        const paragraph = document.createElement("p");
        paragraph.textContent = warning;
        runtimeWarning.append(paragraph);
      });
    } else {
      runtimeWarning.classList.add("hidden");
    }
  }

  function addUserMessage(text) {
    const article = document.createElement("article");
    article.className = "message user-message";

    const meta = document.createElement("div");
    meta.className = "message-meta";
    meta.textContent = "你";

    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = text;

    article.append(meta, bubble);
    stream.append(article);
    updateEmptyState();
    scrollToBottom(true);
  }

  function addAssistantMessage(text, options = {}) {
    const article = document.createElement("article");
    article.className = `message assistant-message${options.kind ? ` is-${options.kind}` : ""}`;

    const avatar = document.createElement("div");
    avatar.className = "avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.textContent = options.avatar || "研";

    const main = document.createElement("div");
    main.className = "message-main";

    const meta = document.createElement("div");
    meta.className = "message-meta";
    meta.textContent = options.label || "研究助手";

    const content = document.createElement("div");
    content.className = "message-content";
    content.innerHTML = renderMarkdown(text);
    styleLinks(content);

    main.append(meta, content);
    article.append(avatar, main);
    stream.append(article);
    updateEmptyState();
    scrollToBottom(options.forceScroll === false ? false : true);
    return article;
  }

  function buildMetaChip(label, value) {
    const chip = document.createElement("span");
    chip.className = "meta-chip";
    chip.append(document.createTextNode(label + " "));
    const strong = document.createElement("strong");
    strong.textContent = value;
    chip.append(strong);
    return chip;
  }

  function countSources(report) {
    const matches = String(report).match(/https?:\/\/[^\s<>"')\]]+/g) || [];
    const cleaned = matches.map((url) => url.replace(/[.,;:!?]+$/g, ""));
    return new Set(cleaned).size;
  }

  function addReportOutline(container, body, prefix) {
    const headings = $$("h2, h3", body).filter((heading) => heading.textContent.trim());
    if (headings.length < 2) return;

    const baseId = `${prefix}-section-${++outlineSequence}`;
    const details = document.createElement("details");
    details.className = "report-outline";
    details.open = true;

    const summary = document.createElement("summary");
    const label = document.createElement("span");
    label.textContent = "报告目录";
    const count = document.createElement("span");
    count.className = "outline-count";
    count.textContent = `${headings.length} 节`;
    summary.append(label, count);

    const list = document.createElement("nav");
    list.className = "outline-list";
    list.setAttribute("aria-label", "报告目录");

    headings.forEach((heading, index) => {
      const id = `${baseId}-${index + 1}`;
      heading.id = id;
      const button = document.createElement("button");
      button.type = "button";
      button.className = `outline-item outline-item--${heading.tagName.toLowerCase()}`;
      button.title = heading.textContent.trim();

      const number = document.createElement("span");
      number.className = "outline-index";
      number.textContent = String(index + 1).padStart(2, "0");
      const text = document.createElement("span");
      text.className = "outline-text";
      text.textContent = heading.textContent.trim();
      button.append(number, text);

      button.addEventListener("click", () => {
        heading.scrollIntoView({ behavior: "smooth", block: "start" });
        heading.classList.remove("outline-target");
        void heading.offsetWidth;
        heading.classList.add("outline-target");
        window.setTimeout(() => heading.classList.remove("outline-target"), 1800);
      });

      list.append(button);
    });

    details.append(summary, list);
    container.insertBefore(details, body);
  }

  function addReportCard(report, options = {}) {
    const card = document.createElement("article");
    card.className = "report-card";

    const head = document.createElement("div");
    head.className = "report-head";

    const heading = document.createElement("div");
    heading.className = "report-heading";
    const kicker = document.createElement("p");
    kicker.className = "report-kicker";
    kicker.textContent = "FINAL REPORT";
    const title = document.createElement("h2");
    title.className = "report-title";
    title.textContent = "最终研究报告";
    heading.append(kicker, title);

    const actions = document.createElement("div");
    actions.className = "report-actions";

    const copyButton = document.createElement("button");
    copyButton.type = "button";
    copyButton.className = "report-button";
    copyButton.innerHTML = `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="8" y="8" width="11" height="11" rx="2" stroke="currentColor" stroke-width="1.7"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" stroke="currentColor" stroke-width="1.7"/></svg><span>复制</span>`;

    const downloadButton = document.createElement("button");
    downloadButton.type = "button";
    downloadButton.className = "report-button";
    downloadButton.innerHTML = `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 4v11m0 0 4-4m-4 4-4-4M5 19h14" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg><span>下载 .md</span>`;

    actions.append(copyButton, downloadButton);
    head.append(heading, actions);

    const meta = document.createElement("div");
    meta.className = "report-meta";
    if (typeof options.duration === "number") {
      meta.append(buildMetaChip("用时", formatDuration(options.duration)));
    }
    meta.append(buildMetaChip("来源", `${countSources(report)} 个链接`));
    if (options.savedFile) {
      meta.append(buildMetaChip("存档", "已写入 reports/"));
    } else if (options.restored) {
      meta.append(buildMetaChip("状态", "已恢复"));
    }

    const body = document.createElement("article");
    body.className = "report-prose";
    body.innerHTML = renderMarkdown(report);
    styleLinks(body);

    copyButton.addEventListener("click", async () => {
      const copied = await copyText(report);
      showToast(copied ? "报告已复制到剪贴板" : "复制失败，请手动选择文本");
    });

    downloadButton.addEventListener("click", () => {
      downloadMarkdown(report, options.savedFile);
    });

    card.append(head, meta, body);
    addReportOutline(card, body, "report");
    stream.append(card);
    updateEmptyState();
    scrollToBottom(true);
    return card;
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (error) {
      // Fall through to the legacy path.
    }
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    document.body.append(textarea);
    textarea.select();
    let copied = false;
    try {
      copied = document.execCommand("copy");
    } catch (error) {
      copied = false;
    }
    textarea.remove();
    return copied;
  }

  function downloadMarkdown(report, savedFile) {
    const stamp = new Date()
      .toISOString()
      .replace(/[-:]/g, "")
      .replace(/\..+$/, "")
      .replace("T", "-");
    const filename = savedFile || `deep-research-${stamp}.md`;
    const blob = new Blob([report], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast("报告已开始下载");
  }

  function openReportModal({ title, markdown, meta, filename, returnFocus }) {
    const existingOutline = $(".report-outline", reportModalScroll);
    if (existingOutline) existingOutline.remove();

    reportModalTitle.textContent = title || "历史研究报告";
    reportModalMeta.textContent = "";
    if (meta) {
      if (meta.created_at) {
        reportModalMeta.append(buildMetaChip("生成于", formatDate(meta.created_at)));
      }
      reportModalMeta.append(
        buildMetaChip("来源", `${countSources(markdown)} 个链接`)
      );
      if (typeof meta.duration_seconds === "number") {
        reportModalMeta.append(
          buildMetaChip("用时", formatDuration(meta.duration_seconds))
        );
      }
    }

    reportModalBody.innerHTML = renderMarkdown(markdown);
    styleLinks(reportModalBody);
    addReportOutline(reportModalScroll, reportModalBody, "archive");

    state.modal = { markdown, filename, returnFocus, title };
    reportModalScroll.scrollTop = 0;
    reportModal.classList.remove("hidden");
    reportModal.setAttribute("aria-hidden", "false");
    document.body.classList.add("modal-open");
    window.requestAnimationFrame(() => modalCloseButton.focus());
  }

  function closeReportModal() {
    if (!state.modal) return;
    const returnFocus = state.modal.returnFocus;
    state.modal = null;
    reportModal.classList.add("hidden");
    reportModal.setAttribute("aria-hidden", "true");
    document.body.classList.remove("modal-open");
    reportModalBody.innerHTML = "";
    reportModalMeta.textContent = "";
    reportModalScroll.scrollTop = 0;
    const existingOutline = $(".report-outline", reportModalScroll);
    if (existingOutline) existingOutline.remove();
    if (returnFocus && returnFocus.isConnected && returnFocus.offsetParent !== null) {
      returnFocus.focus();
    }
  }

  async function openArchivedReport(report, trigger) {
    if (!report || !report.markdown_file) return;
    trigger.disabled = true;
    try {
      const response = await fetch(
        `/api/reports/${encodeURIComponent(report.markdown_file)}`,
        { cache: "no-store" }
      );
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const markdown = await response.text();
      openReportModal({
        title: report.query || "历史研究报告",
        markdown,
        meta: report,
        filename: report.markdown_file,
        returnFocus: trigger,
      });
    } catch (error) {
      showToast("历史报告打开失败，请确认文件仍在。");
    } finally {
      trigger.disabled = false;
    }
  }

  function trapModalFocus(event) {
    if (event.key !== "Tab" || !state.modal) return;
    const focusable = $$(
      "button:not(:disabled), a[href], [tabindex]:not([tabindex='-1'])",
      reportModal
    ).filter((element) => element.offsetParent !== null);
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  function startActivity() {
    if (state.activity) {
      finalizeActivity("重新开始", "running");
    }
    const card = document.createElement("section");
    card.className = "activity-card is-running";
    card.innerHTML = `
      <div class="activity-head">
        <span class="activity-mark" aria-hidden="true"></span>
        <div class="activity-copy">
          <p class="activity-kicker">RESEARCH TRACE</p>
          <h3 class="activity-title">研究进行中</h3>
        </div>
        <span class="activity-timer" aria-label="研究用时">00:00</span>
      </div>
      <ol class="activity-log" aria-live="polite"></ol>
      <details class="brief-details hidden">
        <summary><span>研究简报</span><span class="brief-tag">RESEARCH BRIEF</span></summary>
        <p class="brief-text"></p>
      </details>
    `;
    stream.append(card);
    updateEmptyState();

    const startedAt = Date.now();
    const timerEl = $(".activity-timer", card);
    const timerId = window.setInterval(() => {
      timerEl.textContent = formatClock((Date.now() - startedAt) / 1000);
    }, 1000);

    state.activity = {
      el: card,
      logEl: $(".activity-log", card),
      titleEl: $(".activity-title", card),
      timerEl,
      timerId,
      briefEl: $(".brief-details", card),
      briefTextEl: $(".brief-text", card),
    };
    scrollToBottom(true);
  }

  function stopActivityTimer(activity) {
    if (activity && activity.timerId) {
      window.clearInterval(activity.timerId);
      activity.timerId = null;
    }
  }

  function finalizeActivity(title, kind) {
    const activity = state.activity;
    if (!activity) return;
    stopActivityTimer(activity);
    activity.el.classList.remove(
      "is-running",
      "is-waiting",
      "is-complete",
      "is-error",
      "is-cancelled"
    );
    activity.el.classList.add(`is-${kind}`);
    activity.titleEl.textContent = title;
    state.activity = null;
  }

  function addLog(stage, label, detail) {
    if (!state.activity) startActivity();
    const activity = state.activity;
    if (!activity) return;

    const previous = $(".log-item.is-latest", activity.logEl);
    if (previous) previous.classList.remove("is-latest");

    const item = document.createElement("li");
    item.className = "log-item is-latest";
    item.dataset.stage = stage || "research";

    const labelEl = document.createElement("p");
    labelEl.className = "log-label";
    labelEl.textContent = label;
    item.append(labelEl);

    if (detail) {
      const detailEl = document.createElement("p");
      detailEl.className = "log-detail";
      detailEl.textContent = detail;
      item.append(detailEl);
    }

    activity.logEl.append(item);
    const keepVisible = nearBottom() || activity.logEl.children.length <= 2;
    if (keepVisible) {
      scrollToBottom(true);
    } else {
      markScrollFresh();
    }
  }

  function showBrief(brief) {
    if (!brief) return;
    state.researchBrief = brief;
    if (!state.activity) return;
    state.activity.briefTextEl.textContent = brief;
    state.activity.briefEl.classList.remove("hidden");
  }

  function updateRecentReports(reports) {
    recentReports.textContent = "";
    if (!Array.isArray(reports) || reports.length === 0) {
      const placeholder = document.createElement("p");
      placeholder.className = "muted";
      placeholder.textContent = "还没有已保存的报告";
      recentReports.append(placeholder);
      return;
    }
    reports.forEach((report) => {
      const item = document.createElement("button");
      item.type = "button";
      item.className = "recent-item";
      item.title = "阅读报告";
      const query = document.createElement("span");
      query.className = "recent-query";
      query.textContent = report.query || "未命名研究";
      const date = document.createElement("span");
      date.className = "recent-date";
      date.textContent = formatDate(report.created_at);
      item.append(query, date);
      item.addEventListener("click", () => openArchivedReport(report, item));
      recentReports.append(item);
    });
  }

  async function refreshReports() {
    try {
      const response = await fetch("/api/reports", { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      const reports = payload.reports || [];
      reportCount.textContent = String(reports.length);
      updateRecentReports(reports);
    } catch (error) {
      reportCount.textContent = "!";
      recentReports.textContent = "";
      const placeholder = document.createElement("p");
      placeholder.className = "muted";
      placeholder.textContent = "无法读取报告列表";
      recentReports.append(placeholder);
    }
  }

  function resetWorkspace() {
    if (state.activity) {
      stopActivityTimer(state.activity);
    }
    state.activity = null;
    stream.textContent = "";
    state.busy = false;
    state.cancelling = false;
    state.completed = false;
    state.blocked = false;
    state.researchBrief = "";
    state.report = "";
    state.savedFile = null;
    state.stage = "scope";
    resetStepper();
    updateEmptyState();
    scrollLatestButton.classList.add("hidden");
    scrollLatestButton.classList.remove("has-fresh");
    conversation.scrollTo({ top: 0, behavior: "smooth" });
  }

  function startNewResearch() {
    if (state.busy) {
      const confirmed = window.confirm("当前研究仍在进行，确定要新建研究吗？");
      if (!confirmed) return;
    }
    closeReportModal();
    resetWorkspace();

    const previous = state.ws;
    state.ws = null;
    state.connected = false;
    state.connecting = true;
    state.cancelling = false;
    if (previous) {
      try {
        previous.close();
      } catch (error) {
        // Ignore stale socket errors.
      }
    }

    state.sessionId = makeId();
    localStorage.setItem(SESSION_KEY, state.sessionId);
    input.value = "";
    resizeInput();
    updateCharCount();
    composerNote.textContent = "正在连接研究服务…";
    setPill("connecting", "连接中");
    updateComposer();
    input.focus();
    connectSocket();
  }

  function sendMessage(rawText) {
    const text = String(rawText || "").trim();
    if (!text) return;
    if (!state.connected || !state.ws || state.ws.readyState !== WebSocket.OPEN) {
      showToast("研究服务尚未连接，请稍后再试");
      return;
    }
    if (state.busy || state.completed || state.blocked || state.cancelling) return;
    if (text.length > MAX_INPUT) {
      showToast(`请把问题控制在 ${MAX_INPUT} 个字符以内`);
      return;
    }

    addUserMessage(text);
    input.value = "";
    resizeInput();
    updateCharCount();

    state.busy = true;
    state.cancelling = false;
    state.completed = false;
    state.blocked = false;
    state.stage = "scope";
    setPill("busy", "研究中");
    updateStepper("scope", "running");
    updateComposer();
    startActivity();

    try {
      state.ws.send(JSON.stringify({ type: "message", content: text }));
    } catch (error) {
      state.busy = false;
      state.cancelling = false;
      state.blocked = true;
      finalizeActivity("发送失败", "error");
      addAssistantMessage("**消息发送失败**\n\n请检查本地服务是否仍在运行，然后新建研究。", {
        label: "研究中断",
        kind: "error",
      });
      setPill("offline", "研究中止");
      updateComposer();
    }
  }

  function requestCancel() {
    if (!state.busy || state.cancelling) return;
    if (!state.ws || state.ws.readyState !== WebSocket.OPEN) {
      showToast("连接已断开，无法停止当前研究");
      return;
    }
    state.cancelling = true;
    try {
      state.ws.send(JSON.stringify({ type: "cancel" }));
      addLog(state.stage, "正在停止研究", "等待当前步骤安全结束");
    } catch (error) {
      state.cancelling = false;
      showToast("停止请求发送失败，请稍后再试");
    }
    updateComposer();
  }

  async function handleRestore(event) {
    resetWorkspace();
    state.blocked = false;
    state.completed = false;

    const messages = Array.isArray(event.messages) ? event.messages : [];
    messages.forEach((message) => {
      if (message.role === "user") {
        addUserMessage(message.content);
      } else {
        addAssistantMessage(message.content, { label: "研究助手" });
      }
    });

    if (event.report) {
      state.report = event.report;
      state.researchBrief = event.research_brief || "";
      state.completed = true;
      addReportCard(event.report, { restored: true });
      setPill("complete", "已完成");
      updateStepper(null, "complete");
    } else if (messages.length > 0) {
      const last = messages[messages.length - 1];
      if (!event.research_brief && last && last.role === "assistant") {
        setPill("waiting", "等待补充");
        updateStepper("scope", "question");
      } else if (event.research_brief) {
        state.blocked = true;
        state.researchBrief = event.research_brief;
        setPill("offline", "上次研究中止");
        updateStepper("research", "running");
      } else {
        state.blocked = true;
        setPill("offline", "上次研究中止");
      }
    }
    updateComposer();
    updateEmptyState();
    if (messages.length || event.report) {
      scrollToBottom(true);
    }
  }

  function handleSocketClosed() {
    state.connected = false;
    state.connecting = false;
    const wasBusy = state.busy;
    state.cancelling = false;
    if (wasBusy) {
      state.busy = false;
      state.blocked = true;
      finalizeActivity("连接中断", "error");
      addAssistantMessage(
        "**与本地研究服务的连接中断**\n\n已生成的内容会保留在页面上。请点击右上角状态重新连接，或新建研究。",
        { label: "连接中断", kind: "error" }
      );
    }
    setPill("offline", "连接断开");
    updateComposer();
  }

  function handleEvent(event) {
    if (!event || typeof event !== "object") return;

    switch (event.type) {
      case "session": {
        if (event.session_id) {
          state.sessionId = event.session_id;
          localStorage.setItem(SESSION_KEY, state.sessionId);
        }
        updateRuntime(event.config);
        refreshReports();
        break;
      }
      case "restore": {
        handleRestore(event);
        break;
      }
      case "status": {
        if (state.completed) break;
        state.stage = event.stage || "research";
        if (!state.activity) startActivity();
        if (!state.busy) {
          state.busy = true;
          updateComposer();
        }
        setPill("busy", "研究中");
        updateStepper(state.stage, "running");
        addLog(state.stage, event.label, event.detail);
        break;
      }
      case "brief": {
        showBrief(event.research_brief);
        break;
      }
      case "clarification": {
        state.busy = false;
        state.cancelling = false;
        state.completed = false;
        state.blocked = false;
        finalizeActivity("需要补充信息", "waiting");
        addAssistantMessage(event.message, {
          label: "研究助手 · 需要澄清",
          kind: "clarification",
        });
        setPill("waiting", "等待补充");
        updateStepper("scope", "question");
        updateComposer();
        input.focus();
        break;
      }
      case "report": {
        state.busy = false;
        state.cancelling = false;
        state.completed = true;
        state.blocked = false;
        state.report = event.report || "";
        state.savedFile = event.saved_file || null;
        state.researchBrief = event.research_brief || state.researchBrief;
        finalizeActivity("研究完成", "complete");
        addReportCard(event.report || "", {
          duration: event.duration_seconds,
          savedFile: event.saved_file,
          restored: false,
        });
        setPill("complete", "已完成");
        updateStepper(null, "complete");
        updateComposer();
        refreshReports();
        showToast(
          event.saved_file
            ? "报告已生成，并保存到本地 reports/ 目录"
            : "报告已生成"
        );
        break;
      }
      case "error": {
        state.busy = false;
        state.cancelling = false;
        state.blocked = true;
        state.completed = false;
        finalizeActivity("研究中止", "error");
        addAssistantMessage(`**研究未能完成**\n\n${event.message || "未知错误"}`, {
          label: "研究中断",
          kind: "error",
        });
        setPill("offline", "研究中止");
        updateComposer();
        break;
      }
      case "cancelled": {
        state.busy = false;
        state.cancelling = false;
        state.completed = false;
        state.blocked = true;
        finalizeActivity("研究已停止", "cancelled");
        addAssistantMessage(
          "本轮研究已停止。已产生的内容会保留在页面上；如需重新研究，请点击“新建研究”。",
          { label: "研究已停止", kind: "info" }
        );
        setPill("offline", "已停止");
        updateComposer();
        break;
      }
      case "done": {
        if (event.outcome === "completed") {
          state.busy = false;
          state.cancelling = false;
        }
        break;
      }
      default:
        break;
    }
  }

  function connectSocket() {
    const previous = state.ws;
    if (previous && (previous.readyState === WebSocket.OPEN || previous.readyState === WebSocket.CONNECTING)) {
      return;
    }

    state.connecting = true;
    state.connected = false;
    setPill("connecting", "连接中");
    updateComposer();

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${protocol}//${window.location.host}/ws/research?session_id=${encodeURIComponent(state.sessionId)}`;
    const ws = new WebSocket(url);
    state.ws = ws;

    ws.addEventListener("open", () => {
      if (state.ws !== ws) return;
      state.connected = true;
      state.connecting = false;
      setPill("connected", "已连接");
      updateComposer();
    });

    ws.addEventListener("message", (messageEvent) => {
      if (state.ws !== ws) return;
      try {
        handleEvent(JSON.parse(messageEvent.data));
      } catch (error) {
        showToast("收到无法解析的服务端事件");
      }
    });

    ws.addEventListener("close", () => {
      if (state.ws !== ws) return;
      state.ws = null;
      handleSocketClosed();
    });

    ws.addEventListener("error", () => {
      // The close handler updates the UI.
    });
  }

  function resizeInput() {
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 190)}px`;
  }

  function updateCharCount() {
    const count = input.value.length;
    charCount.textContent = `${count} / ${MAX_INPUT}`;
  }

  function setupEvents() {
    input.addEventListener("input", () => {
      resizeInput();
      updateCharCount();
    });

    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        composer.requestSubmit();
      }
    });

    composer.addEventListener("submit", (event) => {
      event.preventDefault();
      if (!state.connected || state.busy || state.completed || state.blocked) return;
      sendMessage(input.value);
    });

    $$("#suggestions .prompt-card").forEach((card) => {
      card.addEventListener("click", () => {
        if (!state.connected || state.busy || state.completed || state.blocked) {
          showToast("研究服务尚未就绪，请稍等片刻");
          return;
        }
        input.value = card.dataset.prompt || "";
        resizeInput();
        updateCharCount();
        composer.requestSubmit();
      });
    });

    $("#new-research").addEventListener("click", startNewResearch);
    $("#refresh-reports").addEventListener("click", refreshReports);
    stopButton.addEventListener("click", requestCancel);
    scrollLatestButton.addEventListener("click", () => scrollToBottom(true));

    conversation.addEventListener("scroll", () => {
      if (scrollUpdateFrame) return;
      scrollUpdateFrame = window.requestAnimationFrame(() => {
        scrollUpdateFrame = null;
        showScrollLatest(false);
      });
    });

    window.addEventListener("resize", () => showScrollLatest(false));

    reportModal.addEventListener("click", (event) => {
      const trigger = event.target instanceof Element ? event.target.closest("[data-close-modal]") : null;
      if (trigger) closeReportModal();
    });
    modalCloseButton.addEventListener("click", closeReportModal);
    modalCopyButton.addEventListener("click", async () => {
      if (!state.modal) return;
      const copied = await copyText(state.modal.markdown);
      showToast(copied ? "报告已复制到剪贴板" : "复制失败，请手动选择文本");
    });
    modalDownloadButton.addEventListener("click", () => {
      if (!state.modal) return;
      downloadMarkdown(state.modal.markdown, state.modal.filename);
    });

    connectionPill.addEventListener("click", () => {
      if (state.connected) {
        showToast("研究服务连接正常");
      } else {
        connectSocket();
      }
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        if (state.modal) {
          event.preventDefault();
          closeReportModal();
          return;
        }
        if (state.busy) {
          event.preventDefault();
          requestCancel();
        }
        return;
      }
      if (state.modal) {
        trapModalFocus(event);
        return;
      }
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key.toLowerCase() !== "n") return;
      const target = event.target;
      if (target instanceof HTMLElement) {
        if (target.closest("input, textarea, [contenteditable='true']")) return;
      }
      startNewResearch();
    });
  }

  function init() {
    localStorage.setItem(SESSION_KEY, state.sessionId);
    reportModal.setAttribute("aria-hidden", "true");
    setupEvents();
    resizeInput();
    updateCharCount();
    updateEmptyState();
    showScrollLatest(false);
    updateComposer();
    refreshReports();
    connectSocket();
  }

  init();
})();
