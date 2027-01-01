(() => {
  "use strict";

  const PAGE = document.body.dataset.page || "downloads";
  const ASSET_BASE = document.body.dataset.base || ".";
  const IS_FILE_PROTOCOL = window.location.protocol === "file:";

  if (IS_FILE_PROTOCOL) {
    // Local file:// browsing cannot auto-resolve directory URLs to index.html
    document.querySelectorAll('a[href$="/"]').forEach((link) => {
      const href = link.getAttribute("href") || "";
      if (!/^https?:\/\//i.test(href)) {
        link.setAttribute("href", `${href}index.html`);
      }
    });
  } else if (/\/index\.html$/i.test(window.location.pathname) && window.history?.replaceState) {
    // Keep clean extensionless URLs on GitHub Pages / HTTP servers
    const cleanPath = window.location.pathname.replace(/\/index\.html$/i, "/");
    window.history.replaceState(null, "", cleanPath + window.location.search + window.location.hash);
  }

  const CONFIG = {
    owner: "sokojames",
    repo: "nyimbo",
    apiBase: "https://api.github.com",
    perPage: 100,
    maxPages: 10,
    cacheTtlMs: 5 * 60 * 1000,
    cacheKey: "nyimbo_releases_cache_v7",
    themeKey: "nyimbo_site_theme_v3",
    soundKey: "nyimbo_home_sound_v1",
  };

  const state = {
    releases: [],
    source: "loading",
    tagFilter: "all",
    osFilter: "all",
    lightboxIndex: 0,
    announceDismissed: false,
  };

  const numFmt = new Intl.NumberFormat();
  const dateFmt = new Intl.DateTimeFormat(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });

  const byId = (id) => document.getElementById(id);
  let toastTimer = null;

  /* ---------------- Actual OS & Distro SVG Logos ---------------- */

  const LOGOS = {
    windows: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="2" y="2" width="9.4" height="9.4" rx="1.2" fill="#0078D4"/><rect x="12.6" y="2" width="9.4" height="9.4" rx="1.2" fill="#0078D4"/><rect x="2" y="12.6" width="9.4" height="9.4" rx="1.2" fill="#0078D4"/><rect x="12.6" y="12.6" width="9.4" height="9.4" rx="1.2" fill="#0078D4"/></svg>`,
    parrot: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="11" fill="#0B1921"/><path fill="#15E0ED" d="M12 0A12 12 0 0 0 0 12a12 12 0 0 0 12 12 12 12 0 0 0 12-12A12 12 0 0 0 12 0Zm6.267 2.784L13.03 5.54l8.05-.179-8.05 3.333-2.154 2.688 5.007 9.038-1.536-1.605 1.645 3.456-4.937-5.527-6.268-6.28L2.77 12.11l.7-3.442 4.018-.261.823-4.06Z"/></svg>`,
    ubuntu: `<svg viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="15" fill="#E95420"/><circle cx="16" cy="16" r="6.8" fill="none" stroke="#fff" stroke-width="2.4"/><circle cx="22.8" cy="11.2" r="2.2" fill="#fff"/><circle cx="22.8" cy="20.8" r="2.2" fill="#fff"/><circle cx="8.6" cy="16" r="2.2" fill="#fff"/></svg>`,
    debian: `<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M19.7 5.2c-6.8-1.4-13.4 3.1-14.2 10.1-.8 6.8 4.1 12.6 10.7 12.6 4.9 0 8.5-3.4 8.5-7.7 0-3.7-2.6-6.4-6.2-6.4-2.8 0-4.9 2-4.9 4.4 0 1.8 1.2 3.1 2.9 3.1 1.3 0 2.2-.8 2.2-1.9 0-.8-.5-1.4-1.3-1.6" fill="none" stroke="#D70A53" stroke-width="2.6" stroke-linecap="round"/></svg>`,
    kali: `<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="#268BEE" d="M12.778 5.943s-1.97-.13-5.327.92c-3.42 1.07-5.36 2.587-5.36 2.587s5.098-2.847 10.852-3.008zm7.351 3.095l.257-.017s-1.468-1.78-4.278-2.648c1.58.642 2.954 1.493 4.021 2.665zm.42.74c.039-.068.166.217.263.337.004.024.01.039-.045.027-.005-.025-.013-.032-.013-.032s-.135-.08-.177-.137c-.041-.057-.049-.157-.028-.195zm3.448 8.479s.312-3.578-5.31-4.403a18.277 18.277 0 0 0-2.524-.187c-4.506.06-4.67-5.197-1.275-5.462 1.407-.116 3.087.643 4.73 1.408-.007.204.002.385.136.552.134.168.648.35.813.445.164.094.691.43 1.014.85.07-.131.654-.512.654-.512s-.14.003-.465-.119c-.326-.122-.713-.49-.722-.511-.01-.022-.015-.055.06-.07.059-.049-.072-.207-.13-.265-.058-.058-.445-.716-.454-.73-.009-.016-.012-.031-.04-.05-.085-.027-.46.04-.46.04s-.575-.283-.774-.893c.003.107-.099.224 0 .469-.3-.127-.558-.344-.762-.88-.12.305 0 .499 0 .499s-.707-.198-.82-.85c-.124.293 0 .469 0 .469s-1.153-.602-3.069-.61c-1.283-.118-1.55-2.374-1.43-2.754 0 0-1.85-.975-5.493-1.406-3.642-.43-6.628-.065-6.628-.065s6.45-.31 11.617 1.783c.176.785.704 2.094.989 2.723-.815.563-1.733 1.092-1.876 2.97-.143 1.878 1.472 3.53 3.474 3.58 1.9.102 3.214.116 4.806.942 1.52.84 2.766 3.4 2.89 5.703.132-1.709-.509-5.383-3.5-6.498 4.181.732 4.549 3.832 4.549 3.832zM12.68 5.663l-.15-.485s-2.484-.441-5.822-.204C3.37 5.211 0 6.38 0 6.38s6.896-1.735 12.68-.717Z"/></svg>`,
    fedora: `<svg viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="15" fill="#51A2DA"/><path d="M18.2 9.5a4.3 4.3 0 00-4.3 4.3v4.4a4.3 4.3 0 11-4.3-4.3h2.2v2.4H9.6a1.9 1.9 0 101.9 1.9v-4.4a6.7 6.7 0 0113.4 0v1.1h-2.4v-1.1a4.3 4.3 0 00-4.3-4.3z" fill="#fff"/></svg>`,
    arch: `<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M16 3L4.5 28.5c3.5-2.1 6.7-3.4 9.5-3.9l2-5.4 2 5.4c2.8.5 6 1.8 9.5 3.9L16 3z" fill="#1793D1"/><path d="M16 14.5c-1.8 0-3.2 1.8-3.2 4.3v1.2h6.4v-1.2c0-2.5-1.4-4.3-3.2-4.3z" fill="var(--surface)"/></svg>`,
    mint: `<svg viewBox="0 0 32 32" aria-hidden="true"><rect x="2" y="4" width="28" height="24" rx="8" fill="#87CF3E"/><path d="M8.5 10.5v8.2a3.8 3.8 0 003.8 3.8h7.4a3.8 3.8 0 003.8-3.8v-4.2a2.5 2.5 0 00-5 0v3.5h-2.2v-3.5a2.5 2.5 0 00-5 0v3.5H9.1v-7.5H8.5z" fill="#fff"/></svg>`,
    linux: `<svg viewBox="0 0 32 32" aria-hidden="true"><ellipse cx="16" cy="18" rx="8" ry="9.5" fill="#222"/><circle cx="16" cy="10.5" r="5.5" fill="#222"/><ellipse cx="16" cy="19.5" rx="5" ry="6.2" fill="#f5f5f5"/><circle cx="14.2" cy="9.5" r="1.2" fill="#fff"/><circle cx="17.8" cy="9.5" r="1.2" fill="#fff"/><path d="M13.5 12h5l-2.5 2.4z" fill="#F4B400"/><ellipse cx="12" cy="26.8" rx="3" ry="1.8" fill="#F4B400"/><ellipse cx="20" cy="26.8" rx="3" ry="1.8" fill="#F4B400"/></svg>`,
    other: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 16V8a2 2 0 00-1-1.73l-7-4a2 2 0 00-2 0l-7 4A2 2 0 003 8v8a2 2 0 001 1.73l7 4a2 2 0 002 0l7-4A2 2 0 0021 16z"/><polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/></svg>`,
  };

  const DOWNLOAD_ICON = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>`;
  const CHEVRON_ICON = `<svg class="tag-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 18 15 12 9 6"/></svg>`;
  const CHECK_ICON = `<svg class="opt-check" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`;

  /* ---------------- Holiday logo (matches core/utils.py) ---------------- */

  function isHolidaySeason(d = new Date()) {
    const m = d.getMonth() + 1;
    return m === 12 || (m === 1 && d.getDate() <= 5);
  }

  function applyLogos() {
    const holiday = isHolidaySeason();
    const src = holiday
      ? `${ASSET_BASE}/assets/logo-holiday.png`
      : `${ASSET_BASE}/assets/logo.png`;
    const cls = holiday ? "is-holiday" : "is-regular";

    const brandLogo = byId("brandLogo");
    if (brandLogo) {
      brandLogo.src = src;
      brandLogo.classList.remove("is-holiday", "is-regular");
      brandLogo.classList.add(cls);
    }

    const wallpaper = byId("logoWallpaper");
    if (wallpaper) {
      wallpaper.classList.remove("is-holiday", "is-regular");
      wallpaper.classList.add(cls);
      const renderTiles = () => {
        const stepX = 160;
        const stepY = 140;
        const cols = Math.ceil(window.innerWidth / stepX) + 2;
        const rows = Math.ceil(window.innerHeight / stepY) + 2;
        const angles = [-14, 12, -8, 16];
        const frag = document.createDocumentFragment();
        for (let r = 0; r < rows; r += 1) {
          const offsetX = r % 2 === 1 ? stepX / 2 : 0;
          for (let c = 0; c < cols; c += 1) {
            const img = document.createElement("img");
            img.src = src;
            img.alt = "";
            img.decoding = "async";
            img.style.left = `${c * stepX + offsetX - 30}px`;
            img.style.top = `${r * stepY - 20}px`;
            img.style.transform = `rotate(${angles[(r * 3 + c) % angles.length]}deg)`;
            frag.appendChild(img);
          }
        }
        wallpaper.replaceChildren(frag);
      };
      renderTiles();
      let resizeTimer = null;
      window.addEventListener("resize", () => {
        window.clearTimeout(resizeTimer);
        resizeTimer = window.setTimeout(renderTiles, 150);
      });
    }
  }

  /* ---------------- Theme: Dark / Light, default = system ---------------- */

  function storageGet(k) {
    try { return window.localStorage.getItem(k); } catch { return null; }
  }

  function storageSet(k, v) {
    try { window.localStorage.setItem(k, v); } catch { /* ignore */ }
  }

  function systemTheme() {
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches
      ? "Light"
      : "Dark";
  }

  function applyTheme(t) {
    const resolved = t === "Light" ? "Light" : "Dark";
    document.documentElement.setAttribute("data-theme", resolved);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", resolved === "Dark" ? "#1a1a1a" : "#f0f0f0");
    const btn = byId("themeToggle");
    if (btn) btn.setAttribute("aria-label", resolved === "Dark" ? "Switch to light theme" : "Switch to dark theme");
  }

  function initTheme() {
    const saved = storageGet(CONFIG.themeKey);
    applyTheme(saved === "Dark" || saved === "Light" ? saved : systemTheme());
    if (window.matchMedia) {
      const mq = window.matchMedia("(prefers-color-scheme: light)");
      const handler = () => {
        const current = storageGet(CONFIG.themeKey);
        if (current !== "Dark" && current !== "Light") applyTheme(systemTheme());
      };
      if (mq.addEventListener) mq.addEventListener("change", handler);
      else if (mq.addListener) mq.addListener(handler);
    }
  }

  /* ---------------- Helpers ---------------- */

  function esc(v) {
    return String(v ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeUrl(url) {
    if (typeof url !== "string") return "";
    const t = url.trim();
    return /^https?:\/\//i.test(t) || t.startsWith("./") || t.startsWith("../") || t.startsWith("/") ? t : "";
  }

  function safeRemoteUrl(url) {
    if (typeof url !== "string") return "";
    const t = url.trim();
    return /^https?:\/\//i.test(t) ? t : "";
  }

  function fmtBytes(bytes) {
    const n = Number(bytes) || 0;
    if (n <= 0) return "0 B";
    const units = ["B", "KB", "MB", "GB"];
    const i = Math.min(Math.floor(Math.log(n) / Math.log(1024)), units.length - 1);
    const val = n / Math.pow(1024, i);
    return `${val >= 10 || i === 0 ? val.toFixed(0) : val.toFixed(1)} ${units[i]}`;
  }

  function fmtDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? "" : dateFmt.format(d);
  }

  function toast(msg) {
    const el = byId("toast");
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => { el.hidden = true; }, 2200);
  }

  function setBanner(msg) {
    const el = byId("statusBanner");
    if (!el) return;
    el.textContent = msg || "";
    el.hidden = !msg;
  }

  /* ---------------- OS & Distro Detection ---------------- */

  function detectArch(name) {
    const s = String(name || "").toLowerCase();
    if (s.includes("arm64") || s.includes("aarch64")) return "ARM64";
    if (s.includes("x64") || s.includes("amd64") || s.includes("x86_64")) return "x64";
    if (s.includes("x86") || s.includes("i386") || s.includes("i686")) return "x86";
    return "";
  }

  function detectAssetMeta(name) {
    const s = String(name || "").toLowerCase();
    const arch = detectArch(name);

    // Windows
    if (s.endsWith(".exe") || s.endsWith(".msi") || s.includes("windows") || (s.endsWith(".zip") && s.includes("portable"))) {
      const winVer = name.match(/windows[-_\s]?(\d+)/i);
      return {
        platform: "Windows",
        distroKey: "windows",
        distroName: winVer ? `Windows ${winVer[1]}` : "Windows",
        arch,
      };
    }

    // Linux + Distro matching build_linux.sh naming: ...-Linux-${OS_ID}-${OS_VERSION_ID}-${ARCH}.deb
    if (s.endsWith(".deb") || s.endsWith(".rpm") || s.endsWith(".appimage") || s.endsWith(".tar.gz") || s.includes("linux")) {
      const distros = [
        { key: "parrot", match: "parrot", name: "Parrot OS" },
        { key: "ubuntu", match: "ubuntu", name: "Ubuntu" },
        { key: "kali", match: "kali", name: "Kali Linux" },
        { key: "debian", match: "debian", name: "Debian" },
        { key: "fedora", match: "fedora", name: "Fedora" },
        { key: "arch", match: "arch", name: "Arch Linux" },
        { key: "mint", match: "mint", name: "Linux Mint" },
      ];
      const hit = distros.find((d) => s.includes(d.match));
      if (hit) {
        const verMatch = name.match(new RegExp(`${hit.match}[-_]([\\d.]+)`, "i"));
        return {
          platform: "Linux",
          distroKey: hit.key,
          distroName: verMatch ? `${hit.name} ${verMatch[1]}` : hit.name,
          arch,
        };
      }
      return {
        platform: "Linux",
        distroKey: "linux",
        distroName: "Linux",
        arch,
      };
    }

    return { platform: "Other", distroKey: "other", distroName: "Other", arch };
  }

  function friendlyBtnLabel(asset) {
    const s = asset.name.toLowerCase();
    if (s.endsWith(".exe")) return "Download Installer";
    if (s.endsWith(".msi")) return "Download MSI";
    if (s.endsWith(".zip") && s.includes("portable")) return "Download Portable";
    if (s.endsWith(".deb")) return "Download .deb";
    if (s.endsWith(".appimage")) return "Download AppImage";
    if (s.endsWith(".rpm")) return "Download .rpm";
    if (s.endsWith(".tar.gz")) return "Download Archive";
    return "Download";
  }

  function priority(asset) {
    const s = asset.name.toLowerCase();
    if (s.endsWith(".exe") || s.endsWith(".deb")) return 100;
    if (s.endsWith(".msi")) return 90;
    if (s.endsWith(".appimage")) return 85;
    if (s.endsWith(".zip") && s.includes("portable")) return 70;
    return 10;
  }

  function normalize(raw) {
    const assets = Array.isArray(raw.assets)
      ? raw.assets
          .map((a) => {
            const url = safeRemoteUrl(a.browser_download_url);
            if (!url || !a.name) return null;
            const meta = detectAssetMeta(a.name);
            return {
              name: String(a.name),
              url,
              size: Number(a.size) || 0,
              downloads: Number(a.download_count) || 0,
              platform: meta.platform,
              distroKey: meta.distroKey,
              distroName: meta.distroName,
              arch: meta.arch,
              digest: typeof a.digest === "string" ? a.digest.trim() : "",
            };
          })
          .filter(Boolean)
      : [];
    const publishedAt = raw.published_at || raw.created_at || "";
    return {
      id: raw.id,
      tag: String(raw.tag_name || raw.name || ""),
      prerelease: Boolean(raw.prerelease),
      draft: Boolean(raw.draft),
      publishedAt,
      publishedMs: publishedAt ? new Date(publishedAt).getTime() || 0 : 0,
      assets,
      totalDownloads: assets.reduce((s, a) => s + a.downloads, 0),
    };
  }

  function getLatest(releases) {
    if (!releases.length) return null;
    return [...releases].sort((a, b) => b.publishedMs - a.publishedMs)[0];
  }

  function getLatestForPlatform(releases, platform) {
    const sorted = [...releases].sort((a, b) => b.publishedMs - a.publishedMs);
    for (const rel of sorted) {
      const matching = rel.assets.filter((a) => a.platform === platform);
      if (matching.length) {
        return { release: rel, assets: matching };
      }
    }
    return { release: sorted[0] || null, assets: [] };
  }

  /* ---------------- GitHub Fetch + Cache ---------------- */

  function readCache() {
    const raw = storageGet(CONFIG.cacheKey);
    if (!raw) return null;
    try {
      const p = JSON.parse(raw);
      return p && Array.isArray(p.releases) ? p : null;
    } catch { return null; }
  }

  function writeCache(releases) {
    storageSet(CONFIG.cacheKey, JSON.stringify({ fetchedAt: Date.now(), releases }));
  }

  async function fetchReleases() {
    const out = [];
    for (let page = 1; page <= CONFIG.maxPages; page += 1) {
      const url = `${CONFIG.apiBase}/repos/${CONFIG.owner}/${CONFIG.repo}/releases?per_page=${CONFIG.perPage}&page=${page}`;
      const res = await fetch(url, { headers: { Accept: "application/vnd.github+json" } });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const batch = await res.json();
      if (!Array.isArray(batch)) break;
      out.push(...batch);
      if (batch.length < CONFIG.perPage) break;
    }
    return out.map(normalize).filter((r) => !r.draft).sort((a, b) => b.publishedMs - a.publishedMs);
  }

  async function loadReleases() {
    const cached = readCache();
    if (cached && Date.now() - cached.fetchedAt < CONFIG.cacheTtlMs) {
      state.releases = cached.releases;
      state.source = "cache";
      renderPage();
      return;
    }
    if (cached) {
      state.releases = cached.releases;
      state.source = "cache";
      renderPage();
    }
    try {
      const releases = await fetchReleases();
      state.releases = releases;
      state.source = "live";
      writeCache(releases);
      setBanner("");
    } catch (err) {
      if (!cached) {
        state.releases = [];
        state.source = "error";
        setBanner(`Could not load releases (${err.message}).`);
      }
    }
    renderPage();
  }

  /* ---------------- Render: Announcement ---------------- */

  function renderAnnounce() {
    const bar = byId("announceBar");
    const link = byId("announceText");
    if (!bar || !link) return;
    const latest = getLatest(state.releases);
    if (!latest || !latest.tag || state.announceDismissed) {
      bar.hidden = true;
      return;
    }
    link.textContent = `Nyimbo ${latest.tag} is out`;
    bar.dataset.tag = latest.tag;
    bar.hidden = false;
  }

  /* ---------------- Render: Downloads Page ---------------- */

  function renderOsCard({ assets, emblemEl, titleEl, metaEl, verEl, actionsEl, footEl, tag, fallbackKey }) {
    if (!emblemEl || !metaEl || !actionsEl || !footEl) return;

    const sorted = [...assets].sort((a, b) => priority(b) - priority(a));
    if (verEl) verEl.textContent = tag || "";

    if (!sorted.length) {
      emblemEl.innerHTML = LOGOS[fallbackKey] || LOGOS.other;
      metaEl.textContent = "";
      actionsEl.innerHTML = `<div class="unavailable">Not available</div>`;
      footEl.innerHTML = "";
      return;
    }

    const primary = sorted[0];
    emblemEl.innerHTML = LOGOS[primary.distroKey] || LOGOS[fallbackKey] || LOGOS.other;
    if (titleEl && fallbackKey === "linux") {
      titleEl.textContent = primary.distroName !== "Linux" ? primary.distroName : "Linux";
    }
    const subParts = [];
    if (fallbackKey === "windows" && primary.distroName !== "Windows") subParts.push(primary.distroName);
    if (primary.arch) subParts.push(primary.arch);
    metaEl.textContent = subParts.join(" · ");

    const total = sorted.reduce((s, a) => s + a.downloads, 0);

    actionsEl.innerHTML = sorted
      .slice(0, 3)
      .map(
        (a, i) => `
        <a
          class="btn ${i === 0 ? "btn-primary" : "btn-secondary"} btn-split"
          href="${esc(a.url)}"
          data-dl="${esc(a.name)}"
        >
          <span class="btn-label">${DOWNLOAD_ICON}<span>${esc(friendlyBtnLabel(a))}</span></span>
          <span class="btn-size mono">${esc(fmtBytes(a.size))}</span>
        </a>`
      )
      .join("");

    const hash = primary.digest ? primary.digest.replace(/^sha256:/i, "") : "";
    footEl.innerHTML = `
      <span><strong>${numFmt.format(total)}</strong> download${total === 1 ? "" : "s"}</span>
      ${hash ? `<button type="button" class="hash-btn" data-hash="${esc(hash)}">SHA-256</button>` : ""}
    `;
  }

  function renderDownloads() {
    const latest = getLatest(state.releases);
    const winPick = getLatestForPlatform(state.releases, "Windows");
    const linuxPick = getLatestForPlatform(state.releases, "Linux");
    const grandTotal = state.releases.reduce((s, r) => s + r.totalDownloads, 0);

    renderOsCard({
      assets: winPick.assets,
      emblemEl: byId("winEmblem"),
      metaEl: byId("winMeta"),
      verEl: byId("winVersion"),
      actionsEl: byId("winActions"),
      footEl: byId("winFoot"),
      tag: winPick.release ? winPick.release.tag : "",
      fallbackKey: "windows",
    });

    renderOsCard({
      assets: linuxPick.assets,
      emblemEl: byId("linuxEmblem"),
      titleEl: byId("linuxTitle"),
      metaEl: byId("linuxMeta"),
      verEl: byId("linuxVersion"),
      actionsEl: byId("linuxActions"),
      footEl: byId("linuxFoot"),
      tag: linuxPick.release ? linuxPick.release.tag : "",
      fallbackKey: "linux",
    });

    const totalBar = byId("homeTotalBar");
    const totalEl = byId("homeTotalDownloads");
    if (totalBar && totalEl) {
      if (state.releases.length) {
        totalEl.textContent = numFmt.format(grandTotal);
        totalBar.hidden = false;
      } else {
        totalBar.hidden = true;
      }
    }

    const extra = byId("otherLatestAssets");
    const others = latest ? latest.assets.filter((a) => a.platform === "Other") : [];
    if (extra) {
      if (others.length) {
        extra.hidden = false;
        extra.innerHTML = others
          .map((a) => `<a class="btn-link mono" href="${esc(a.url)}" data-dl="${esc(a.name)}">${esc(a.name)}</a>`)
          .join("");
      } else {
        extra.hidden = true;
      }
    }
  }

  /* ---------------- Render: Releases (Tag & OS Dropdowns) ---------------- */

  function closeDropdowns(except = null) {
    document.querySelectorAll(".dropdown.is-open").forEach((dd) => {
      if (dd === except) return;
      dd.classList.remove("is-open");
      const btn = dd.querySelector(".dropdown-trigger");
      const menu = dd.querySelector(".dropdown-menu");
      if (btn) btn.setAttribute("aria-expanded", "false");
      if (menu) menu.hidden = true;
    });
  }

  function openDropdown(dd, focusSelected = false) {
    if (!dd) return;
    closeDropdowns(dd);
    const btn = dd.querySelector(".dropdown-trigger");
    const menu = dd.querySelector(".dropdown-menu");
    if (!btn || !menu || !menu.children.length) return;
    dd.classList.add("is-open");
    btn.setAttribute("aria-expanded", "true");
    menu.hidden = false;
    if (focusSelected) {
      const target = menu.querySelector('.dropdown-option[aria-selected="true"]') || menu.querySelector(".dropdown-option");
      target?.focus();
    }
  }

  function renderCustomDropdown(ddId, items, selectedValue) {
    const dd = byId(ddId);
    if (!dd) return;
    const labelEl = dd.querySelector(".dropdown-label");
    const menu = dd.querySelector(".dropdown-menu");
    const active = items.find((item) => item.value === selectedValue) || items[0];
    if (labelEl && active) labelEl.textContent = active.label;
    if (menu) {
      menu.innerHTML = items
        .map((item) => {
          const isSelected = active && item.value === active.value;
          return `<li class="dropdown-option${item.mono ? " mono" : ""}" role="option" tabindex="-1" data-value="${esc(item.value)}" aria-selected="${isSelected ? "true" : "false"}"><span>${esc(item.label)}</span>${isSelected ? CHECK_ICON : ""}</li>`;
        })
        .join("");
    }
  }

  function populateReleaseFilters() {
    const tagValid = state.tagFilter === "all" || state.releases.some((r) => r.tag === state.tagFilter);
    if (!tagValid) state.tagFilter = "all";
    renderCustomDropdown(
      "tagDropdown",
      [
        { value: "all", label: "All tags" },
        ...state.releases.map((r) => ({ value: r.tag, label: r.tag, mono: true })),
      ],
      state.tagFilter
    );

    const present = new Set();
    state.releases.forEach((r) => r.assets.forEach((a) => present.add(a.platform)));
    const ordered = ["Windows", "Linux", "Other"].filter((p) => present.has(p));
    const osValid = state.osFilter === "all" || present.has(state.osFilter);
    if (!osValid) state.osFilter = "all";
    renderCustomDropdown(
      "osDropdown",
      [
        { value: "all", label: "All OS" },
        ...ordered.map((p) => ({ value: p, label: p })),
      ],
      state.osFilter
    );
  }

  function renderReleases() {
    populateReleaseFilters();

    const wrap = byId("releasesList");
    const totalEl = byId("statTotalDownloads");
    if (!wrap || state.source === "loading") return;

    const filteredReleases = state.releases
      .filter((r) => state.tagFilter === "all" || r.tag === state.tagFilter)
      .map((r) => {
        const matchingAssets =
          state.osFilter === "all"
            ? r.assets
            : r.assets.filter((a) => a.platform === state.osFilter);
        return {
          ...r,
          visibleAssets: matchingAssets,
          visibleDownloads: matchingAssets.reduce((s, a) => s + a.downloads, 0),
        };
      })
      .filter((r) => state.osFilter === "all" || r.visibleAssets.length > 0);

    const grandTotal = filteredReleases.reduce((s, r) => s + r.visibleDownloads, 0);
    if (totalEl) totalEl.textContent = numFmt.format(grandTotal);

    if (!filteredReleases.length) {
      wrap.innerHTML = `<div class="empty-cell">No releases found.</div>`;
      return;
    }

    const latest = getLatest(state.releases);

    wrap.innerHTML = filteredReleases
      .map((rel, idx) => {
        const isLatest = latest && rel.id === latest.id;
        const openAttr = idx === 0 ? " open" : "";

        // Group assets by OS inside each tag dropdown
        const osOrder = ["Windows", "Linux", "Other"];
        const byOs = osOrder
          .map((os) => ({
            os,
            items: rel.visibleAssets.filter((a) => a.platform === os),
          }))
          .filter((g) => g.items.length > 0);

        const osMiniIcons = byOs
          .map((g) => {
            const firstKey = g.items[0]?.distroKey || (g.os === "Windows" ? "windows" : g.os === "Linux" ? "linux" : "other");
            return LOGOS[firstKey] || LOGOS.other;
          })
          .join("");

        const bodyHtml = byOs.length
          ? byOs
              .map((g) => {
                const subTotal = g.items.reduce((s, a) => s + a.downloads, 0);
                const subLogo =
                  g.os === "Windows"
                    ? LOGOS.windows
                    : g.os === "Linux"
                    ? LOGOS[g.items[0]?.distroKey] || LOGOS.linux
                    : LOGOS.other;
                const rowsHtml = g.items
                  .map((a) => {
                    const hash = a.digest ? a.digest.replace(/^sha256:/i, "") : "";
                    const metaBits = [a.distroName, a.arch, fmtBytes(a.size)].filter(Boolean).join(" · ");
                    return `
                      <div class="asset-row">
                        <div class="asset-main">
                          <span class="asset-mini-logo">${LOGOS[a.distroKey] || LOGOS.other}</span>
                          <div class="asset-info">
                            <div class="asset-name mono">${esc(a.name)}</div>
                            <div class="asset-sub">
                              <span>${esc(metaBits)}</span>
                              ${hash ? `<button type="button" class="hash-btn" data-hash="${esc(hash)}">SHA-256</button>` : ""}
                            </div>
                          </div>
                        </div>
                        <div class="asset-end">
                          <span class="asset-dl"><strong>${numFmt.format(a.downloads)}</strong></span>
                          <a class="btn ${isLatest ? "btn-primary" : "btn-secondary"} btn-sm" href="${esc(a.url)}" data-dl="${esc(a.name)}">
                            ${DOWNLOAD_ICON}<span>Download</span>
                          </a>
                        </div>
                      </div>`;
                  })
                  .join("");

                return `
                  <div class="os-subgroup">
                    <div class="os-subhead">
                      <span class="os-subhead-left">${subLogo}<span>${esc(g.os)}</span></span>
                      <span class="mono">${numFmt.format(subTotal)}</span>
                    </div>
                    ${rowsHtml}
                  </div>`;
              })
              .join("")
          : `<div class="empty-cell">No files attached.</div>`;

        return `
          <details class="tag-group"${openAttr}>
            <summary class="tag-summary">
              <div class="tag-left">
                ${CHEVRON_ICON}
                <span class="tag-title mono">${esc(rel.tag)}</span>
                ${isLatest ? '<span class="latest-badge">Latest</span>' : ""}
                ${rel.prerelease ? '<span class="pre-badge">Pre-release</span>' : ""}
                <span class="tag-date">${esc(fmtDate(rel.publishedAt))}</span>
              </div>
              <div class="tag-right">
                <span class="tag-os-icons">${osMiniIcons}</span>
                <span class="tag-downloads"><strong>${numFmt.format(rel.visibleDownloads)}</strong> downloads</span>
              </div>
            </summary>
            <div class="tag-body">${bodyHtml}</div>
          </details>`;
      })
      .join("");
  }

  /* ---------------- Render: Features Slideshow & Lightbox ---------------- */

  const DEFAULT_SCREENSHOTS = [
    {
      file: "screenshots/1.0%20Album%20Playing.png",
      title: "Album playback & synced lyrics",
      desc: "Browse albums with live lyrics and a reactive waveform.",
    },
    {
      file: "screenshots/2.0%20Loop.png",
      title: "A–B section loop",
      desc: "Repeat any chorus or verse directly on the waveform.",
    },
    {
      file: "screenshots/3.0%20Sync%20Lyrics.png",
      title: "Interactive lyric sync",
      desc: "Tap line-by-line while playing to time lyrics accurately.",
    },
    {
      file: "screenshots/3.1%20Tamplates.png",
      title: "Nine live visual templates",
      desc: "Switch live between Disc, Vinyl, Cassette, Polaroid, and more.",
    },
    {
      file: "screenshots/4.0%20Metadata.png",
      title: "Built-in metadata editor",
      desc: "Click cover art to edit titles, artists, genre, and artwork.",
    },
    {
      file: "screenshots/5.0%20Pop-out%20Video.png",
      title: "Pop-out video with captions",
      desc: "Detach music videos into an always-on-top mini player.",
    },
    {
      file: "screenshots/6.0%20Light%20Theme.png",
      title: "Dark & Light themes",
      desc: "Switch seamlessly between crisp Dark and Light modes.",
    },
    {
      file: "screenshots/7.0%20Floating%20Lyrics.png",
      title: "Floating desktop lyrics",
      desc: "Keep synced lyrics floating cleanly over your desktop.",
    },
  ];

  function resolveShotUrl(entry) {
    if (typeof entry === "string") return safeUrl(entry);
    if (entry?.src) return safeUrl(entry.src);
    if (entry?.file) {
      const clean = String(entry.file).replace(/^\/+/, "");
      return safeUrl(`${ASSET_BASE}/${clean}`);
    }
    return "";
  }

  function getShots() {
    const raw =
      Array.isArray(window.NYIMBO_SCREENSHOTS) && window.NYIMBO_SCREENSHOTS.length
        ? window.NYIMBO_SCREENSHOTS
        : DEFAULT_SCREENSHOTS;
    return raw
      .map((item, i) => {
        const src = resolveShotUrl(item);
        if (!src) return null;
        return {
          src,
          step: item?.step || String(i + 1).padStart(2, "0"),
          title: item?.title || `Screenshot ${i + 1}`,
          desc: item?.desc || "",
        };
      })
      .filter(Boolean);
  }

  function openLightbox(index) {
    const shots = getShots();
    const modal = byId("lightbox");
    const img = byId("lightboxImg");
    const titleEl = byId("lightboxTitle");
    const descEl = byId("lightboxDesc");
    const captionEl = byId("lightboxCaption");
    const prev = byId("lightboxPrev");
    const next = byId("lightboxNext");
    if (!modal || !img || !shots.length) return;
    state.lightboxIndex = (index + shots.length) % shots.length;
    const current = shots[state.lightboxIndex];
    img.src = current.src;
    img.alt = current.title;
    if (titleEl) titleEl.textContent = current.title;
    if (descEl) descEl.textContent = current.desc;
    if (captionEl) captionEl.hidden = !current.title && !current.desc;
    if (prev) prev.hidden = shots.length < 2;
    if (next) next.hidden = shots.length < 2;
    modal.hidden = false;
    document.body.style.overflow = "hidden";
  }

  function closeLightbox() {
    const modal = byId("lightbox");
    if (!modal || modal.hidden) return;
    modal.hidden = true;
    document.body.style.overflow = "";
  }

  function initScreenshotSlideshow() {
    const section = byId("walkthroughSection");
    const deck = byId("stackDeck");
    const captionEl = byId("stackCaption");
    const titleEl = byId("stackTitle");
    const descEl = byId("stackDesc");
    if (!deck) return;

    const shots = getShots();
    if (!shots.length) {
      if (section) section.hidden = true;
      return;
    }

    const inner = document.createElement("div");
    inner.className = "stack-deck-inner";
    inner.innerHTML = shots
      .map(
        (s, i) => `
        <button
          type="button"
          class="stack-card"
          data-card="${i}"
          data-depth="${i <= 3 ? i : "back"}"
          aria-label="Open ${esc(s.title)} fullscreen"
        >
          <img
            src="${esc(s.src)}"
            alt="${esc(s.title)}"
            loading="${i < 3 ? "eager" : "lazy"}"
            decoding="async"
          />
        </button>`
      )
      .join("");
    deck.replaceChildren(inner);

    const cards = [...inner.querySelectorAll(".stack-card")];
    let activeIdx = 0;
    let isShuffling = false;
    let swapTimer = null;
    let shuffleTimer = null;

    const renderCaption = (idx, animate = true) => {
      const current = shots[idx];
      if (!current) return;
      const applyText = () => {
        if (titleEl) titleEl.textContent = current.title;
        if (descEl) descEl.textContent = current.desc;
      };
      if (!animate || !captionEl) {
        applyText();
        return;
      }
      captionEl.classList.add("is-swapping");
      window.clearTimeout(swapTimer);
      swapTimer = window.setTimeout(() => {
        applyText();
        captionEl.classList.remove("is-swapping");
      }, 160);
    };

    const syncDepths = (frontIdx, enteringIdx = -1) => {
      cards.forEach((card, i) => {
        if (i === enteringIdx) return;
        const depth = (frontIdx - i + shots.length) % shots.length;
        card.dataset.depth = depth <= 3 ? String(depth) : "back";
        card.tabIndex = depth === 0 ? 0 : -1;
        card.setAttribute("aria-hidden", depth === 0 ? "false" : "true");
      });
    };

    const shuffleNext = () => {
      if (isShuffling || shots.length < 2) return;
      const modal = byId("lightbox");
      if (modal && !modal.hidden) return;

      isShuffling = true;
      const nextIdx = (activeIdx + 1) % shots.length;
      const enteringCard = cards[nextIdx];

      activeIdx = nextIdx;
      renderCaption(activeIdx, true);

      // Push existing stack down one 3D layer while new card glides in smoothly from the left
      syncDepths(activeIdx, nextIdx);
      enteringCard.dataset.depth = "0";
      enteringCard.dataset.state = "entering";
      enteringCard.tabIndex = 0;
      enteringCard.setAttribute("aria-hidden", "false");

      window.setTimeout(() => {
        delete enteringCard.dataset.state;
        isShuffling = false;
      }, 720);
    };

    cards.forEach((card, i) => {
      card.addEventListener("click", () => {
        if (i === activeIdx) openLightbox(i);
      });
    });

    syncDepths(0);
    renderCaption(0, false);

    window.clearInterval(shuffleTimer);
    shuffleTimer = window.setInterval(shuffleNext, 3400);
  }

  function renderPage() {
    renderAnnounce();
    if (PAGE === "downloads") renderDownloads();
    if (PAGE === "releases") renderReleases();
  }

  /* ---------------- Events ---------------- */

  function bind() {
    byId("announceClose")?.addEventListener("click", () => {
      const bar = byId("announceBar");
      if (!bar) return;
      state.announceDismissed = true;
      bar.hidden = true;
    });

    byId("themeToggle")?.addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "Dark" ? "Light" : "Dark";
      applyTheme(next);
      storageSet(CONFIG.themeKey, next);
    });

    if (PAGE === "releases") {
      document.addEventListener("click", (e) => {
        const trigger = e.target.closest(".dropdown-trigger");
        if (trigger) {
          const dd = trigger.closest(".dropdown");
          if (dd?.classList.contains("is-open")) {
            closeDropdowns();
          } else {
            openDropdown(dd, false);
          }
          return;
        }

        const opt = e.target.closest(".dropdown-option");
        if (opt) {
          const dd = opt.closest(".dropdown");
          if (!dd) return;
          const val = opt.dataset.value ?? "all";
          if (dd.dataset.filter === "tag") state.tagFilter = val;
          if (dd.dataset.filter === "os") state.osFilter = val;
          closeDropdowns();
          renderReleases();
          dd.querySelector(".dropdown-trigger")?.focus();
          return;
        }

        if (!e.target.closest(".dropdown")) closeDropdowns();
      });

      document.addEventListener("keydown", (e) => {
        const openDd = document.querySelector(".dropdown.is-open");
        const activeDd = e.target.closest?.(".dropdown");

        if (!openDd) {
          if (activeDd && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
            e.preventDefault();
            openDropdown(activeDd, true);
          }
          return;
        }

        if (e.key === "Escape") {
          e.preventDefault();
          const trigger = openDd.querySelector(".dropdown-trigger");
          closeDropdowns();
          trigger?.focus();
          return;
        }

        const options = [...openDd.querySelectorAll(".dropdown-option")];
        if (!options.length) return;
        const idx = options.indexOf(document.activeElement);

        if (e.key === "ArrowDown") {
          e.preventDefault();
          options[(idx + 1 + options.length) % options.length].focus();
        } else if (e.key === "ArrowUp") {
          e.preventDefault();
          options[(idx - 1 + options.length) % options.length].focus();
        } else if (e.key === "Home") {
          e.preventDefault();
          options[0].focus();
        } else if (e.key === "End") {
          e.preventDefault();
          options[options.length - 1].focus();
        } else if ((e.key === "Enter" || e.key === " ") && e.target.classList?.contains("dropdown-option")) {
          e.preventDefault();
          e.target.click();
        }
      });
    }

    document.addEventListener("click", async (e) => {
      const hashBtn = e.target.closest(".hash-btn");
      if (hashBtn?.dataset.hash) {
        try {
          await navigator.clipboard.writeText(hashBtn.dataset.hash);
          toast("SHA-256 copied");
        } catch {
          toast("Copy failed");
        }
        return;
      }
      const dl = e.target.closest("a[data-dl]");
      if (dl) {
        toast(`Downloading ${dl.dataset.dl}`);
        return;
      }
      const shot = e.target.closest("[data-shot]");
      if (shot) openLightbox(Number(shot.dataset.shot) || 0);
    });

    document.addEventListener("keydown", (e) => {
      const modal = byId("lightbox");
      if (!modal || modal.hidden) return;
      if (e.key === "Escape") closeLightbox();
      if (e.key === "ArrowLeft") openLightbox(state.lightboxIndex - 1);
      if (e.key === "ArrowRight") openLightbox(state.lightboxIndex + 1);
    });

    if (PAGE === "features") {
      const modal = byId("lightbox");
      byId("lightboxClose")?.addEventListener("click", closeLightbox);
      byId("lightboxPrev")?.addEventListener("click", () => openLightbox(state.lightboxIndex - 1));
      byId("lightboxNext")?.addEventListener("click", () => openLightbox(state.lightboxIndex + 1));
      modal?.addEventListener("click", (e) => { if (e.target === modal) closeLightbox(); });

      let lbTouchX = null;
      modal?.addEventListener("touchstart", (e) => {
        if (e.touches && e.touches.length === 1) lbTouchX = e.touches[0].clientX;
      }, { passive: true });
      modal?.addEventListener("touchend", (e) => {
        if (lbTouchX === null || !e.changedTouches?.length) return;
        const dx = e.changedTouches[0].clientX - lbTouchX;
        lbTouchX = null;
        if (Math.abs(dx) > 45) openLightbox(dx < 0 ? state.lightboxIndex + 1 : state.lightboxIndex - 1);
      }, { passive: true });
    }
  }

  /* ---------------- Features Video & Synced Feature Lyrics ---------------- */

  const APP_FEATURES = [
    { title: "Know the lyrics", desc: "Real-time synced lyrics that move with every line." },
    { title: "Auto-fetch LRC lyrics", desc: "Downloads and embeds lyrics from lrclib.net automatically." },
    { title: "A–B section looping", desc: "Repeat any chorus or verse directly on the waveform." },
    { title: "Floating lyrics & video", desc: "Keep lyrics or pop-out video on top while you work." },
    { title: "Nine visual templates", desc: "Switch live between Disc, Vinyl, Cassette, Polaroid, Bars, and more." },
    { title: "Instant lyric video recording", desc: "Capture MP4 lyric videos live with zero post-export wait." },
    { title: "10-band equalizer", desc: "Shape your sound from 31 Hz to 16 kHz in real time." },
    { title: "Direct YouTube upload", desc: "Publish recorded lyric videos straight from Connected Accounts." },
    { title: "Interactive lyric sync", desc: "Fine-tune timestamps line by line for exact timing." },
    { title: "Metadata & artwork editor", desc: "Click any cover art to edit titles, credits, and artwork." },
    { title: "Dark & Light themes", desc: "Clean monochrome Dark and Light modes tuned for clarity." },
    { title: "Windows & Linux", desc: "Native builds with built-in update checks." },
  ];

  function initFeatureLyrics() {
    const viewport = byId("lyricsViewport");
    const track = byId("lyricsTrack");
    if (!viewport || !track || !APP_FEATURES.length) return;

    track.innerHTML = APP_FEATURES.map(
      (f, i) => `
      <li class="lyrics-line" data-idx="${i}">
        <span class="lyrics-title">${esc(f.title)}</span>
        <span class="lyrics-desc">${esc(f.desc)}</span>
      </li>`
    ).join("");

    const lines = [...track.querySelectorAll(".lyrics-line")];
    let activeIdx = 0;
    let timer = null;
    let paused = false;

    const applyPosition = () => {
      lines.forEach((el, i) => {
        const dist = Math.abs(i - activeIdx);
        el.classList.toggle("is-active", dist === 0);
        el.classList.toggle("is-near", dist === 1);
      });
      const activeEl = lines[activeIdx];
      if (!activeEl) return;
      const offset = viewport.clientHeight / 2 - (activeEl.offsetTop + activeEl.offsetHeight / 2);
      track.style.transform = `translate3d(0, ${offset}px, 0)`;
    };

    const goTo = (idx) => {
      activeIdx = (idx + lines.length) % lines.length;
      applyPosition();
      // Recenter once active description expands.
      window.setTimeout(applyPosition, 80);
    };

    const startCycle = () => {
      window.clearInterval(timer);
      timer = window.setInterval(() => {
        if (!paused) goTo(activeIdx + 1);
      }, 3200);
    };

    lines.forEach((el, i) => {
      el.addEventListener("click", () => {
        goTo(i);
        startCycle();
      });
    });

    viewport.addEventListener("mouseenter", () => { paused = true; });
    viewport.addEventListener("mouseleave", () => { paused = false; });
    window.addEventListener("resize", applyPosition);

    goTo(0);
    startCycle();
  }

  function initFeatureVideo() {
    const video = byId("featureVideo");
    const fallback = byId("featureVideoFallback");
    const toggle = byId("soundToggle");
    if (!video) return;

    let userMuted = storageGet(CONFIG.soundKey) === "muted";
    let unlockBound = false;

    const syncBtn = (isMuted) => {
      if (!toggle) return;
      toggle.dataset.muted = isMuted ? "true" : "false";
      toggle.setAttribute("aria-pressed", isMuted ? "true" : "false");
      toggle.setAttribute("aria-label", isMuted ? "Unmute video" : "Mute video");
    };

    const removeUnlock = () => {
      if (!unlockBound) return;
      unlockBound = false;
      document.removeEventListener("pointerdown", onFirstGesture);
      document.removeEventListener("keydown", onFirstGesture);
    };

    const onFirstGesture = (e) => {
      if (toggle && toggle.contains(e.target)) return;
      removeUnlock();
      if (userMuted) return;
      video.muted = false;
      const p = video.play();
      if (p && typeof p.then === "function") {
        p.then(() => syncBtn(false)).catch(() => {
          video.muted = true;
          syncBtn(true);
        });
      } else {
        syncBtn(false);
      }
    };

    const addUnlock = () => {
      if (unlockBound || userMuted) return;
      unlockBound = true;
      document.addEventListener("pointerdown", onFirstGesture, { passive: true });
      document.addEventListener("keydown", onFirstGesture);
    };

    const startPlayback = () => {
      video.loop = true;
      video.playsInline = true;
      if (userMuted) {
        video.muted = true;
        syncBtn(true);
        video.play().catch(() => {});
        return;
      }
      video.muted = false;
      syncBtn(false);
      const p = video.play();
      if (p && typeof p.catch === "function") {
        p.catch(() => {
          // Browser blocked unmuted autoplay; keep looping muted until first user gesture.
          video.muted = true;
          syncBtn(true);
          video.play().catch(() => {});
          addUnlock();
        });
      }
    };

    video.addEventListener("error", () => {
      video.hidden = true;
      if (fallback) fallback.hidden = false;
      if (toggle) toggle.hidden = true;
    });

    toggle?.addEventListener("click", () => {
      removeUnlock();
      if (video.muted || userMuted) {
        userMuted = false;
        video.muted = false;
        storageSet(CONFIG.soundKey, "on");
        syncBtn(false);
        video.play().catch(() => {});
      } else {
        userMuted = true;
        video.muted = true;
        storageSet(CONFIG.soundKey, "muted");
        syncBtn(true);
      }
    });

    startPlayback();
  }

  /* ---------------- Init ---------------- */

  const footerYear = byId("footerYear");
  if (footerYear) footerYear.textContent = String(new Date().getFullYear());

  initTheme();
  applyLogos();
  bind();

  if (PAGE === "features") {
    initFeatureVideo();
    initScreenshotSlideshow();
  }
  loadReleases();
})();
