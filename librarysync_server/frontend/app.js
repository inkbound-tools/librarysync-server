(() => {
  const TOKEN_KEY = "lsync_token";
  const THEME_KEY = "lsync_theme";
  const VIEW_KEY = "lsync_view";
  const SORT_KEY = "lsync_sort";
  const DEVICE_KEY = "lsync_device_id";
  const HINT_KEY = "lsync_split_hint_dismissed";
  const GiB = 1024 ** 3;
  const $ = (id) => document.getElementById(id);
  const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

  const i18n = window.LSyncI18n;
  const t = (key, vars) => i18n.t(key, vars);

  const ICON_PATHS = {
    qr: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zM17 17h4v4h-4zM14 20h3"/>',
    archive: '<rect x="3" y="4" width="18" height="4" rx="1"/><path d="M5 8v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8"/><path d="M10 12h4"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    theme: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"/>',
    lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    key: '<circle cx="7.5" cy="15.5" r="4.5"/><path d="M11 12l9-9M17 6l3 3"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.35-4.35"/>',
    x: '<path d="M18 6L6 18M6 6l12 12"/>',
    grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
    "arrow-up": '<path d="M12 19V5M5 12l7-7 7 7"/>',
    "arrow-left": '<path d="M19 12H5M12 19l-7-7 7-7"/>',
    upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/>',
    "folder-plus": '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/><path d="M12 11v6M9 14h6"/>',
    "check-square": '<polyline points="9 11 12 14 22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
    "square-x": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M15 9l-6 6M9 9l6 6"/>',
    refresh: '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
    book: '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>',
    move: '<path d="M5 9l-3 3 3 3M9 5l3-3 3 3M15 19l-3 3-3-3M19 9l3 3-3 3M2 12h20M12 2v20"/>',
    image: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="M21 15l-5-5L5 21"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
    folder: '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
    alert: '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    edit: '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
    trash: '<polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    more: '<circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/><circle cx="5" cy="12" r="1.5"/>',
    share: '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/>',
    copy: '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    check: '<polyline points="20 6 9 17 4 12"/>',
    grip: '<circle cx="9" cy="6" r="1.3"/><circle cx="15" cy="6" r="1.3"/><circle cx="9" cy="12" r="1.3"/><circle cx="15" cy="12" r="1.3"/><circle cx="9" cy="18" r="1.3"/><circle cx="15" cy="18" r="1.3"/>',
    "chev-down": '<polyline points="6 9 12 15 18 9"/>',
    "chev-up": '<polyline points="18 15 12 9 6 15"/>',
    "chev-right": '<polyline points="9 18 15 12 9 6"/>',
    layers: '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
    tablet: '<rect x="4" y="2" width="16" height="20" rx="2" ry="2"/><line x1="12" y1="18" x2="12.01" y2="18"/>',
    tag: '<path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/>',
    "hard-drive": '<line x1="22" y1="12" x2="2" y2="12"/><path d="M5.45 5.11L2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/><line x1="6" y1="16" x2="6.01" y2="16"/><line x1="10" y1="16" x2="10.01" y2="16"/>',
    shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    zap: '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
    maximize: '<polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/><line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/>',
  };

  const enhancedSelects = new Map();

  function syncCustomSelect(sel) {
    const rec = enhancedSelects.get(sel);
    if (!rec) return;
    const { wrap, btnLabel, menu } = rec;
    const opts = Array.from(sel.options);
    const chosen = opts.find((o) => o.value === sel.value) || opts[0];
    btnLabel.textContent = chosen ? chosen.textContent : "";
    menu.textContent = "";
    for (const o of opts) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "csel-opt" + (o.value === sel.value ? " selected" : "");
      const lbl = document.createElement("span");
      lbl.textContent = o.textContent;
      lbl.style.overflow = "hidden";
      lbl.style.textOverflow = "ellipsis";
      const chk = document.createElement("span");
      chk.className = "ico";
      chk.appendChild(iconSvg("check", 13));
      btn.append(lbl, chk);
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const prev = sel.value;
        sel.value = o.value;
        wrap.classList.remove("open");
        syncCustomSelect(sel);
        if (prev !== sel.value) sel.dispatchEvent(new Event("change", { bubbles: true }));
      });
      menu.appendChild(btn);
    }
  }

  function enhanceSelect(sel) {
    if (!sel || enhancedSelects.has(sel)) return;
    const wrap = document.createElement("div");
    wrap.className = "csel" + (sel.classList.contains("sm") ? " csel-sm" : "");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "csel-btn";
    const btnLabel = document.createElement("span");
    btnLabel.className = "csel-label";
    const chev = document.createElement("span");
    chev.className = "csel-chev";
    chev.appendChild(iconSvg("chev-down", 13));
    btn.append(btnLabel, chev);

    const menu = document.createElement("div");
    menu.className = "csel-menu";

    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      const willOpen = !wrap.classList.contains("open");
      document.querySelectorAll(".csel.open").forEach((w) => {
        if (w !== wrap) w.classList.remove("open");
      });
      if (willOpen) syncCustomSelect(sel);
      wrap.classList.toggle("open", willOpen);
    });

    sel.classList.add("sr-select");
    sel.tabIndex = -1;
    sel.parentNode.insertBefore(wrap, sel);
    wrap.append(sel, btn, menu);
    enhancedSelects.set(sel, { wrap, btnLabel, menu });

    sel.addEventListener("change", () => syncCustomSelect(sel));
    new MutationObserver(() => syncCustomSelect(sel)).observe(sel, { childList: true, subtree: true, characterData: true });
    syncCustomSelect(sel);
  }

  function enhanceNumberInput(inp) {
    if (!inp || inp.dataset.stepperDone) return;
    inp.dataset.stepperDone = "1";
    const box = document.createElement("div");
    box.className = "num-stepper";
    inp.parentNode.insertBefore(box, inp);
    box.appendChild(inp);

    const ctrl = document.createElement("div");
    ctrl.className = "num-step-btns";
    const stepBy = (delta) => {
      const step = Number(inp.step) || 1;
      const min = inp.min !== "" ? Number(inp.min) : -Infinity;
      const max = inp.max !== "" ? Number(inp.max) : Infinity;
      const cur = inp.value === "" ? 0 : Number(inp.value);
      const next = Math.min(max, Math.max(min, (Number.isFinite(cur) ? cur : 0) + delta * step));
      inp.value = String(next);
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      inp.dispatchEvent(new Event("change", { bubbles: true }));
    };
    const upBtn = document.createElement("button");
    upBtn.type = "button";
    upBtn.className = "num-step-btn";
    upBtn.setAttribute("aria-label", "Increment");
    upBtn.appendChild(iconSvg("chev-up", 10));
    upBtn.addEventListener("click", (e) => { e.preventDefault(); stepBy(1); });

    const dnBtn = document.createElement("button");
    dnBtn.type = "button";
    dnBtn.className = "num-step-btn";
    dnBtn.setAttribute("aria-label", "Decrement");
    dnBtn.appendChild(iconSvg("chev-down", 10));
    dnBtn.addEventListener("click", (e) => { e.preventDefault(); stepBy(-1); });

    ctrl.append(upBtn, dnBtn);
    box.appendChild(ctrl);
  }

  document.addEventListener("click", (e) => {
    if (!e.target.closest(".csel")) {
      document.querySelectorAll(".csel.open").forEach((w) => w.classList.remove("open"));
    }
  });

  function iconSvg(name, size = 15) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("width", String(size));
    svg.setAttribute("height", String(size));
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    svg.innerHTML = ICON_PATHS[name] || "";
    return svg;
  }

  function applyStaticIcons(root = document) {
    root.querySelectorAll("[data-icon]").forEach((el) => {
      const name = el.getAttribute("data-icon");
      el.textContent = "";
      el.appendChild(iconSvg(name, el.dataset.size ? Number(el.dataset.size) : 15));
    });
  }

  let state = {
    overview: null,
    devices: [],
    deviceId: localStorage.getItem(DEVICE_KEY) || "default",
    cwd: "",
    items: [],
    breadcrumbs: [],
    searchQuery: "",
    searchItems: [],
    searchTruncated: false,
    searchTimer: null,
    coverBust: {},
    coverCache: new Map(),
    coverTarget: "",
    coverPendingFile: null,
    coverPreviewBlob: null,
    browseCache: new Map(),
    browseAbortCtrl: null,
    browseSeq: 0,
    coverAbortCtrl: null,
    scope: "all",
    format: "",
    sort: localStorage.getItem(SORT_KEY) || "name",
    view: localStorage.getItem(VIEW_KEY) || "grid",
    selectedPaths: new Set(),
    lastCheckedPath: null,
    suppressClick: false,
    pendingForcePayload: null,
    dragItem: null,
    moveSrc: "",
    movePaths: null,
    renameSrc: "",
    sharePaths: [],
    confirmCb: null,
    openMenuEl: null,
    pollTimer: null,
  };

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem(THEME_KEY, theme);
  }
  applyTheme(localStorage.getItem(THEME_KEY) || "dark");
  const toggleTheme = () => applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark");
  $("btn-theme").addEventListener("click", toggleTheme);
  $("btn-theme-login").addEventListener("click", toggleTheme);

  function syncLangSelectors() {
    const cur = i18n.getLang();
    if ($("lang-select-login")) { $("lang-select-login").value = cur; syncCustomSelect($("lang-select-login")); }
    if ($("lang-select-app")) { $("lang-select-app").value = cur; syncCustomSelect($("lang-select-app")); }
  }

  function handleLanguageChange(lang) {
    i18n.setLang(lang);
    syncLangSelectors();
    document.querySelectorAll("select").forEach(syncCustomSelect);
    if (state.overview) {
      renderDevicesBar();
      renderOverview(state.overview);
      renderBreadcrumbs();
      renderItems();
    }
  }
  $("lang-select-login").addEventListener("change", (e) => handleLanguageChange(e.target.value));
  $("lang-select-app").addEventListener("change", (e) => handleLanguageChange(e.target.value));
  i18n.apply(document);
  applyStaticIcons(document);
  document.querySelectorAll("select").forEach(enhanceSelect);
  document.querySelectorAll('input[type="number"]').forEach(enhanceNumberInput);
  syncLangSelectors();

  function fmtBytes(b) {
    if (!b || b < 0) return "0 B";
    if (b >= GiB) return (b / GiB).toFixed(2) + " GiB";
    if (b >= 1024 ** 2) return (b / 1024 ** 2).toFixed(1) + " MiB";
    if (b >= 1024) return (b / 1024).toFixed(0) + " KiB";
    return b + " B";
  }

  function showStatus(text, cls = "ok") {
    const el = $("status-msg");
    if (!text) { el.classList.add("hidden"); return; }
    el.textContent = text;
    el.className = "msg " + cls;
    el.classList.remove("hidden");
  }

  function clearCoverCache(prefix = "") {
    for (const [key, entry] of Array.from(state.coverCache.entries())) {
      if (!prefix || key.startsWith(prefix + "@")) {
        if (entry && entry.url) URL.revokeObjectURL(entry.url);
        state.coverCache.delete(key);
      }
    }
  }

  function invalidateBrowseCache() {
    state.browseCache.clear();
  }

  function currentSourceItems() {
    return state.searchQuery ? state.searchItems : state.items;
  }

  function itemByPath(relPath) {
    return currentSourceItems().find((it) => it.path === relPath) || null;
  }

  function syncSelectionDom() {
    const count = state.selectedPaths.size;
    document.body.classList.toggle("has-multi-sel", count > 0);
    document.querySelectorAll("[data-item-path]").forEach((el) => {
      const p = el.getAttribute("data-item-path");
      const checked = state.selectedPaths.has(p);
      el.classList.toggle("multi-selected", checked);
      const chk = el.querySelector(".item-check");
      if (chk) chk.classList.toggle("checked", checked);
    });

    const bar = $("bulk-bar");
    if (!bar) return;
    if (count === 0) {
      bar.classList.add("hidden");
      return;
    }
    let totalBytes = 0;
    let hasSyncable = false;
    state.selectedPaths.forEach((p) => {
      const it = itemByPath(p);
      if (it) {
        totalBytes += it.bytes || 0;
        if (!it.is_device_backup) hasSyncable = true;
      }
    });
    $("bulk-count").textContent = t("bulk.selected", { count });
    $("bulk-size").textContent = fmtBytes(totalBytes);
    $("bulk-sync").disabled = !hasSyncable;
    $("bulk-archive").disabled = !hasSyncable;
    const gokapiEnabled = !!(state.overview && state.overview.gokapi_enabled);
    $("bulk-share").disabled = !gokapiEnabled;
    $("bulk-share").title = gokapiEnabled ? "" : "GOKAPI_API_KEY not configured";
    bar.classList.remove("hidden");
  }

  function clearMultiSelection() {
    state.selectedPaths.clear();
    state.lastCheckedPath = null;
    syncSelectionDom();
  }

  function toggleItemSelection(relPath, shiftKey = false) {
    const visible = filteredItems().map((i) => i.path);
    if (shiftKey && state.lastCheckedPath && visible.includes(state.lastCheckedPath) && visible.includes(relPath)) {
      const a = visible.indexOf(state.lastCheckedPath);
      const b = visible.indexOf(relPath);
      const [lo, hi] = a < b ? [a, b] : [b, a];
      for (let i = lo; i <= hi; i++) state.selectedPaths.add(visible[i]);
    } else {
      if (state.selectedPaths.has(relPath)) state.selectedPaths.delete(relPath);
      else state.selectedPaths.add(relPath);
      state.lastCheckedPath = relPath;
    }
    syncSelectionDom();
  }

  function lockApp(errText = "") {
    localStorage.removeItem(TOKEN_KEY);
    abortPendingCovers();
    if (state.browseAbortCtrl) {
      try { state.browseAbortCtrl.abort(); } catch (_) {}
      state.browseAbortCtrl = null;
    }
    invalidateBrowseCache();
    clearCoverCache("");
    clearMultiSelection();
    if (reader) reader.reset();
    if (state.pollTimer) { clearTimeout(state.pollTimer); state.pollTimer = null; }
    $("app-view").classList.add("hidden");
    $("auth-view").classList.remove("hidden");
    if (errText) {
      $("auth-error").textContent = errText;
      $("auth-error").classList.remove("hidden");
    }
  }

  async function apiFetch(url, opts = {}) {
    const token = localStorage.getItem(TOKEN_KEY) || "";
    const headers = Object.assign({}, opts.headers || {}, { Authorization: "Bearer " + token });
    const res = await fetch(url, Object.assign({}, opts, { headers }));
    if (res.status === 401) {
      lockApp(t("auth.invalidToken"));
      throw new Error(t("auth.invalidToken"));
    }
    if (res.status === 403) {
      const data = await res.clone().json().catch(() => ({}));
      const msg = data.error || t("auth.deviceForbidden");
      if (url.startsWith("/api/ui/")) {
        lockApp(t("auth.deviceForbidden"));
      }
      throw new Error(msg);
    }
    return res;
  }

  async function apiJson(url, opts = {}) {
    const res = await apiFetch(url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error(data.error || ("HTTP " + res.status));
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  async function fetchBlobUrl(url, pool) {
    const res = await apiFetch(url);
    if (!res.ok) throw new Error("HTTP " + res.status);
    const blob = await res.blob();
    const u = URL.createObjectURL(blob);
    if (Array.isArray(pool)) pool.push(u);
    return u;
  }

  function isNotebookFile(pathOrName) {
    const low = String(pathOrName || "").toLowerCase();
    return low.endsWith(".scribe") || low.endsWith(".xopp");
  }

  let nbExportTarget = null;

  async function saveNotebookDefaultFormat(fmt) {
    try {
      const ov = await apiJson("/api/ui/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          device_id: state.deviceId,
          notebook_export_format: fmt,
        }),
      });
      renderOverview(ov);
    } catch (err) {
      showStatus(err.message, "err");
    }
  }

  function openNotebookExportModal(relPath, filename) {
    nbExportTarget = { path: relPath, name: filename };
    $("nb-export-name").textContent = relPath;
    $("nb-export-remember").checked = false;
    $("modal-notebook-export").classList.remove("hidden");
  }

  async function downloadBook(relPath, filename, opts) {
    const forceFmt = opts && opts.format ? String(opts.format) : "";
    const isNb = isNotebookFile(relPath);
    if (isNb && !forceFmt) {
      const pref = (state.overview && state.overview.notebook_export_format) || "ask";
      if (pref === "ask") {
        openNotebookExportModal(relPath, filename);
        return;
      }
      return downloadBook(relPath, filename, { format: pref });
    }
    try {
      const url = isNb
        ? `/api/ui/notebook/export?download=1&path=${encodeURIComponent(relPath)}&format=${encodeURIComponent(forceFmt || "pdf")}`
        : `/api/ui/file?download=1&path=${encodeURIComponent(relPath)}`;
      const res = await apiFetch(url);
      if (!res.ok) throw new Error(t("err.downloadFailed", { status: res.status }));
      const blob = await res.blob();
      const stem = filename.replace(/\.[^.]+$/, "");
      const dlName = isNb
        ? (forceFmt === "xopp" ? `${stem}.xopp` : forceFmt === "png_zip" ? `${stem}_pages.zip` : `${stem}.pdf`)
        : filename;
      const u = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = u;
      a.download = dlName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(u), 2000);
    } catch (err) {
      showStatus(err.message, "err");
    }
  }

  document.querySelectorAll("#modal-notebook-export .nb-choice-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!nbExportTarget) return;
      const fmt = btn.dataset.nbFmt || "pdf";
      const remember = $("nb-export-remember").checked;
      const target = nbExportTarget;
      nbExportTarget = null;
      $("modal-notebook-export").classList.add("hidden");
      if (remember) {
        await saveNotebookDefaultFormat(fmt);
      }
      await downloadBook(target.path, target.name, { format: fmt });
    });
  });

  const reader = window.LSyncReader.createReader({
    apiJson,
    fetchBlobUrl,
    downloadBook,
  });

  $("btn-preview-fs").addEventListener("click", () => reader.toggleFullscreen());

  function openConfirm({ title, text, confirmLabel, danger = false, onConfirm }) {
    $("confirm-title").textContent = title || t("confirm.title");
    $("confirm-text").textContent = text || "";
    const okBtn = $("btn-confirm-ok");
    const lbl = okBtn.querySelector(".btn-lbl");
    if (lbl) lbl.textContent = confirmLabel || t("confirm.proceed");
    else okBtn.textContent = confirmLabel || t("confirm.proceed");
    const ico = okBtn.querySelector(".ico");
    if (ico) {
      ico.textContent = "";
      ico.appendChild(iconSvg(danger ? "trash" : "check", 15));
    }
    okBtn.className = danger ? "danger" : "primary";
    state.confirmCb = onConfirm;
    $("modal-confirm").classList.remove("hidden");
  }

  $("btn-confirm-ok").addEventListener("click", async () => {
    const cb = state.confirmCb;
    state.confirmCb = null;
    closeModal("modal-confirm");
    if (typeof cb === "function") await cb();
  });

  function devQuery(prefix = "?") {
    return prefix + "device=" + encodeURIComponent(state.deviceId || "default");
  }

  function renderDevicesBar() {
    const bar = $("device-bar");
    if (!bar) return;
    bar.textContent = "";

    const lbl = document.createElement("span");
    lbl.className = "device-bar-label";
    lbl.textContent = t("dev.label") + ":";
    bar.appendChild(lbl);

    for (const dev of state.devices) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "device-pill" + (dev.id === state.deviceId ? " active" : "");
      if (dev.active_transfer) {
        const dot = document.createElement("span");
        dot.className = "dev-dot";
        btn.appendChild(dot);
      }
      const nm = document.createElement("span");
      nm.textContent = dev.name;
      btn.appendChild(nm);

      const meta = document.createElement("span");
      meta.className = "dev-meta";
      meta.textContent = `${dev.selected_files || 0} · ${fmtBytes(dev.selected_bytes || 0)}`;
      btn.appendChild(meta);

      btn.addEventListener("click", () => switchDevice(dev.id));
      bar.appendChild(btn);
    }

    const addBtn = document.createElement("button");
    addBtn.type = "button";
    addBtn.className = "sm";
    addBtn.append(iconSvg("plus", 14), document.createTextNode(t("dev.add")));
    addBtn.addEventListener("click", openAddDeviceModal);
    bar.appendChild(addBtn);
  }

  async function refreshDevices() {
    try {
      const res = await apiJson("/api/ui/devices");
      state.devices = res.devices || [];
      if (!state.devices.some((d) => d.id === state.deviceId)) {
        state.deviceId = res.default_device_id || (state.devices[0] && state.devices[0].id) || "default";
        localStorage.setItem(DEVICE_KEY, state.deviceId);
      }
      renderDevicesBar();
    } catch (_) {}
  }

  async function switchDevice(deviceId) {
    if (!deviceId || deviceId === state.deviceId) return;
    state.deviceId = deviceId;
    localStorage.setItem(DEVICE_KEY, deviceId);
    showStatus("");
    await loadBrowse(state.cwd);
  }

  function renderSyncPill(tx) {
    const pill = $("hdr-sync-pill");
    const txt = $("hdr-sync-text");
    if (!pill || !txt) return;
    const dot = pill.querySelector(".sync-dot");
    if (dot) dot.classList.remove("pulsing");

    const status = (tx && tx.status) || "idle";
    if (tx && tx.active) {
      pill.className = "pill accent";
      if (dot) dot.classList.add("pulsing");
      txt.textContent = t("hdr.syncActive", { pct: Math.round(tx.pct || 0) });
      pill.title = tx.active_file || tx.label || "";
    } else if (status === "completed") {
      pill.className = "pill ok";
      txt.textContent = t("hdr.syncDone");
      const ts = tx.last_completed_at || tx.last_activity_at;
      pill.title = ts ? t("hdr.lastSynced", { date: new Date(ts * 1000).toLocaleString() }) : "";
    } else if (status === "error") {
      pill.className = "pill err";
      txt.textContent = t("hdr.syncError");
      pill.title = tx.label || "";
    } else if (status === "paused" || status === "in_progress") {
      pill.className = "pill warn";
      txt.textContent = t("hdr.syncPaused", { done: tx.done_files || 0, total: tx.total_files || 0 });
      pill.title = tx.label || "";
    } else {
      pill.className = "pill slate";
      txt.textContent = t("hdr.syncIdle");
      const ts = tx && (tx.last_completed_at || tx.last_activity_at);
      pill.title = ts ? t("hdr.lastSynced", { date: new Date(ts * 1000).toLocaleString() }) : "";
    }
  }

  function renderOverview(ov) {
    state.overview = ov;
    if (ov.device_id) {
      state.deviceId = ov.device_id;
      localStorage.setItem(DEVICE_KEY, ov.device_id);
    }
    $("hdr-title").textContent = ov.library_name || "LibrarySync";
    $("hdr-device").textContent = ov.device_name || "E-Reader";
    $("hdr-version").textContent = "v" + (ov.version || "1.4.0");
    $("sidecar-badge").textContent = String(ov.sidecars_count || 0);

    const usable = ov.usable_bytes || ov.max_bytes || 1;
    const selB = ov.selected_bytes || 0;
    const pct = Math.min(100, (selB / usable) * 100);
    $("quota-summary").textContent = t("quota.summary", {
      sel: fmtBytes(selB),
      files: ov.selected_files,
      usable: fmtBytes(usable),
      total: ov.total_library_files,
    });
    $("quota-reserve").textContent = t("quota.reserve", {
      max: fmtBytes(ov.max_bytes),
      res: fmtBytes(ov.reserve_bytes),
    });
    const fill = $("quota-fill");
    fill.style.width = pct.toFixed(1) + "%";
    fill.className = "fill" + (ov.over_max ? " err" : ov.over_usable || pct > 85 ? " warn" : "");

    const warnEl = $("quota-warning");
    if (ov.over_max) {
      warnEl.textContent = t("quota.overMax");
      warnEl.className = "msg err";
      warnEl.classList.remove("hidden");
    } else if (ov.over_usable) {
      warnEl.textContent = t("quota.overUsable");
      warnEl.className = "msg warn";
      warnEl.classList.remove("hidden");
    } else {
      warnEl.classList.add("hidden");
    }

    const tx = ov.transfer || {};
    renderSyncPill(tx);
    const banner = $("transfer-banner");
    if (tx.active || tx.status === "in_progress") {
      banner.classList.remove("hidden");
      $("tx-label").textContent = tx.label || t("tx.active");
      $("tx-file").textContent = tx.active_file || (tx.active_files && tx.active_files[0]) || "";
      const parts = [t("tx.files", { done: tx.done_files || 0, total: tx.total_files || 0 }), `${tx.pct || 0}%`];
      if (tx.speed_str) parts.push(tx.speed_str);
      if (tx.eta_str) parts.push(t("tx.eta", { eta: tx.eta_str }));
      $("tx-stats").textContent = parts.join(" · ");
      $("tx-fill").style.width = Math.min(100, tx.pct || 0) + "%";
    } else {
      banner.classList.add("hidden");
    }
  }

  function renderBreadcrumbs() {
    const upBtn = $("btn-up");
    if (upBtn) {
      upBtn.disabled = !state.cwd;
    }
    const scopeTag = $("search-scope-tag");
    if (scopeTag) {
      scopeTag.textContent = state.cwd
        ? t("search.scopeFolder", { folder: state.cwd.split("/").pop() })
        : t("search.scopeRoot");
    }
    const selAllBtn = $("btn-select-all");
    const clrAllBtn = $("btn-clear-all");
    if (selAllBtn) {
      const span = selAllBtn.querySelector("[data-i18n]");
      if (span) span.textContent = state.cwd ? t("toolbar.selectFolder") : t("toolbar.selectAll");
    }
    if (clrAllBtn) {
      const span = clrAllBtn.querySelector("[data-i18n]");
      if (span) span.textContent = state.cwd ? t("toolbar.clearFolder") : t("toolbar.clearAll");
    }

    const el = $("breadcrumbs");
    el.textContent = "";
    state.breadcrumbs.forEach((b, idx) => {
      if (idx > 0) {
        const sep = document.createElement("span");
        sep.className = "crumb-sep";
        sep.textContent = "/";
        el.appendChild(sep);
      }
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "crumb" + (idx === state.breadcrumbs.length - 1 ? " current" : "");
      btn.textContent = b.name;
      if (idx < state.breadcrumbs.length - 1) {
        btn.addEventListener("click", () => loadBrowse(b.path));
      }
      el.appendChild(btn);
    });
  }

  function filteredItems() {
    const fmt = state.format;
    const source = currentSourceItems();
    const list = source.filter((it) => {
      if (state.scope === "selected" && (it.is_device_backup || it.sync_state === "unselected")) return false;
      if (state.scope === "unselected" && (it.is_device_backup || it.sync_state !== "unselected")) return false;
      if (state.scope === "folders" && !it.is_dir) return false;
      if (fmt) {
        if (it.is_dir) return false;
        if (fmt === "comic" && it.ext !== "cbz" && it.ext !== "cbr") return false;
        else if (fmt === "notebook" && !it.is_notebook && it.ext !== "scribe" && it.ext !== "xopp") return false;
        else if (fmt === "image" && !["png", "jpg", "jpeg", "webp"].includes(it.ext)) return false;
        else if (fmt !== "comic" && fmt !== "image" && fmt !== "notebook" && it.ext !== fmt) return false;
      }
      return true;
    });
    const mode = state.sort || "name";
    list.sort((a, b) => {
      if (mode === "size_desc") return (b.bytes || 0) - (a.bytes || 0) || collator.compare(a.name, b.name);
      if (mode === "files_desc") return (b.files || 0) - (a.files || 0) || collator.compare(a.name, b.name);
      if (mode === "mtime_desc") return (b.mtime || 0) - (a.mtime || 0) || collator.compare(a.name, b.name);
      if (a.is_dir !== b.is_dir) return a.is_dir ? -1 : 1;
      return collator.compare(a.name, b.name);
    });
    return list;
  }

  function makeToggle(item) {
    if (item.is_device_backup) {
      const badge = document.createElement("span");
      badge.className = "backup-badge";
      badge.textContent = t("zone.backupBadge");
      badge.title = t("zone.backupHint");
      return badge;
    }
    const label = document.createElement("label");
    label.className = "switch" + (item.sync_state === "partial" ? " partial" : "");
    label.title = item.sync_state === "selected" ? t("toggle.synced") : item.sync_state === "partial" ? t("toggle.partial") : t("toggle.archive");
    const chk = document.createElement("input");
    chk.type = "checkbox";
    chk.checked = item.sync_state === "selected";
    chk.addEventListener("change", () => sendSelection({
      action: "toggle",
      path: item.path,
      selected: chk.checked,
    }));
    const slider = document.createElement("span");
    slider.className = "slider";
    label.append(chk, slider);
    return label;
  }

  function coverVersion(itemOrPath) {
    if (typeof itemOrPath === "string") {
      return state.coverBust[itemOrPath] || "";
    }
    const bust = state.coverBust[itemOrPath.path];
    const sig = itemOrPath.cover_v || "";
    return bust ? `${sig}_${bust}` : sig;
  }

  function coverUrl(itemOrPath) {
    const relPath = typeof itemOrPath === "string" ? itemOrPath : itemOrPath.path;
    const v = coverVersion(itemOrPath);
    return "/api/ui/cover?path=" + encodeURIComponent(relPath) + (v ? "&v=" + encodeURIComponent(v) : "");
  }

  function bumpCoverBust(relPath) {
    const now = Date.now();
    let cur = relPath;
    while (cur) {
      state.coverBust[cur] = now;
      clearCoverCache(cur);
      if (!cur.includes("/")) break;
      cur = cur.slice(0, cur.lastIndexOf("/"));
    }
  }

  const coverLoadMap = new WeakMap();
  const coverObserver = typeof IntersectionObserver !== "undefined"
    ? new IntersectionObserver((entries, obs) => {
        for (const ent of entries) {
          if (ent.isIntersecting || ent.intersectionRatio > 0) {
            const fn = coverLoadMap.get(ent.target);
            obs.unobserve(ent.target);
            coverLoadMap.delete(ent.target);
            if (fn) fn();
          }
        }
      }, { rootMargin: "240px" })
    : null;

  let coverQueue = [];
  let activeCoverFetches = 0;
  let coverQueueGen = 0;
  const MAX_CONCURRENT_COVERS = 4;

  function abortPendingCovers() {
    coverQueue.length = 0;
    coverQueueGen++;
    activeCoverFetches = 0;
    if (coverObserver) {
      try { coverObserver.disconnect(); } catch (_) {}
    }
    if (state.coverAbortCtrl) {
      try { state.coverAbortCtrl.abort(); } catch (_) {}
    }
    state.coverAbortCtrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    for (const [k, v] of Array.from(state.coverCache.entries())) {
      if (v && !v.url) state.coverCache.delete(k);
    }
  }

  function pumpCoverQueue() {
    while (activeCoverFetches < MAX_CONCURRENT_COVERS && coverQueue.length > 0) {
      const job = coverQueue.shift();
      if (!job || !job.imgEl.isConnected || job.gen !== coverQueueGen) continue;
      const cacheKey = job.cacheKey;
      const cached = state.coverCache.get(cacheKey);
      if (cached && cached.url) {
        job.imgEl.src = cached.url;
        continue;
      }
      activeCoverFetches++;
      const url = coverUrl(job.itemOrPath);
      const fetchOpts = url.includes("&v=") ? { cache: "force-cache" } : {};
      if (state.coverAbortCtrl) fetchOpts.signal = state.coverAbortCtrl.signal;
      let prom = cached && cached.promise;
      if (!prom) {
        prom = apiFetch(url, fetchOpts)
          .then((res) => {
            if (!res.ok) throw new Error("HTTP " + res.status);
            return res.blob();
          })
          .then((blob) => {
            const objUrl = URL.createObjectURL(blob);
            state.coverCache.set(cacheKey, { url: objUrl, promise: null });
            return objUrl;
          })
          .catch((err) => {
            const cur = state.coverCache.get(cacheKey);
            if (cur && !cur.url) state.coverCache.delete(cacheKey);
            throw err;
          });
        state.coverCache.set(cacheKey, { url: null, promise: prom });
      }
      prom
        .then((u) => {
          if (job.imgEl.isConnected && job.gen === coverQueueGen) job.imgEl.src = u;
        })
        .catch(() => {})
        .finally(() => {
          if (job.gen === coverQueueGen) {
            activeCoverFetches = Math.max(0, activeCoverFetches - 1);
            pumpCoverQueue();
          }
        });
    }
  }

  function fetchCoverNow(imgEl, itemOrPath, cacheKey) {
    const cached = state.coverCache.get(cacheKey);
    if (cached && cached.url) {
      if (imgEl.isConnected) imgEl.src = cached.url;
      return;
    }
    coverQueue.push({ imgEl, itemOrPath, cacheKey, gen: coverQueueGen });
    pumpCoverQueue();
  }

  function attachCover(imgEl, itemOrPath) {
    const relPath = typeof itemOrPath === "string" ? itemOrPath : itemOrPath.path;
    const ver = coverVersion(itemOrPath);
    const cacheKey = `${relPath}@${ver}`;
    const cached = state.coverCache.get(cacheKey);
    if (cached && cached.url) {
      imgEl.src = cached.url;
      return;
    }
    if (coverObserver) {
      coverLoadMap.set(imgEl, () => fetchCoverNow(imgEl, itemOrPath, cacheKey));
      coverObserver.observe(imgEl);
    } else {
      fetchCoverNow(imgEl, itemOrPath, cacheKey);
    }
  }

  function formatTagClass(item) {
    if (item.is_dir) return "fmt-tag fmt-dir";
    const ext = (item.ext || "").toLowerCase();
    if (item.is_notebook || ext === "scribe" || ext === "xopp") return "fmt-tag fmt-notebook";
    if (ext === "pdf") return "fmt-tag fmt-pdf";
    if (ext === "epub") return "fmt-tag fmt-epub";
    if (ext === "cbz" || ext === "cbr") return "fmt-tag fmt-comic";
    if (["png", "jpg", "jpeg", "webp"].includes(ext)) return "fmt-tag fmt-img";
    return "fmt-tag";
  }

  function closeCardMenu() {
    if (state.openMenuEl) {
      state.openMenuEl.remove();
      state.openMenuEl = null;
    }
  }

  document.addEventListener("click", (e) => {
    if (state.openMenuEl && !e.target.closest(".card-menu") && !e.target.closest(".btn-more-menu")) {
      closeCardMenu();
    }
  });

  function openCardMenu(anchorEl, item) {
    const wasSame = state.openMenuEl && state.openMenuEl.dataset.path === item.path;
    closeCardMenu();
    if (wasSame) return;

    const menu = document.createElement("div");
    menu.className = "card-menu";
    menu.dataset.path = item.path;

    const addItem = (icon, label, fn, isDanger = false) => {
      const btn = document.createElement("button");
      btn.type = "button";
      if (isDanger) btn.className = "danger-item";
      btn.append(iconSvg(icon, 13), document.createTextNode(label));
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        closeCardMenu();
        fn();
      });
      menu.appendChild(btn);
    };

    if (item.is_dir) {
      addItem("folder", t("common.open"), () => loadBrowse(item.path));
      addItem("image", t("cover.title"), () => openCoverModal(item));
    } else {
      if (item.previewable) addItem("book", t("common.read"), () => reader.open(item));
      addItem("download", t("common.download"), () => downloadBook(item.path, item.name));
      if (item.is_notebook || isNotebookFile(item.name)) {
        addItem("download", t("nb.exportAs"), () => openNotebookExportModal(item.path, item.name));
      }
    }
    if (state.overview && state.overview.gokapi_enabled) {
      addItem("share", t("share.menu"), () => openShareModal([item.path]));
    }
    addItem("move", t("common.move"), () => openMoveModal(item));
    addItem("edit", t("menu.rename"), () => openRenameModal(item));
    addItem("trash", t("menu.delete"), () => promptDeleteItem(item), true);

    anchorEl.parentElement.appendChild(menu);
    state.openMenuEl = menu;
  }

  function makeDragGrip(hostEl, item) {
    const grip = document.createElement("button");
    grip.type = "button";
    grip.className = "drag-grip xs";
    grip.title = t("zone.divider", { device: (state.overview && state.overview.device_name) || "E-Reader" });
    grip.draggable = true;
    grip.appendChild(iconSvg("grip", 13));
    const zoneName = item.sync_state === "unselected" ? "archive" : "synced";
    grip.addEventListener("dragstart", (e) => {
      closeCardMenu();
      state.dragItem = { path: item.path, zone: zoneName };
      hostEl.classList.add("dragging");
      if (e.dataTransfer) {
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", JSON.stringify(state.dragItem));
        if (e.dataTransfer.setDragImage) e.dataTransfer.setDragImage(hostEl, 28, 28);
      }
    });
    grip.addEventListener("dragend", () => {
      hostEl.classList.remove("dragging");
      state.dragItem = null;
      document.querySelectorAll(".sync-zone.drag-over").forEach((z) => z.classList.remove("drag-over"));
    });
    return grip;
  }

  function bindDropZone(zoneEl, targetZone) {
    let dragDepth = 0;
    zoneEl.addEventListener("dragenter", (e) => {
      e.preventDefault();
      dragDepth++;
      zoneEl.classList.add("drag-over");
    });
    zoneEl.addEventListener("dragover", (e) => {
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = "move";
      zoneEl.classList.add("drag-over");
    });
    zoneEl.addEventListener("dragleave", () => {
      dragDepth = Math.max(0, dragDepth - 1);
      if (dragDepth === 0) zoneEl.classList.remove("drag-over");
    });
    zoneEl.addEventListener("drop", (e) => {
      e.preventDefault();
      dragDepth = 0;
      zoneEl.classList.remove("drag-over");
      let payload = state.dragItem;
      if (!payload && e.dataTransfer) {
        try { payload = JSON.parse(e.dataTransfer.getData("text/plain") || "null"); } catch (_) {}
      }
      if (!payload || !payload.path) return;
      if (payload.zone === targetZone) return;
      sendSelection({
        action: "toggle",
        path: payload.path,
        selected: targetZone === "synced",
      });
    });
  }

  function renderItemCollection(items) {
    if (state.view === "grid") {
      const grid = document.createElement("div");
      grid.className = "grid";
      for (const item of items) {
        const card = document.createElement("div");
        const isSel = state.selectedPaths.has(item.path);
        card.setAttribute("data-item-path", item.path);
        card.className = "book-card"
          + (item.is_dir ? " is-dir" : "")
          + (!item.is_device_backup && item.sync_state === "selected" ? " selected" : "")
          + (!item.is_device_backup && item.sync_state === "partial" ? " partial" : "")
          + (isSel ? " multi-selected" : "");

        const chkBtn = document.createElement("button");
        chkBtn.type = "button";
        chkBtn.className = "item-check" + (isSel ? " checked" : "");
        chkBtn.appendChild(iconSvg("check", 13));
        chkBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          toggleItemSelection(item.path, e.shiftKey);
        });
        card.appendChild(chkBtn);

        const coverWrap = document.createElement("div");
        coverWrap.className = "cover-wrap";
        const img = document.createElement("img");
        img.alt = item.name;
        img.loading = "lazy";
        img.draggable = false;
        attachCover(img, item);
        coverWrap.appendChild(img);

        const tag = document.createElement("span");
        tag.className = formatTagClass(item);
        if (item.is_dir) {
          tag.append(iconSvg("folder", 11), document.createTextNode(String(item.files || 0)));
        } else {
          tag.textContent = item.ext;
        }
        coverWrap.appendChild(tag);

        if (item.is_dir && item.has_custom_cover) {
          const cBadge = document.createElement("span");
          cBadge.className = "custom-cover-badge";
          cBadge.title = t("cover.title");
          cBadge.appendChild(iconSvg("image", 11));
          coverWrap.appendChild(cBadge);
        }

        const quick = document.createElement("div");
        quick.className = "cover-quick";
        if (item.is_dir) {
          const qc = document.createElement("button");
          qc.type = "button";
          qc.title = t("cover.title");
          qc.append(iconSvg("image", 11), document.createTextNode(t("btn.cover")));
          qc.addEventListener("click", (e) => { e.stopPropagation(); openCoverModal(item); });
          quick.appendChild(qc);
        } else if (item.previewable) {
          const qr = document.createElement("button");
          qr.type = "button";
          qr.append(iconSvg("book", 11), document.createTextNode(t("common.read")));
          qr.addEventListener("click", (e) => { e.stopPropagation(); reader.open(item); });
          quick.appendChild(qr);
        }
        if (quick.childElementCount) coverWrap.appendChild(quick);

        const openTarget = (e) => {
          if (state.suppressClick) return;
          if (e && (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey)) {
            toggleItemSelection(item.path, e.shiftKey);
            return;
          }
          if (item.is_dir) loadBrowse(item.path);
          else reader.open(item);
        };
        coverWrap.addEventListener("click", openTarget);

        const body = document.createElement("div");
        body.className = "card-body";

        const title = document.createElement("div");
        title.className = "book-title";
        title.textContent = item.name;
        title.title = item.path;
        title.addEventListener("click", openTarget);

        const meta = document.createElement("div");
        meta.className = "card-meta";
        const metaTxt = document.createElement("span");
        metaTxt.className = "card-meta-txt";
        const baseMeta = item.is_dir
          ? t("card.filesMeta", { count: item.files, size: fmtBytes(item.bytes) })
          : fmtBytes(item.bytes);
        metaTxt.textContent = (state.searchQuery && item.parent_dir) ? `${item.parent_dir} · ${baseMeta}` : baseMeta;
        if (state.searchQuery && item.parent_dir) metaTxt.title = "/" + item.parent_dir;
        meta.appendChild(metaTxt);
        if (item.is_dir && !item.is_device_backup && item.sync_state === "partial" && item.files > 0) {
          const pPill = document.createElement("span");
          pPill.className = "partial-pill";
          pPill.textContent = t("card.partialMeta", { sel: item.selected_files, total: item.files });
          meta.appendChild(pPill);
        }

        const actions = document.createElement("div");
        actions.className = "card-actions";
        actions.appendChild(makeToggle(item));

        const btns = document.createElement("div");
        btns.className = "card-actions-right";
        if (!item.is_device_backup && state.scope !== "selected" && state.scope !== "unselected") {
          btns.appendChild(makeDragGrip(card, item));
        }
        const mBtn = document.createElement("button");
        mBtn.type = "button";
        mBtn.className = "xs icon-btn";
        mBtn.title = t("card.moveTitle");
        mBtn.setAttribute("aria-label", t("common.move"));
        mBtn.appendChild(iconSvg("move", 13));
        mBtn.addEventListener("click", () => openMoveModal(item));
        btns.appendChild(mBtn);

        const moreBtn = document.createElement("button");
        moreBtn.type = "button";
        moreBtn.className = "xs icon-btn btn-more-menu";
        moreBtn.title = t("card.more");
        moreBtn.setAttribute("aria-label", t("card.more"));
        moreBtn.appendChild(iconSvg("more", 13));
        moreBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          openCardMenu(moreBtn, item);
        });
        btns.appendChild(moreBtn);

        actions.appendChild(btns);
        body.append(title, meta, actions);
        card.append(coverWrap, body);
        grid.appendChild(card);
      }
      return grid;
    }

    const table = document.createElement("table");
    const thead = document.createElement("thead");
    const hr = document.createElement("tr");
    [
      { text: "", w: "30px" },
      { text: "", w: "44px" },
      { text: t("list.title") },
      { text: t("list.sync") },
      { text: t("list.type"), cls: "hide-sm" },
      { text: t("list.size"), cls: "hide-sm" },
      { text: t("list.actions"), align: "right" },
    ].forEach((c) => {
      const th = document.createElement("th");
      if (c.w) th.style.width = c.w;
      if (c.cls) th.className = c.cls;
      if (c.align) th.style.textAlign = c.align;
      th.textContent = c.text;
      hr.appendChild(th);
    });
    thead.appendChild(hr);
    table.appendChild(thead);

    const tbody = document.createElement("tbody");
    for (const item of items) {
      const tr = document.createElement("tr");
      const isSel = state.selectedPaths.has(item.path);
      tr.setAttribute("data-item-path", item.path);
      if (isSel) tr.classList.add("multi-selected");

      const tdChk = document.createElement("td");
      const chkBtn = document.createElement("button");
      chkBtn.type = "button";
      chkBtn.className = "item-check item-check-inline" + (isSel ? " checked" : "");
      chkBtn.appendChild(iconSvg("check", 12));
      chkBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleItemSelection(item.path, e.shiftKey);
      });
      tdChk.appendChild(chkBtn);

      const tdCov = document.createElement("td");
      const img = document.createElement("img");
      img.className = "thumb-sm";
      img.alt = "";
      img.draggable = false;
      attachCover(img, item);
      tdCov.appendChild(img);

      const tdName = document.createElement("td");
      const link = document.createElement("button");
      link.type = "button";
      link.className = "crumb";
      link.style.textAlign = "left";
      link.textContent = (item.is_dir ? t("list.folderPrefix") : "") + item.name;
      link.addEventListener("click", (e) => {
        if (state.suppressClick) return;
        if (e.ctrlKey || e.metaKey || e.shiftKey) {
          toggleItemSelection(item.path, e.shiftKey);
          return;
        }
        if (item.is_dir) loadBrowse(item.path);
        else reader.open(item);
      });
      tdName.appendChild(link);
      if (state.searchQuery && item.parent_dir) {
        const sub = document.createElement("div");
        sub.className = "muted mono";
        sub.style.fontSize = ".72rem";
        sub.style.paddingLeft = "8px";
        sub.textContent = "/" + item.parent_dir;
        tdName.appendChild(sub);
      }

      const tdSync = document.createElement("td");
      tdSync.appendChild(makeToggle(item));

      const tdType = document.createElement("td");
      tdType.className = "hide-sm mono";
      tdType.textContent = item.is_dir
        ? (!item.is_device_backup && item.sync_state === "partial" ? `${item.selected_files}/${item.files}` : t("list.booksCount", { count: item.files }))
        : item.ext.toUpperCase();

      const tdSize = document.createElement("td");
      tdSize.className = "hide-sm mono";
      tdSize.textContent = fmtBytes(item.bytes);

      const tdAct = document.createElement("td");
      tdAct.style.textAlign = "right";
      const actRow = document.createElement("div");
      actRow.className = "row";
      actRow.style.justifyContent = "flex-end";
      actRow.style.gap = "5px";
      if (!item.is_device_backup) actRow.appendChild(makeDragGrip(tr, item));
      if (!item.is_dir) {
        if (item.previewable) {
          const pBtn = document.createElement("button");
          pBtn.type = "button";
          pBtn.className = "sm";
          pBtn.append(iconSvg("book", 14), document.createTextNode(t("common.read")));
          pBtn.addEventListener("click", () => reader.open(item));
          actRow.appendChild(pBtn);
        }
        const dBtn = document.createElement("button");
        dBtn.type = "button";
        dBtn.className = "sm";
        dBtn.append(iconSvg("download", 14), document.createTextNode(t("common.download")));
        dBtn.addEventListener("click", () => downloadBook(item.path, item.name));
        actRow.appendChild(dBtn);
      } else {
        const oBtn = document.createElement("button");
        oBtn.type = "button";
        oBtn.className = "sm";
        oBtn.append(iconSvg("folder", 14), document.createTextNode(t("common.open")));
        oBtn.addEventListener("click", () => loadBrowse(item.path));
        actRow.appendChild(oBtn);

        const cBtn = document.createElement("button");
        cBtn.type = "button";
        cBtn.className = "sm";
        cBtn.append(iconSvg("image", 14), document.createTextNode(t("btn.cover")));
        cBtn.addEventListener("click", () => openCoverModal(item));
        actRow.appendChild(cBtn);
      }
      if (state.overview && state.overview.gokapi_enabled) {
        const sBtn = document.createElement("button");
        sBtn.type = "button";
        sBtn.className = "sm icon-btn";
        sBtn.title = t("share.menu");
        sBtn.appendChild(iconSvg("share", 14));
        sBtn.addEventListener("click", () => openShareModal([item.path]));
        actRow.appendChild(sBtn);
      }
      const mBtn = document.createElement("button");
      mBtn.type = "button";
      mBtn.className = "sm";
      mBtn.append(iconSvg("move", 14), document.createTextNode(t("common.move")));
      mBtn.addEventListener("click", () => openMoveModal(item));
      actRow.appendChild(mBtn);

      const rBtn = document.createElement("button");
      rBtn.type = "button";
      rBtn.className = "sm icon-btn";
      rBtn.title = t("menu.rename");
      rBtn.appendChild(iconSvg("edit", 14));
      rBtn.addEventListener("click", () => openRenameModal(item));
      actRow.appendChild(rBtn);

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "sm icon-btn danger";
      delBtn.title = t("menu.delete");
      delBtn.appendChild(iconSvg("trash", 14));
      delBtn.addEventListener("click", () => promptDeleteItem(item));
      actRow.appendChild(delBtn);

      tdAct.appendChild(actRow);

      tr.append(tdChk, tdCov, tdName, tdSync, tdType, tdSize, tdAct);
      tbody.appendChild(tr);
    }
    table.appendChild(tbody);
    return table;
  }

  function renderItems() {
    closeCardMenu();
    const container = $("browser-container");
    container.textContent = "";
    const items = filteredItems();

    // Prune stale selections that no longer exist in current items
    const validSet = new Set(currentSourceItems().map((it) => it.path));
    for (const p of Array.from(state.selectedPaths)) {
      if (!validSet.has(p)) state.selectedPaths.delete(p);
    }

    if (state.searchQuery && state.searchTruncated) {
      const strip = document.createElement("div");
      strip.className = "info-strip";
      const txt = document.createElement("span");
      txt.textContent = t("search.truncated", { count: state.searchItems.length });
      strip.appendChild(txt);
      container.appendChild(strip);
    }

    if (state.searchQuery && !items.length) {
      const p = document.createElement("p");
      p.className = "muted";
      p.style.padding = "24px 4px";
      p.textContent = t("search.empty", { query: state.searchQuery });
      container.appendChild(p);
      syncSelectionDom();
      return;
    }

    // If inside Quaderni Kindle (device backup folder), show clean single backup view without Sync/Archive split
    if (state.cwd === "Quaderni Kindle" || state.cwd.startsWith("Quaderni Kindle/")) {
      const strip = document.createElement("div");
      strip.className = "info-strip";
      const txt = document.createElement("span");
      txt.textContent = t("zone.backupBanner");
      const fmtBox = document.createElement("div");
      fmtBox.className = "nb-fmt-inline";
      const fmtLbl = document.createElement("label");
      fmtLbl.htmlFor = "nb-fmt-quick";
      fmtLbl.textContent = t("nb.defaultLabel");
      const fmtSel = document.createElement("select");
      fmtSel.id = "nb-fmt-quick";
      fmtSel.className = "sm";
      [
        ["ask", t("nb.ask")],
        ["pdf", t("nb.pdf")],
        ["xopp", t("nb.xopp")],
        ["png_zip", t("nb.pngZip")],
      ].forEach(([val, lbl]) => {
        const opt = document.createElement("option");
        opt.value = val;
        opt.textContent = lbl;
        fmtSel.appendChild(opt);
      });
      fmtSel.value = (state.overview && state.overview.notebook_export_format) || "ask";
      fmtSel.addEventListener("change", async () => {
        await saveNotebookDefaultFormat(fmtSel.value);
        showStatus(t("settings.saved"), "ok");
      });
      fmtBox.append(fmtLbl, fmtSel);
      strip.append(txt, fmtBox);
      container.appendChild(strip);
      syncCustomSelect(fmtSel);
      if (!items.length) {
        const p = document.createElement("p");
        p.className = "muted";
        p.style.padding = "24px 4px";
        p.textContent = t("zone.noMatches");
        container.appendChild(p);
      } else {
        container.appendChild(renderItemCollection(items));
      }
      syncSelectionDom();
      return;
    }

    if (state.scope === "selected" || state.scope === "unselected") {
      if (!items.length) {
        const p = document.createElement("p");
        p.className = "muted";
        p.style.padding = "24px 4px";
        p.textContent = t("zone.noMatches");
        container.appendChild(p);
        syncSelectionDom();
        return;
      }
      container.appendChild(renderItemCollection(items));
      syncSelectionDom();
      return;
    }

    const devName = (state.overview && state.overview.device_name) || "E-Reader";

    if (localStorage.getItem(HINT_KEY) !== "1") {
      const strip = document.createElement("div");
      strip.className = "info-strip";
      const txt = document.createElement("span");
      txt.textContent = t("zone.hintBanner", { device: devName });
      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.className = "xs";
      closeBtn.textContent = t("common.dismiss");
      closeBtn.addEventListener("click", () => {
        localStorage.setItem(HINT_KEY, "1");
        strip.remove();
      });
      strip.append(txt, closeBtn);
      container.appendChild(strip);
    }

    const syncedItems = items.filter((it) => !it.is_device_backup && (it.sync_state === "selected" || it.sync_state === "partial"));
    const archiveItems = items.filter((it) => !it.is_device_backup && it.sync_state === "unselected");
    const backupItems = items.filter((it) => it.is_device_backup);
    const syncedBytes = syncedItems.reduce((acc, it) => acc + (it.selected_bytes != null ? it.selected_bytes : it.bytes || 0), 0);
    const archiveBytes = archiveItems.reduce((acc, it) => acc + (it.bytes || 0), 0);
    const backupBytes = backupItems.reduce((acc, it) => acc + (it.bytes || 0), 0);

    // Zone 1: Above the line (On E-Reader)
    const zone1 = document.createElement("section");
    zone1.className = "sync-zone zone-synced" + (syncedItems.length ? "" : " is-empty");
    bindDropZone(zone1, "synced");

    const z1Head = document.createElement("div");
    z1Head.className = "zone-head";
    const z1Left = document.createElement("div");
    z1Left.className = "row";
    const z1Badge = document.createElement("span");
    z1Badge.className = "pill ok";
    z1Badge.textContent = t("zone.syncedTitle", { device: devName });
    const z1Count = document.createElement("span");
    z1Count.className = "mono muted";
    z1Count.textContent = t("zone.itemCount", { count: syncedItems.length, size: fmtBytes(syncedBytes) });
    z1Left.append(z1Badge, z1Count);
    const z1Hint = document.createElement("span");
    z1Hint.className = "zone-hint";
    z1Hint.textContent = t("zone.syncedHint", { device: devName });
    z1Head.append(z1Left, z1Hint);
    zone1.appendChild(z1Head);

    if (syncedItems.length) {
      zone1.appendChild(renderItemCollection(syncedItems));
    } else {
      const empty1 = document.createElement("div");
      empty1.className = "zone-empty";
      empty1.textContent = t("zone.syncedEmpty");
      zone1.appendChild(empty1);
    }
    container.appendChild(zone1);

    // Horizontal Sync Divider
    const divider = document.createElement("div");
    divider.className = "sync-divider";
    const divLabel = document.createElement("span");
    divLabel.textContent = t("zone.divider", { device: devName });
    divider.appendChild(divLabel);
    container.appendChild(divider);

    // Zone 2: Below the line (Server Archive Only)
    const zone2 = document.createElement("section");
    zone2.className = "sync-zone zone-archive" + (archiveItems.length ? "" : " is-empty");
    bindDropZone(zone2, "archive");

    const z2Head = document.createElement("div");
    z2Head.className = "zone-head";
    const z2Left = document.createElement("div");
    z2Left.className = "row";
    const z2Badge = document.createElement("span");
    z2Badge.className = "pill slate";
    z2Badge.textContent = t("zone.archiveTitle");
    const z2Count = document.createElement("span");
    z2Count.className = "mono muted";
    z2Count.textContent = t("zone.itemCount", { count: archiveItems.length, size: fmtBytes(archiveBytes) });
    z2Left.append(z2Badge, z2Count);
    const z2Hint = document.createElement("span");
    z2Hint.className = "zone-hint";
    z2Hint.textContent = t("zone.archiveHint", { device: devName });
    z2Head.append(z2Left, z2Hint);
    zone2.appendChild(z2Head);

    if (archiveItems.length) {
      zone2.appendChild(renderItemCollection(archiveItems));
    } else {
      const empty2 = document.createElement("div");
      empty2.className = "zone-empty";
      empty2.textContent = t("zone.archiveEmpty");
      zone2.appendChild(empty2);
    }
    container.appendChild(zone2);

    // Zone 3: Automatic Device Backups (Quaderni Kindle)
    if (backupItems.length) {
      const zone3 = document.createElement("section");
      zone3.className = "sync-zone zone-backup";
      const z3Head = document.createElement("div");
      z3Head.className = "zone-head";
      const z3Left = document.createElement("div");
      z3Left.className = "row";
      const z3Badge = document.createElement("span");
      z3Badge.className = "pill accent";
      z3Badge.textContent = t("zone.backupTitle");
      const z3Count = document.createElement("span");
      z3Count.className = "mono muted";
      z3Count.textContent = t("zone.itemCount", { count: backupItems.length, size: fmtBytes(backupBytes) });
      z3Left.append(z3Badge, z3Count);
      const z3Hint = document.createElement("span");
      z3Hint.className = "zone-hint";
      z3Hint.textContent = t("zone.backupHint");
      z3Head.append(z3Left, z3Hint);
      zone3.appendChild(z3Head);
      zone3.appendChild(renderItemCollection(backupItems));
      container.appendChild(zone3);
    }

    syncSelectionDom();
  }

  // Marquee Rubber-Band Drag Selection
  (function initMarquee() {
    const container = $("browser-container");
    if (!container) return;
    let active = false;
    let boxEl = null;
    let startX = 0;
    let startY = 0;
    let baseSelection = new Set();

    container.addEventListener("mousedown", (e) => {
      if (e.button !== 0) return;
      if (e.target.closest("button, a, input, select, label, .switch, .item-check, .drag-grip, .card-menu, .info-strip")) return;
      startX = e.clientX;
      startY = e.clientY;
      active = false;
      baseSelection = (e.ctrlKey || e.metaKey || e.shiftKey) ? new Set(state.selectedPaths) : new Set();

      const onMove = (ev) => {
        const dx = ev.clientX - startX;
        const dy = ev.clientY - startY;
        if (!active && Math.hypot(dx, dy) < 7) return;
        if (!active) {
          active = true;
          closeCardMenu();
          boxEl = document.createElement("div");
          boxEl.className = "marquee-box";
          document.body.appendChild(boxEl);
        }
        const left = Math.min(startX, ev.clientX);
        const top = Math.min(startY, ev.clientY);
        const right = Math.max(startX, ev.clientX);
        const bottom = Math.max(startY, ev.clientY);
        boxEl.style.left = left + "px";
        boxEl.style.top = top + "px";
        boxEl.style.width = (right - left) + "px";
        boxEl.style.height = (bottom - top) + "px";

        const nextSel = new Set(baseSelection);
        container.querySelectorAll("[data-item-path]").forEach((el) => {
          const r = el.getBoundingClientRect();
          if (r.left < right && r.right > left && r.top < bottom && r.bottom > top) {
            nextSel.add(el.getAttribute("data-item-path"));
          }
        });
        state.selectedPaths = nextSel;
        syncSelectionDom();
      };

      const onUp = () => {
        document.removeEventListener("mousemove", onMove);
        document.removeEventListener("mouseup", onUp);
        if (boxEl) {
          boxEl.remove();
          boxEl = null;
        }
        if (active) {
          state.suppressClick = true;
          setTimeout(() => { state.suppressClick = false; }, 60);
        }
        active = false;
      };

      document.addEventListener("mousemove", onMove);
      document.addEventListener("mouseup", onUp);
    });
  })();

  function clearSearchState() {
    if (state.searchTimer) {
      clearTimeout(state.searchTimer);
      state.searchTimer = null;
    }
    state.searchQuery = "";
    state.searchItems = [];
    state.searchTruncated = false;
    if ($("search-input")) $("search-input").value = "";
    if ($("btn-clear-search")) $("btn-clear-search").classList.add("hidden");
  }

  async function runSearch(query) {
    const q = (query || "").trim();
    if (!q) {
      state.searchQuery = "";
      state.searchItems = [];
      state.searchTruncated = false;
      clearMultiSelection();
      renderItems();
      return;
    }
    try {
      const res = await apiJson(
        "/api/ui/search?q=" + encodeURIComponent(q)
        + "&path=" + encodeURIComponent(state.cwd || "")
        + "&device=" + encodeURIComponent(state.deviceId || "default")
      );
      if ($("search-input").value.trim() !== q) return;
      state.searchQuery = q;
      state.searchItems = res.items || [];
      state.searchTruncated = !!res.truncated;
      clearMultiSelection();
      renderItems();
    } catch (err) {
      showStatus(err.message, "err");
    }
  }

  async function loadBrowse(relPath = state.cwd, opts = {}) {
    const prevCwd = state.cwd;
    const force = !!opts.force;
    const targetPath = relPath || "";
    clearSearchState();
    abortPendingCovers();

    const seq = ++state.browseSeq;
    if (state.browseAbortCtrl) {
      try { state.browseAbortCtrl.abort(); } catch (_) {}
    }
    const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
    state.browseAbortCtrl = ctrl;
    const fetchOpts = ctrl ? { signal: ctrl.signal } : {};

    const cacheKey = `${state.deviceId || "default"}::${targetPath}`;
    const cached = !force ? state.browseCache.get(cacheKey) : null;
    if (cached) {
      if (cached.path !== prevCwd) clearMultiSelection();
      state.cwd = cached.path;
      state.items = cached.items || [];
      state.breadcrumbs = cached.breadcrumbs || [];
      $("auth-view").classList.add("hidden");
      $("app-view").classList.remove("hidden");
      renderOverview(cached.overview);
      renderDevicesBar();
      renderBreadcrumbs();
      renderItems();
    }

    let data;
    try {
      data = await apiJson(
        "/api/ui/browse?path=" + encodeURIComponent(targetPath) + "&device=" + encodeURIComponent(state.deviceId || "default"),
        fetchOpts
      );
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (err.status === 404 && state.deviceId !== "default") {
        state.deviceId = "default";
        localStorage.setItem(DEVICE_KEY, "default");
        data = await apiJson(
          "/api/ui/browse?path=" + encodeURIComponent(targetPath) + "&device=default",
          fetchOpts
        );
      } else {
        if (cached) return;
        throw err;
      }
    }
    if (seq !== state.browseSeq) return;
    const finalKey = `${state.deviceId || "default"}::${data.path || ""}`;
    state.browseCache.set(finalKey, data);

    const unchanged = !!(cached && cached.path === data.path && JSON.stringify(cached.items || []) === JSON.stringify(data.items || []));
    if (data.path !== state.cwd) clearMultiSelection();
    state.cwd = data.path;
    state.items = data.items || [];
    state.breadcrumbs = data.breadcrumbs || [];
    $("auth-view").classList.add("hidden");
    $("app-view").classList.remove("hidden");
    renderOverview(data.overview);
    if (!state.devices.length || opts.refreshDevices) {
      await refreshDevices();
    } else {
      renderDevicesBar();
    }
    if (!unchanged) {
      renderBreadcrumbs();
      renderItems();
    }
    schedulePoll();
  }

  async function refreshCurrentView(opts = {}) {
    invalidateBrowseCache();
    if (state.searchQuery) {
      const ov = await apiJson("/api/ui/overview" + devQuery());
      renderOverview(ov);
      await refreshDevices();
      await runSearch(state.searchQuery);
    } else {
      await loadBrowse(state.cwd, Object.assign({ force: true, refreshDevices: true }, opts));
    }
  }

  async function sendSelection(payload) {
    try {
      showStatus("");
      const bodyPayload = Object.assign({}, payload, { device_id: state.deviceId });
      const ov = await apiJson("/api/ui/select", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(bodyPayload),
      });
      renderOverview(ov);
      if (ov.warning) showStatus(ov.warning, "warn");
      await refreshCurrentView();
    } catch (err) {
      if (err.status === 409 && err.data && err.data.code === "QUOTA_EXCEEDED") {
        state.pendingForcePayload = Object.assign({}, payload, { force: true });
        $("quota-modal-text").textContent = t("quota.body", {
          total: fmtBytes(err.data.total_bytes),
          usable: fmtBytes(err.data.usable_bytes),
          reserve: fmtBytes(err.data.reserve_bytes),
        });
        $("modal-quota").classList.remove("hidden");
        await refreshCurrentView();
      } else {
        showStatus(err.message, "err");
        await refreshCurrentView();
      }
    }
  }

  // Bulk Action Bar Handlers
  $("bulk-clear").addEventListener("click", clearMultiSelection);
  $("bulk-sync").addEventListener("click", () => {
    const paths = Array.from(state.selectedPaths).filter((p) => {
      const it = itemByPath(p);
      return it && !it.is_device_backup;
    });
    if (paths.length) sendSelection({ action: "add", paths });
  });
  $("bulk-archive").addEventListener("click", () => {
    const paths = Array.from(state.selectedPaths).filter((p) => {
      const it = itemByPath(p);
      return it && !it.is_device_backup;
    });
    if (paths.length) sendSelection({ action: "remove", paths });
  });
  $("bulk-move").addEventListener("click", () => {
    const paths = Array.from(state.selectedPaths);
    if (paths.length) openMoveModalBatch(paths);
  });
  $("bulk-share").addEventListener("click", () => {
    const paths = Array.from(state.selectedPaths);
    if (paths.length) openShareModal(paths);
  });
  $("bulk-delete").addEventListener("click", () => {
    const paths = Array.from(state.selectedPaths);
    if (!paths.length) return;
    let totalBytes = 0;
    paths.forEach((p) => { const it = itemByPath(p); if (it) totalBytes += it.bytes || 0; });
    openConfirm({
      title: t("delete.title"),
      text: t("delete.confirmBatch", { count: paths.length, size: fmtBytes(totalBytes) }),
      confirmLabel: t("common.delete"),
      danger: true,
      onConfirm: async () => {
        try {
          await apiJson("/api/ui/delete-batch", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ paths, device_id: state.deviceId }),
          });
          paths.forEach(bumpCoverBust);
          clearMultiSelection();
          showStatus(t("delete.batchDone", { count: paths.length }), "ok");
          await refreshCurrentView();
        } catch (err) {
          showStatus(err.message, "err");
        }
      },
    });
  });

  // Gokapi Share Modal
  function openShareModal(paths) {
    state.sharePaths = Array.from(paths || []);
    if (!state.sharePaths.length) return;
    let totalBytes = 0;
    let needsZip = state.sharePaths.length > 1;
    state.sharePaths.forEach((p) => {
      const it = itemByPath(p);
      if (it) {
        totalBytes += it.bytes || 0;
        if (it.is_dir) needsZip = true;
      }
    });
    $("share-summary").textContent = `${state.sharePaths.length} · ${fmtBytes(totalBytes)}`;
    $("share-items-list").textContent = state.sharePaths.map((p) => "/" + p).join("\n");
    $("share-name-field").classList.toggle("hidden", !needsZip);
    $("share-name").value = "";
    $("share-days").value = "14";
    $("share-downloads").value = "0";
    $("share-password").value = "";
    $("share-msg").classList.add("hidden");
    $("share-result-box").classList.add("hidden");
    $("btn-share-submit").disabled = false;
    $("modal-share").classList.remove("hidden");
  }

  $("share-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = $("share-msg");
    const resBox = $("share-result-box");
    const submitBtn = $("btn-share-submit");
    msg.textContent = t("share.uploading");
    msg.className = "msg";
    msg.classList.remove("hidden");
    resBox.classList.add("hidden");
    submitBtn.disabled = true;
    try {
      const res = await apiJson("/api/ui/share", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          paths: state.sharePaths,
          days: Number($("share-days").value || 14),
          downloads: Number($("share-downloads").value || 0),
          password: $("share-password").value,
          name: $("share-name").value.trim(),
        }),
      });
      msg.classList.add("hidden");
      const link = $("share-result-link");
      link.href = res.url;
      link.textContent = res.url;
      resBox.classList.remove("hidden");
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "msg err";
      msg.classList.remove("hidden");
    } finally {
      submitBtn.disabled = false;
    }
  });

  $("btn-copy-share").addEventListener("click", async () => {
    const href = $("share-result-link").href;
    if (!href) return;
    await navigator.clipboard.writeText(href);
    const msg = $("share-msg");
    msg.textContent = t("common.copied");
    msg.className = "msg ok";
    msg.classList.remove("hidden");
  });

  // Add Device Modal
  function presetBrandOf(key, p) {
    if (p && p.brand) return p.brand;
    const k = String(key || "").toLowerCase();
    if (k.startsWith("kindle-")) return "kindle";
    if (k.startsWith("kobo-")) return "kobo";
    if (k.startsWith("boox-")) return "boox";
    if (k.startsWith("pocketbook-")) return "pocketbook";
    return "custom";
  }

  function applyAddDevicePreset(val) {
    const ov = state.overview;
    const p = ov && ov.presets && ov.presets[val];
    if (p) {
      $("add-dev-max-gb").value = Math.round(p.max_bytes / GiB);
      $("add-dev-res-gb").value = Math.round(p.reserve_bytes / GiB);
      const nmInp = $("add-dev-name");
      const curNm = nmInp.value.trim();
      const presetNames = Object.values(ov.presets || {}).map((pr) => pr.device_name);
      if (val !== "custom" && (!curNm || presetNames.includes(curNm))) {
        nmInp.value = p.device_name || "";
      }
    }
  }

  function populateAddDevicePresets(brandFilter) {
    const ov = state.overview || {};
    const presetSel = $("add-dev-preset");
    const prev = presetSel.value;
    presetSel.textContent = "";
    const entries = Object.entries(ov.presets || {}).filter(([k, p]) => {
      if (!brandFilter || brandFilter === "all") return true;
      return presetBrandOf(k, p) === brandFilter;
    });
    for (const [k, p] of entries) {
      const opt = document.createElement("option");
      opt.value = k;
      opt.textContent = p.label;
      presetSel.appendChild(opt);
    }
    if (entries.some(([k]) => k === prev)) {
      presetSel.value = prev;
    } else if (entries.length) {
      presetSel.value = entries.some(([k]) => k === "custom" && brandFilter === "all") ? "custom" : entries[0][0];
    }
    syncCustomSelect(presetSel);
    if (presetSel.value) {
      applyAddDevicePreset(presetSel.value);
    }
  }

  function openAddDeviceModal() {
    $("add-dev-msg").classList.add("hidden");
    $("add-dev-name").value = "";
    const brandSel = $("add-dev-brand");
    if (brandSel) {
      brandSel.value = "all";
      syncCustomSelect(brandSel);
    }
    populateAddDevicePresets("all");
    $("add-dev-max-gb").value = "32";
    $("add-dev-res-gb").value = "3";
    $("add-dev-parallel").value = "2";

    const copySel = $("add-dev-copy");
    copySel.textContent = "";
    const optNone = document.createElement("option");
    optNone.value = "";
    optNone.textContent = t("dev.copyEmpty");
    copySel.appendChild(optNone);
    for (const d of state.devices) {
      const opt = document.createElement("option");
      opt.value = d.id;
      opt.textContent = `${d.name} (${d.selected_files || 0})`;
      copySel.appendChild(opt);
    }
    syncCustomSelect(copySel);
    $("modal-add-device").classList.remove("hidden");
    setTimeout(() => $("add-dev-name").focus(), 30);
  }

  if ($("add-dev-brand")) {
    $("add-dev-brand").addEventListener("change", () => {
      populateAddDevicePresets($("add-dev-brand").value);
    });
  }

  $("add-dev-preset").addEventListener("change", () => {
    applyAddDevicePreset($("add-dev-preset").value);
  });

  $("add-device-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = $("add-dev-msg");
    msg.classList.add("hidden");
    try {
      const name = $("add-dev-name").value.trim();
      const payload = {
        name,
        preset: $("add-dev-preset").value,
        max_bytes: Number($("add-dev-max-gb").value) * GiB,
        reserve_bytes: Number($("add-dev-res-gb").value) * GiB,
        parallel_downloads: Number($("add-dev-parallel").value),
      };
      const copyFrom = $("add-dev-copy").value;
      if (copyFrom) payload.copy_selection_from = copyFrom;
      const res = await apiJson("/api/ui/devices", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      $("modal-add-device").classList.add("hidden");
      if (res.device && res.device.id) {
        state.deviceId = res.device.id;
        localStorage.setItem(DEVICE_KEY, res.device.id);
      }
      showStatus(t("dev.created", { name: (res.device && res.device.name) || name }), "ok");
      invalidateBrowseCache();
      await loadBrowse(state.cwd, { force: true, refreshDevices: true });
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "msg err";
      msg.classList.remove("hidden");
    }
  });

  // Upload workflow (files & recursive folders + destination picker + global drop)
  state.uploadQueue = [];
  let treeExpanded = new Set();

  function renderUploadQueue() {
    const q = state.uploadQueue || [];
    const wrap = $("upload-queue-wrap");
    const list = $("upload-queue-list");
    const sum = $("upload-queue-summary");
    const startBtn = $("btn-upload-start");
    if (!q.length) {
      wrap.classList.add("hidden");
      list.textContent = "";
      startBtn.disabled = true;
      return;
    }
    wrap.classList.remove("hidden");
    const totalBytes = q.reduce((acc, it) => acc + (it.file ? it.file.size : 0), 0);
    sum.textContent = t("up.queueSummary", { count: q.length, size: fmtBytes(totalBytes) });
    list.textContent = "";
    for (const entry of q.slice(0, 60)) {
      const div = document.createElement("div");
      const rel = entry.relSubdir ? `${entry.relSubdir}/${entry.file.name}` : entry.file.name;
      div.textContent = `${rel} (${fmtBytes(entry.file.size)})`;
      list.appendChild(div);
    }
    if (q.length > 60) {
      const more = document.createElement("div");
      more.className = "muted";
      more.textContent = `+ ${q.length - 60} ...`;
      list.appendChild(more);
    }
    startBtn.disabled = false;
  }

  function enqueueFromFileList(fileList) {
    const items = [];
    for (const f of Array.from(fileList || [])) {
      let relSubdir = "";
      if (f.webkitRelativePath && f.webkitRelativePath.includes("/")) {
        const parts = f.webkitRelativePath.split("/");
        parts.pop();
        relSubdir = parts.join("/");
      }
      if (!f.name.startsWith(".")) items.push({ file: f, relSubdir });
    }
    state.uploadQueue = (state.uploadQueue || []).concat(items);
    renderUploadQueue();
  }

  async function readDirectoryEntry(entry, prefix) {
    const out = [];
    if (!entry) return out;
    if (entry.isFile) {
      const file = await new Promise((resolve, reject) => entry.file(resolve, reject));
      if (!file.name.startsWith(".")) {
        out.push({ file, relSubdir: prefix });
      }
      return out;
    }
    if (entry.isDirectory) {
      const readerDir = entry.createReader();
      const subPrefix = prefix ? `${prefix}/${entry.name}` : entry.name;
      while (true) {
        const batch = await new Promise((resolve, reject) => readerDir.readEntries(resolve, reject));
        if (!batch || !batch.length) break;
        for (const child of batch) {
          const sub = await readDirectoryEntry(child, subPrefix);
          out.push(...sub);
        }
      }
    }
    return out;
  }

  async function extractDroppedItems(dataTransfer) {
    if (!dataTransfer) return [];
    const dtItems = dataTransfer.items ? Array.from(dataTransfer.items) : [];
    const entries = dtItems
      .map((it) => (typeof it.webkitGetAsEntry === "function" ? it.webkitGetAsEntry() : null))
      .filter(Boolean);
    if (entries.length) {
      const collected = [];
      for (const ent of entries) {
        collected.push(...(await readDirectoryEntry(ent, "")));
      }
      return collected;
    }
    return Array.from(dataTransfer.files || [])
      .filter((f) => !f.name.startsWith("."))
      .map((f) => ({ file: f, relSubdir: "" }));
  }

  async function populateUploadDestinations(selectedDir) {
    const sel = $("upload-dst-select");
    sel.textContent = "";
    const addOpt = (val, lbl) => {
      const o = document.createElement("option");
      o.value = val;
      o.textContent = lbl;
      sel.appendChild(o);
    };
    addOpt("", "/ (Root)");
    try {
      const data = await apiJson("/api/ui/tree" + devQuery());
      const seen = new Set([""]);
      for (const node of (data.folders || [])) {
        if (!node.is_device_backup) {
          addOpt(node.path, "/" + node.path);
          seen.add(node.path);
          for (const ch of (node.children || [])) {
            addOpt(ch.path, "  /" + ch.path);
            seen.add(ch.path);
          }
        }
      }
      if (selectedDir && !seen.has(selectedDir)) {
        addOpt(selectedDir, "/" + selectedDir);
      }
    } catch (_) {
      if (selectedDir) addOpt(selectedDir, "/" + selectedDir);
    }
    sel.value = selectedDir || "";
    syncCustomSelect(sel);
  }

  function joinRelPaths(...parts) {
    return parts.map((p) => (p || "").trim().replace(/^\/+|\/+$/g, "")).filter(Boolean).join("/");
  }

  function uploadSingleFile(file, relDir, autoSync, idx, total) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/ui/upload", true);
      xhr.setRequestHeader("Authorization", "Bearer " + (localStorage.getItem(TOKEN_KEY) || ""));
      xhr.setRequestHeader("X-Upload-Path", encodeURIComponent(relDir));
      xhr.setRequestHeader("X-Upload-Filename", encodeURIComponent(file.name));
      xhr.setRequestHeader("X-Auto-Sync", autoSync ? "1" : "0");
      xhr.setRequestHeader("X-Device-Id", state.deviceId || "default");
      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable) {
          const overall = Math.round(((idx + ev.loaded / Math.max(1, ev.total)) / Math.max(1, total)) * 100);
          $("upload-progress-label").textContent = t("up.uploading", { idx: idx + 1, total, name: file.name });
          $("upload-progress-pct").textContent = overall + "%";
          $("upload-progress-fill").style.width = overall + "%";
        }
      };
      xhr.onload = () => {
        if (xhr.status === 401) {
          lockApp(t("auth.invalidToken"));
          reject(new Error(t("auth.invalidToken")));
          return;
        }
        let data = {};
        try { data = JSON.parse(xhr.responseText || "{}"); } catch (_) {}
        if (xhr.status >= 200 && xhr.status < 300) resolve(data);
        else reject(new Error(data.error || t("up.failed", { status: xhr.status })));
      };
      xhr.onerror = () => reject(new Error(t("up.netErr")));
      xhr.send(file);
    });
  }

  async function runQueuedUpload() {
    const queue = state.uploadQueue || [];
    const msg = $("upload-msg");
    if (!queue.length) {
      msg.textContent = t("up.emptyQueue");
      msg.className = "msg warn";
      msg.classList.remove("hidden");
      return;
    }
    msg.classList.add("hidden");
    $("upload-progress-wrap").classList.remove("hidden");
    const baseDir = $("upload-dst-select").value || "";
    const customSub = ($("upload-subfolder").value || "").replace(/\\/g, "/");
    const autoSync = $("upload-autosync").checked;
    const startBtn = $("btn-upload-start");
    startBtn.disabled = true;
    const warnings = [];
    try {
      for (let i = 0; i < queue.length; i++) {
        const entry = queue[i];
        const targetDir = joinRelPaths(baseDir, customSub, entry.relSubdir);
        const res = await uploadSingleFile(entry.file, targetDir, autoSync, i, queue.length);
        if (res.warning) warnings.push(res.warning);
        if (res.path) bumpCoverBust(res.path);
      }
      const doneCount = queue.length;
      state.uploadQueue = [];
      renderUploadQueue();
      $("upload-progress-pct").textContent = "100%";
      $("upload-progress-fill").style.width = "100%";
      msg.textContent = warnings.length
        ? t("up.doneWarn", { count: doneCount, warn: warnings[0] })
        : t("up.done", { count: doneCount });
      msg.className = "msg " + (warnings.length ? "warn" : "ok");
      msg.classList.remove("hidden");
      invalidateBrowseCache();
      await loadBrowse(state.cwd, { force: true, refreshDevices: true });
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "msg err";
      msg.classList.remove("hidden");
      startBtn.disabled = false;
    }
  }

  async function openUploadModal(prequeued) {
    const devName = (state.overview && state.overview.device_name) || "E-Reader";
    $("upload-autosync-label").textContent = t("up.autosync", { device: devName });
    $("upload-msg").classList.add("hidden");
    $("upload-progress-wrap").classList.add("hidden");
    $("upload-progress-fill").style.width = "0%";
    $("upload-subfolder").value = "";
    $("upload-file-input").value = "";
    $("upload-folder-input").value = "";
    state.uploadQueue = Array.isArray(prequeued) ? prequeued : [];
    renderUploadQueue();
    $("modal-upload").classList.remove("hidden");
    await populateUploadDestinations(state.cwd || "");
  }

  $("btn-open-upload").addEventListener("click", () => openUploadModal([]));
  $("btn-up-choose-files").addEventListener("click", (e) => { e.stopPropagation(); $("upload-file-input").click(); });
  $("btn-up-choose-folder").addEventListener("click", (e) => { e.stopPropagation(); $("upload-folder-input").click(); });
  $("btn-up-clear-queue").addEventListener("click", () => { state.uploadQueue = []; renderUploadQueue(); });
  $("btn-upload-start").addEventListener("click", runQueuedUpload);
  $("upload-file-input").addEventListener("change", (e) => enqueueFromFileList(e.target.files));
  $("upload-folder-input").addEventListener("change", (e) => enqueueFromFileList(e.target.files));

  const upDrop = $("upload-drop");
  upDrop.addEventListener("click", (e) => {
    if (!e.target.closest("button")) $("upload-file-input").click();
  });
  upDrop.addEventListener("dragover", (e) => { e.preventDefault(); upDrop.classList.add("drag-over"); });
  upDrop.addEventListener("dragleave", () => upDrop.classList.remove("drag-over"));
  upDrop.addEventListener("drop", async (e) => {
    e.preventDefault();
    upDrop.classList.remove("drag-over");
    const items = await extractDroppedItems(e.dataTransfer);
    if (items.length) {
      state.uploadQueue = (state.uploadQueue || []).concat(items);
      renderUploadQueue();
    }
  });

  // Global OS file/folder drag-and-drop directly onto the library browser
  const browserEl = $("browser-container");
  const isExternalFileDrag = (e) => !state.dragItem && e.dataTransfer && Array.from(e.dataTransfer.types || []).includes("Files");
  browserEl.addEventListener("dragover", (e) => {
    if (isExternalFileDrag(e)) {
      e.preventDefault();
      browserEl.classList.add("file-drop-active");
    }
  });
  browserEl.addEventListener("dragleave", (e) => {
    if (!browserEl.contains(e.relatedTarget)) browserEl.classList.remove("file-drop-active");
  });
  browserEl.addEventListener("drop", async (e) => {
    if (isExternalFileDrag(e)) {
      e.preventDefault();
      browserEl.classList.remove("file-drop-active");
      const items = await extractDroppedItems(e.dataTransfer);
      if (items.length) openUploadModal(items);
    }
  });

  // Quick Folder Sync Tree Modal
  function makeTreeRow(node, isChild) {
    const row = document.createElement("div");
    row.className = "tree-row" + (isChild ? " child" : "");

    const left = document.createElement("div");
    left.className = "tree-row-left";
    if (!isChild && node.children && node.children.length) {
      const expBtn = document.createElement("button");
      expBtn.type = "button";
      expBtn.className = "tree-expand xs";
      const isOpen = treeExpanded.has(node.path);
      expBtn.title = isOpen ? t("tree.collapse") : t("tree.expand");
      expBtn.appendChild(iconSvg(isOpen ? "chev-down" : "chev-right", 13));
      expBtn.addEventListener("click", () => {
        if (treeExpanded.has(node.path)) treeExpanded.delete(node.path);
        else treeExpanded.add(node.path);
        loadSyncTree();
      });
      left.appendChild(expBtn);
    } else if (!isChild) {
      const pad = document.createElement("span");
      pad.style.width = "21px";
      pad.style.flexShrink = "0";
      left.appendChild(pad);
    }

    const ico = document.createElement("span");
    ico.className = "ico muted";
    ico.appendChild(iconSvg("folder", 14));
    const nm = document.createElement("span");
    nm.className = "tree-name";
    nm.textContent = node.name;
    nm.title = "/" + node.path;
    nm.addEventListener("click", () => {
      closeModal("modal-sync-tree");
      loadBrowse(node.path);
    });
    const meta = document.createElement("span");
    meta.className = "tree-meta mono";
    meta.textContent = t("tree.selectedCount", { sel: node.selected_files, total: node.files }) + " · " + fmtBytes(node.bytes);
    left.append(ico, nm, meta);

    row.appendChild(left);
    if (node.is_device_backup) {
      const b = document.createElement("span");
      b.className = "backup-badge";
      b.textContent = t("zone.backupBadge");
      row.appendChild(b);
    } else {
      const sw = document.createElement("label");
      sw.className = "switch" + (node.sync_state === "partial" ? " partial" : "");
      const chk = document.createElement("input");
      chk.type = "checkbox";
      chk.checked = node.sync_state === "selected";
      chk.addEventListener("change", async () => {
        await sendSelection({ action: "toggle", path: node.path, selected: chk.checked });
        if (!$("modal-sync-tree").classList.contains("hidden")) await loadSyncTree();
      });
      const slider = document.createElement("span");
      slider.className = "slider";
      sw.append(chk, slider);
      row.appendChild(sw);
    }
    return row;
  }

  async function loadSyncTree() {
    const body = $("sync-tree-body");
    try {
      const data = await apiJson("/api/ui/tree" + devQuery());
      const ov = data.overview || {};
      $("sync-tree-device-pill").textContent = ov.device_name || state.deviceId;
      const pct = ov.usable_bytes ? Math.min(100, Math.round((ov.selected_bytes / ov.usable_bytes) * 100)) : 0;
      const qBar = $("sync-tree-quota");
      qBar.textContent = "";
      const rowTop = document.createElement("div");
      rowTop.className = "row between";
      const leftTxt = document.createElement("span");
      leftTxt.textContent = t("quota.summary", {
        sel: fmtBytes(ov.selected_bytes || 0),
        files: ov.selected_files || 0,
        usable: fmtBytes(ov.usable_bytes || 0),
        total: ov.total_library_files || 0,
      });
      const pctTxt = document.createElement("span");
      pctTxt.className = "mono";
      pctTxt.textContent = pct + "%";
      rowTop.append(leftTxt, pctTxt);
      const bar = document.createElement("div");
      bar.className = "bar";
      const fill = document.createElement("div");
      fill.className = "fill" + (ov.over_usable ? " err" : (pct > 85 ? " warn" : ""));
      fill.style.width = pct + "%";
      bar.appendChild(fill);
      qBar.append(rowTop, bar);

      $("sync-tree-summary").textContent = `${ov.selected_files || 0} / ${ov.total_library_files || 0}`;
      body.textContent = "";
      for (const node of (data.folders || [])) {
        if (!treeExpanded.has(node.path) && node.sync_state === "partial" && node.children && node.children.length) {
          treeExpanded.add(node.path);
        }
        const grp = document.createElement("div");
        grp.className = "tree-group";
        grp.appendChild(makeTreeRow(node, false));
        if (treeExpanded.has(node.path) && node.children && node.children.length) {
          for (const ch of node.children) {
            grp.appendChild(makeTreeRow(ch, true));
          }
        }
        body.appendChild(grp);
      }
    } catch (err) {
      body.textContent = "";
      const m = document.createElement("div");
      m.className = "msg err";
      m.textContent = err.message;
      body.appendChild(m);
    }
  }

  $("btn-sync-tree").addEventListener("click", () => {
    $("sync-tree-body").textContent = "";
    const p = document.createElement("p");
    p.className = "muted";
    p.textContent = t("tree.loading");
    $("sync-tree-body").appendChild(p);
    $("modal-sync-tree").classList.remove("hidden");
    loadSyncTree();
  });

  // Create Folder
  $("btn-open-mkdir").addEventListener("click", () => {
    $("mkdir-parent").textContent = state.cwd ? "/" + state.cwd : "/";
    $("mkdir-name").value = "";
    $("mkdir-msg").classList.add("hidden");
    $("modal-mkdir").classList.remove("hidden");
    setTimeout(() => $("mkdir-name").focus(), 30);
  });
  $("mkdir-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = $("mkdir-msg");
    msg.classList.add("hidden");
    try {
      await apiJson("/api/ui/mkdir", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: state.cwd || "", name: $("mkdir-name").value.trim(), device_id: state.deviceId }),
      });
      $("modal-mkdir").classList.add("hidden");
      showStatus(t("mkdir.created"), "ok");
      invalidateBrowseCache();
      await loadBrowse(state.cwd, { force: true, refreshDevices: true });
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "msg err";
      msg.classList.remove("hidden");
    }
  });

  // Move Item (single & batch)
  async function populateMoveCandidates(excludeSet) {
    const sel = $("move-dst-select");
    sel.textContent = "";
    const candidates = [{ label: t("move.rootLabel"), value: "" }];
    if (state.cwd && state.cwd.includes("/")) {
      const parent = state.cwd.slice(0, state.cwd.lastIndexOf("/"));
      candidates.push({ label: `.. (/${parent})`, value: parent });
    }
    for (const it of state.items) {
      if (it.is_dir && !excludeSet.has(it.path)) {
        candidates.push({ label: "/" + it.path, value: it.path });
      }
    }
    try {
      const rootData = await apiJson("/api/ui/browse?path=" + "&device=" + encodeURIComponent(state.deviceId || "default"));
      for (const it of (rootData.items || [])) {
        if (it.is_dir && !excludeSet.has(it.path) && !candidates.some((c) => c.value === it.path)) {
          candidates.push({ label: "/" + it.path, value: it.path });
        }
      }
    } catch (_) {}
    candidates.forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.value;
      opt.textContent = c.label;
      sel.appendChild(opt);
    });
    syncCustomSelect(sel);
  }

  async function openMoveModal(item) {
    state.moveSrc = item.path;
    state.movePaths = null;
    $("move-src-label").textContent = item.path;
    $("move-msg").classList.add("hidden");
    await populateMoveCandidates(new Set([item.path]));
    $("move-dst-input").value = "";
    $("modal-move").classList.remove("hidden");
  }

  async function openMoveModalBatch(paths) {
    state.moveSrc = "";
    state.movePaths = Array.from(paths);
    $("move-src-label").textContent = t("move.batchCount", { count: state.movePaths.length });
    $("move-msg").classList.add("hidden");
    await populateMoveCandidates(new Set(state.movePaths));
    $("move-dst-input").value = "";
    $("modal-move").classList.remove("hidden");
  }

  $("move-dst-select").addEventListener("change", (e) => {
    $("move-dst-input").value = e.target.value;
  });
  $("move-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = $("move-msg");
    msg.classList.add("hidden");
    const dstDir = $("move-dst-input").value.trim();
    try {
      if (state.movePaths && state.movePaths.length) {
        const res = await apiJson("/api/ui/move-batch", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ srcs: state.movePaths, dst_dir: dstDir, device_id: state.deviceId }),
        });
        state.movePaths.forEach(bumpCoverBust);
        (res.moved || []).forEach((m) => bumpCoverBust(m.dst));
        clearMultiSelection();
        $("modal-move").classList.add("hidden");
        showStatus(t("move.batchDone", { count: (res.moved || []).length, dst: "/" + (res.dst_dir || "") }), "ok");
      } else {
        const res = await apiJson("/api/ui/move", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ src: state.moveSrc, dst_dir: dstDir, device_id: state.deviceId }),
        });
        bumpCoverBust(state.moveSrc);
        if (res.dst) bumpCoverBust(res.dst);
        $("modal-move").classList.add("hidden");
        showStatus(t("move.done", { dst: res.dst }), "ok");
      }
      await refreshCurrentView();
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "msg err";
      msg.classList.remove("hidden");
    }
  });

  // Rename Item
  function openRenameModal(item) {
    state.renameSrc = item.path;
    $("rename-src-label").textContent = "/" + item.path;
    $("rename-input").value = item.name;
    $("rename-msg").classList.add("hidden");
    $("modal-rename").classList.remove("hidden");
    setTimeout(() => {
      const inp = $("rename-input");
      inp.focus();
      const dot = item.is_dir ? -1 : item.name.lastIndexOf(".");
      inp.setSelectionRange(0, dot > 0 ? dot : item.name.length);
    }, 30);
  }

  $("rename-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = $("rename-msg");
    msg.classList.add("hidden");
    try {
      const res = await apiJson("/api/ui/rename", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ src: state.renameSrc, new_name: $("rename-input").value.trim(), device_id: state.deviceId }),
      });
      bumpCoverBust(state.renameSrc);
      if (res.dst) bumpCoverBust(res.dst);
      closeModal("modal-rename");
      showStatus(t("rename.done", { dst: res.dst }), "ok");
      await refreshCurrentView();
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "msg err";
      msg.classList.remove("hidden");
    }
  });

  // Delete Item
  function promptDeleteItem(item) {
    const body = item.is_dir
      ? t("delete.confirmDir", { name: item.name, files: item.files || 0, size: fmtBytes(item.bytes || 0) })
      : t("delete.confirmFile", { name: item.name });
    openConfirm({
      title: t("delete.title"),
      text: body,
      confirmLabel: t("common.delete"),
      danger: true,
      onConfirm: async () => {
        try {
          await apiJson("/api/ui/delete", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ path: item.path, device_id: state.deviceId }),
          });
          bumpCoverBust(item.path);
          state.selectedPaths.delete(item.path);
          showStatus(t("delete.done", { name: item.name }), "ok");
          await refreshCurrentView();
        } catch (err) {
          showStatus(err.message, "err");
        }
      },
    });
  }

  // Custom Folder Cover Modal
  function revokeCoverPreviewBlob() {
    if (state.coverPreviewBlob) {
      URL.revokeObjectURL(state.coverPreviewBlob);
      state.coverPreviewBlob = null;
    }
  }

  function openCoverModal(item) {
    state.coverTarget = item.path;
    state.coverPendingFile = null;
    revokeCoverPreviewBlob();
    $("cover-target-label").textContent = "/" + item.path;
    $("cover-file-name").textContent = "";
    $("cover-file-input").value = "";
    $("cover-msg").classList.add("hidden");
    $("cover-preview-img").src = "";
    fetchBlobUrl(coverUrl(item))
      .then((u) => {
        if (!state.coverPendingFile) {
          state.coverPreviewBlob = u;
          $("cover-preview-img").src = u;
        } else {
          URL.revokeObjectURL(u);
        }
      })
      .catch(() => {});
    $("modal-cover").classList.remove("hidden");
  }

  function selectCoverFile(file) {
    const msg = $("cover-msg");
    msg.classList.add("hidden");
    if (!file) return;
    const validMime = ["image/jpeg", "image/png", "image/webp"].includes((file.type || "").toLowerCase());
    const validExt = /\.(jpe?g|png|webp)$/i.test(file.name || "");
    if (!validMime && !validExt) {
      msg.textContent = t("cover.invalidType");
      msg.className = "msg err";
      msg.classList.remove("hidden");
      return;
    }
    state.coverPendingFile = file;
    $("cover-file-name").textContent = `${file.name} (${fmtBytes(file.size)})`;
    revokeCoverPreviewBlob();
    state.coverPreviewBlob = URL.createObjectURL(file);
    $("cover-preview-img").src = state.coverPreviewBlob;
  }

  const coverDrop = $("cover-drop");
  coverDrop.addEventListener("click", () => $("cover-file-input").click());
  $("cover-file-input").addEventListener("change", (e) => {
    if (e.target.files && e.target.files[0]) selectCoverFile(e.target.files[0]);
  });
  coverDrop.addEventListener("dragover", (e) => { e.preventDefault(); coverDrop.classList.add("drag-over"); });
  coverDrop.addEventListener("dragleave", () => coverDrop.classList.remove("drag-over"));
  coverDrop.addEventListener("drop", (e) => {
    e.preventDefault();
    coverDrop.classList.remove("drag-over");
    if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {
      selectCoverFile(e.dataTransfer.files[0]);
    }
  });

  $("btn-cover-save").addEventListener("click", async () => {
    const msg = $("cover-msg");
    msg.classList.add("hidden");
    if (!state.coverPendingFile) {
      msg.textContent = t("cover.selectFirst");
      msg.className = "msg err";
      msg.classList.remove("hidden");
      return;
    }
    const file = state.coverPendingFile;
    const form = new FormData();
    form.append("file", file, file.name);
    try {
      await apiJson("/api/ui/cover?path=" + encodeURIComponent(state.coverTarget), {
        method: "POST",
        body: form,
      });
      bumpCoverBust(state.coverTarget);
      closeModal("modal-cover");
      showStatus(t("cover.updated"), "ok");
      await refreshCurrentView();
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "msg err";
      msg.classList.remove("hidden");
    }
  });

  $("btn-cover-reset").addEventListener("click", async () => {
    const msg = $("cover-msg");
    msg.classList.add("hidden");
    try {
      await apiJson("/api/ui/cover?path=" + encodeURIComponent(state.coverTarget), {
        method: "DELETE",
      });
      bumpCoverBust(state.coverTarget);
      closeModal("modal-cover");
      showStatus(t("cover.resetDone"), "ok");
      await refreshCurrentView();
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "msg err";
      msg.classList.remove("hidden");
    }
  });

  function closeModal(id) {
    const el = $(id);
    if (!el) return;
    el.classList.add("hidden");
    if (id === "modal-preview") {
      if (document.fullscreenElement && document.exitFullscreen) {
        document.exitFullscreen().catch(() => {});
      }
      reader.reset();
    } else if (id === "modal-cover") {
      revokeCoverPreviewBlob();
      state.coverPendingFile = null;
    } else if (id === "modal-confirm") {
      state.confirmCb = null;
    }
  }

  // Keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : "";
    const inInput = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
    if (e.key === "Escape") {
      closeCardMenu();
      if (document.fullscreenElement) return;
      const openModals = Array.from(document.querySelectorAll(".modal-backdrop:not(.hidden)"));
      if (openModals.length) {
        closeModal(openModals[openModals.length - 1].id);
        return;
      }
      if (state.selectedPaths.size > 0) clearMultiSelection();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a" && !inInput) {
      const openModals = document.querySelectorAll(".modal-backdrop:not(.hidden)");
      if (!openModals.length && !$("app-view").classList.contains("hidden")) {
        e.preventDefault();
        filteredItems().forEach((it) => state.selectedPaths.add(it.path));
        syncSelectionDom();
        return;
      }
    }
    if ($("modal-preview").classList.contains("hidden") || inInput) return;
    reader.handleKeydown(e);
  });

  function schedulePoll() {
    if (state.pollTimer) clearTimeout(state.pollTimer);
    const active = state.overview && state.overview.transfer && state.overview.transfer.active;
    state.pollTimer = setTimeout(async () => {
      try {
        const ov = await apiJson("/api/ui/overview" + devQuery());
        renderOverview(ov);
        schedulePoll();
      } catch (_) {}
    }, active ? 3000 : 12000);
  }

  // Event bindings
  $("auth-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("auth-error").classList.add("hidden");
    const tok = $("token-input").value.trim();
    $("token-input").value = "";
    localStorage.setItem(TOKEN_KEY, tok);
    try {
      await loadBrowse("");
    } catch (err) {
      $("auth-error").textContent = err.message;
      $("auth-error").classList.remove("hidden");
    }
  });

  $("btn-logout").addEventListener("click", () => lockApp(""));
  $("btn-up").addEventListener("click", () => {
    if (!state.cwd) return;
    const parent = state.cwd.includes("/") ? state.cwd.slice(0, state.cwd.lastIndexOf("/")) : "";
    loadBrowse(parent);
  });
  $("btn-refresh").addEventListener("click", () => refreshCurrentView());

  $("btn-select-all").addEventListener("click", () => {
    if (state.cwd) {
      const paths = state.items.filter((i) => !i.is_device_backup).map((i) => i.path);
      if (paths.length) sendSelection({ action: "add", paths });
      return;
    }
    const ov = state.overview || {};
    openConfirm({
      title: t("toolbar.selectAll"),
      text: t("confirm.selectAll", {
        files: ov.total_library_files || 0,
        size: fmtBytes(ov.total_library_bytes || 0),
        device: ov.device_name || "E-Reader",
      }),
      confirmLabel: t("toolbar.selectAll"),
      onConfirm: () => sendSelection({ action: "all" }),
    });
  });

  $("btn-clear-all").addEventListener("click", () => {
    if (state.cwd) {
      const paths = state.items.filter((i) => !i.is_device_backup).map((i) => i.path);
      if (paths.length) sendSelection({ action: "remove", paths });
      return;
    }
    const ov = state.overview || {};
    openConfirm({
      title: t("toolbar.clearAll"),
      text: t("confirm.clearAll", { device: ov.device_name || "E-Reader" }),
      confirmLabel: t("toolbar.clearAll"),
      danger: true,
      onConfirm: () => sendSelection({ action: "clear" }),
    });
  });

  $("search-input").addEventListener("input", () => {
    const raw = $("search-input").value;
    const q = raw.trim();
    $("btn-clear-search").classList.toggle("hidden", !raw);
    if (state.searchTimer) clearTimeout(state.searchTimer);
    if (!q) {
      state.searchQuery = "";
      state.searchItems = [];
      state.searchTruncated = false;
      clearMultiSelection();
      renderItems();
      return;
    }
    state.searchTimer = setTimeout(() => runSearch(q), 180);
  });
  $("btn-clear-search").addEventListener("click", () => {
    clearSearchState();
    clearMultiSelection();
    renderItems();
    $("search-input").focus();
  });
  $("filter-format").addEventListener("change", (e) => { state.format = e.target.value; renderItems(); });
  $("sort-select").value = state.sort;
  $("sort-select").addEventListener("change", (e) => {
    state.sort = e.target.value;
    localStorage.setItem(SORT_KEY, state.sort);
    renderItems();
  });

  $("filter-scope").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-scope]");
    if (!btn) return;
    state.scope = btn.dataset.scope;
    $("filter-scope").querySelectorAll("button").forEach((b) => b.classList.toggle("active", b === btn));
    renderItems();
  });

  $("view-toggle").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-view]");
    if (!btn) return;
    state.view = btn.dataset.view;
    localStorage.setItem(VIEW_KEY, state.view);
    $("view-toggle").querySelectorAll("button").forEach((b) => b.classList.toggle("active", b === btn));
    renderItems();
  });
  $("view-toggle").querySelectorAll("button").forEach((b) => b.classList.toggle("active", b.dataset.view === state.view));

  $("btn-force-select").addEventListener("click", () => {
    closeModal("modal-quota");
    if (state.pendingForcePayload) {
      const p = state.pendingForcePayload;
      state.pendingForcePayload = null;
      sendSelection(p);
    }
  });

  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.getAttribute("data-close")));
  });
  document.querySelectorAll(".modal-backdrop").forEach((bd) => {
    bd.addEventListener("click", (e) => {
      if (e.target === bd) closeModal(bd.id);
    });
  });

  // Settings Modal (scoped to active device)
  $("btn-settings").addEventListener("click", () => {
    const ov = state.overview;
    if (!ov) return;
    $("settings-msg").classList.add("hidden");
    $("rotated-token-box").classList.add("hidden");
    const sel = $("set-preset");
    sel.textContent = "";
    for (const [k, p] of Object.entries(ov.presets || {})) {
      const opt = document.createElement("option");
      opt.value = k;
      opt.textContent = p.label;
      sel.appendChild(opt);
    }
    sel.value = ov.preset || "custom";
    syncCustomSelect(sel);
    $("set-lib-name").value = ov.library_name || "";
    if ($("set-lib-dir")) $("set-lib-dir").value = ov.library_dir || "";
    $("set-dev-name").value = ov.device_name || "";
    $("set-max-gb").value = Math.round((ov.max_bytes || 40 * GiB) / GiB);
    $("set-res-gb").value = Math.round((ov.reserve_bytes || 0) / GiB);
    $("set-parallel").value = ov.parallel_downloads || 4;
    if ($("set-nb-fmt")) {
      $("set-nb-fmt").value = ov.notebook_export_format || "ask";
      syncCustomSelect($("set-nb-fmt"));
    }
    $("set-ignore-paths").value = Array.isArray(ov.ignore_paths) ? ov.ignore_paths.join("\n") : "";

    const isDefault = !!ov.is_default;
    const rotLbl = $("btn-rotate-token").querySelector(".btn-lbl");
    if (rotLbl) rotLbl.textContent = isDefault ? t("settings.rotateMaster") : t("settings.rotateDevice");
    else $("btn-rotate-token").textContent = isDefault ? t("settings.rotateMaster") : t("settings.rotateDevice");
    $("rotate-token-hint").textContent = isDefault ? t("settings.rotateMasterHint") : t("settings.rotateDeviceHint");
    $("btn-delete-device").classList.toggle("hidden", isDefault);

    $("modal-settings").classList.remove("hidden");
  });

  $("set-preset").addEventListener("change", () => {
    const ov = state.overview;
    const p = ov && ov.presets && ov.presets[$("set-preset").value];
    if (p && $("set-preset").value !== "custom") {
      $("set-dev-name").value = p.device_name;
      $("set-max-gb").value = Math.round(p.max_bytes / GiB);
      $("set-res-gb").value = Math.round(p.reserve_bytes / GiB);
    }
  });

  $("settings-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = $("settings-msg");
    msg.classList.add("hidden");
    try {
      const ignorePaths = $("set-ignore-paths").value
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter((line) => line && !line.startsWith("#"));
      const payload = {
        device_id: state.deviceId,
        library_name: $("set-lib-name").value.trim(),
        device_name: $("set-dev-name").value.trim(),
        preset: $("set-preset").value,
        max_bytes: Number($("set-max-gb").value) * GiB,
        reserve_bytes: Number($("set-res-gb").value) * GiB,
        parallel_downloads: Number($("set-parallel").value),
        notebook_export_format: $("set-nb-fmt") ? $("set-nb-fmt").value : "ask",
        ignore_paths: ignorePaths,
      };
      if ($("set-lib-dir") && $("set-lib-dir").value.trim()) {
        payload.library_dir = $("set-lib-dir").value.trim();
      }
      const ov = await apiJson("/api/ui/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      $("set-ignore-paths").value = Array.isArray(ov.ignore_paths) ? ov.ignore_paths.join("\n") : "";
      if ($("set-lib-dir") && ov.library_dir) $("set-lib-dir").value = ov.library_dir;
      renderOverview(ov);
      invalidateBrowseCache();
      if (ov.library_dir_changed) {
        abortPendingCovers();
        clearCoverCache("");
        state.cwd = "";
        await loadBrowse("", { force: true, refreshDevices: true });
      } else {
        try {
          await loadBrowse(state.cwd, { force: true, refreshDevices: true });
        } catch (browseErr) {
          if (state.cwd) {
            await loadBrowse("", { force: true, refreshDevices: true });
          } else {
            throw browseErr;
          }
        }
      }
      msg.textContent = t("settings.saved");
      msg.className = "msg ok";
      msg.classList.remove("hidden");
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "msg err";
      msg.classList.remove("hidden");
    }
  });

  $("btn-rotate-token").addEventListener("click", () => {
    const ov = state.overview;
    if (!ov) return;
    if (ov.is_default) {
      openConfirm({
        title: t("settings.rotateMaster"),
        text: t("settings.confirmRotateMaster"),
        confirmLabel: t("settings.rotateMaster"),
        danger: true,
        onConfirm: async () => {
          try {
            const res = await apiJson("/api/ui/settings", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ device_id: state.deviceId, rotate_token: true }),
            });
            if (res.new_token) {
              localStorage.setItem(TOKEN_KEY, res.new_token);
              $("rotated-token-val").textContent = res.new_token;
              $("rotated-token-box").classList.remove("hidden");
            }
            renderOverview(res);
          } catch (err) {
            $("settings-msg").textContent = err.message;
            $("settings-msg").className = "msg err";
            $("settings-msg").classList.remove("hidden");
          }
        },
      });
    } else {
      openConfirm({
        title: t("settings.rotateDevice"),
        text: t("settings.confirmRotateDevice", { name: ov.device_name }),
        confirmLabel: t("settings.rotateDevice"),
        danger: true,
        onConfirm: async () => {
          try {
            const res = await apiJson("/api/ui/devices/rotate-token", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ device_id: state.deviceId }),
            });
            $("rotated-token-val").textContent = res.token;
            $("rotated-token-box").classList.remove("hidden");
          } catch (err) {
            $("settings-msg").textContent = err.message;
            $("settings-msg").className = "msg err";
            $("settings-msg").classList.remove("hidden");
          }
        },
      });
    }
  });

  $("btn-delete-device").addEventListener("click", () => {
    const ov = state.overview;
    if (!ov || ov.is_default) return;
    openConfirm({
      title: t("dev.deleteBtn"),
      text: t("dev.confirmDelete", { name: ov.device_name }),
      confirmLabel: t("dev.deleteBtn"),
      danger: true,
      onConfirm: async () => {
        try {
          const deletedName = ov.device_name;
          await apiJson("/api/ui/devices/delete", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ device_id: state.deviceId }),
          });
          $("modal-settings").classList.add("hidden");
          state.deviceId = "default";
          localStorage.setItem(DEVICE_KEY, "default");
          showStatus(t("dev.deleted", { name: deletedName }), "ok");
          invalidateBrowseCache();
          await loadBrowse(state.cwd, { force: true, refreshDevices: true });
        } catch (err) {
          $("settings-msg").textContent = err.message;
          $("settings-msg").className = "msg err";
          $("settings-msg").classList.remove("hidden");
        }
      },
    });
  });

  // Pairing Modal (scoped to active device)
  let lastPairing = null;
  async function loadPairing() {
    $("pair-msg").textContent = "";
    $("pair-code").textContent = t("common.loading");
    try {
      lastPairing = await apiJson("/api/ui/pairing" + devQuery());
      $("pair-device-pill").textContent = lastPairing.device_name || state.deviceId;
      const scopeEl = $("pair-scope-pill");
      if (lastPairing.scope === "device_sync_only") {
        scopeEl.textContent = t("pair.scopeDevice");
        scopeEl.className = "pill ok";
      } else {
        scopeEl.textContent = t("pair.scopeMaster");
        scopeEl.className = "pill warn";
      }
      $("pair-urls").textContent = (lastPairing.urls || []).join(", ");
      $("pair-code").textContent = lastPairing.pairing_code || "";
    } catch (err) {
      $("pair-code").textContent = err.message;
    }
  }

  $("btn-pairing").addEventListener("click", () => {
    $("modal-pairing").classList.remove("hidden");
    loadPairing();
  });

  $("btn-pair-rotate").addEventListener("click", () => {
    const name = (lastPairing && lastPairing.device_name) || state.deviceId;
    openConfirm({
      title: t("pair.rotateSync"),
      text: t("settings.confirmRotateDevice", { name }),
      confirmLabel: t("pair.rotateSync"),
      danger: true,
      onConfirm: async () => {
        try {
          await apiJson("/api/ui/devices/rotate-token", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ device_id: state.deviceId }),
          });
          await loadPairing();
          await refreshDevices();
        } catch (err) {
          $("pair-msg").textContent = err.message;
        }
      },
    });
  });

  $("btn-copy-pair").addEventListener("click", async () => {
    if (!lastPairing) return;
    await navigator.clipboard.writeText(lastPairing.pairing_code);
    $("pair-msg").textContent = t("common.copied");
  });

  $("btn-dl-client").addEventListener("click", () => {
    if (!lastPairing) return;
    const blob = new Blob([JSON.stringify(lastPairing.client_config, null, 2) + "\n"], { type: "application/json" });
    const u = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = u;
    a.download = "client.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(u), 2000);
  });

  // Sidecars Modal (scoped to active device)
  $("btn-sidecars").addEventListener("click", async () => {
    const body = $("sidecars-body");
    body.textContent = "";
    const pLoad = document.createElement("p");
    pLoad.className = "muted";
    pLoad.textContent = t("sdr.loading");
    body.appendChild(pLoad);
    $("sidecars-device-pill").textContent = (state.overview && state.overview.device_name) || state.deviceId;
    $("modal-sidecars").classList.remove("hidden");
    try {
      const data = await apiJson("/api/ui/sidecars" + devQuery());
      const list = data.sidecars || [];
      if (!list.length) {
        body.textContent = "";
        const pEmpty = document.createElement("p");
        pEmpty.className = "muted";
        pEmpty.textContent = t("sdr.empty");
        body.appendChild(pEmpty);
        return;
      }
      const table = document.createElement("table");
      const thead = document.createElement("thead");
      const hr = document.createElement("tr");
      [
        { text: t("sdr.colArchive") },
        { text: t("sdr.colDate") },
        { text: t("sdr.colSize") },
        { text: t("sdr.colDownload"), align: "right" },
      ].forEach((c) => {
        const th = document.createElement("th");
        if (c.align) th.style.textAlign = c.align;
        th.textContent = c.text;
        hr.appendChild(th);
      });
      thead.appendChild(hr);
      table.appendChild(thead);

      const tb = document.createElement("tbody");
      for (const sc of list) {
        const tr = document.createElement("tr");
        const dt = new Date((sc.mtime || 0) * 1000).toLocaleString();
        const tdName = document.createElement("td");
        tdName.className = "mono";
        tdName.textContent = sc.name;
        const tdDate = document.createElement("td");
        tdDate.className = "muted";
        tdDate.textContent = dt;
        const tdSize = document.createElement("td");
        tdSize.className = "mono";
        tdSize.textContent = fmtBytes(sc.size);
        const td = document.createElement("td");
        td.style.textAlign = "right";
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "sm";
        btn.textContent = t("common.download");
        btn.addEventListener("click", async () => {
          const res = await apiFetch("/api/ui/sidecar?name=" + encodeURIComponent(sc.name) + "&device=" + encodeURIComponent(state.deviceId || "default"));
          const blob = await res.blob();
          const u = URL.createObjectURL(blob);
          const a = document.createElement("a");
          a.href = u;
          a.download = sc.name;
          a.click();
          setTimeout(() => URL.revokeObjectURL(u), 2000);
        });
        td.appendChild(btn);
        tr.append(tdName, tdDate, tdSize, td);
        tb.appendChild(tr);
      }
      table.appendChild(tb);
      body.textContent = "";
      body.appendChild(table);
    } catch (err) {
      body.textContent = "";
      const d = document.createElement("div");
      d.className = "msg err";
      d.textContent = err.message;
      body.appendChild(d);
    }
  });

  // Server Directory Chooser (#modal-fs-picker)
  let fsPickerState = { currentPath: "", parent: null };

  function shortcutLabel(sc) {
    if (sc.kind === "library") return t("fs.shortcutLibrary");
    if (sc.kind === "home") return t("fs.shortcutHome");
    if (sc.kind === "root") return t("fs.shortcutRoot");
    return sc.label;
  }

  async function loadFsPickerPath(rawPath) {
    const msg = $("fs-msg");
    const listEl = $("fs-dir-list");
    if (msg) msg.classList.add("hidden");
    try {
      const showHidden = !!($("fs-show-hidden") && $("fs-show-hidden").checked);
      const data = await apiJson(
        "/api/ui/fs/browse?path=" + encodeURIComponent(rawPath || "") + "&hidden=" + (showHidden ? "1" : "0")
      );
      fsPickerState.currentPath = data.path || "/";
      fsPickerState.parent = data.parent || null;
      if ($("fs-path-input")) $("fs-path-input").value = fsPickerState.currentPath;
      if ($("btn-fs-up")) $("btn-fs-up").disabled = !fsPickerState.parent;
      if ($("fs-cur-label")) $("fs-cur-label").textContent = data.current_library_dir || "";
      if ($("fs-container-note")) $("fs-container-note").classList.toggle("hidden", !data.in_container);

      const scEl = $("fs-shortcuts");
      if (scEl) {
        scEl.textContent = "";
        for (const sc of (data.shortcuts || [])) {
          const b = document.createElement("button");
          b.type = "button";
          b.className = "sm" + (sc.path === fsPickerState.currentPath ? " primary" : "");
          b.append(iconSvg("folder", 13), document.createTextNode(shortcutLabel(sc)));
          b.addEventListener("click", () => loadFsPickerPath(sc.path));
          scEl.appendChild(b);
        }
      }

      if (listEl) {
        listEl.textContent = "";
        const dirs = data.dirs || [];
        if (!dirs.length) {
          const empty = document.createElement("div");
          empty.className = "muted";
          empty.style.padding = "18px 14px";
          empty.textContent = t("fs.empty");
          listEl.appendChild(empty);
        } else {
          for (const d of dirs) {
            const row = document.createElement("button");
            row.type = "button";
            row.className = "fs-row" + (d.path === data.current_library_dir ? " active" : "");
            row.disabled = d.readable === false;
            const nm = document.createElement("span");
            nm.className = "fs-row-name";
            nm.textContent = d.name;
            row.append(iconSvg("folder", 15), nm, iconSvg("chev-right", 14));
            row.addEventListener("click", () => loadFsPickerPath(d.path));
            listEl.appendChild(row);
          }
        }
      }
      if (data.error && msg) {
        msg.textContent = data.error;
        msg.className = "msg warn";
        msg.classList.remove("hidden");
      }
    } catch (err) {
      if (msg) {
        msg.textContent = err.message;
        msg.className = "msg err";
        msg.classList.remove("hidden");
      }
    }
  }

  if ($("btn-browse-lib-dir")) {
    $("btn-browse-lib-dir").addEventListener("click", () => {
      const start = ($("set-lib-dir") && $("set-lib-dir").value.trim()) || (state.overview && state.overview.library_dir) || "";
      $("modal-fs-picker").classList.remove("hidden");
      loadFsPickerPath(start);
    });
  }
  if ($("btn-fs-up")) {
    $("btn-fs-up").addEventListener("click", () => {
      if (fsPickerState.parent) loadFsPickerPath(fsPickerState.parent);
    });
  }
  if ($("btn-fs-go")) {
    $("btn-fs-go").addEventListener("click", () => loadFsPickerPath($("fs-path-input").value));
  }
  if ($("fs-path-input")) {
    $("fs-path-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        loadFsPickerPath($("fs-path-input").value);
      }
    });
  }
  if ($("fs-show-hidden")) {
    $("fs-show-hidden").addEventListener("change", () => loadFsPickerPath(fsPickerState.currentPath));
  }
  if ($("btn-fs-select")) {
    $("btn-fs-select").addEventListener("click", () => {
      if ($("set-lib-dir") && fsPickerState.currentPath) {
        $("set-lib-dir").value = fsPickerState.currentPath;
      }
      closeModal("modal-fs-picker");
    });
  }

  if (localStorage.getItem(TOKEN_KEY)) {
    loadBrowse("", { refreshDevices: true }).catch(() => {});
  }
})();
