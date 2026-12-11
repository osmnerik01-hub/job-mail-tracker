/* Başvuru Radar — dashboard logic */

const STATUS = {
  applied: { label: "Sent", color: "#94a3b8", cls: "applied" },
  viewed: { label: "Viewed", color: "#38bdf8", cls: "viewed" },
  interview: { label: "Interview", color: "#a78bfa", cls: "interview" },
  rejected: { label: "Rejected", color: "#f87171", cls: "rejected" },
  closed: { label: "Closed", color: "#64748b", cls: "closed" },
};

const PLATFORM = {
  linkedin: { label: "LinkedIn", cls: "linkedin", badge: "in" },
  diger: { label: "Other", cls: "diger", badge: "?" },
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const PATHS = {
  layers: '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5"/><path d="m3 16 9 5 9-5"/>',
  send: '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
  chat: '<path d="M21 15a4 4 0 0 1-4 4H8l-5 3V6a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4Z"/>',
  x: '<circle cx="12" cy="12" r="9"/><path d="m15 9-6 6M9 9l6 6"/>',
  activity: '<path d="M22 12h-4l-3 8L9 4l-3 8H2"/>',
  lock: '<rect x="3" y="11" width="18" height="10" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
};

const EVENT_ICON = {
  applied: "send",
  viewed: "eye",
  interview: "chat",
  rejected: "x",
  closed: "lock",
};

const state = {
  data: null,
  status: null,
  filters: { status: "all", platform: "all", q: "" },
  view: [],
  authTimer: null,
  refreshing: false,
};

const $ = (sel) => document.querySelector(sel);

function icon(name, size = 17) {
  return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${PATHS[name] || ""}</svg>`;
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.detail;
    throw new Error(typeof detail === "string" ? detail : `Request failed (${response.status})`);
  }
  return data;
}

/* ---------------- Date helpers ---------------- */

function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
}

function fmtTime(iso) {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" });
}

function timeAgo(iso) {
  if (!iso) return "—";
  const ms = Date.now() - new Date(iso).getTime();
  if (Number.isNaN(ms)) return "—";
  const sec = Math.max(0, Math.floor(ms / 1000));
  if (sec < 60) return "just now";
  if (sec < 3600) return `${Math.floor(sec / 60)} min ago`;
  if (sec < 86400) return `${Math.floor(sec / 3600)} hr ago`;
  if (sec < 604800) return `${Math.floor(sec / 86400)} days ago`;
  return fmtDate(iso);
}

function initials(name) {
  const parts = String(name || "?").trim().split(/\s+/).filter(Boolean);
  return (parts[0]?.[0] || "?").toLocaleUpperCase("en");
}

function colorFor(name) {
  const palette = ["#6366f1", "#0ea5e9", "#10b981", "#f59e0b", "#ef4444", "#8b5cf6", "#ec4899", "#14b8a6"];
  let hash = 0;
  for (const ch of String(name || "")) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return palette[hash % palette.length];
}

/* ---------------- Loading ---------------- */

async function loadStatus() {
  try {
    state.status = await api("/api/status");
    updateHeader();
    return state.status;
  } catch (err) {
    console.error(err);
    return null;
  }
}

async function loadSummary() {
  try {
    const data = await api("/api/summary");
    state.data = data;
    if (data.status) {
      state.status = data.status;
      updateHeader();
    }
    renderAll();
    updateOnboarding();
  } catch (err) {
    toast(`Failed to load data: ${err.message}`, "error");
  }
}

function renderAll() {
  renderKpis();
  renderDonut();
  renderPlatforms();
  renderTrend();
  renderChips();
  renderTable();
  renderTimeline();
}

/* ---------------- Top bar ---------------- */

function updateHeader() {
  const s = state.status;
  const pill = $("#connPill");
  const text = $("#connText");
  const btn = $("#connectBtn");
  pill.className = "status-pill";

  if (!s) {
    text.textContent = "Server unreachable";
    pill.classList.add("err");
  } else if (s.auth_state === "connected") {
    pill.classList.add("on");
    text.textContent = s.syncing ? "Syncing…" : "Gmail connected";
    btn.hidden = true;
  } else if (s.auth_state === "running") {
    pill.classList.add("busy");
    text.textContent = "Waiting for connection…";
    btn.hidden = false;
    btn.textContent = "Connecting…";
  } else if (s.auth_state === "error") {
    pill.classList.add("err");
    text.textContent = "Connection error";
    btn.hidden = false;
    btn.textContent = "Reconnect";
  } else {
    text.textContent = "Gmail not connected";
    btn.hidden = false;
    btn.textContent = "Connect Gmail";
  }

  const lastSync = s?.last_sync || state.data?.last_sync;
  $("#syncMeta").textContent = lastSync ? `Last update ${timeAgo(lastSync)}` : "Not synced yet";
  $("#refreshBtn").classList.toggle("spinning", Boolean(s?.syncing) || state.refreshing);

  const demoTotal = state.data?.status?.demo_total ?? s?.demo_total ?? 0;
  $("#demoPill").hidden = demoTotal === 0;

  const syncError = s?.last_error;
  $("#errorBanner").hidden = !syncError;
  if (syncError) $("#errorText").textContent = syncError;

  if (s?.credentials_path) $("#credPath").textContent = s.credentials_path;
}

/* ---------------- KPI ---------------- */

function renderKpis() {
  if (!state.data) return;
  const k = state.data.kpis;
  const cards = [
    { label: "Total Applications", sub: "LinkedIn applications", value: k.total, color: "#6366f1", icon: "layers" },
    { label: "Sent", sub: "awaiting response", value: k.pending, color: "#94a3b8", icon: "send" },
    { label: "Viewed", sub: "at least once", value: k.viewed, color: "#38bdf8", icon: "eye" },
    { label: "Interview", sub: "interview invite", value: k.interview, color: "#a78bfa", icon: "chat" },
    { label: "Rejected", sub: "unsuccessful", value: k.rejected, color: "#f87171", icon: "x" },
    { label: "Response Rate", sub: "views + replies", value: `${k.response_rate}%`, color: "#34d399", icon: "activity" },
  ];

  $("#kpis").innerHTML = cards.map((card, index) => `
    <article class="kpi" style="--kpi-color:${card.color}; animation-delay:${index * 45}ms">
      <div class="kpi-top">
        <div class="kpi-icon">${icon(card.icon)}</div>
      </div>
      <div class="kpi-value">${esc(card.value)}</div>
      <div class="kpi-label">${card.label}</div>
      <div class="kpi-sub">${card.sub}</div>
    </article>
  `).join("");
}

/* ---------------- Donut ---------------- */

function renderDonut() {
  if (!state.data) return;
  const dist = state.data.status_distribution || [];
  const total = state.data.kpis.total || 0;
  const radius = 62;
  const circumference = 2 * Math.PI * radius;
  let offset = 0;

  const segments = [];
  for (const item of dist) {
    if (!item.count || !total) continue;
    const length = (item.count / total) * circumference;
    segments.push(
      `<circle cx="84" cy="84" r="${radius}" fill="none" stroke="${item.color}" stroke-width="17" stroke-dasharray="${length} ${circumference - length}" stroke-dashoffset="${-offset}"></circle>`
    );
    offset += length;
  }

  const track = `<circle cx="84" cy="84" r="${radius}" fill="none" stroke="rgba(255,255,255,0.06)" stroke-width="17"></circle>`;
  const ring = segments.length ? segments.join("") : "";

  const legend = dist.map((item) => `
    <div class="row">
      <span class="swatch" style="background:${item.color}"></span>
      <span>${esc(item.label)}</span>
      <b>${item.count}</b>
    </div>
  `).join("");

  $("#statusDonut").innerHTML = `
    <svg class="donut-svg" viewBox="0 0 168 168" role="img" aria-label="Status distribution">
      ${track}
      ${ring}
      <text x="84" y="82" text-anchor="middle" class="donut-center-num">${total}</text>
      <text x="84" y="100" text-anchor="middle" class="donut-center-label">applications</text>
    </svg>
    <div class="donut-legend">${legend}</div>
  `;
}

/* ---------------- Platform bars ---------------- */

function renderPlatforms() {
  if (!state.data) return;
  const platforms = state.data.platform_distribution || [];
  const max = Math.max(1, ...platforms.map((p) => p.count));
  const total = state.data.kpis.total || 1;

  $("#platformBars").innerHTML = platforms.map((p) => {
    const meta = PLATFORM[p.platform] || PLATFORM.diger;
    const width = Math.max(p.count ? 6 : 0, Math.round((p.count / max) * 100));
    const share = total ? Math.round((p.count / total) * 100) : 0;
    return `
      <div class="pb-row">
        <div class="pb-head">
          <span class="pb-badge ${meta.cls}">${meta.badge}</span>
          <span>${esc(meta.label)}</span>
          <b>${p.count}</b>
        </div>
        <div class="pb-track"><div class="pb-fill ${meta.cls}" style="width:${width}%"></div></div>
        <span style="font-size:10.5px;color:var(--muted-2)">${share}% of applications</span>
      </div>
    `;
  }).join("");
}

/* ---------------- Trend chart ---------------- */

function renderTrend() {
  if (!state.data) return;
  const daily = state.data.daily || [];
  const hasData = daily.some((d) => d.applied || d.viewed);
  if (!hasData) {
    $("#trendChart").innerHTML = `<div class="trend-empty">No activity in the last 30 days.</div>`;
    return;
  }

  const width = 680, height = 220, padL = 34, padR = 14, padT = 16, padB = 28;
  const rawMax = Math.max(1, ...daily.map((d) => Math.max(d.applied, d.viewed)));
  const step = Math.max(1, Math.ceil(rawMax / 4));
  const maxY = step * 4;

  const x = (i) => padL + (i / Math.max(1, daily.length - 1)) * (width - padL - padR);
  const y = (v) => padT + (1 - v / maxY) * (height - padT - padB);
  const line = (key) => daily.map((d, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(d[key]).toFixed(1)}`).join(" ");
  const area = (key) => `${line(key)} L${x(daily.length - 1).toFixed(1)},${(height - padB).toFixed(1)} L${x(0).toFixed(1)},${(height - padB).toFixed(1)} Z`;

  const grid = [];
  for (let i = 0; i <= 4; i += 1) {
    const value = (maxY / 4) * i;
    const yy = y(value);
    grid.push(`<line class="trend-grid" x1="${padL}" y1="${yy}" x2="${width - padR}" y2="${yy}"></line>`);
    grid.push(`<text class="trend-axis" x="${padL - 8}" y="${yy + 3}" text-anchor="end">${Math.round(value)}</text>`);
  }

  const labels = [];
  [0, 7, 14, 21, 29].forEach((index) => {
    if (!daily[index]) return;
    const d = new Date(`${daily[index].date}T00:00:00`);
    labels.push(`<text class="trend-axis" x="${x(index)}" y="${height - 8}" text-anchor="middle">${d.getDate()} ${MONTHS[d.getMonth()]}</text>`);
  });

  const dots = [];
  daily.forEach((d, i) => {
    const dateLabel = `${new Date(`${d.date}T00:00:00`).getDate()} ${MONTHS[new Date(`${d.date}T00:00:00`).getMonth()]}`;
    if (d.applied) {
      dots.push(`<circle class="trend-dot" cx="${x(i)}" cy="${y(d.applied)}" fill="#818cf8"><title>${dateLabel}: ${d.applied} applications</title></circle>`);
    }
    if (d.viewed) {
      dots.push(`<circle class="trend-dot" cx="${x(i)}" cy="${y(d.viewed)}" fill="#38bdf8"><title>${dateLabel}: ${d.viewed} views</title></circle>`);
    }
  });

  $("#trendChart").innerHTML = `
    <svg class="trend-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none">
      <defs>
        <linearGradient id="gradApplied" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#818cf8" stop-opacity="0.5"></stop>
          <stop offset="100%" stop-color="#818cf8" stop-opacity="0"></stop>
        </linearGradient>
        <linearGradient id="gradViewed" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.4"></stop>
          <stop offset="100%" stop-color="#38bdf8" stop-opacity="0"></stop>
        </linearGradient>
      </defs>
      ${grid.join("")}
      <path class="trend-area" d="${area("applied")}" fill="url(#gradApplied)"></path>
      <path class="trend-area" d="${area("viewed")}" fill="url(#gradViewed)"></path>
      <path class="trend-line" d="${line("applied")}" stroke="#818cf8"></path>
      <path class="trend-line" d="${line("viewed")}" stroke="#38bdf8"></path>
      ${dots.join("")}
      ${labels.join("")}
    </svg>
  `;
}

/* ---------------- Filter chips ---------------- */

function renderChips() {
  if (!state.data) return;
  const total = state.data.kpis.total || 0;
  const items = [{ status: "all", label: "All", count: total }].concat(
    (state.data.status_distribution || []).map((d) => ({ status: d.status, label: d.label, count: d.count }))
  );
  $("#statusChips").innerHTML = items.map((item) => `
    <button class="chip ${state.filters.status === item.status ? "active" : ""}" data-status="${item.status}">
      ${esc(item.label)} <small>${item.count}</small>
    </button>
  `).join("");

  $("#statusChips").querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      state.filters.status = chip.dataset.status;
      renderChips();
      renderTable();
    });
  });
}

/* ---------------- Applications table ---------------- */

function filteredApps() {
  if (!state.data) return [];
  const term = state.filters.q.trim().toLocaleLowerCase("en");
  return state.data.applications.filter((app) => {
    if (state.filters.status !== "all" && app.status !== state.filters.status) return false;
    if (state.filters.platform !== "all" && app.platform !== state.filters.platform) return false;
    if (term) {
      const haystack = `${app.company} ${app.position} ${app.status_label}`.toLocaleLowerCase("en");
      if (!haystack.includes(term)) return false;
    }
    return true;
  });
}

function renderTable() {
  if (!state.data) return;
  const apps = filteredApps();
  state.view = apps;
  const total = state.data.kpis.total || 0;
  const active = state.filters.status !== "all" || state.filters.platform !== "all" || state.filters.q.trim();

  $("#tableSummary").textContent = active
    ? `${apps.length} results · ${total} total applications`
    : `${total} applications`;

  const rows = apps.map((app, index) => {
    const platform = PLATFORM[app.platform] || PLATFORM.diger;
    const status = STATUS[app.status] || STATUS.applied;
    return `
      <tr data-index="${index}">
        <td>
          <div class="cell-company">
            <span class="avatar" style="--av:${colorFor(app.company)}">${esc(initials(app.company))}</span>
            <div class="meta">
              <strong title="${esc(app.company)}">${esc(app.company)}</strong>
              <span class="platform-badge ${platform.cls}">${platform.badge} ${platform.label}</span>
            </div>
          </div>
        </td>
        <td class="pos" title="${esc(app.position)}">${esc(app.position)}</td>
        <td><span class="badge ${status.cls}">${esc(app.status_label)}</span></td>
        <td class="cell-date">${fmtDate(app.last_occurred_at)}</td>
        <td class="cell-count">${app.event_count}</td>
      </tr>
    `;
  }).join("");

  $("#appRows").innerHTML = rows;
  $("#tableEmpty").hidden = apps.length > 0;
  if (apps.length === 0) {
    $("#tableEmpty p").textContent = (state.data.kpis.total === 0)
      ? "No applications yet. Connect Gmail or load demo data."
      : "No applications match the filters.";
  }

  $("#appRows").querySelectorAll("tr").forEach((row) => {
    row.addEventListener("click", () => {
      const app = state.view[Number(row.dataset.index)];
      if (app) openAppDialog(app);
    });
  });
}

/* ---------------- Timeline ---------------- */

function renderTimeline() {
  if (!state.data) return;
  const events = state.data.recent_events || [];
  if (!events.length) {
    $("#timeline").innerHTML = `<div class="tl-empty">No events yet.</div>`;
    return;
  }

  $("#timeline").innerHTML = events.map((event, index) => {
    const status = STATUS[event.type] || STATUS.applied;
    const iconName = EVENT_ICON[event.type] || "activity";
    return `
      <div class="tl-item" style="animation-delay:${index * 30}ms">
        <div class="tl-icon" style="--tl-color:${status.color}">${icon(iconName, 14)}</div>
        <div class="tl-body">
          <div class="tl-title">${esc(event.label)}</div>
          <div class="tl-sub">${esc(event.company)} · ${esc(event.position)} · ${esc(event.platform_label)}</div>
        </div>
        <div class="tl-time">${timeAgo(event.occurred_at)}</div>
      </div>
    `;
  }).join("");
}

/* ---------------- Detail dialog ---------------- */

function openAppDialog(app) {
  const platform = PLATFORM[app.platform] || PLATFORM.diger;
  const status = STATUS[app.status] || STATUS.applied;
  const events = app.events || [];
  const cells = [
    ["Application", fmtDate(app.applied_at)],
    ["First viewed", fmtDate(app.first_viewed_at)],
    ["Interview", fmtDate(app.interview_at)],
    ["Last activity", `${fmtDate(app.last_occurred_at)} · ${timeAgo(app.last_occurred_at)}`],
  ];

  $("#appDialogBody").innerHTML = `
    <div class="app-dialog-head">
      <span class="avatar" style="--av:${colorFor(app.company)}">${esc(initials(app.company))}</span>
      <div>
        <h2>${esc(app.company)}</h2>
        <p>${esc(app.position)} · ${platform.label}</p>
      </div>
    </div>
    <div style="margin-bottom:16px"><span class="badge ${status.cls}">${esc(app.status_label)}</span></div>
    <div class="detail-grid">
      ${cells.map(([label, value]) => `<div class="detail-cell"><span>${label}</span><b>${esc(value)}</b></div>`).join("")}
    </div>
    <h3 style="margin:0 0 8px;font-size:13px">Event history <span style="color:var(--muted-2);font-weight:500">(${app.event_count})</span></h3>
    <div class="detail-events">
      ${events.map((event) => {
        const meta = STATUS[event.type] || STATUS.applied;
        return `
          <div class="de">
            <span class="de-dot" style="--de-color:${meta.color}"></span>
            <div class="de-body">
              <b>${esc(event.label)}</b>
              <span title="${esc(event.subject)}">${esc(event.subject || "—")}</span>
            </div>
            <span class="de-time">${fmtDate(event.occurred_at)}</span>
          </div>
        `;
      }).join("") || `<div class="tl-empty">No event records.</div>`}
    </div>
  `;
  openDialog("appDialog");
}

/* ---------------- Onboarding ---------------- */

function updateOnboarding() {
  if (!state.data) return;
  const banner = $("#onboardBanner");
  const show = state.data.kpis.total === 0;
  banner.hidden = !show;
  if (!show) return;

  const connected = state.status?.auth_state === "connected";
  if (connected) {
    $("#onboardTitle").textContent = "Scanning your inbox";
    $("#onboardText").textContent = "No job application emails found yet. The dashboard updates automatically as new mail arrives. You can also try demo data.";
  } else {
    $("#onboardTitle").textContent = "No data yet";
    $("#onboardText").textContent = "Connect your Gmail account to start processing LinkedIn application emails automatically. This is a one-time setup.";
  }
  $("#onboardConnect").hidden = connected;
  $("#onboardDemo").textContent = state.status?.demo_total ? "Refresh demo data" : "Load demo data";
}

/* ---------------- Gmail connection ---------------- */

function setAuthBusy(busy) {
  $("#startAuthBtn").disabled = busy;
  $("#authCancelBtn").hidden = !busy;
}

async function connectGmail() {
  if (state.status?.auth_state === "running") {
    $("#connectNote").textContent = "Waiting for the Google consent screen. If you changed your mind, you can cancel the connection.";
    setAuthBusy(true);
    openDialog("connectDialog");
    watchAuth();
    return;
  }
  try {
    const result = await api("/api/auth/connect", { method: "POST" });
    if (result.state === "missing_credentials") {
      $("#credPath").textContent = result.credentials_path;
      openDialog("connectDialog");
      return;
    }
    if (result.state === "connected") {
      toast("Gmail is already connected.", "success");
      await loadSummary();
      return;
    }
    $("#connectNote").textContent = "The Google consent screen opened in your browser. Once you finish, this dashboard will update automatically.";
    setAuthBusy(true);
    openDialog("connectDialog");
    toast("The Google consent screen opened in your browser.", "info");
    await loadStatus();
    updateHeader();
    watchAuth();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function cancelAuth() {
  try {
    await api("/api/auth/cancel", { method: "POST" });
  } catch (err) {
    toast(err.message, "error");
    return;
  }
  if (state.authTimer) {
    clearInterval(state.authTimer);
    state.authTimer = null;
  }
  setAuthBusy(false);
  $("#connectNote").textContent = "Connection cancelled. You can try again whenever you're ready.";
  toast("Connection cancelled.", "info");
  await loadStatus();
  updateHeader();
}

function watchAuth() {
  if (state.authTimer) clearInterval(state.authTimer);
  const started = Date.now();
  state.authTimer = setInterval(async () => {
    const status = await loadStatus();
    if (!status) return;
    updateHeader();
    if (status.auth_state === "connected") {
      clearInterval(state.authTimer);
      state.authTimer = null;
      setAuthBusy(false);
      closeDialog("connectDialog");
      toast("Gmail connected! Scanning your emails…", "success");
      await loadSummary();
    } else if (status.auth_state === "error") {
      clearInterval(state.authTimer);
      state.authTimer = null;
      setAuthBusy(false);
      $("#connectNote").textContent = status.auth_error || "Connection could not be completed. Try again.";
      toast(status.auth_error || "Connection failed.", "error");
      updateHeader();
    } else if (status.auth_state === "disconnected") {
      clearInterval(state.authTimer);
      state.authTimer = null;
      setAuthBusy(false);
    } else if (Date.now() - started > 300000) {
      clearInterval(state.authTimer);
      state.authTimer = null;
      setAuthBusy(false);
      toast("Connection timed out. Try again.", "error");
    }
  }, 1500);
}

/* ---------------- Manual actions ---------------- */

async function manualSync() {
  if (state.status?.auth_state !== "connected") {
    toast("Connect your Gmail account first.", "error");
    connectGmail();
    return;
  }
  if (state.refreshing) return;
  state.refreshing = true;
  updateHeader();
  try {
    await api("/api/sync", { method: "POST" });
    toast("Sync started…", "info");
  } catch (err) {
    toast(err.message, "error");
  } finally {
    setTimeout(() => {
      state.refreshing = false;
      updateHeader();
      loadStatus();
    }, 2500);
  }
}

async function loadDemo() {
  try {
    const result = await api("/api/demo/load", { method: "POST" });
    closeDialog("demoDialog");
    toast(`${result.added} demo emails added.`, "success");
    await loadSummary();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function clearDemo() {
  if (!window.confirm("Remove demo data? Real Gmail data will not be touched.")) return;
  try {
    await api("/api/demo/clear", { method: "POST" });
    closeDialog("demoDialog");
    toast("Demo data cleared.", "success");
    await loadSummary();
  } catch (err) {
    toast(err.message, "error");
  }
}

/* ---------------- Dialog & toast ---------------- */

function openDialog(id) {
  const dialog = document.getElementById(id);
  if (dialog && !dialog.open) dialog.showModal();
}

function closeDialog(id) {
  const dialog = document.getElementById(id);
  if (dialog && dialog.open) dialog.close();
}

function toast(message, type = "info") {
  const symbol = type === "success" ? "✓" : type === "error" ? "!" : "i";
  const node = document.createElement("div");
  node.className = `toast ${type}`;
  node.innerHTML = `<span class="t-icon">${symbol}</span><span>${esc(message)}</span>`;
  $("#toastStack").appendChild(node);
  setTimeout(() => {
    node.classList.add("leave");
    setTimeout(() => node.remove(), 260);
  }, 4200);
}

/* ---------------- SSE ---------------- */

function startStream() {
  if (!("EventSource" in window)) return;
  const source = new EventSource("/api/stream");
  source.onmessage = (event) => {
    try {
      const message = JSON.parse(event.data);
      if (message.type === "sync") {
        loadSummary();
        loadStatus();
      } else if (message.type === "sync_error") {
        loadStatus();
      }
    } catch (err) {
      /* ignore */
    }
  };
}

/* ---------------- Start ---------------- */

function bindEvents() {
  $("#refreshBtn").addEventListener("click", manualSync);
  $("#connectBtn").addEventListener("click", connectGmail);
  $("#onboardConnect").addEventListener("click", connectGmail);
  $("#errorRetry").addEventListener("click", manualSync);
  $("#onboardDemo").addEventListener("click", loadDemo);
  $("#startAuthBtn").addEventListener("click", connectGmail);
  $("#authCancelBtn").addEventListener("click", cancelAuth);
  $("#loadDemoBtn").addEventListener("click", loadDemo);
  $("#clearDemoBtn").addEventListener("click", clearDemo);
  $("#demoToolsBtn").addEventListener("click", () => openDialog("demoDialog"));
  $("#demoPill").addEventListener("click", () => openDialog("demoDialog"));

  document.querySelectorAll("[data-close]").forEach((button) => {
    button.addEventListener("click", () => closeDialog(button.dataset.close));
  });

  document.querySelectorAll("dialog").forEach((dialog) => {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
  });

  const search = $("#searchInput");
  let searchTimer = null;
  search.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      state.filters.q = search.value;
      renderTable();
    }, 180);
  });

  $("#platformFilter").addEventListener("change", (event) => {
    state.filters.platform = event.target.value;
    renderTable();
  });
}

async function init() {
  bindEvents();
  const initialStatus = await loadStatus();
  await loadSummary();
  startStream();
  if (initialStatus?.auth_state === "running") {
    $("#connectNote").textContent = "Waiting for the Google consent screen. If you changed your mind, you can cancel the connection.";
    setAuthBusy(true);
    watchAuth();
  }

  setInterval(() => {
    loadStatus();
    updateHeader();
  }, 30000);

  setInterval(() => {
    if (!document.hidden) loadSummary();
  }, 60000);
}

init();
