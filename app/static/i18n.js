"use strict";

/*
 * Minimal bilingual layer for the MacPilot UI.
 *
 * - Static text is tagged with data-i18n / data-i18n-placeholder /
 *   data-i18n-aria-label / data-i18n-title in index.html.
 * - Dynamic text in app.js calls I18n.t(key, params).
 * - The backend and API speak English; in Chinese mode localizeError()
 *   maps the known messages (and their prefixes) to Chinese.
 * - The UI defaults to English. A choice made with the toggle is stored in
 *   localStorage.
 */
(function () {
  const STORAGE_KEY = "macpilot.lang";
  const SUPPORTED = ["zh", "en"];

  const STRINGS = {
    zh: {
      "meta.title": "MacPilot — 本机控制台",
      "skip.link": "跳到主要内容",
      "nav.label_sidebar": "主导航",
      "nav.label_pages": "页面",
      "nav.dashboard": "总览",
      "nav.ai": "AI Lab",
      "nav.network": "网络诊断",
      "nav.system": "系统信息",
      "brand.subtitle": "本机控制台",
      "sidebar.running": "本机运行中",
      "sidebar.localhost": "仅监听 127.0.0.1",
      "topbar.live": "实时监控",
      "lang.switch_en": "切换到英文",
      "lang.switch_zh": "切换到中文",
      "page.dashboard": "系统总览",
      "page.ai": "AI Lab",
      "page.network": "网络诊断",
      "page.system": "系统信息",

      "dash.running": "运行状态",
      "dash.loading_info": "正在读取设备信息…",
      "dash.autorefresh": "自动刷新 · 2 秒",
      "dash.cpu_usage": "CPU 使用率",
      "dash.cpu_cores_initial": "逻辑核心 --",
      "dash.processor": "处理器",
      "dash.mem_usage": "内存使用",
      "dash.disk_usage": "磁盘使用",
      "dash.disk_avail_initial": "-- 可用",
      "dash.boot_volume": "启动卷",
      "dash.swap_usage": "Swap 使用",
      "dash.virtual_mem": "虚拟内存",
      "dash.cpu_chart_title": "CPU 负载",
      "dash.cpu_chart_sub": "最近 60 次采样",
      "dash.cpu_chart_aria": "CPU 使用率历史曲线",
      "dash.net_chart_title": "网络吞吐",
      "dash.net_chart_sub": "实时上传 / 下载",
      "dash.net_upload": "上传",
      "dash.net_download": "下载",
      "dash.net_chart_aria": "网络吞吐历史曲线",
      "dash.device_info": "设备信息",
      "dash.current_env": "当前运行环境",
      "dash.system_summary": "系统概况",
      "dash.current_state": "当前资源状态",
      "dash.process_count": "运行进程",
      "dash.uptime": "系统运行时间",
      "dash.load_avg": "平均负载",

      "ai.title": "本地模型管理",
      "ai.subtitle": "扫描 GGUF 模型，可选启动本机 llama-server。",
      "ai.scan_models": "扫描模型",
      "ai.model_dirs": "模型目录",
      "ai.model_dirs_sub": "可手动输入路径，或用「浏览…」从 Finder 选择",
      "ai.dir_placeholder": "例如 ~/Documents/Models",
      "ai.dir_aria": "模型目录路径",
      "ai.browse": "浏览…",
      "ai.add": "添加",
      "ai.loading": "加载中…",
      "ai.server_settings": "llama-server 设置",
      "ai.server_settings_sub": "可填写命令名，或用「浏览…」选择可执行文件",
      "ai.server_placeholder": "llama-server 或 /完整路径/llama-server",
      "ai.server_aria": "llama-server 路径",
      "ai.save": "保存",
      "ai.not_checked": "尚未检查",
      "ai.found_models": "已发现模型",
      "ai.model_count": "{count} 个模型",
      "ai.model_count_one": "{count} 个模型",
      "ai.model_count_zero": "0 个模型",
      "ai.scanning": "正在扫描模型目录…",
      "ai.no_models": "没有找到 GGUF 文件。请在上方添加模型目录。",
      "ai.no_models_yet": "还没有扫描模型",
      "ai.scan_dir": "扫描模型目录",
      "ai.server_section": "启动模型服务",
      "ai.server_section_sub": "服务只绑定到本机 127.0.0.1",
      "ai.selected_model": "已选模型",
      "ai.select_model_placeholder": "请先扫描模型",
      "ai.context_size": "上下文长度",
      "ai.port": "端口",
      "ai.start_server": "启动服务",
      "ai.stop_server": "停止服务",
      "ai.server_log": "服务日志",
      "ai.refresh": "刷新",
      "ai.no_log": "暂无日志",
      "ai.choose": "选择",
      "ai.not_running": "未运行",
      "ai.running_pid": "运行中 · PID {pid}",
      "ai.server_found": "已找到 llama-server。",
      "ai.server_missing": "尚未找到 llama-server；请填写完整路径或安装 llama.cpp。",

      "net.title": "网络诊断",
      "net.subtitle": "测试 DNS 解析与基本连通性。",
      "net.dns_title": "DNS 查询",
      "net.dns_sub": "输入域名或 IP 地址",
      "net.dns_aria": "DNS 查询目标",
      "net.dns_btn": "查询",
      "net.dns_waiting": "等待查询…",
      "net.dns_querying": "查询中…",
      "net.ping_title": "Ping 连通性",
      "net.ping_sub": "发送 4 个 ICMP 请求；部分网络可能屏蔽 Ping。",
      "net.ping_aria": "Ping 目标",
      "net.ping_btn": "开始测试",
      "net.ping_waiting": "等待测试…",
      "net.ping_testing": "测试中…",

      "sys.title": "系统信息",
      "sys.subtitle": "当前设备与运行环境信息。",
      "sys.refresh": "刷新信息",
      "sys.permissions_title": "权限说明",
      "sys.permissions_body": "MacPilot 以普通用户运行。它不会修改 SIP、SSV、MDM 配置或系统文件；需要更高权限的功能应单独设计并经过明确授权。",

      "info.device_model": "设备型号",
      "info.chip": "芯片架构",
      "info.macos_version": "macOS 版本",
      "info.hostname": "主机名",
      "info.python_version": "Python 版本",
      "info.sampled_at": "采样时间",

      "metrics.cpu_cores": "{count} 个逻辑核心",
      "metrics.disk_free": "{free} 可用",
      "metrics.swap_unused": "未使用",
      "metrics.unsupported": "不支持",
      "pressure.normal": "正常",
      "pressure.elevated": "偏紧",
      "pressure.high": "紧张",

      "duration.days_hours": "{d} 天 {h} 小时",
      "duration.hours_minutes": "{h} 小时 {m} 分钟",
      "duration.minutes": "{m} 分钟",

      "config.missing_dirs": "未配置目录",
      "config.remove_dir_aria": "移除 {path}",
      "config.remove_dir_title": "移除该目录",

      "toast.enter_dir_path": "请输入目录路径",
      "toast.dir_added": "模型目录已添加",
      "toast.dir_added_scan_failed": "模型目录已添加，但扫描失败",
      "toast.dir_removed": "已移除模型目录",
      "toast.dir_removed_scan_failed": "已移除模型目录，但重新扫描失败",
      "toast.scan_done": "模型扫描完成",
      "toast.scan_failed": "模型扫描失败",
      "toast.server_path_saved": "已保存 llama-server 路径",
      "toast.server_path_set": "已设置 llama-server 路径",
      "toast.model_selected": "已选择模型",
      "toast.server_started": "模型服务已启动",
      "toast.server_stopped": "模型服务已停止",
      "toast.info_refreshed": "系统信息已刷新",
      "toast.select_model_first": "请先选择一个模型",
      "toast.picking": "选择中…",

      "msg.starting": "正在启动…",
      "msg.started": "已启动 PID {pid}，API 端口 {port}",
      "msg.stopped": "已停止模型服务",

      "confirm.remove_dir": "从模型目录中移除？\n\n{path}\n\n不会删除磁盘上的文件。",
      "dns.result": "主机：{host}\n解析地址：\n{addresses}",
      "dns.no_addresses": "没有结果",
      "ping.exit_code": "Ping 结束，退出码 {code}",
      "empty.retry": "重试",
      "chart.unavailable": "图表库未加载；上方监控数字仍可使用。",
      "error.http": "请求失败 ({status})",
      "error.load_failed": "读取失败：{message}"
    },

    en: {
      "meta.title": "MacPilot — Local Console",
      "skip.link": "Skip to main content",
      "nav.label_sidebar": "Main navigation",
      "nav.label_pages": "Pages",
      "nav.dashboard": "Overview",
      "nav.ai": "AI Lab",
      "nav.network": "Network",
      "nav.system": "System",
      "brand.subtitle": "Local Console",
      "sidebar.running": "Running locally",
      "sidebar.localhost": "Loopback only · 127.0.0.1",
      "topbar.live": "Live monitoring",
      "lang.switch_en": "Switch to English",
      "lang.switch_zh": "Switch to Chinese",
      "page.dashboard": "System Overview",
      "page.ai": "AI Lab",
      "page.network": "Network Diagnostics",
      "page.system": "System Info",

      "dash.running": "System status",
      "dash.loading_info": "Reading device info…",
      "dash.autorefresh": "Auto refresh · 2s",
      "dash.cpu_usage": "CPU usage",
      "dash.cpu_cores_initial": "Logical cores --",
      "dash.processor": "Processor",
      "dash.mem_usage": "Memory usage",
      "dash.disk_usage": "Disk usage",
      "dash.disk_avail_initial": "-- free",
      "dash.boot_volume": "Boot volume",
      "dash.swap_usage": "Swap usage",
      "dash.virtual_mem": "Virtual memory",
      "dash.cpu_chart_title": "CPU load",
      "dash.cpu_chart_sub": "Last 60 samples",
      "dash.cpu_chart_aria": "CPU usage history chart",
      "dash.net_chart_title": "Network throughput",
      "dash.net_chart_sub": "Live upload / download",
      "dash.net_upload": "Upload",
      "dash.net_download": "Download",
      "dash.net_chart_aria": "Network throughput history chart",
      "dash.device_info": "Device info",
      "dash.current_env": "Current runtime environment",
      "dash.system_summary": "System summary",
      "dash.current_state": "Current resource state",
      "dash.process_count": "Processes",
      "dash.uptime": "Uptime",
      "dash.load_avg": "Load average",

      "ai.title": "Local model manager",
      "ai.subtitle": "Scan GGUF models and optionally launch a local llama-server.",
      "ai.scan_models": "Scan models",
      "ai.model_dirs": "Model directories",
      "ai.model_dirs_sub": "Type a path or use “Browse…” to pick one in Finder",
      "ai.dir_placeholder": "e.g. ~/Documents/Models",
      "ai.dir_aria": "Model directory path",
      "ai.browse": "Browse…",
      "ai.add": "Add",
      "ai.loading": "Loading…",
      "ai.server_settings": "llama-server settings",
      "ai.server_settings_sub": "Enter a command name or use “Browse…” to pick the executable",
      "ai.server_placeholder": "llama-server or /full/path/to/llama-server",
      "ai.server_aria": "llama-server path",
      "ai.save": "Save",
      "ai.not_checked": "Not checked yet",
      "ai.found_models": "Discovered models",
      "ai.model_count": "{count} models",
      "ai.model_count_one": "{count} model",
      "ai.model_count_zero": "0 models",
      "ai.scanning": "Scanning model directories…",
      "ai.no_models": "No GGUF files found. Add a model directory above.",
      "ai.no_models_yet": "No models scanned yet",
      "ai.scan_dir": "Scan model directories",
      "ai.server_section": "Launch model server",
      "ai.server_section_sub": "Binds to 127.0.0.1 only",
      "ai.selected_model": "Model",
      "ai.select_model_placeholder": "Scan models first",
      "ai.context_size": "Context size",
      "ai.port": "Port",
      "ai.start_server": "Start server",
      "ai.stop_server": "Stop server",
      "ai.server_log": "Server log",
      "ai.refresh": "Refresh",
      "ai.no_log": "No log yet",
      "ai.choose": "Select",
      "ai.not_running": "Not running",
      "ai.running_pid": "Running · PID {pid}",
      "ai.server_found": "llama-server found.",
      "ai.server_missing": "llama-server not found. Enter its full path or install llama.cpp.",

      "net.title": "Network Diagnostics",
      "net.subtitle": "Test DNS resolution and basic connectivity.",
      "net.dns_title": "DNS lookup",
      "net.dns_sub": "Enter a hostname or IP address",
      "net.dns_aria": "DNS lookup target",
      "net.dns_btn": "Look up",
      "net.dns_waiting": "Waiting for a lookup…",
      "net.dns_querying": "Looking up…",
      "net.ping_title": "Ping connectivity",
      "net.ping_sub": "Sends 4 ICMP packets; some networks may block ping.",
      "net.ping_aria": "Ping target",
      "net.ping_btn": "Run test",
      "net.ping_waiting": "Waiting for a test…",
      "net.ping_testing": "Testing…",

      "sys.title": "System Info",
      "sys.subtitle": "Current device and runtime details.",
      "sys.refresh": "Refresh info",
      "sys.permissions_title": "About permissions",
      "sys.permissions_body": "MacPilot runs as a normal user. It never modifies SIP, SSV, MDM configuration or system files; features that need higher privileges should be designed separately and explicitly authorized.",

      "info.device_model": "Device model",
      "info.chip": "Architecture",
      "info.macos_version": "macOS version",
      "info.hostname": "Hostname",
      "info.python_version": "Python version",
      "info.sampled_at": "Sampled at",

      "metrics.cpu_cores": "{count} logical cores",
      "metrics.disk_free": "{free} free",
      "metrics.swap_unused": "Unused",
      "metrics.unsupported": "Unavailable",
      "pressure.normal": "Normal",
      "pressure.elevated": "Elevated",
      "pressure.high": "Critical",

      "duration.days_hours": "{d}d {h}h",
      "duration.hours_minutes": "{h}h {m}m",
      "duration.minutes": "{m}m",

      "config.missing_dirs": "No directories configured",
      "config.remove_dir_aria": "Remove {path}",
      "config.remove_dir_title": "Remove this directory",

      "toast.enter_dir_path": "Enter a directory path",
      "toast.dir_added": "Model directory added",
      "toast.dir_added_scan_failed": "Model directory added, but the scan failed",
      "toast.dir_removed": "Model directory removed",
      "toast.dir_removed_scan_failed": "Model directory removed, but rescanning failed",
      "toast.scan_done": "Model scan complete",
      "toast.scan_failed": "Model scan failed",
      "toast.server_path_saved": "llama-server path saved",
      "toast.server_path_set": "llama-server path set",
      "toast.model_selected": "Model selected",
      "toast.server_started": "Model server started",
      "toast.server_stopped": "Model server stopped",
      "toast.info_refreshed": "System info refreshed",
      "toast.select_model_first": "Select a model first",
      "toast.picking": "Choosing…",

      "msg.starting": "Starting…",
      "msg.started": "Started PID {pid} on API port {port}",
      "msg.stopped": "Model server stopped",

      "confirm.remove_dir": "Remove this model directory?\n\n{path}\n\nNo files on disk will be deleted.",
      "dns.result": "Host: {host}\nAddresses:\n{addresses}",
      "dns.no_addresses": "No results",
      "ping.exit_code": "Ping finished with exit code {code}",
      "empty.retry": "Retry",
      "chart.unavailable": "Chart library did not load; the metric cards above still work.",
      "error.http": "Request failed ({status})",
      "error.load_failed": "Failed to load: {message}"
    }
  };

  /* The backend speaks English. In Chinese mode, map known `detail` strings
     and message prefixes to Chinese so the UI stays consistent. */
  const ZH_ERRORS = {
    "Enter a valid hostname or IP address.": "请输入有效的主机名或 IP 地址。",
    "Enter an absolute path, for example ~/Documents/Models.": "请输入绝对路径，例如 ~/Documents/Models。",
    "The directory does not exist or is not a folder.": "目录不存在或不是文件夹。",
    "That directory is too broad or is a system folder. Pick a more specific folder such as ~/Documents/Models.":
      "该目录范围过大或属于系统目录，请选择更具体的文件夹，例如 ~/Documents/Models。",
    "That directory is not in the current list.": "该目录不在当前列表中。",
    "At least one model directory must remain, otherwise models cannot be scanned.": "至少要保留一个模型目录，否则无法扫描模型。",
    "Enter the llama-server executable path or command name.": "请填写 llama-server 可执行文件路径或命令名。",
    "The picker timed out. Try again.": "选择超时，请重试。",
    "The selected file is not executable. Choose the llama-server binary itself, not a config or readme file.":
      "所选文件不可执行。请选择 llama-server 本体，而不是配置或说明文件。",
    "That model is not in the current scan results. Add its directory first.": "模型不在当前扫描结果中，请先添加模型所在目录。",
    "Context size must be one of 2048, 4096, 8192, 16384 or 32768.": "上下文长度只能选择 2048、4096、8192、16384 或 32768。",
    "Port must be between 1024 and 65535.": "端口范围必须是 1024–65535。",
    "llama-server not found. Install llama.cpp or set the full llama-server path in settings.":
      "找不到 llama-server。请先安装 llama.cpp，或在设置中填写 llama-server 的完整路径。",
    "A model server is already running. Stop it first.": "已有模型服务在运行，请先停止它。",
    "No model server is currently running.": "当前没有运行中的模型服务。",
    "Could not read the log file.": "无法读取日志文件。",
    "Ping timed out.": "Ping 超时。"
  };

  const ZH_ERROR_PREFIXES = [
    ["DNS lookup failed: ", "DNS 查询失败："],
    ["Could not run ping: ", "无法运行 ping："],
    ["Failed to start: ", "启动失败："],
    ["Could not open the system file dialog: ", "无法调用系统选择对话框："],
    ["System dialog failed: ", "系统对话框调用失败："]
  ];

  function loadLang() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (SUPPORTED.includes(saved)) return saved;
    } catch { /* storage unavailable */ }
    return "en";
  }

  let lang = loadLang();

  function t(key, params) {
    const table = STRINGS[lang] || STRINGS.en;
    let text = Object.prototype.hasOwnProperty.call(table, key)
      ? table[key]
      : (Object.prototype.hasOwnProperty.call(STRINGS.en, key) ? STRINGS.en[key] : key);
    if (params) {
      for (const name of Object.keys(params)) {
        text = text.split(`{${name}}`).join(String(params[name]));
      }
    }
    return text;
  }

  function has(key) {
    return Object.prototype.hasOwnProperty.call(STRINGS[lang] || STRINGS.en, key);
  }

  function localizeError(message) {
    if (lang !== "zh" || typeof message !== "string") return message;
    if (Object.prototype.hasOwnProperty.call(ZH_ERRORS, message)) return ZH_ERRORS[message];
    for (const [prefix, replacement] of ZH_ERROR_PREFIXES) {
      if (message.startsWith(prefix)) return replacement + message.slice(prefix.length);
    }
    return message;
  }

  function apply(root) {
    const scope = root || document;
    if (scope === document) {
      document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
      document.title = t("meta.title");
    }
    scope.querySelectorAll("[data-i18n]").forEach((el) => {
      el.textContent = t(el.dataset.i18n);
    });
    scope.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      el.setAttribute("placeholder", t(el.dataset.i18nPlaceholder));
    });
    scope.querySelectorAll("[data-i18n-aria-label]").forEach((el) => {
      el.setAttribute("aria-label", t(el.dataset.i18nAriaLabel));
    });
    scope.querySelectorAll("[data-i18n-title]").forEach((el) => {
      el.setAttribute("title", t(el.dataset.i18nTitle));
    });
  }

  function setLang(next) {
    if (!SUPPORTED.includes(next)) return lang;
    lang = next;
    try {
      localStorage.setItem(STORAGE_KEY, lang);
    } catch { /* storage unavailable */ }
    return lang;
  }

  window.I18n = {
    t,
    has,
    apply,
    localizeError,
    getLang: () => lang,
    setLang,
    locale: () => (lang === "zh" ? "zh-CN" : "en-US"),
    languages: SUPPORTED,
  };
})();
