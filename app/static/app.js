"use strict";

const $ = (id) => document.getElementById(id);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const t = (key, params) => I18n.t(key, params);

/* ---------- formatting ---------- */
const fmtBytes = (n) => {
  if (n === null || n === undefined || !Number.isFinite(Number(n))) return "--";
  const units = ["B", "KB", "MB", "GB", "TB", "PB"];
  let v = Number(n), i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
};
const bytesToMbps = (bytesPerSec) => (Number(bytesPerSec) || 0) * 8 / 1e6;
const fmtDuration = (s) => {
  s = Math.max(0, Number(s) || 0);
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  if (d) return t("duration.days_hours", { d, h });
  if (h) return t("duration.hours_minutes", { h, m });
  return t("duration.minutes", { m });
};
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/* ---------- toast ---------- */
let toastTimer;
function toast(msg, tone = "ok") {
  const el = $("toast");
  el.textContent = msg;
  el.dataset.tone = tone;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 3200);
}

/* ---------- api ---------- */
async function api(url, options = {}) {
  const opts = { ...options, headers: { "Content-Type": "application/json", ...(options.headers || {}) } };
  const res = await fetch(url, opts);
  let data = {};
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) {
    const detail = typeof data.detail === "string" ? data.detail : "";
    const message = detail ? I18n.localizeError(detail) : t("error.http", { status: res.status });
    const err = new Error(message);
    err.status = res.status;
    throw err;
  }
  return data;
}

/* ---------- state ---------- */
let modelCache = [];
let modelsRequest = 0;

/* ---------- charts ---------- */
let cpuChart, netChart;
const MAX_SAMPLES = 60;
// Named `series`, not `history`: a top-level `const history` shadows
// window.history in a classic script and breaks window.history.replaceState().
const series = { labels: [], cpu: [], up: [], down: [] };
let chartsReady = false;

function makeTooltip(unit) {
  return {
    backgroundColor: "#1c2030",
    borderColor: "#313749",
    borderWidth: 1,
    titleColor: "#fff",
    bodyColor: "#cfd3e3",
    padding: 10,
    displayColors: true,
    boxWidth: 8,
    boxHeight: 8,
    usePointStyle: true,
    callbacks: {
      label: (ctx) => {
        const name = ctx.dataset.label ? `${ctx.dataset.label}  ` : "";
        const val = Number(ctx.parsed.y) || 0;
        return `${name}${val.toFixed(1)} ${unit}`.trim();
      },
    },
  };
}

function makeCharts() {
  if (chartsReady) return;
  if (!window.Chart) {
    $$(".chart-wrap").forEach((el) => {
      el.innerHTML = `<div class="empty-state" style="padding:16px">${esc(t("chart.unavailable"))}</div>`;
    });
    return;
  }
  chartsReady = true;
  const gridColor = "#1e2232";
  const tickColor = "#646b82";
  const baseScales = {
    x: { display: false, grid: { display: false } },
    y: {
      min: 0,
      grid: { color: gridColor, drawTicks: false },
      border: { display: false },
      ticks: { color: tickColor, font: { size: 9, family: "JetBrains Mono, monospace" }, maxTicksLimit: 5 },
    },
  };
  const baseOptions = {
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    interaction: { intersect: false, mode: "index" },
    plugins: {
      legend: { display: false },
      tooltip: makeTooltip(""),
    },
    scales: baseScales,
  };

  cpuChart = new Chart($("cpu-chart"), {
    type: "line",
    data: {
      labels: series.labels,
      datasets: [{
        data: series.cpu,
        borderColor: "#8b7bff",
        backgroundColor: (ctx) => {
          const g = ctx.chart.ctx.createLinearGradient(0, 0, 0, 180);
          g.addColorStop(0, "rgba(139,123,255,.28)");
          g.addColorStop(1, "rgba(139,123,255,0)");
          return g;
        },
        fill: true,
        tension: 0.35,
        pointRadius: 0,
        borderWidth: 2,
      }],
    },
    options: {
      ...baseOptions,
      plugins: { ...baseOptions.plugins, tooltip: makeTooltip("%") },
      scales: { ...baseScales, y: { ...baseScales.y, max: 100 } },
    },
  });

  netChart = new Chart($("net-chart"), {
    type: "line",
    data: {
      labels: series.labels,
      datasets: [
        { label: t("dash.net_upload"), data: series.up, borderColor: "#8b7bff", tension: 0.35, pointRadius: 0, borderWidth: 2 },
        { label: t("dash.net_download"), data: series.down, borderColor: "#5aa2ff", tension: 0.35, pointRadius: 0, borderWidth: 2 },
      ],
    },
    options: { ...baseOptions, plugins: { ...baseOptions.plugins, tooltip: makeTooltip("Mbps") } },
  });
}

function pushSample(cpu, up, down) {
  series.labels.push("");
  series.cpu.push(cpu);
  series.up.push(up);
  series.down.push(down);
  if (series.labels.length > MAX_SAMPLES) {
    series.labels.shift();
    series.cpu.shift();
    series.up.shift();
    series.down.shift();
  }
  if (!chartsReady) return;
  cpuChart.update("none");
  netChart.update("none");
}

function updateChartLabels() {
  if (!chartsReady) return;
  netChart.data.datasets[0].label = t("dash.net_upload");
  netChart.data.datasets[1].label = t("dash.net_download");
  netChart.update("none");
}

/* ---------- render helpers ---------- */
function setBar(id, value) {
  $(id).style.width = `${Math.min(100, Math.max(0, Number(value) || 0))}%`;
}
function infoRows(items) {
  return items.map(([k, v]) => `<div class="info-row"><span>${esc(k)}</span><strong>${esc(v ?? "--")}</strong></div>`).join("");
}

/* ---------- data loaders ---------- */
async function loadInfo() {
  try {
    const d = await api("/api/info");
    $("device-subtitle").textContent = `${d.mac_model} · ${d.macos_version} · ${d.chip_arch}`;
    const rows = [
      [t("info.device_model"), d.mac_model],
      [t("info.chip"), d.chip_arch],
      [t("info.macos_version"), d.macos_version],
      [t("info.hostname"), d.hostname],
      [t("info.python_version"), d.python_version],
      [t("info.sampled_at"), new Date(d.sampled_at).toLocaleString(I18n.locale())],
    ];
    $("quick-info").innerHTML = infoRows(rows.slice(0, 4));
    $("full-info").innerHTML = infoRows(rows);
  } catch (e) {
    const failed = esc(t("error.load_failed", { message: e.message }));
    $("quick-info").innerHTML = `<div class="muted">${failed}</div>`;
    $("full-info").innerHTML = `<div class="muted">${failed}</div>`;
  }
}

async function loadMetrics() {
  const d = await api("/api/metrics");
  $("cpu-val").textContent = Number(d.cpu_percent).toFixed(0);
  setBar("cpu-bar", d.cpu_percent);
  $("cpu-count").textContent = t("metrics.cpu_cores", { count: d.cpu_count });

  $("mem-val").textContent = Number(d.memory.percent).toFixed(0);
  setBar("mem-bar", d.memory.percent);
  $("mem-detail").textContent = `${fmtBytes(d.memory.used)} / ${fmtBytes(d.memory.total)}`;
  const hintEl = $("mem-hint");
  const level = d.memory.pressure_level || String(d.memory.pressure_hint || "").toLowerCase();
  hintEl.textContent = level && I18n.has(`pressure.${level}`)
    ? t(`pressure.${level}`)
    : (d.memory.pressure_hint || "--");
  hintEl.dataset.level = level;

  $("disk-val").textContent = Number(d.disk.percent).toFixed(0);
  setBar("disk-bar", d.disk.percent);
  $("disk-detail").textContent = t("metrics.disk_free", { free: fmtBytes(d.disk.free) });

  $("swap-val").textContent = Number(d.swap.percent).toFixed(0);
  setBar("swap-bar", d.swap.percent);
  $("swap-detail").textContent = Number(d.swap.total) > 0
    ? `${fmtBytes(d.swap.used)} / ${fmtBytes(d.swap.total)}`
    : t("metrics.swap_unused");

  $("process-count").textContent = d.process_count;
  $("uptime").textContent = fmtDuration(d.uptime_seconds);
  $("loadavg").textContent = d.load_average.length
    ? d.load_average.map((x) => Number(x).toFixed(2)).join("  /  ")
    : t("metrics.unsupported");

  pushSample(
    Number(d.cpu_percent) || 0,
    bytesToMbps(d.network.upload_bytes_sec),
    bytesToMbps(d.network.download_bytes_sec),
  );
}

async function loadConfig() {
  try {
    const d = await api("/api/config");
    $("server-path").value = d.llama_server_path;
    $("model-dirs").innerHTML = d.model_dirs.length
      ? d.model_dirs.map((p, i) => `
          <span class="tag">
            <span class="tag-path" title="${esc(p)}">${esc(p)}</span>
            <button class="tag-remove" data-index="${i}" aria-label="${esc(t("config.remove_dir_aria", { path: p }))}" title="${esc(t("config.remove_dir_title"))}">×</button>
          </span>`).join("")
      : `<span class="muted">${esc(t("config.missing_dirs"))}</span>`;
  } catch (e) {
    $("model-dirs").innerHTML = `<span class="muted">${esc(t("error.load_failed", { message: e.message }))}</span>`;
  }
}

async function loadModels() {
  const token = ++modelsRequest;
  const list = $("model-list");
  list.innerHTML = `<div class="empty-state"><span class="empty-ico" aria-hidden="true">✳</span><p>${esc(t("ai.scanning"))}</p></div>`;
  try {
    const d = await api("/api/models");
    if (token !== modelsRequest) return true;  // a newer scan already won
    modelCache = d.models;
    const count = modelCache.length;
    $("model-count").textContent = count === 0
      ? t("ai.model_count_zero")
      : t(count === 1 ? "ai.model_count_one" : "ai.model_count", { count });
    if (!modelCache.length) {
      list.innerHTML = `<div class="empty-state"><span class="empty-ico" aria-hidden="true">✳</span><p>${esc(t("ai.no_models"))}</p></div>`;
    } else {
      list.innerHTML = modelCache.map((m, i) => `
        <div class="model-row">
          <div class="model-icon" aria-hidden="true">✳</div>
          <div class="model-main"><strong>${esc(m.name)}</strong><small>${esc(m.path)}</small></div>
          <span class="model-size">${fmtBytes(m.size_bytes)}</span>
          <button class="secondary-btn choose-model" data-index="${i}">${esc(t("ai.choose"))}</button>
        </div>`).join("");
    }
    const current = $("selected-model").value;
    $("selected-model").innerHTML = modelCache.length
      ? modelCache.map((m, i) => `<option value="${i}">${esc(m.name)} · ${fmtBytes(m.size_bytes)}</option>`).join("")
      : `<option value="">${esc(t("ai.select_model_placeholder"))}</option>`;
    if (current && modelCache[Number(current)]) $("selected-model").value = current;
    return true;
  } catch (e) {
    if (token !== modelsRequest) return false;  // a newer scan already won
    list.innerHTML = `<div class="empty-state"><span class="empty-ico" aria-hidden="true">!</span><p>${esc(e.message)}</p><button class="secondary-btn" id="empty-scan">${esc(t("empty.retry"))}</button></div>`;
    return false;
  }
}

async function loadServerStatus() {
  try {
    const d = await api("/api/llama-server/status");
    const badge = $("server-state");
    badge.textContent = d.running ? t("ai.running_pid", { pid: d.pid }) : t("ai.not_running");
    badge.classList.toggle("running", d.running);
    $("server-hint").textContent = d.available
      ? t("ai.server_found")
      : t("ai.server_missing");
  } catch (e) {
    $("server-hint").textContent = e.message;
  }
}

async function loadLog() {
  try {
    const d = await api("/api/llama-server/log");
    const pre = $("server-log");
    const lines = d.lines.map((line) => I18n.localizeError(line));
    pre.textContent = lines.length ? lines.join("\n") : t("ai.no_log");
    pre.scrollTop = pre.scrollHeight;
  } catch (e) {
    $("server-log").textContent = e.message;
  }
}

/* ---------- routing ---------- */
const TITLES = { dashboard: "page.dashboard", ai: "page.ai", network: "page.network", system: "page.system" };
const PAGES = Object.keys(TITLES);
let activePage = "dashboard";

function pageFromHash() {
  const h = location.hash.replace(/^#\/?/, "");
  return PAGES.includes(h) ? h : "dashboard";
}

function clearHistory() {
  series.labels.length = 0;
  series.cpu.length = 0;
  series.up.length = 0;
  series.down.length = 0;
  if (chartsReady) {
    cpuChart.update("none");
    netChart.update("none");
  }
}

function navigate(page, { updateHash = true } = {}) {
  if (!PAGES.includes(page)) page = "dashboard";
  const previous = activePage;
  activePage = page;
  $$(".nav-item").forEach((b) => {
    const on = b.dataset.page === page;
    b.classList.toggle("active", on);
    if (on) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  $$(".page").forEach((p) => p.classList.toggle("active", p.id === `page-${page}`));
  $("page-title").textContent = t(TITLES[page]);

  if (updateHash && location.hash !== `#${page}`) {
    window.history.replaceState(null, "", `#${page}`);
  }

  // Metrics are only collected while the dashboard is visible, so discard the
  // stale series instead of showing a gap in the chart.
  if (previous === "dashboard" && page !== "dashboard") clearHistory();

  if (page === "ai") { loadConfig(); loadModels(); loadServerStatus(); loadLog(); }
  if (page === "system") loadInfo();
  if (page === "dashboard" && previous !== "dashboard") safeMetrics();
}

$$(".nav-item").forEach((btn) =>
  btn.addEventListener("click", () => navigate(btn.dataset.page)),
);

window.addEventListener("hashchange", () => {
  const p = pageFromHash();
  if (p !== activePage) navigate(p, { updateHash: false });
});

/* keyboard shortcuts: 1..4 */
document.addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const tag = (e.target.tagName || "").toLowerCase();
  if (tag === "input" || tag === "select" || tag === "textarea") return;
  const idx = Number(e.key);
  if (idx >= 1 && idx <= 4) navigate(PAGES[idx - 1]);
});

/* ---------- model dir form ---------- */
$("dir-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = $("model-dir");
  const btn = $("add-dir");
  const path = input.value.trim();
  if (!path) return toast(t("toast.enter_dir_path"), "error");
  btn.disabled = true;
  try {
    await api("/api/model-dirs", { method: "POST", body: JSON.stringify({ path }) });
    input.value = "";
    await loadConfig();
    const ok = await loadModels();
    toast(ok ? t("toast.dir_added") : t("toast.dir_added_scan_failed"), ok ? "ok" : "error");
  } catch (err) {
    toast(err.message, "error");
  } finally {
    btn.disabled = false;
  }
});

// The picker is a native Finder dialog, so the request stays open while the
// user browses. Disable the button meanwhile to avoid stacking dialogs.
async function pickPath(url, buttonId, busyText, doneText) {
  const btn = $(buttonId);
  const label = btn.textContent;
  btn.disabled = true;
  btn.textContent = busyText;
  try {
    const d = await api(url, { method: "POST" });
    if (d.cancelled) return;
    await loadConfig();
    const ok = await loadModels();
    toast(ok ? doneText : t("toast.dir_added_scan_failed"), ok ? "ok" : "error");
  } catch (err) {
    toast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = label;
  }
}

$("browse-dir").addEventListener("click", () =>
  pickPath("/api/model-dirs/pick", "browse-dir", t("toast.picking"), t("toast.dir_added")));

$("model-dirs").addEventListener("click", async (e) => {
  const btn = e.target.closest(".tag-remove");
  if (!btn) return;
  const tag = btn.closest(".tag");
  const path = tag.querySelector(".tag-path").textContent;
  if (!confirm(t("confirm.remove_dir", { path }))) return;
  btn.disabled = true;
  try {
    await api("/api/model-dirs", { method: "DELETE", body: JSON.stringify({ path }) });
    await loadConfig();
    const ok = await loadModels();
    toast(ok ? t("toast.dir_removed") : t("toast.dir_removed_scan_failed"), ok ? "ok" : "error");
  } catch (err) {
    btn.disabled = false;
    toast(err.message, "error");
  }
});

$("scan-models").addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  try {
    const ok = await loadModels();
    toast(ok ? t("toast.scan_done") : t("toast.scan_failed"), ok ? "ok" : "error");
  } catch (err) {
    toast(err.message, "error");
  } finally {
    btn.disabled = false;
  }
});

document.addEventListener("click", (e) => {
  if (!e.target.closest("#empty-scan")) return;
  loadModels().then((ok) => toast(ok ? t("toast.scan_done") : t("toast.scan_failed"), ok ? "ok" : "error"))
    .catch((err) => toast(err.message, "error"));
});

/* ---------- server path form ---------- */
$("server-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("save-server-path");
  btn.disabled = true;
  try {
    await api("/api/llama-server-path", { method: "POST", body: JSON.stringify({ path: $("server-path").value }) });
    await loadServerStatus();
    toast(t("toast.server_path_saved"));
  } catch (err) {
    toast(err.message, "error");
  } finally {
    btn.disabled = false;
  }
});

$("browse-server").addEventListener("click", async () => {
  const btn = $("browse-server");
  const label = btn.textContent;
  btn.disabled = true;
  btn.textContent = t("toast.picking");
  try {
    const d = await api("/api/llama-server-path/pick", { method: "POST" });
    if (d.cancelled) return;
    await loadConfig();
    await loadServerStatus();
    toast(t("toast.server_path_set"));
  } catch (err) {
    toast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = label;
  }
});

$("model-list").addEventListener("click", (e) => {
  const b = e.target.closest(".choose-model");
  if (b) {
    $("selected-model").value = b.dataset.index;
    toast(t("toast.model_selected"));
    $("selected-model").scrollIntoView({ block: "center", behavior: "smooth" });
  }
});

/* ---------- start / stop ---------- */
$("start-server").addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  const i = $("selected-model").value;
  if (i === "" || !modelCache[Number(i)]) return toast(t("toast.select_model_first"), "error");
  btn.disabled = true;
  $("server-message").textContent = t("msg.starting");
  try {
    const d = await api("/api/llama-server/start", {
      method: "POST",
      body: JSON.stringify({
        model_path: modelCache[Number(i)].path,
        context_size: Number($("context-size").value),
        port: Number($("server-port").value),
      }),
    });
    $("server-message").textContent = t("msg.started", { pid: d.pid, port: d.port });
    toast(t("toast.server_started"));
    await loadServerStatus();
    await loadLog();
  } catch (err) {
    $("server-message").textContent = err.message;
    toast(err.message, "error");
  } finally {
    btn.disabled = false;
  }
});

$("stop-server").addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  try {
    await api("/api/llama-server/stop", { method: "POST" });
    await loadServerStatus();
    await loadLog();
    $("server-message").textContent = t("msg.stopped");
    toast(t("toast.server_stopped"));
  } catch (err) {
    toast(err.message, "error");
  } finally {
    btn.disabled = false;
  }
});

$("refresh-log").addEventListener("click", loadLog);

/* ---------- network ---------- */
let lastDns = null;
let lastPing = null;

function renderDns() {
  const out = $("dns-result");
  if (!lastDns) { out.textContent = t("net.dns_waiting"); return; }
  out.textContent = t("dns.result", {
    host: lastDns.host,
    addresses: lastDns.addresses.join("\n") || t("dns.no_addresses"),
  });
}

function renderPing() {
  const out = $("ping-result");
  if (!lastPing) { out.textContent = t("net.ping_waiting"); return; }
  out.textContent = lastPing.output || t("ping.exit_code", { code: lastPing.return_code });
}

$("dns-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const out = $("dns-result");
  const btn = $("run-dns");
  lastDns = null;
  out.textContent = t("net.dns_querying");
  btn.disabled = true;
  try {
    lastDns = await api("/api/network/dns", { method: "POST", body: JSON.stringify({ host: $("dns-host").value }) });
    renderDns();
  } catch (err) {
    out.textContent = err.message;
  } finally {
    btn.disabled = false;
  }
});

$("ping-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const out = $("ping-result");
  const btn = $("run-ping");
  lastPing = null;
  out.textContent = t("net.ping_testing");
  btn.disabled = true;
  try {
    lastPing = await api("/api/network/ping", { method: "POST", body: JSON.stringify({ host: $("ping-host").value }) });
    renderPing();
  } catch (err) {
    out.textContent = err.message;
  } finally {
    btn.disabled = false;
  }
});

/* ---------- system ---------- */
$("refresh-info").addEventListener("click", () =>
  loadInfo().then(() => toast(t("toast.info_refreshed"))).catch((e) => toast(e.message, "error")),
);

/* ---------- clock ---------- */
function tickClock() {
  $("clock").textContent = new Date().toLocaleTimeString(I18n.locale(), { hour12: false });
}

/* ---------- polling (paused when tab hidden) ---------- */
let metricsTimer = null;
let statusTimer = null;

async function safeMetrics() {
  if (document.hidden || activePage !== "dashboard") return;
  try { await loadMetrics(); } catch (e) { console.error(e); }
}
async function safeStatus() {
  if (document.hidden || activePage !== "ai") return;
  await loadServerStatus();
}

function startPolling() {
  stopPolling();
  metricsTimer = setInterval(safeMetrics, 2000);
  statusTimer = setInterval(safeStatus, 5000);
}
function stopPolling() {
  clearInterval(metricsTimer);
  clearInterval(statusTimer);
  metricsTimer = statusTimer = null;
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) stopPolling();
  else { startPolling(); safeMetrics(); }
});

/* ---------- language ---------- */
function updateLangToggle() {
  const btn = $("lang-toggle");
  if (!btn) return;
  const zh = I18n.getLang() === "zh";
  btn.textContent = zh ? "EN" : "中文";
  const label = t(zh ? "lang.switch_en" : "lang.switch_zh");
  btn.setAttribute("aria-label", label);
  btn.setAttribute("title", label);
}

async function refreshCurrentPage() {
  try {
    if (!$("run-dns").disabled) renderDns();
    if (!$("run-ping").disabled) renderPing();
    if (activePage === "dashboard") {
      await Promise.allSettled([loadInfo(), loadMetrics()]);
    } else if (activePage === "ai") {
      await Promise.allSettled([loadConfig(), loadModels(), loadServerStatus(), loadLog()]);
    } else if (activePage === "system") {
      await loadInfo();
    }
  } catch (e) {
    console.error(e);
  }
}

function applyLanguage() {
  I18n.apply(document);
  updateLangToggle();
  updateChartLabels();
  $("page-title").textContent = t(TITLES[activePage]);
  tickClock();
  refreshCurrentPage();
}

$("lang-toggle").addEventListener("click", () => {
  I18n.setLang(I18n.getLang() === "zh" ? "en" : "zh");
  applyLanguage();
});

/* ---------- init ---------- */
async function init() {
  I18n.apply(document);
  updateLangToggle();
  tickClock();
  setInterval(tickClock, 1000);
  makeCharts();
  updateChartLabels();
  renderDns();
  renderPing();
  navigate(pageFromHash(), { updateHash: false });
  const initial = [loadInfo()];
  if (activePage === "dashboard") initial.push(loadMetrics());
  await Promise.allSettled(initial);
  startPolling();
}
init();
