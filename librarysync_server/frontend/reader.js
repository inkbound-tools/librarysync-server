(() => {
  const EPUB_PREFS_KEY = "lsync_epub_prefs";
  const COMIC_PREFS_KEY = "lsync_comic_prefs";

  function $(id) {
    return document.getElementById(id);
  }

  function t(key, vars) {
    return window.LSyncI18n ? window.LSyncI18n.t(key, vars) : key;
  }

  function loadJsonPref(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? Object.assign({}, fallback, JSON.parse(raw)) : Object.assign({}, fallback);
    } catch (_) {
      return Object.assign({}, fallback);
    }
  }

  function saveJsonPref(key, val) {
    try { localStorage.setItem(key, JSON.stringify(val)); } catch (_) {}
  }

  function savePosition(relPath, pos) {
    try { localStorage.setItem("lsync_pos:" + relPath, String(pos)); } catch (_) {}
  }

  function loadPosition(relPath, fallback = 0) {
    try {
      const v = parseInt(localStorage.getItem("lsync_pos:" + relPath) || "", 10);
      return Number.isFinite(v) && v >= 0 ? v : fallback;
    } catch (_) {
      return fallback;
    }
  }

  function revokeList(arr) {
    while (arr.length) URL.revokeObjectURL(arr.pop());
  }

  function createReader(deps) {
    const readerState = {
      previewUrls: [],
      comicState: null,
      epubState: null,
      pdfState: null,
    };

    function reset() {
      revokeList(readerState.previewUrls);
      if (readerState.comicState && readerState.comicState.observer) {
        readerState.comicState.observer.disconnect();
      }
      readerState.comicState = null;
      readerState.epubState = null;
      readerState.pdfState = null;
    }

    function toggleFullscreen() {
      const dlg = $("preview-dialog");
      if (!dlg) return;
      try {
        if (!document.fullscreenElement) {
          if (dlg.requestFullscreen) dlg.requestFullscreen().catch(() => {});
        } else if (document.exitFullscreen) {
          document.exitFullscreen().catch(() => {});
        }
      } catch (_) {}
    }

    async function fetchComicPageUrl(cs, pageIdx) {
      if (pageIdx < 0 || pageIdx >= cs.pages) return null;
      if (cs.cache.has(pageIdx)) return cs.cache.get(pageIdx);
      const p = deps.fetchBlobUrl(
        `/api/ui/preview?path=${encodeURIComponent(cs.path)}&page=${pageIdx}`,
        readerState.previewUrls
      ).then((u) => {
        cs.cache.set(pageIdx, u);
        return u;
      });
      cs.cache.set(pageIdx, p);
      return p;
    }

    async function renderComic(container) {
      const cs = readerState.comicState;
      if (!cs || cs.pages <= 0) {
        container.textContent = "";
        const p = document.createElement("p");
        p.className = "muted";
        p.textContent = t("reader.noPages");
        container.appendChild(p);
        return;
      }
      if (cs.observer) {
        cs.observer.disconnect();
        cs.observer = null;
      }
      savePosition(cs.path, cs.page);
      saveJsonPref(COMIC_PREFS_KEY, { mode: cs.mode, dir: cs.dir, fit: cs.fit, zoom: cs.zoom });

      container.innerHTML = `
        <div class="reader-toolbar">
          <div class="row">
            <button id="comic-prev" type="button" class="sm"></button>
            <span id="comic-counter" class="mono"></span>
            <button id="comic-next" type="button" class="sm"></button>
            <input id="comic-scrub" type="range" min="0" max="${cs.pages - 1}" value="${cs.page}" style="width:140px;padding:0">
          </div>
          <div class="row">
            <select id="comic-mode"></select>
            <button id="comic-dir" type="button" class="sm"></button>
            <select id="comic-fit"></select>
            <select id="comic-zoom" class="${cs.fit === "zoom" ? "" : "hidden"}">
              <option value="60">60%</option>
              <option value="80">80%</option>
              <option value="100">100%</option>
              <option value="125">125%</option>
              <option value="150">150%</option>
              <option value="175">175%</option>
              <option value="200">200%</option>
            </select>
          </div>
        </div>
        <div id="comic-stage" class="reader-stage"></div>`;

      $("comic-prev").textContent = t("reader.prev");
      $("comic-next").textContent = t("reader.next");
      $("comic-counter").textContent = t("reader.pageOf", { cur: cs.page + 1, total: cs.pages });
      $("comic-dir").textContent = cs.dir === "rtl" ? t("reader.dirRtl") : t("reader.dirLtr");

      const modeSel = $("comic-mode");
      [
        ["single", t("reader.modeSingle")],
        ["spread", t("reader.modeSpread")],
        ["scroll", t("reader.modeScroll")],
      ].forEach(([val, lbl]) => {
        const opt = document.createElement("option");
        opt.value = val;
        opt.textContent = lbl;
        modeSel.appendChild(opt);
      });
      modeSel.value = cs.mode;

      const fitSel = $("comic-fit");
      [
        ["fit-height", t("reader.fitHeight")],
        ["fit-width", t("reader.fitWidth")],
        ["zoom", t("reader.fitZoom")],
      ].forEach(([val, lbl]) => {
        const opt = document.createElement("option");
        opt.value = val;
        opt.textContent = lbl;
        fitSel.appendChild(opt);
      });
      fitSel.value = cs.fit;
      $("comic-zoom").value = String(cs.zoom);

      const step = cs.mode === "spread" ? 2 : 1;
      const goPrev = () => {
        if (cs.page > 0) {
          cs.page = Math.max(0, cs.page - step);
          renderComic(container);
        }
      };
      const goNext = () => {
        if (cs.page < cs.pages - 1) {
          cs.page = Math.min(cs.pages - 1, cs.page + step);
          renderComic(container);
        }
      };
      cs.goPrev = goPrev;
      cs.goNext = goNext;

      $("comic-prev").disabled = cs.page <= 0;
      $("comic-next").disabled = cs.page >= cs.pages - 1;
      $("comic-prev").onclick = goPrev;
      $("comic-next").onclick = goNext;
      $("comic-scrub").oninput = (e) => {
        $("comic-counter").textContent = t("reader.pageOf", { cur: Number(e.target.value) + 1, total: cs.pages });
      };
      $("comic-scrub").onchange = (e) => {
        cs.page = Number(e.target.value);
        renderComic(container);
      };
      modeSel.onchange = (e) => { cs.mode = e.target.value; renderComic(container); };
      $("comic-dir").onclick = () => { cs.dir = cs.dir === "rtl" ? "ltr" : "rtl"; renderComic(container); };
      fitSel.onchange = (e) => { cs.fit = e.target.value; renderComic(container); };
      $("comic-zoom").onchange = (e) => { cs.zoom = Number(e.target.value); renderComic(container); };

      const stage = $("comic-stage");

      if (cs.mode === "scroll") {
        const list = document.createElement("div");
        list.className = "comic-scroll-list";
        const slots = [];
        for (let i = 0; i < cs.pages; i++) {
          const slot = document.createElement("div");
          slot.className = "comic-scroll-slot";
          slot.dataset.page = String(i);
          const span = document.createElement("span");
          span.className = "muted";
          span.textContent = t("reader.loadingPage", { n: i + 1 });
          slot.appendChild(span);
          list.appendChild(slot);
          slots.push(slot);
        }
        stage.appendChild(list);

        const loadSlot = async (slot, idx) => {
          if (slot.dataset.loaded) return;
          slot.dataset.loaded = "1";
          try {
            const u = await fetchComicPageUrl(cs, idx);
            if (!u || readerState.comicState !== cs) return;
            slot.textContent = "";
            const img = document.createElement("img");
            img.src = u;
            img.alt = t("reader.pageOf", { cur: idx + 1, total: cs.pages });
            if (cs.fit === "zoom") img.style.width = cs.zoom + "%";
            else if (cs.fit === "fit-width") img.style.width = "100%";
            else img.style.maxHeight = "calc(94vh - 155px)";
            slot.appendChild(img);
          } catch (_) {}
        };

        const obs = new IntersectionObserver((entries) => {
          for (const ent of entries) {
            if (ent.isIntersecting) {
              const idx = Number(ent.target.dataset.page);
              loadSlot(ent.target, idx);
              if (idx + 1 < cs.pages) loadSlot(slots[idx + 1], idx + 1);
              cs.page = idx;
              savePosition(cs.path, idx);
              const ctr = $("comic-counter");
              const scrub = $("comic-scrub");
              if (ctr) ctr.textContent = t("reader.pageOf", { cur: idx + 1, total: cs.pages });
              if (scrub) scrub.value = String(idx);
            }
          }
        }, { root: stage, rootMargin: "400px 0px" });
        cs.observer = obs;
        slots.forEach((s) => obs.observe(s));
        if (slots[cs.page]) {
          await loadSlot(slots[cs.page], cs.page);
          slots[cs.page].scrollIntoView({ block: "start" });
        }
        return;
      }

      const wrap = document.createElement("div");
      wrap.className = `comic-page-wrap ${cs.fit === "zoom" ? "" : cs.fit} ${cs.mode === "spread" ? "spread" : ""} ${cs.dir}`;
      const indices = cs.mode === "spread" && cs.page + 1 < cs.pages ? [cs.page, cs.page + 1] : [cs.page];

      const leftZone = document.createElement("div");
      leftZone.className = "comic-click-zone comic-click-left";
      leftZone.title = cs.dir === "rtl" ? t("reader.nextPage") : t("reader.prevPage");
      leftZone.onclick = () => (cs.dir === "rtl" ? goNext() : goPrev());

      const rightZone = document.createElement("div");
      rightZone.className = "comic-click-zone comic-click-right";
      rightZone.title = cs.dir === "rtl" ? t("reader.prevPage") : t("reader.nextPage");
      rightZone.onclick = () => (cs.dir === "rtl" ? goPrev() : goNext());

      wrap.append(leftZone, rightZone);
      stage.appendChild(wrap);

      const urls = await Promise.all(indices.map((i) => fetchComicPageUrl(cs, i)));
      if (readerState.comicState !== cs) return;
      urls.forEach((u, pos) => {
        if (!u) return;
        const img = document.createElement("img");
        img.src = u;
        img.alt = t("reader.pageOf", { cur: indices[pos] + 1, total: cs.pages });
        if (cs.fit === "zoom") {
          img.style.width = (cs.mode === "spread" ? cs.zoom / 2 : cs.zoom) + "%";
          img.style.maxWidth = "none";
        }
        wrap.appendChild(img);
      });

      const preloadStart = cs.page + indices.length;
      if (preloadStart < cs.pages) fetchComicPageUrl(cs, preloadStart).catch(() => {});
      if (cs.mode === "spread" && preloadStart + 1 < cs.pages) fetchComicPageUrl(cs, preloadStart + 1).catch(() => {});
    }

    async function renderEpub(container) {
      const es = readerState.epubState;
      if (!es) return;
      saveJsonPref(EPUB_PREFS_KEY, { font: es.font, size: es.size });

      if (!es.chapterCount) {
        container.innerHTML = `<div class="row" style="align-items:flex-start;gap:18px">
          <img id="epub-prev-cov" style="width:160px;border-radius:10px;border:1px solid var(--line)" alt="">
          <div class="grow">
            <h3 id="epub-t"></h3>
            <div id="epub-a" class="muted" style="margin:4px 0 10px"></div>
            <p id="epub-d" style="margin:0 0 12px"></p>
            <p id="epub-none" class="muted"></p>
          </div>
        </div>`;
        $("epub-t").textContent = es.title;
        $("epub-a").textContent = es.author ? t("reader.author", { author: es.author }) : "";
        $("epub-d").textContent = es.description || t("reader.noDesc");
        $("epub-none").textContent = t("reader.noEpubChap");
        deps.fetchBlobUrl("/api/ui/cover?path=" + encodeURIComponent(es.path), readerState.previewUrls)
          .then((u) => { const el = $("epub-prev-cov"); if (el) el.src = u; })
          .catch(() => {});
        return;
      }

      savePosition(es.path, es.chapter);
      container.innerHTML = `
        <div class="reader-toolbar">
          <div class="row">
            <button id="epub-prev" type="button" class="sm"></button>
            <select id="epub-chap-sel" style="max-width:340px"></select>
            <button id="epub-next" type="button" class="sm"></button>
          </div>
          <div class="row">
            <button id="epub-font" type="button" class="sm"></button>
            <button id="epub-fminus" type="button" class="sm">A-</button>
            <span id="epub-fsize" class="mono">${es.size}px</span>
            <button id="epub-fplus" type="button" class="sm">A+</button>
          </div>
        </div>
        <div class="epub-body" id="epub-scroll">
          <div class="muted" style="margin-bottom:10px;font-size:.82rem" id="epub-meta-line"></div>
          <div id="epub-reader-body" class="epub-content ${es.font}" style="font-size:${es.size}px"></div>
        </div>`;

      $("epub-prev").textContent = t("reader.prevChap");
      $("epub-next").textContent = t("reader.nextChap");
      $("epub-font").textContent = es.font === "serif" ? t("reader.serif") : t("reader.sans");
      $("epub-reader-body").textContent = t("reader.loadingChap");
      $("epub-meta-line").textContent = es.author ? `${es.title} — ${es.author}` : es.title;

      const sel = $("epub-chap-sel");
      es.chapters.forEach((chTitle, idx) => {
        const opt = document.createElement("option");
        opt.value = String(idx);
        opt.textContent = `${idx + 1}. ${chTitle}`;
        sel.appendChild(opt);
      });
      sel.value = String(es.chapter);

      const goPrev = () => { if (es.chapter > 0) { es.chapter--; renderEpub(container); } };
      const goNext = () => { if (es.chapter < es.chapterCount - 1) { es.chapter++; renderEpub(container); } };
      es.goPrev = goPrev;
      es.goNext = goNext;

      $("epub-prev").disabled = es.chapter <= 0;
      $("epub-next").disabled = es.chapter >= es.chapterCount - 1;
      $("epub-prev").onclick = goPrev;
      $("epub-next").onclick = goNext;
      sel.onchange = (e) => { es.chapter = Number(e.target.value); renderEpub(container); };
      $("epub-font").onclick = () => {
        es.font = es.font === "serif" ? "sans" : "serif";
        saveJsonPref(EPUB_PREFS_KEY, { font: es.font, size: es.size });
        $("epub-font").textContent = es.font === "serif" ? t("reader.serif") : t("reader.sans");
        const bodyEl = $("epub-reader-body");
        if (bodyEl) bodyEl.className = "epub-content " + es.font;
      };
      const updateFontSize = (delta) => {
        es.size = Math.min(28, Math.max(12, es.size + delta));
        saveJsonPref(EPUB_PREFS_KEY, { font: es.font, size: es.size });
        $("epub-fsize").textContent = es.size + "px";
        const bodyEl = $("epub-reader-body");
        if (bodyEl) bodyEl.style.fontSize = es.size + "px";
      };
      $("epub-fminus").onclick = () => updateFontSize(-2);
      $("epub-fplus").onclick = () => updateFontSize(2);

      try {
        const ch = await deps.apiJson(`/api/ui/preview?path=${encodeURIComponent(es.path)}&chapter=${es.chapter}`);
        if (readerState.epubState !== es) return;
        const bodyEl = $("epub-reader-body");
        if (bodyEl) {
          if (ch.html) {
            bodyEl.innerHTML = ch.html;
          } else {
            bodyEl.textContent = "";
            const p = document.createElement("p");
            p.className = "muted";
            p.textContent = t("reader.emptyChap");
            bodyEl.appendChild(p);
          }
        }
        const scroller = $("epub-scroll");
        if (scroller) scroller.scrollTop = 0;
      } catch (err) {
        const bodyEl = $("epub-reader-body");
        if (bodyEl) {
          bodyEl.textContent = "";
          const d = document.createElement("div");
          d.className = "msg err";
          d.textContent = err.message;
          bodyEl.appendChild(d);
        }
      }
    }

    async function open(item) {
      reset();
      $("preview-title").textContent = item.name;
      $("btn-preview-dl").onclick = () => deps.downloadBook(item.path, item.name);
      const body = $("preview-body");
      body.textContent = "";
      const loadingP = document.createElement("p");
      loadingP.className = "muted";
      loadingP.textContent = t("reader.loadingPreview");
      body.appendChild(loadingP);
      $("modal-preview").classList.remove("hidden");

      try {
        const info = await deps.apiJson("/api/ui/preview?info=1&path=" + encodeURIComponent(item.path));
        body.textContent = "";
        if (info.kind === "pdf") {
          const streamUrl = info.stream_url || ("/api/ui/file?download=0&path=" + encodeURIComponent(item.path));
          const u = await deps.fetchBlobUrl(streamUrl, readerState.previewUrls);
          readerState.pdfState = { url: u, path: item.path };
          const tb = document.createElement("div");
          tb.className = "reader-toolbar";
          const lbl = document.createElement("span");
          lbl.className = "muted";
          lbl.textContent = info.is_notebook
            ? t("reader.notebookDoc", { pages: info.pages || 1 })
            : t("reader.pdfDoc");
          const row = document.createElement("div");
          row.className = "row";
          const bNew = document.createElement("button");
          bNew.type = "button";
          bNew.className = "sm";
          bNew.textContent = t("reader.newTab");
          bNew.onclick = () => window.open(u, "_blank", "noopener");
          const bFs = document.createElement("button");
          bFs.type = "button";
          bFs.className = "sm";
          bFs.textContent = t("common.fullscreen");
          bFs.onclick = toggleFullscreen;
          const bDl = document.createElement("button");
          bDl.type = "button";
          bDl.className = "sm";
          bDl.textContent = t("common.download");
          bDl.onclick = () => deps.downloadBook(item.path, item.name);
          row.append(bNew, bFs, bDl);
          tb.append(lbl, row);

          const frame = document.createElement("iframe");
          frame.className = "reader-frame";
          frame.src = u;
          body.append(tb, frame);
        } else if (info.kind === "image") {
          const u = await deps.fetchBlobUrl("/api/ui/file?download=0&path=" + encodeURIComponent(item.path), readerState.previewUrls);
          const stage = document.createElement("div");
          stage.className = "reader-stage";
          const img = document.createElement("img");
          img.className = "reader-img";
          img.src = u;
          stage.appendChild(img);
          body.appendChild(stage);
        } else if (info.kind === "comic") {
          const prefs = loadJsonPref(COMIC_PREFS_KEY, { mode: "single", dir: "ltr", fit: "fit-height", zoom: 100 });
          const total = info.pages || 0;
          const savedPage = Math.min(Math.max(0, loadPosition(item.path, 0)), Math.max(0, total - 1));
          readerState.comicState = {
            path: item.path,
            page: savedPage,
            pages: total,
            mode: prefs.mode,
            dir: prefs.dir,
            fit: prefs.fit,
            zoom: prefs.zoom,
            cache: new Map(),
            observer: null,
          };
          renderComic(body);
        } else if (info.kind === "text") {
          const pre = document.createElement("pre");
          pre.className = "reader-text";
          pre.textContent = info.text || "";
          body.appendChild(pre);
        } else if (info.kind === "epub") {
          const prefs = loadJsonPref(EPUB_PREFS_KEY, { font: "serif", size: 17 });
          const count = info.chapter_count || (info.chapters ? info.chapters.length : 0);
          const savedChap = Math.min(Math.max(0, loadPosition(item.path, 0)), Math.max(0, count - 1));
          readerState.epubState = {
            path: item.path,
            title: info.title || item.name,
            author: info.author || "",
            description: info.description || "",
            chapters: info.chapters || [],
            chapterCount: count,
            chapter: savedChap,
            font: prefs.font,
            size: prefs.size,
          };
          renderEpub(body);
        } else {
          const p = document.createElement("p");
          p.className = "muted";
          p.textContent = t("reader.unsupported");
          body.appendChild(p);
        }
      } catch (err) {
        body.textContent = "";
        const d = document.createElement("div");
        d.className = "msg err";
        d.textContent = err.message;
        body.appendChild(d);
      }
    }

    function handleKeydown(e) {
      if (e.key === "f" || e.key === "F") {
        e.preventDefault();
        toggleFullscreen();
        return true;
      }
      if (readerState.comicState) {
        const cs = readerState.comicState;
        if (e.key === "ArrowLeft") {
          e.preventDefault();
          if (cs.dir === "rtl") cs.goNext && cs.goNext();
          else cs.goPrev && cs.goPrev();
          return true;
        }
        if (e.key === "ArrowRight") {
          e.preventDefault();
          if (cs.dir === "rtl") cs.goPrev && cs.goPrev();
          else cs.goNext && cs.goNext();
          return true;
        }
        if (e.key === " ") {
          e.preventDefault();
          if (cs.mode === "scroll") {
            const st = $("comic-stage");
            if (st) st.scrollBy({ top: st.clientHeight * 0.85, behavior: "smooth" });
          } else {
            cs.goNext && cs.goNext();
          }
          return true;
        }
      } else if (readerState.epubState) {
        const es = readerState.epubState;
        if (e.key === "ArrowLeft") {
          e.preventDefault();
          es.goPrev && es.goPrev();
          return true;
        }
        if (e.key === "ArrowRight") {
          e.preventDefault();
          es.goNext && es.goNext();
          return true;
        }
      }
      return false;
    }

    return {
      open,
      reset,
      toggleFullscreen,
      handleKeydown,
    };
  }

  window.LSyncReader = { createReader };
})();
