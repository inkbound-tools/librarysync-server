(() => {
  const TOKEN_KEY = "lsync_token";
  const THEME_KEY = "lsync_theme";
  const VIEW_KEY = "lsync_view";
  const DEVICE_KEY = "lsync_device_id";
  const HINT_KEY = "lsync_split_hint_dismissed";
  const GiB = 1024 ** 3;
  const $ = (id) => document.getElementById(id);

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
  };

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
    coverTarget: "",
    coverPendingFile: null,
    coverPreviewBlob: null,
    scope: "all",
    format: "",
    view: localStorage.getItem(VIEW_KEY) || "grid",
    blobUrls: [],
    pendingForcePayload: null,
    dragItem: null,
    moveSrc: "",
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
    if ($("lang-select-login")) $("lang-select-login").value = cur;
    if ($("lang-select-app")) $("lang-select-app").value = cur;
  }

  function handleLanguageChange(lang) {
    i18n.setLang(lang);
    syncLangSelectors();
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

  function revokeList(arr) {
    while (arr.length) URL.revokeObjectURL(arr.pop());
  }

  function lockApp(errText = "") {
    localStorage.removeItem(TOKEN_KEY);
    revokeList(state.blobUrls);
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
    pool.push(u);
    return u;
  }

  async function downloadBook(relPath, filename) {
    try {
      const res = await apiFetch("/api/ui/file?download=1&path=" + encodeURIComponent(relPath));
      if (!res.ok) throw new Error(t("err.downloadFailed", { status: res.status }));
      const blob = await res.blob();
      const u = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = u;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(u), 2000);
    } catch (err) {
      showStatus(err.message, "err");
    }
  }

  const reader = window.LSyncReader.createReader({
    apiJson,
    fetchBlobUrl,
    downloadBook,
  });

  $("btn-preview-fs").addEventListener("click", () => reader.toggleFullscreen());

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

  function renderOverview(ov) {
    state.overview = ov;
    if (ov.device_id) {
      state.deviceId = ov.device_id;
      localStorage.setItem(DEVICE_KEY, ov.device_id);
    }
    $("hdr-title").textContent = ov.library_name || "LibrarySync";
    $("hdr-device").textContent = ov.device_name || "E-Reader";
    $("hdr-version").textContent = "v" + (ov.version || "1.1.0");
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
      upBtn.classList.toggle("hidden", !state.cwd);
      upBtn.disabled = !state.cwd;
    }
    const scopeTag = $("search-scope-tag");
    if (scopeTag) {
      scopeTag.textContent = state.cwd
        ? t("search.scopeFolder", { folder: state.cwd.split("/").pop() })
        : t("search.scopeRoot");
    }
    const el = $("breadcrumbs");
    el.textContent = "";
    state.breadcrumbs.forEach((b, idx) => {
      if (idx > 0) {
        const sep = document.createElement("span");
        sep.className = "muted";
        sep.textContent = "›";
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
    const source = state.searchQuery ? state.searchItems : state.items;
    return source.filter((it) => {
      if (state.scope === "selected" && it.sync_state === "unselected") return false;
      if (state.scope === "unselected" && it.sync_state !== "unselected") return false;
      if (state.scope === "folders" && !it.is_dir) return false;
      if (fmt) {
        if (it.is_dir) return false;
        if (fmt === "comic" && it.ext !== "cbz" && it.ext !== "cbr") return false;
        else if (fmt === "image" && !["png", "jpg", "jpeg", "webp"].includes(it.ext)) return false;
        else if (fmt !== "comic" && fmt !== "image" && it.ext !== fmt) return false;
      }
      return true;
    });
  }

  function makeToggle(item) {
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

  function coverUrl(relPath) {
    const bust = state.coverBust[relPath];
    return "/api/ui/cover?path=" + encodeURIComponent(relPath) + (bust ? "&v=" + encodeURIComponent(bust) : "");
  }

  function bumpCoverBust(relPath) {
    const now = Date.now();
    let cur = relPath;
    while (cur) {
      state.coverBust[cur] = now;
      if (!cur.includes("/")) break;
      cur = cur.slice(0, cur.lastIndexOf("/"));
    }
  }

  function attachCover(imgEl, relPath) {
    fetchBlobUrl(coverUrl(relPath), state.blobUrls)
      .then((u) => { imgEl.src = u; })
      .catch(() => {});
  }

  function bindDraggable(el, item) {
    const zoneName = item.sync_state === "unselected" ? "archive" : "synced";
    el.draggable = true;
    el.addEventListener("dragstart", (e) => {
      state.dragItem = { path: item.path, zone: zoneName };
      el.classList.add("dragging");
      if (e.dataTransfer) {
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", JSON.stringify(state.dragItem));
      }
    });
    el.addEventListener("dragend", () => {
      el.classList.remove("dragging");
      state.dragItem = null;
      document.querySelectorAll(".sync-zone.drag-over").forEach((z) => z.classList.remove("drag-over"));
    });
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
        card.className = "book-card " + (item.sync_state === "selected" ? "selected" : item.sync_state === "partial" ? "partial" : "");
        bindDraggable(card, item);

        const coverWrap = document.createElement("div");
        coverWrap.className = "cover-wrap";
        const img = document.createElement("img");
        img.alt = item.name;
        img.loading = "lazy";
        img.draggable = false;
        attachCover(img, item.path);
        coverWrap.appendChild(img);

        const tag = document.createElement("span");
        tag.className = "fmt-tag";
        tag.textContent = item.is_dir ? "DIR" : item.ext;
        coverWrap.appendChild(tag);

        if (item.is_dir && item.has_custom_cover) {
          const cBadge = document.createElement("span");
          cBadge.className = "custom-cover-badge";
          cBadge.title = t("cover.title");
          cBadge.appendChild(iconSvg("image", 11));
          coverWrap.appendChild(cBadge);
        }

        const openTarget = () => item.is_dir ? loadBrowse(item.path) : reader.open(item);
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
        const baseMeta = item.is_dir
          ? t("card.filesMeta", { count: item.files, size: fmtBytes(item.bytes) })
          : fmtBytes(item.bytes);
        meta.textContent = (state.searchQuery && item.parent_dir) ? `${item.parent_dir} · ${baseMeta}` : baseMeta;
        if (state.searchQuery && item.parent_dir) meta.title = "/" + item.parent_dir;

        const actions = document.createElement("div");
        actions.className = "card-actions";
        actions.appendChild(makeToggle(item));

        const btns = document.createElement("div");
        btns.className = "row";
        btns.style.gap = "3px";
        if (!item.is_dir && item.previewable) {
          const pBtn = document.createElement("button");
          pBtn.type = "button";
          pBtn.className = "xs";
          pBtn.append(iconSvg("book", 12), document.createTextNode(t("common.read")));
          pBtn.addEventListener("click", () => reader.open(item));
          btns.appendChild(pBtn);
        }
        if (item.is_dir) {
          const cBtn = document.createElement("button");
          cBtn.type = "button";
          cBtn.className = "xs";
          cBtn.title = t("cover.title");
          cBtn.append(iconSvg("image", 12), document.createTextNode(t("btn.cover")));
          cBtn.addEventListener("click", () => openCoverModal(item));
          btns.appendChild(cBtn);
        }
        const mBtn = document.createElement("button");
        mBtn.type = "button";
        mBtn.className = "xs";
        mBtn.title = t("card.moveTitle");
        mBtn.append(iconSvg("move", 12), document.createTextNode(t("common.move")));
        mBtn.addEventListener("click", () => openMoveModal(item));
        btns.appendChild(mBtn);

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
      { text: "", w: "42px" },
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
      bindDraggable(tr, item);

      const tdCov = document.createElement("td");
      const img = document.createElement("img");
      img.className = "thumb-sm";
      img.alt = "";
      img.draggable = false;
      attachCover(img, item.path);
      tdCov.appendChild(img);

      const tdName = document.createElement("td");
      const link = document.createElement("button");
      link.type = "button";
      link.className = "crumb";
      link.style.textAlign = "left";
      link.textContent = (item.is_dir ? t("list.folderPrefix") : "") + item.name;
      link.addEventListener("click", () => item.is_dir ? loadBrowse(item.path) : reader.open(item));
      tdName.appendChild(link);
      if (state.searchQuery && item.parent_dir) {
        const sub = document.createElement("div");
        sub.className = "muted mono";
        sub.style.fontSize = ".72rem";
        sub.style.paddingLeft = "7px";
        sub.textContent = "/" + item.parent_dir;
        tdName.appendChild(sub);
      }

      const tdSync = document.createElement("td");
      tdSync.appendChild(makeToggle(item));

      const tdType = document.createElement("td");
      tdType.className = "hide-sm mono";
      tdType.textContent = item.is_dir ? t("list.booksCount", { count: item.files }) : item.ext.toUpperCase();

      const tdSize = document.createElement("td");
      tdSize.className = "hide-sm mono";
      tdSize.textContent = fmtBytes(item.bytes);

      const tdAct = document.createElement("td");
      tdAct.style.textAlign = "right";
      const actRow = document.createElement("div");
      actRow.className = "row";
      actRow.style.justifyContent = "flex-end";
      actRow.style.gap = "5px";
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
      const mBtn = document.createElement("button");
      mBtn.type = "button";
      mBtn.className = "sm";
      mBtn.append(iconSvg("move", 14), document.createTextNode(t("common.move")));
      mBtn.addEventListener("click", () => openMoveModal(item));
      actRow.appendChild(mBtn);
      tdAct.appendChild(actRow);

      tr.append(tdCov, tdName, tdSync, tdType, tdSize, tdAct);
      tbody.appendChild(tr);
    }
    table.appendChild(tbody);
    return table;
  }

  function renderItems() {
    revokeList(state.blobUrls);
    const container = $("browser-container");
    container.textContent = "";
    const items = filteredItems();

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
      return;
    }

    if (state.scope === "selected" || state.scope === "unselected") {
      if (!items.length) {
        const p = document.createElement("p");
        p.className = "muted";
        p.style.padding = "24px 4px";
        p.textContent = t("zone.noMatches");
        container.appendChild(p);
        return;
      }
      container.appendChild(renderItemCollection(items));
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

    const syncedItems = items.filter((it) => it.sync_state === "selected" || it.sync_state === "partial");
    const archiveItems = items.filter((it) => it.sync_state === "unselected");
    const syncedBytes = syncedItems.reduce((acc, it) => acc + (it.selected_bytes != null ? it.selected_bytes : it.bytes || 0), 0);
    const archiveBytes = archiveItems.reduce((acc, it) => acc + (it.bytes || 0), 0);

    // Zone 1: Above the line (On E-Reader)
    const zone1 = document.createElement("section");
    zone1.className = "sync-zone zone-synced";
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
    zone2.className = "sync-zone zone-archive";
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
  }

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
      renderItems();
    } catch (err) {
      showStatus(err.message, "err");
    }
  }

  async function loadBrowse(relPath = state.cwd) {
    clearSearchState();
    let data;
    try {
      data = await apiJson("/api/ui/browse?path=" + encodeURIComponent(relPath) + "&device=" + encodeURIComponent(state.deviceId || "default"));
    } catch (err) {
      if (err.status === 404 && state.deviceId !== "default") {
        state.deviceId = "default";
        localStorage.setItem(DEVICE_KEY, "default");
        data = await apiJson("/api/ui/browse?path=" + encodeURIComponent(relPath) + "&device=default");
      } else {
        throw err;
      }
    }
    state.cwd = data.path;
    state.items = data.items || [];
    state.breadcrumbs = data.breadcrumbs || [];
    $("auth-view").classList.add("hidden");
    $("app-view").classList.remove("hidden");
    renderOverview(data.overview);
    await refreshDevices();
    renderBreadcrumbs();
    renderItems();
    schedulePoll();
  }

  async function refreshCurrentView() {
    if (state.searchQuery) {
      const ov = await apiJson("/api/ui/overview" + devQuery());
      renderOverview(ov);
      await refreshDevices();
      await runSearch(state.searchQuery);
    } else {
      await loadBrowse(state.cwd);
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

  // Add Device Modal
  function openAddDeviceModal() {
    const ov = state.overview || {};
    $("add-dev-msg").classList.add("hidden");
    $("add-dev-name").value = "";
    const presetSel = $("add-dev-preset");
    presetSel.textContent = "";
    for (const [k, p] of Object.entries(ov.presets || {})) {
      const opt = document.createElement("option");
      opt.value = k;
      opt.textContent = p.label;
      presetSel.appendChild(opt);
    }
    presetSel.value = "custom";
    $("add-dev-max-gb").value = "32";
    $("add-dev-res-gb").value = "3";
    $("add-dev-parallel").value = "4";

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
    $("modal-add-device").classList.remove("hidden");
    setTimeout(() => $("add-dev-name").focus(), 30);
  }

  $("add-dev-preset").addEventListener("change", () => {
    const ov = state.overview;
    const val = $("add-dev-preset").value;
    const p = ov && ov.presets && ov.presets[val];
    if (p && val !== "custom") {
      $("add-dev-max-gb").value = Math.round(p.max_bytes / GiB);
      $("add-dev-res-gb").value = Math.round(p.reserve_bytes / GiB);
    }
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
      await loadBrowse(state.cwd);
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "msg err";
      msg.classList.remove("hidden");
    }
  });

  // Upload workflow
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
          const pct = Math.round((ev.loaded / ev.total) * 100);
          $("upload-progress-label").textContent = t("up.uploading", { idx: idx + 1, total, name: file.name });
          $("upload-progress-pct").textContent = pct + "%";
          $("upload-progress-fill").style.width = pct + "%";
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

  async function handleUploadFiles(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    const msg = $("upload-msg");
    msg.classList.add("hidden");
    $("upload-progress-wrap").classList.remove("hidden");
    const autoSync = $("upload-autosync").checked;
    const warnings = [];
    try {
      for (let i = 0; i < files.length; i++) {
        const res = await uploadSingleFile(files[i], state.cwd || "", autoSync, i, files.length);
        if (res.warning) warnings.push(res.warning);
      }
      msg.textContent = warnings.length
        ? t("up.doneWarn", { count: files.length, warn: warnings[0] })
        : t("up.done", { count: files.length });
      msg.className = "msg " + (warnings.length ? "warn" : "ok");
      msg.classList.remove("hidden");
      await loadBrowse(state.cwd);
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "msg err";
      msg.classList.remove("hidden");
    }
  }

  $("btn-open-upload").addEventListener("click", () => {
    const devName = (state.overview && state.overview.device_name) || "E-Reader";
    $("upload-target-dir").textContent = state.cwd ? "/" + state.cwd : "/";
    $("upload-autosync-label").textContent = t("up.autosync", { device: devName });
    $("upload-msg").classList.add("hidden");
    $("upload-progress-wrap").classList.add("hidden");
    $("upload-file-input").value = "";
    $("modal-upload").classList.remove("hidden");
  });
  const upDrop = $("upload-drop");
  upDrop.addEventListener("click", () => $("upload-file-input").click());
  $("upload-file-input").addEventListener("change", (e) => handleUploadFiles(e.target.files));
  upDrop.addEventListener("dragover", (e) => { e.preventDefault(); upDrop.classList.add("drag-over"); });
  upDrop.addEventListener("dragleave", () => upDrop.classList.remove("drag-over"));
  upDrop.addEventListener("drop", (e) => {
    e.preventDefault();
    upDrop.classList.remove("drag-over");
    handleUploadFiles(e.dataTransfer && e.dataTransfer.files);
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
      await loadBrowse(state.cwd);
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "msg err";
      msg.classList.remove("hidden");
    }
  });

  // Move Item
  async function openMoveModal(item) {
    state.moveSrc = item.path;
    $("move-src-label").textContent = item.path;
    $("move-msg").classList.add("hidden");
    const sel = $("move-dst-select");
    sel.textContent = "";
    const candidates = [{ label: t("move.rootLabel"), value: "" }];
    if (state.cwd && state.cwd.includes("/")) {
      const parent = state.cwd.slice(0, state.cwd.lastIndexOf("/"));
      candidates.push({ label: `.. (/${parent})`, value: parent });
    }
    for (const it of state.items) {
      if (it.is_dir && it.path !== item.path) {
        candidates.push({ label: "/" + it.path, value: it.path });
      }
    }
    try {
      const rootData = await apiJson("/api/ui/browse?path=" + "&device=" + encodeURIComponent(state.deviceId || "default"));
      for (const it of (rootData.items || [])) {
        if (it.is_dir && it.path !== item.path && !candidates.some((c) => c.value === it.path)) {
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
    try {
      const res = await apiJson("/api/ui/move", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ src: state.moveSrc, dst_dir: $("move-dst-input").value.trim(), device_id: state.deviceId }),
      });
      $("modal-move").classList.add("hidden");
      showStatus(t("move.done", { dst: res.dst }), "ok");
      await loadBrowse(state.cwd);
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "msg err";
      msg.classList.remove("hidden");
    }
  });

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
    fetchBlobUrl(coverUrl(item.path), state.blobUrls)
      .then((u) => {
        if (!state.coverPendingFile) $("cover-preview-img").src = u;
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
    }
  }

  // Keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : "";
    const inInput = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
    if (e.key === "Escape") {
      if (document.fullscreenElement) return;
      const openModals = Array.from(document.querySelectorAll(".modal-backdrop:not(.hidden)"));
      if (openModals.length) {
        closeModal(openModals[openModals.length - 1].id);
      }
      return;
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
  $("btn-select-all").addEventListener("click", () => sendSelection({ action: "all" }));
  $("btn-clear-all").addEventListener("click", () => sendSelection({ action: "clear" }));
  $("search-input").addEventListener("input", () => {
    const raw = $("search-input").value;
    const q = raw.trim();
    $("btn-clear-search").classList.toggle("hidden", !raw);
    if (state.searchTimer) clearTimeout(state.searchTimer);
    if (!q) {
      state.searchQuery = "";
      state.searchItems = [];
      state.searchTruncated = false;
      renderItems();
      return;
    }
    state.searchTimer = setTimeout(() => runSearch(q), 180);
  });
  $("btn-clear-search").addEventListener("click", () => {
    clearSearchState();
    renderItems();
    $("search-input").focus();
  });
  $("filter-format").addEventListener("change", (e) => { state.format = e.target.value; renderItems(); });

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
    $("set-lib-name").value = ov.library_name || "";
    $("set-dev-name").value = ov.device_name || "";
    $("set-max-gb").value = Math.round((ov.max_bytes || 40 * GiB) / GiB);
    $("set-res-gb").value = Math.round((ov.reserve_bytes || 0) / GiB);
    $("set-parallel").value = ov.parallel_downloads || 4;
    $("set-ignore-paths").value = Array.isArray(ov.ignore_paths) ? ov.ignore_paths.join("\n") : "";

    const isDefault = !!ov.is_default;
    $("btn-rotate-token").textContent = isDefault ? t("settings.rotateMaster") : t("settings.rotateDevice");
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
      const ov = await apiJson("/api/ui/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          device_id: state.deviceId,
          library_name: $("set-lib-name").value.trim(),
          device_name: $("set-dev-name").value.trim(),
          preset: $("set-preset").value,
          max_bytes: Number($("set-max-gb").value) * GiB,
          reserve_bytes: Number($("set-res-gb").value) * GiB,
          parallel_downloads: Number($("set-parallel").value),
          ignore_paths: ignorePaths,
        }),
      });
      $("set-ignore-paths").value = Array.isArray(ov.ignore_paths) ? ov.ignore_paths.join("\n") : "";
      renderOverview(ov);
      try {
        await loadBrowse(state.cwd);
      } catch (browseErr) {
        if (state.cwd) {
          await loadBrowse("");
        } else {
          throw browseErr;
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

  $("btn-rotate-token").addEventListener("click", async () => {
    const ov = state.overview;
    if (!ov) return;
    if (ov.is_default) {
      if (!confirm(t("settings.confirmRotateMaster"))) return;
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
    } else {
      if (!confirm(t("settings.confirmRotateDevice", { name: ov.device_name }))) return;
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
    }
  });

  $("btn-delete-device").addEventListener("click", async () => {
    const ov = state.overview;
    if (!ov || ov.is_default) return;
    if (!confirm(t("dev.confirmDelete", { name: ov.device_name }))) return;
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
      await loadBrowse(state.cwd);
    } catch (err) {
      $("settings-msg").textContent = err.message;
      $("settings-msg").className = "msg err";
      $("settings-msg").classList.remove("hidden");
    }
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

  $("btn-pair-rotate").addEventListener("click", async () => {
    const name = (lastPairing && lastPairing.device_name) || state.deviceId;
    if (!confirm(t("settings.confirmRotateDevice", { name }))) return;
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

  if (localStorage.getItem(TOKEN_KEY)) {
    loadBrowse("").catch(() => {});
  }
})();
