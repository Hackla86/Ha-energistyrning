"use strict";
/* Energistyrning – webbgränssnitt (ren JavaScript, inga externa beroenden) */

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const ICON = {
  sun: "M12 7a5 5 0 1 1 0 10 5 5 0 0 1 0-10zm0-5 2.4 3.4H9.6L12 2zm0 20-2.4-3.4h4.8L12 22zM2 12l3.4-2.4v4.8L2 12zm20 0-3.4 2.4V9.6L22 12zM4.9 4.9l4.1.7-3.4 3.4-.7-4.1zm14.2 14.2-4.1-.7 3.4-3.4.7 4.1zM4.9 19.1l.7-4.1 3.4 3.4-4.1.7zM19.1 4.9l-.7 4.1-3.4-3.4 4.1-.7z",
  grid: "M11 2h2l5 20h-2.1l-1-4H9.1l-1 4H6l5-20zm-1.4 14h4.8L12 6.5 9.6 16zM4 6h16v2H4zm2 4h12v2H6z",
  house: "M12 3 2 12h3v8h5v-6h4v6h5v-8h3L12 3z",
  battery: "M16 4h-2V2h-4v2H8a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2z",
  bolt: "M13 2 4 14h7l-1 8 9-12h-7l1-8z",
  charge: "M12 22l-6-6h4V8h4v8h4l-6 6zM5 2h14v2H5z",
  self_consumption: "M12 4V1L8 5l4 4V6a6 6 0 0 1 6 6c0 1.2-.4 2.3-1 3.3l1.5 1.5A8 8 0 0 0 20 12a8 8 0 0 0-8-8zm0 14a6 6 0 0 1-6-6c0-1.2.4-2.3 1-3.3L5.5 7.2A8 8 0 0 0 4 12a8 8 0 0 0 8 8v3l4-4-4-4v3z",
  hold: "M7 5h3.5v14H7zm6.5 0H17v14h-3.5z",
  discharge: "M12 2l6 6h-4v8h-4V8H6l6-6zM5 20h14v2H5z",
  off: "M13 3h-2v10h2V3zm4.8 2.2-1.4 1.4A7 7 0 1 1 7.6 6.6L6.2 5.2a9 9 0 1 0 11.6 0z",
  info: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 2a8 8 0 1 1 0 16 8 8 0 0 1 0-16zm-1 3h2v2h-2zm0 4h2v6h-2z",
  warn: "M12 2 1 21h22L12 2zm-1 7h2v6h-2zm0 8h2v2h-2z",
  price: "M21.4 11.6l-9-9A2 2 0 0 0 11 2H4a2 2 0 0 0-2 2v7c0 .6.2 1 .6 1.4l9 9a2 2 0 0 0 2.8 0l7-7a2 2 0 0 0 0-2.8zM6.5 8a1.5 1.5 0 1 1 0-3 1.5 1.5 0 0 1 0 3z",
  peak: "M3 17l6-6 4 4 7-7v4h2V4h-8v2h4l-5 5-4-4-8 8z",
  clock: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 2a8 8 0 1 1 0 16 8 8 0 0 1 0-16zm-1 3v6l5 3 1-1.6-4-2.4V7z",
  cog: "M3 6h10v2H3zm14 0h4v2h-4zm-2-2h2v6h-2zM3 16h4v2H3zm8 0h10v2H11zm-2-2h2v6H9z",
  sensor: "M2 11h4l3-7 4 14 3-7h6v2h-4.6L13 22 9 8.5 7.4 13H2z",
  control: "M7 7h10a5 5 0 0 1 0 10H7A5 5 0 0 1 7 7zm10 2a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  car: "M5 11l1.5-4.5A2 2 0 0 1 8.4 5h7.2a2 2 0 0 1 1.9 1.5L19 11v6a1 1 0 0 1-1 1h-1a1 1 0 0 1-1-1v-1H8v1a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-6zm2.2-1h9.6l-1-3H8.2l-1 3zM7.5 14a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zm9 0a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z",
};
const svgIcon = (name, cls = "") => `<svg class="${cls}" viewBox="0 0 24 24"><path fill-rule="evenodd" d="${ICON[name] || ICON.info}"/></svg>`;

const MODE = {
  charge: { label: "Laddar från nät", short: "Ladda", color: "var(--m-charge)" },
  self_consumption: { label: "Självförbrukning", short: "Självförbr.", color: "var(--m-self)" },
  hold: { label: "Håller batteriet", short: "Håll", color: "var(--m-hold)" },
  discharge: { label: "Urladdning", short: "Urladda", color: "var(--m-discharge)" },
  off: { label: "Inaktiv", short: "Av", color: "var(--m-off)" },
};

const state = {
  status: null, sections: null, saved: {}, draft: {}, errors: {}, entities: null,
  overrideMinutes: 60, tab: "overview", openPicker: null,
};

/* ---------------------------------------------------------------- hjälp */
async function api(path, body) {
  const opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const res = await fetch(path, opts);
  let data = null;
  try { data = await res.json(); } catch (e) { /* tomt svar */ }
  if (!res.ok) { const err = new Error((data && (data.error || "Fel")) || res.statusText); err.data = data; err.status = res.status; throw err; }
  return data;
}
const nf = (n, d = 0) => Number(n).toLocaleString("sv-SE", { minimumFractionDigits: d, maximumFractionDigits: d });
function fmtW(w) {
  if (w === null || w === undefined) return "–";
  const a = Math.abs(w);
  return a >= 1000 ? `${nf(w / 1000, a >= 10000 ? 0 : 1)} kW` : `${nf(w)} W`;
}
function fmtPrice(p) {
  if (p === null || p === undefined) return "–";
  return nf(p, Math.abs(p) >= 10 ? 1 : 2);
}
const hhmm = (iso) => (iso ? iso.slice(11, 16) : "");
function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast show" + (isError ? " error" : "");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.className = "toast"), 3200);
}
const priceUnit = () => (state.status && state.status.price && state.status.price.unit) || "kr/kWh";

/* ---------------------------------------------------------------- flikar */
function setTab(tab) {
  state.tab = tab;
  $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  $$(".tab-page").forEach((p) => p.classList.toggle("active", p.id === "page-" + tab));
  if ((tab === "strategy" || tab === "entities") && !state.sections) loadSettings();
  else if (tab === "strategy" || tab === "entities") renderSettings();
  if (tab === "entities" && !state.entities) loadEntities();
  if (tab === "log") renderLog($("#logFull"), (state.status && state.status.log) || [], 200);
}
$$("#tabs button").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));
document.addEventListener("click", (e) => {
  const g = e.target.closest("[data-goto]");
  if (g) setTab(g.dataset.goto);
});

/* ---------------------------------------------------------------- status */
async function refresh() {
  try {
    state.status = await api("api/status");
    renderStatus();
  } catch (e) {
    renderAlerts([`Kan inte nå tillägget: ${e.message}`], []);
  }
}

function renderStatus() {
  const s = state.status;
  if (!s || !s.ready) {
    renderAlerts((s && s.errors) || [], []);
    $("#heroCard").innerHTML = `<div class="empty">Startar…</div>`;
    return;
  }
  const toggle = $("#masterToggle");
  toggle.checked = !!s.enabled;
  $("#masterLabel").textContent = s.enabled ? "Aktiv" : "Av";
  $("#simBadge").hidden = !s.dry_run;
  renderAlerts(s.errors || [], s.warnings || []);
  renderHero(s);
  renderFlow(s.live);
  renderSoc(s);
  renderPrice(s);
  renderPeak(s);
  renderEv(s);
  renderChart(s);
  renderForecast(s);
  renderTariff(s);
  renderLog($("#logShort"), s.log || [], 5);
  if (state.tab === "log") renderLog($("#logFull"), s.log || [], 200);
  $("#flowTime").textContent = "Uppdaterad " + hhmm(s.now) + s.now.slice(16, 19);
}

function renderAlerts(errors, warnings) {
  const html = errors.map((e) => `<div class="alert error">${svgIcon("warn")}<div>${esc(e)}</div></div>`).join("") +
    warnings.map((w) => `<div class="alert warning">${svgIcon("info")}<div>${esc(w)}</div></div>`).join("");
  const el = $("#alerts");
  if (el.innerHTML !== html) el.innerHTML = html;
}

function renderHero(s) {
  const modeKey = !s.enabled ? "off" : (s.mode || s.desired || "off");
  const m = MODE[modeKey] || MODE.off;
  const chips = [];
  if (!s.enabled) chips.push(`<span class="chip"><span class="dot"></span>Systemet är avstängt – inga scener aktiveras</span>`);
  if (s.enabled && !s.mode && s.desired) chips.push(`<span class="chip"><span class="dot" style="--c:var(--warn)"></span>Startar…</span>`);
  if (s.dry_run && s.enabled) chips.push(`<span class="chip"><span class="dot" style="--c:var(--warn)"></span>Simulering – invertern styrs inte</span>`);
  if (s.pending) chips.push(`<span class="chip"><span class="dot" style="--c:${MODE[s.pending].color}"></span>Byter till ${esc(MODE[s.pending].label.toLowerCase())} strax</span>`);
  if (modeKey === "charge" && s.charge_w) chips.push(`<span class="chip"><span class="dot" style="--c:var(--m-charge)"></span>Laddeffekt ${fmtW(s.charge_w)}</span>`);
  chips.push(`<span class="chip"><span class="dot" style="--c:var(--battery)"></span>Laddmål ${nf(s.target_soc)} %</span>`);
  if (s.target_note) chips.push(`<span class="chip"><span class="dot" style="--c:var(--solar)"></span>${esc(s.target_note)}</span>`);
  if (s.peak.shave && modeKey === "self_consumption") chips.push(`<span class="chip"><span class="dot" style="--c:var(--accent)"></span>Batteriet tar över vid ${fmtW(s.peak.start_w)}</span>`);
  if (s.peak.active) chips.push(`<span class="chip"><span class="dot" style="--c:var(--danger)"></span>Över effektgränsen</span>`);
  if (!s.enabled && s.desired) chips.push(`<span class="chip"><span class="dot" style="--c:${MODE[s.desired].color}"></span>Skulle välja: ${esc(MODE[s.desired].label.toLowerCase())}</span>`);

  const ov = s.override;
  const ovMode = ov ? ov.mode : null;
  const until = ov ? (ov.until ? "till " + new Date(ov.until).toLocaleTimeString("sv-SE", { hour: "2-digit", minute: "2-digit" }) : "tills vidare") : "";
  const btn = (key, label, color) =>
    `<button data-ov="${key}" class="${(key === "auto" ? !ovMode : ovMode === key) ? "on" : ""}" style="--c:${color}"><span class="dot"></span>${label}</button>`;
  const mins = [[30, "30 min"], [60, "1 timme"], [120, "2 timmar"], [240, "4 timmar"], [0, "Tills vidare"]];

  const html = `
    <div class="mode-row">
      <div class="mode-icon" style="--mc:${m.color}">${svgIcon(modeKey)}</div>
      <div>
        <div class="mode-label">Aktuellt läge${ovMode ? " · manuellt" : ""}</div>
        <div class="mode-name">${esc(m.label)}</div>
      </div>
    </div>
    <div class="reason">${svgIcon("info")}<div>${esc(s.reason || "")}</div></div>
    <div class="chips">${chips.join("")}</div>
    ${upcoming(s)}
    <div class="override">
      <div class="override-title"><span>Styr manuellt</span><span>${ovMode ? "Manuellt " + esc(until) : "Automatik"}</span></div>
      <div class="seg">
        ${btn("auto", "Auto", "var(--accent)")}
        ${btn("charge", "Ladda", MODE.charge.color)}
        ${btn("self_consumption", "Självförbr.", MODE.self_consumption.color)}
        ${btn("hold", "Håll", MODE.hold.color)}
        ${btn("discharge", "Urladda", MODE.discharge.color)}
        <select id="ovMinutes" title="Hur länge det manuella läget ska gälla">
          ${mins.map(([v, l]) => `<option value="${v}" ${v === state.overrideMinutes ? "selected" : ""}>${l}</option>`).join("")}
        </select>
      </div>
    </div>`;
  if (html === renderHero.last) return;
  renderHero.last = html;
  $("#heroCard").innerHTML = html;
  $("#ovMinutes").addEventListener("change", (e) => { state.overrideMinutes = Number(e.target.value); renderHero.last = null; });
  $$("#heroCard [data-ov]").forEach((b) => b.addEventListener("click", () => setOverride(b.dataset.ov)));
}

function upcoming(s) {
  const plan = s.plan || [];
  const cur = plan.findIndex((p) => p.action);
  if (cur < 0) return "";
  const rows = [];
  let last = plan[cur].action;
  for (let i = cur + 1; i < plan.length && rows.length < 4; i++) {
    if (plan[i].action && plan[i].action !== last) {
      last = plan[i].action;
      const tomorrow = plan[i].start.slice(0, 10) !== s.now.slice(0, 10);
      rows.push(`<div class="up-row"><span class="up-time">${tomorrow ? "imorgon " : ""}${hhmm(plan[i].start)}</span>` +
        `<span class="dot" style="--c:${MODE[last].color}"></span><span>${esc(MODE[last].label)}</span>` +
        `<span class="muted small">${fmtPrice(plan[i].price)} ${esc(s.price.unit || "")}</span></div>`);
    }
  }
  if (!rows.length) return "";
  return `<div class="upcoming"><div class="override-title"><span>Planerat framåt</span><span>enligt elpris</span></div>${rows.join("")}</div>`;
}

async function setOverride(key) {
  try {
    if (key === "auto") await api("api/override", { mode: null });
    else {
      if (state.status && !state.status.enabled) toast("Obs: systemet är avstängt – slå på det för att manuella lägen ska verkställas");
      await api("api/override", { mode: key, minutes: state.overrideMinutes });
    }
    setTimeout(refresh, 300);
  } catch (e) { toast(e.message, true); }
}

$("#masterToggle").addEventListener("change", async (e) => {
  const on = e.target.checked;
  if (on && state.status && !state.status.dry_run &&
      !confirm("Systemet kommer att börja styra batteriet genom att aktivera dina scener. Fortsätta?")) {
    e.target.checked = false;
    return;
  }
  try {
    await api("api/enabled", { enabled: on });
    toast(on ? "Systemet aktiverat" : "Systemet inaktiverat");
    setTimeout(refresh, 300);
  } catch (err) { toast(err.message, true); e.target.checked = !on; }
});

/* ---------------------------------------------------------------- energiflöde */
// SVG:n byggs en gång och uppdateras sedan på plats, så att animationerna inte startar om var 3:e sekund.
const FLOW = {
  pv: { d: "M200 92L200 143", color: "var(--solar)" },
  grid: { d: "M102 165L178 165", color: "var(--grid)" },
  load: { d: "M222 165L298 165", color: "var(--house)" },
  batt: { d: "M200 187L200 238", color: "var(--battery)" },
  car: { d: "M338 203L338 240", color: "var(--car)" },
};
const NODES = {
  pv: { x: 200, y: 52, icon: "sun", color: "var(--solar)", pos: "right" },
  grid: { x: 62, y: 165, icon: "grid", color: "var(--grid)", pos: "below" },
  load: { x: 338, y: 165, icon: "house", color: "var(--house)", pos: "above" },
  batt: { x: 200, y: 278, icon: "battery", color: "var(--battery)", pos: "below" },
  car: { x: 338, y: 278, icon: "car", color: "var(--car)", pos: "below" },
};
const ARC = 2 * Math.PI * 38;
function buildFlow() {
  const lines = Object.entries(FLOW).map(([k, f]) =>
    `<g id="pf-g-${k}"><path class="pf-line" d="${f.d}"/><path id="pf-f-${k}" class="pf-flow" stroke="${f.color}" d="${f.d}" style="display:none"/></g>`).join("");
  const nodes = Object.entries(NODES).map(([k, n]) => {
    const lx = n.pos === "right" ? n.x + 52 : n.x;
    const ly = n.pos === "right" ? n.y + 4 : n.pos === "above" ? n.y - 48 : n.y + 58;
    const anchor = n.pos === "right" ? "start" : "middle";
    const arc = k === "batt" ? `<circle id="pf-soc" cx="${n.x}" cy="${n.y}" r="38" fill="none" stroke="var(--battery)" stroke-width="4"
        stroke-linecap="round" stroke-dasharray="0 ${ARC}" transform="rotate(-90 ${n.x} ${n.y})"/>` : "";
    return `<g class="pf-node" id="pf-n-${k}"><circle class="ring" cx="${n.x}" cy="${n.y}" r="38" stroke="${n.color}" stroke-opacity=".28"/>${arc}
      <g transform="translate(${n.x - 11} ${n.y - 25})" fill="${n.color}"><path fill-rule="evenodd" d="${ICON[n.icon]}"/></g>
      <text id="pf-v-${k}" class="val" x="${n.x}" y="${n.y + 17}">–</text>
      <text id="pf-l-${k}" class="sub" x="${lx}" y="${ly}" style="text-anchor:${anchor}"></text></g>`;
  }).join("");
  $("#powerflow").innerHTML = `<svg viewBox="0 0 400 350" role="img" aria-label="Energiflöde">${lines}
    <circle class="pf-hub" cx="200" cy="165" r="22"/>
    <g transform="translate(189 154)" fill="var(--muted)"><path d="${ICON.bolt}"/></g>${nodes}</svg>`;
}
function renderFlow(live) {
  if (!$("#pf-f-pv")) buildFlow();
  const T = 15;
  const val = (x) => (x === null || x === undefined ? null : x);
  const pv = val(live.pv), grid = val(live.grid), batt = val(live.battery), load = val(live.load), soc = val(live.soc);
  const setFlow = (k, w, forward) => {
    const el = $("#pf-f-" + k);
    const on = w !== null && Math.abs(w) > T;
    el.style.display = on ? "" : "none";
    if (!on) return;
    el.classList.toggle("rev", !forward);
    const spd = Math.max(0.45, 2.4 - Math.abs(w) / 2500).toFixed(1) + "s";
    if (el.style.getPropertyValue("--spd") !== spd) el.style.setProperty("--spd", spd);
  };
  setFlow("pv", pv, true);
  setFlow("grid", grid, (grid || 0) > 0);
  setFlow("load", load, true);
  setFlow("batt", batt, (batt || 0) < 0);
  const abs = (w) => (w === null ? "–" : fmtW(Math.abs(w)));
  const text = (id, t) => { const el = $(id); if (el.textContent !== t) el.textContent = t; };
  text("#pf-v-pv", abs(pv));
  text("#pf-v-grid", abs(grid));
  text("#pf-v-load", abs(load));
  text("#pf-v-batt", abs(batt));
  const sol = (state.status && state.status.solar) || {};
  const fc = sol.tomorrow ?? sol.today;
  const src = { solcast: "Solcast", forecast_solar: "Forecast.Solar", custom: "prognos" }[sol.source] || "prognos";
  text("#pf-l-pv", fc === null || fc === undefined ? "Sol" :
    `Sol · ${src} ${sol.tomorrow != null ? "imorgon" : "idag"} ${nf(fc, 1)} kWh`);
  text("#pf-l-grid", grid === null ? "Nät" : grid > T ? "Nät · köper" : grid < -T ? "Nät · säljer" : "Nät");
  text("#pf-l-load", "Hus");
  text("#pf-l-batt", (soc === null ? "Batteri" : `Batteri · ${nf(soc)} %`) +
    (batt === null ? "" : batt > T ? " · urladdar" : batt < -T ? " · laddar" : ""));
  $("#pf-soc").setAttribute("stroke-dasharray", `${(ARC * Math.max(0, Math.min(100, soc || 0))) / 100} ${ARC}`);
  const ev = state.status && state.status.ev;
  $("#pf-g-car").style.display = ev ? "" : "none";
  $("#pf-n-car").style.display = ev ? "" : "none";
  if (ev) {
    const ew = ev.power === null || ev.power === undefined ? null : ev.power;
    setFlow("car", ew, true);
    text("#pf-v-car", abs(ew));
    text("#pf-l-car", "Elbil" + (ev.soc != null ? ` · ${nf(ev.soc)} %` : "") +
      (ev.paused ? " · pausad" : ev.charging ? (ev.amps ? ` · ${nf(ev.amps)} A` : " · laddar") : ""));
  }
}

/* ---------------------------------------------------------------- KPI-kort */
function renderSoc(s) {
  const soc = s.live.soc;
  $("#socCard").innerHTML = `
    <div class="kpi-top"><div class="kpi-title">${svgIcon("battery")}Batteri</div></div>
    <div class="kpi-value">${soc === null ? "–" : nf(soc)}<small>%</small></div>
    <div class="bar"><i style="width:${Math.max(0, Math.min(100, soc || 0))}%;background:var(--battery)"></i>
      <span class="mark" style="left:${s.target_soc}%" title="Laddmål"></span></div>
    <div class="kpi-foot"><span>Laddmål ${nf(s.target_soc)} %</span><span>${s.live.battery === null ? "" :
      s.live.battery > 15 ? "Urladdar " + fmtW(s.live.battery) : s.live.battery < -15 ? "Laddar " + fmtW(-s.live.battery) : "Vilar"}</span></div>`;
}

function renderPrice(s) {
  const p = s.price || {};
  const lvl = { expensive: "Dyrt", normal: "Normalt", cheap: "Billigt" }[p.level] || "";
  const nextExp = p.next_expensive ? `Nästa dyra period ${hhmm(p.next_expensive)}` : "Ingen dyr period framåt";
  $("#priceCard").innerHTML = `
    <div class="kpi-top"><div class="kpi-title">${svgIcon("price")}Elpris nu</div>${lvl ? `<span class="level ${p.level}">${lvl}</span>` : ""}</div>
    <div class="kpi-value">${fmtPrice(p.current)}<small>${esc(p.unit || "")}</small></div>
    <div class="kpi-foot"><span>Snitt idag ${fmtPrice(p.avg)}</span><span>Dyrt från ${fmtPrice(p.expensive_from)}</span></div>
    <div class="kpi-foot"><span>Min ${fmtPrice(p.min)} · Max ${fmtPrice(p.max)}</span><span>${nextExp}</span></div>`;
}

function renderPeak(s) {
  const pk = s.peak;
  const net = s.live.net;
  const limit = pk.limit || 0;
  const metric = pk.metric;
  const pct = limit > 0 && metric !== null ? Math.min(100, (Math.max(0, metric) / limit) * 100) : 0;
  const color = pct >= 100 ? "var(--danger)" : pct > 80 ? "var(--warn)" : "var(--accent)";
  const what = (pk.window === 0 ? "Effekt nu" : pk.window === 15 ? "Prognos denna kvart" : "Prognos denna timme") +
    (s.ev && s.ev.enabled ? " (utan elbil – den styrs separat)" : "");
  let badge = `<span class="level normal">Ingen gräns</span>`;
  if (pk.enabled && limit > 0) badge = pk.active ? `<span class="level active">Över gräns</span>` : `<span class="level ok">Under gräns</span>`;
  const shave = pk.shave ? `Toppkapning: batteriet tar över vid ${fmtW(pk.start_w)}` : "Toppkapning av";
  renderPeakCtl(pk);
  $("#peakBody").innerHTML = `
    <div class="kpi-top"><div class="kpi-title">${svgIcon("peak")}Effekttariff</div>${badge}</div>
    <div class="kpi-value">${metric === null || metric === undefined ? "–" : fmtW(metric)}<small>/ ${limit > 0 ? fmtW(limit) : "ingen gräns"}</small></div>
    <div class="bar"><i style="width:${pct}%;background:${color}"></i></div>
    <div class="kpi-foot"><span>${what}</span><span>Husets behov ${fmtW(net)}</span></div>
    ${pk.shave ? "" : `<div class="kpi-foot"><span>${shave}</span></div>`}
`;
}

/* Snabbjustering av startgränsen – byggs en gång så att den inte nollställs vid varje uppdatering */
const START_MIN = 0, START_MAX = 1500, START_STEP = 50;
let startBusy = false, startTimer = null;
function renderPeakCtl(pk) {
  const box = $("#peakCtl");
  box.hidden = !pk.shave;
  if (!pk.shave) return;
  if (!box.firstChild) {
    box.className = "start-ctl";
    box.innerHTML = `
      <div class="start-label">Startgräns<small>batteriet tar över vid</small></div>
      <div class="stepper">
        <button type="button" class="btn sm" data-d="-1" aria-label="Sänk">−</button>
        <input type="number" id="startInput" min="${START_MIN}" max="${START_MAX}" step="${START_STEP}" inputmode="numeric">
        <span class="unit">W</span>
        <button type="button" class="btn sm" data-d="1" aria-label="Höj">+</button>
      </div>
      <input type="range" id="startRange" min="${START_MIN}" max="${START_MAX}" step="${START_STEP}">
      <div class="start-actual" id="startActual"></div>`;
    const inp = $("#startInput"), rng = $("#startRange");
    const set = (v, now) => {
      v = Math.max(START_MIN, Math.min(START_MAX, Math.round(Number(v) / START_STEP) * START_STEP));
      if (!Number.isFinite(v)) return;
      inp.value = v; rng.value = v;
      startBusy = true;
      clearTimeout(startTimer);
      startTimer = setTimeout(() => saveStart(v), now ? 0 : 700);
    };
    box.querySelectorAll("[data-d]").forEach((b) =>
      b.addEventListener("click", () => set(Number(inp.value) + Number(b.dataset.d) * START_STEP)));
    rng.addEventListener("input", () => { inp.value = rng.value; startBusy = true; clearTimeout(startTimer); });
    rng.addEventListener("change", () => set(rng.value, true));
    inp.addEventListener("change", () => set(inp.value, true));
    inp.addEventListener("focus", () => { startBusy = true; });
    inp.addEventListener("blur", () => { if (!startTimer) startBusy = false; });
  }
  if (!startBusy) { $("#startInput").value = pk.start_w; $("#startRange").value = pk.start_w; }
  const act = pk.start_actual;
  const dry = state.status && state.status.dry_run;
  $("#startActual").textContent = act === null || act === undefined ? "" :
    `Växelriktaren just nu: ${fmtW(act)}` + (dry && Math.round(act) !== pk.start_w ? " · skrivs inte i simuleringsläge" : "");
}
async function saveStart(v) {
  try {
    const res = await api("api/start_power", { watts: v });
    if (state.saved) { state.saved.discharge_start_w = res.watts; if (state.draft) state.draft.discharge_start_w = res.watts; }
    toast(`Startgräns ${res.watts} W sparad`);
    setTimeout(refresh, 800);
  } catch (e) {
    toast("Kunde inte spara startgränsen: " + ((e.data && e.data.errors && e.data.errors.discharge_start_w) || e.message), true);
  } finally {
    startTimer = null;
    if (document.activeElement !== $("#startInput")) startBusy = false;
  }
}

function renderTariff(s) {
  const tf = s.peak && s.peak.tariff;
  const card = $("#tariffCard");
  card.hidden = !tf;
  if (!tf) return;
  const months = ["januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti", "september", "oktober", "november", "december"];
  const month = months[Number(s.now.slice(5, 7)) - 1];
  const nowCat = s.peak.category === "high" ? "Höglast" : "Låglast";
  const row = (key, label) => {
    const c = tf[key];
    const tops = c.top.length ? c.top.map((x) => `${Number(x.day.slice(8))}/${Number(x.day.slice(5, 7))} ${fmtW(x.w)}`).join(" · ") : "Inga toppar ännu";
    return `<div class="tariff-row">
      <div class="tariff-head"><span class="tariff-cat ${key}">${label}</span><span>${fmtW(c.avg_w)} × ${nf(c.kr_kw)} kr/kW</span><b>${nf(c.cost_kr)} kr</b></div>
      <div class="tariff-tops">${tops}</div></div>`;
  };
  card.innerHTML = `
    <div class="tariff-sum">
      <div class="kpi-top"><div class="kpi-title">${svgIcon("price")}Effektavgift ${month}</div>
        <span class="level ${s.peak.category === "high" && s.peak.high_season ? "active" : "normal"}">${nowCat} nu</span></div>
      <div class="kpi-value">${nf(tf.total_kr)}<small>kr hittills</small></div>
      <div class="kpi-foot"><span>Snitt av de ${tf.n} högsta dygnen per kategori</span></div>
    </div>
    ${row("high", "Höglast")}
    ${row("low", "Låglast")}`;
}

function renderEv(s) {
  const card = $("#evCard");
  const ev = s.ev;
  card.hidden = !ev;
  if (!ev) return;
  const a = ev.enabled ? (ev.set_a ?? ev.desired_a) : (ev.amps != null ? Math.round(ev.amps * 10) / 10 : null);
  let badge = `<span class="level normal">–</span>`;
  if (ev.paused) badge = `<span class="level active">Pausad</span>`;
  else if (ev.charging) badge = `<span class="level ok">Laddar</span>`;
  else if (ev.power !== null) badge = `<span class="level normal">Laddar inte</span>`;
  const pct = a ? Math.min(100, (a / ev.max_a) * 100) : 0;
  card.innerHTML = `
    <div class="kpi-top"><div class="kpi-title">${svgIcon("car")}Elbil</div>${badge}</div>
    <div class="kpi-value">${ev.power === null ? "–" : fmtW(ev.power)}<small>${a ? "· " + (ev.paused ? "paus" : nf(a, Number.isInteger(a) ? 0 : 1) + " A") : ""}</small></div>
    ${ev.enabled ? `<div class="bar"><i style="width:${ev.paused ? 0 : pct}%;background:var(--car)"></i></div>` : ""}
    <div class="kpi-foot"><span>${esc(ev.reason || "")}</span></div>
    <div class="kpi-foot"><span>${ev.soc != null ? "Bilens laddnivå " + nf(ev.soc) + " %" : ""}</span><span>Max ${ev.max_a} A</span></div>`;
}

/* ---------------------------------------------------------------- diagram */
/* Plan kommande dygn: lägesband + beräknad laddnivå */
function renderPlanNotes(s, slots) {
  const notes = s.plan_notes || [];
  const charging = slots.some((p) => p.action === "charge");
  const box = $("#fcNotes");
  if (!notes.length) { box.innerHTML = ""; return; }
  box.innerHTML = `<div class="fc-notes-title">${charging ? "Nätladdning i planen" : "Varför planeras ingen nätladdning?"}</div>` +
    `<ul>${notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>`;
}

function renderForecast(s) {
  const HORIZON = 24 * 3600 * 1000;
  const now = Date.parse(s.now);
  const slots = (s.plan || []).filter((p) => p.action && Date.parse(p.end) > now && Date.parse(p.start) < now + HORIZON);
  renderPlanNotes(s, slots);
  $("#fcLegend").innerHTML = [["charge", "Ladda"], ["self_consumption", "Självförbrukning"], ["hold", "Håll"], ["discharge", "Urladda"]]
    .map(([k, l]) => `<span><i style="background:${MODE[k].color}"></i>${l}</span>`).join("") +
    `<span><i style="background:var(--battery);height:3px;border-radius:2px"></i>Laddnivå</span>` +
    `<span><i class="line" style="border-color:var(--warn)"></i>Effektreserv</span>`;
  if (!slots.length || s.live.soc === null) {
    $("#fcChart").innerHTML = `<div class="empty">${!slots.length ? "Ingen plan ännu – elpriser saknas." : "Batteriets laddnivå saknas."}</div>`;
    return;
  }
  const W = 1000, H = 240, pl = 46, pr = 8, bandY = 6, bandH = 30, pt = 52, pb = 30;
  const t0 = now, t1 = Math.min(now + HORIZON, Date.parse(slots[slots.length - 1].end));
  const X = (ms) => pl + ((Math.max(t0, Math.min(t1, ms)) - t0) / (t1 - t0)) * (W - pl - pr);
  const Y = (v) => pt + (1 - v / 100) * (H - pt - pb);

  let g = "";
  for (const v of [0, 25, 50, 75, 100]) {
    g += `<line class="gridline" x1="${pl}" x2="${W - pr}" y1="${Y(v)}" y2="${Y(v)}"/>` +
      `<text class="axis" x="${pl - 8}" y="${Y(v) + 4}" text-anchor="end">${v} %</text>`;
  }
  // Lägesband – sammanhängande perioder med samma läge slås ihop
  let band = "";
  const runs = [];
  slots.forEach((p, i) => {
    const last = runs[runs.length - 1];
    if (last && last.action === p.action) { last.end = p.end; last.to = i; } else runs.push({ action: p.action, start: p.start, end: p.end, from: i, to: i });
  });
  runs.forEach((r) => {
    const x0 = X(Date.parse(r.start)), x1 = X(Date.parse(r.end)), w = Math.max(1, x1 - x0 - 1.5);
    band += `<rect x="${x0}" y="${bandY}" width="${w}" height="${bandH}" rx="6" fill="${MODE[r.action].color}" opacity=".9"/>`;
    const label = MODE[r.action].label;
    if (w > label.length * 6.6 + 16) band += `<text x="${x0 + w / 2}" y="${bandY + bandH / 2 + 4}" text-anchor="middle" font-size="11.5" font-weight="600" fill="#fff">${esc(label)}</text>`;
    else if (w > 44) band += `<text x="${x0 + w / 2}" y="${bandY + bandH / 2 + 4}" text-anchor="middle" font-size="10.5" font-weight="600" fill="#fff">${hhmm(r.start)}</text>`;
  });
  // Laddnivå
  const pts = [[X(now), Y(s.live.soc)]];
  slots.forEach((p) => { if (p.soc !== null && p.soc !== undefined) pts.push([X(Date.parse(p.end)), Y(p.soc)]); });
  const path = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join("");
  const area = `${path}L${pts[pts.length - 1][0].toFixed(1)},${Y(0)}L${pts[0][0].toFixed(1)},${Y(0)}Z`;
  const lim = s.soc_limits || {};
  let lines = "";
  if (lim.reserve) lines += `<line x1="${pl}" x2="${W - pr}" y1="${Y(lim.reserve)}" y2="${Y(lim.reserve)}" stroke="var(--warn)" stroke-width="1.5" stroke-dasharray="6 5"/>`;
  lines += `<path d="${area}" fill="var(--battery)" opacity=".12"/>` +
    `<path d="${path}" fill="none" stroke="var(--battery)" stroke-width="2.5" stroke-linejoin="round"/>` +
    `<circle cx="${pts[0][0]}" cy="${pts[0][1]}" r="4.5" fill="var(--battery)"/>`;
  const endSoc = slots[slots.length - 1].soc;
  if (endSoc !== null && endSoc !== undefined) {
    const [ex, ey] = pts[pts.length - 1];
    lines += `<text x="${ex - 4}" y="${ey - 8}" text-anchor="end" font-size="11" font-weight="700" fill="var(--battery)">${nf(endSoc)} %</text>`;
  }
  // Tidsaxel
  let labels = "";
  slots.forEach((p, i) => {
    const hh = p.start.slice(11, 13), mm = p.start.slice(14, 16);
    if (mm !== "00" || Date.parse(p.start) <= now || Number(hh) % 3 !== 0) return;
    const x = X(Date.parse(p.start));
    if (x - pl < 40) return; // krockar med "Nu"
    const midnight = hh === "00";
    labels += `<text class="axis" x="${x}" y="${H - 10}" text-anchor="middle" ${midnight ? 'font-weight="700"' : ""}>${midnight ? "Imorgon" : hh}</text>`;
    if (midnight) g += `<line class="gridline" x1="${x}" x2="${x}" y1="${bandY}" y2="${H - pb}" stroke-dasharray="4 4"/>`;
  });
  labels += `<text class="axis" x="${pl}" y="${H - 10}" text-anchor="start" font-weight="700">Nu</text>`;
  // Osynliga träffytor för tooltip
  let hits = "";
  slots.forEach((p, i) => {
    const x0 = X(Date.parse(p.start)), x1 = X(Date.parse(p.end));
    hits += `<rect data-i="${i}" x="${x0}" y="0" width="${Math.max(1, x1 - x0)}" height="${H - pb}" fill="transparent"/>`;
  });
  $("#fcChart").innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${g}${band}${lines}${labels}<line id="fcCursor" y1="${bandY}" y2="${H - pb}" stroke="var(--text)" stroke-width="1" opacity="0"/>${hits}</svg>`;
  const svg = $("#fcChart svg");
  svg.addEventListener("mousemove", (e) => {
    const r = e.target.closest("rect[data-i]");
    const tip = $("#tooltip");
    if (!r) { tip.className = "tooltip"; return; }
    const p = slots[Number(r.dataset.i)];
    const cur = $("#fcCursor");
    const cx = X(Date.parse(p.end)); cur.setAttribute("x1", cx); cur.setAttribute("x2", cx); cur.setAttribute("opacity", ".35");
    tip.innerHTML = `<b>${hhmm(p.start)}–${hhmm(p.end)}</b> ${p.start.slice(0, 10) !== s.now.slice(0, 10) ? "imorgon" : ""}<br>` +
      `${MODE[p.action].label} · ${fmtPrice(p.price)} ${esc(s.price.unit || "")}<br>` +
      (p.soc !== null && p.soc !== undefined ? `Laddnivå därefter ca ${nf(p.soc)} %` : "");
    tip.style.left = Math.min(window.innerWidth - 210, e.clientX + 14) + "px";
    tip.style.top = e.clientY + 14 + "px";
    tip.className = "tooltip show";
  });
  svg.addEventListener("mouseleave", () => { $("#tooltip").className = "tooltip"; $("#fcCursor").setAttribute("opacity", "0"); });
}

function renderChart(s) {
  const plan = s.plan || [];
  const legend = [["charge", "Ladda"], ["self_consumption", "Självförbrukning"], ["hold", "Håll"], ["discharge", "Urladda"]]
    .map(([k, l]) => `<span><i style="background:${MODE[k].color}"></i>${l}</span>`).join("") +
    `<span><i class="line"></i>Dyrt från</span>`;
  $("#legend").innerHTML = legend;
  if (!plan.length) {
    $("#chart").innerHTML = `<div class="empty">Inga elpriser tillgängliga ännu – välj elpris-sensor under <button class="link" data-goto="entities">Enheter</button>.</div>`;
    return;
  }
  const W = 1000, H = 250, pl = 46, pr = 8, pt = 14, pb = 30;
  const t = plan.map((p) => [Date.parse(p.start), Date.parse(p.end)]);
  const t0 = t[0][0], t1 = t[t.length - 1][1];
  const prices = plan.map((p) => p.price);
  const lo = Math.min(0, ...prices);
  let hi = Math.max(...prices, ...Object.values(s.thresholds || {}).filter((v) => v !== null), s.price.expensive_from || 0);
  hi = hi <= lo ? lo + 1 : hi * 1.08;
  const X = (ms) => pl + ((ms - t0) / (t1 - t0)) * (W - pl - pr);
  const Y = (v) => pt + (1 - (v - lo) / (hi - lo)) * (H - pt - pb);
  const now = Date.parse(s.now);

  const step = niceStep((hi - lo) / 4);
  let g = "";
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
    g += `<line class="gridline" x1="${pl}" x2="${W - pr}" y1="${Y(v)}" y2="${Y(v)}"/>` +
      `<text class="axis" x="${pl - 8}" y="${Y(v) + 4}" text-anchor="end">${fmtPrice(v)}</text>`;
  }
  let bars = "", labels = "";
  plan.forEach((p, i) => {
    const x = X(t[i][0]), w = Math.max(0.6, X(t[i][1]) - x - (plan.length > 60 ? 0.6 : 2));
    const past = !p.action;
    const color = past ? "var(--m-hold)" : MODE[p.action].color;
    const y0 = Y(Math.max(0, p.price)), y1 = Y(Math.min(0, p.price));
    bars += `<rect class="bar-rect" data-i="${i}" x="${x}" y="${y0}" width="${w}" height="${Math.max(1, y1 - y0)}" rx="${w > 6 ? 2 : 0.5}" fill="${color}" opacity="${past ? 0.25 : 0.9}"/>`;
    const hh = p.start.slice(11, 13), mm = p.start.slice(14, 16);
    if (mm === "00" && Number(hh) % 3 === 0) {
      const midnight = hh === "00" && i > 0;
      labels += `<text class="axis" x="${x}" y="${H - 10}" text-anchor="middle" ${midnight ? 'font-weight="700"' : ""}>${midnight ? "Imorgon" : hh}</text>`;
      if (midnight) g += `<line class="gridline" x1="${x}" x2="${x}" y1="${pt}" y2="${H - pb}" stroke-dasharray="4 4"/>`;
    }
  });
  // Dyrt-gränsen räknas per dygn – rita en linje för varje dygn
  let lines = "";
  const thr = s.thresholds || {};
  for (const day of Object.keys(thr)) {
    const idx = plan.map((p, i) => (p.start.slice(0, 10) === day ? i : -1)).filter((i) => i >= 0);
    if (!idx.length || thr[day] === null || thr[day] === undefined) continue;
    const x0 = X(t[idx[0]][0]), x1 = X(t[idx[idx.length - 1]][1]), y = Y(thr[day]);
    lines += `<line x1="${x0}" x2="${x1}" y1="${y}" y2="${y}" stroke="var(--danger)" stroke-width="1.5" stroke-dasharray="6 5"/>`;
  }
  if (now >= t0 && now <= t1) {
    lines += `<line x1="${X(now)}" x2="${X(now)}" y1="${pt - 4}" y2="${H - pb}" stroke="var(--text)" stroke-width="1.5"/>` +
      `<rect x="${X(now) - 15}" y="${pt - 12}" width="30" height="16" rx="8" fill="var(--text)"/>` +
      `<text x="${X(now)}" y="${pt}" text-anchor="middle" font-size="10.5" font-weight="700" fill="var(--bg)">Nu</text>`;
  }
  $("#chart").innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${g}${bars}${lines}${labels}</svg>`;
  const svg = $("#chart svg");
  svg.addEventListener("mousemove", (e) => {
    const r = e.target.closest("rect[data-i]");
    const tip = $("#tooltip");
    if (!r) { tip.className = "tooltip"; return; }
    const p = plan[Number(r.dataset.i)];
    const lvl = { expensive: "Dyrt", normal: "Normalt", cheap: "Billigt" }[p.level];
    tip.innerHTML = `<b>${hhmm(p.start)}–${hhmm(p.end)}</b> ${p.start.slice(0, 10) !== s.now.slice(0, 10) ? "imorgon" : ""}<br>` +
      `${fmtPrice(p.price)} ${esc(s.price.unit || "")} · ${lvl}<br>${p.action ? "Plan: " + MODE[p.action].label : "Passerad"}`;
    tip.style.left = Math.min(window.innerWidth - 190, e.clientX + 14) + "px";
    tip.style.top = e.clientY + 14 + "px";
    tip.className = "tooltip show";
  });
  svg.addEventListener("mouseleave", () => ($("#tooltip").className = "tooltip"));
}
function niceStep(raw) {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(raw, 1e-6))));
  const n = raw / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

/* ---------------------------------------------------------------- logg */
function renderLog(el, items, limit) {
  if (!items.length) { el.innerHTML = `<div class="empty">Inga händelser ännu.</div>`; return; }
  el.innerHTML = items.slice(0, limit).map((it) => {
    const d = new Date(it.ts);
    const today = new Date().toDateString() === d.toDateString();
    const ts = (today ? "" : d.toLocaleDateString("sv-SE", { day: "numeric", month: "short" }) + " ") +
      d.toLocaleTimeString("sv-SE", { hour: "2-digit", minute: "2-digit" });
    return `<div class="log-item ${esc(it.level)}"><span class="log-dot"></span><span class="log-time">${ts}</span><span class="log-text">${esc(it.text)}</span></div>`;
  }).join("");
}

/* ---------------------------------------------------------------- inställningar */
async function loadSettings() {
  try {
    const data = await api("api/settings");
    state.sections = data.sections;
    state.optionLabels = data.option_labels || {};
    state.saved = { ...data.values };
    state.draft = { ...data.values };
    state.errors = {};
    renderSettings();
  } catch (e) { toast("Kunde inte läsa inställningar: " + e.message, true); }
}
async function loadEntities() {
  try {
    state.entities = await api("api/entities");
    if (state.sections) renderSettings();
  } catch (e) { toast("Kunde inte hämta entiteter från Home Assistant: " + e.message, true); }
}

const isDirty = () => Object.keys(state.saved).some((k) => String(state.saved[k]) !== String(state.draft[k]));
function updateSavebar() {
  $("#savebar").classList.toggle("show", isDirty());
}
function visible(f) {
  if (f.show_if_domain) {
    const src = state.draft[f.show_if_domain.key] || "";
    if (!f.show_if_domain.domains.includes(src.split(".")[0])) return false;
  }
  return Object.entries(f.show_if || {}).every(([k, v]) => state.draft[k] === v);
}

function renderSettings() {
  if (!state.sections) return;
  for (const group of ["strategy", "entities"]) {
    const root = $("#settings-" + group);
    root.innerHTML = state.sections.filter((s) => s.group === group).map((sec) => `
      <div class="card">
        <div class="sec-head"><div class="sec-icon">${svgIcon(sec.icon)}</div><h2>${esc(sec.title)}</h2></div>
        ${sec.description ? `<p class="sec-desc">${esc(sec.description)}</p>` : ""}
        ${sec.fields.filter(visible).map(renderField).join("")}
      </div>`).join("");
  }
  bindFields();
  updateSavebar();
}

function renderField(f) {
  const v = state.draft[f.key];
  const err = state.errors[f.key];
  const help = f.help ? `<div class="help">${esc(f.help)}</div>` : "";
  const errHtml = err ? `<div class="err">${esc(err)}</div>` : "";
  const label = `<label class="lbl" for="f_${f.key}">${esc(f.label)}${f.required ? '<span class="req">*</span>' : ""}</label>`;
  let control = "";
  if (f.type === "number") {
    const unit = f.unit === "price" ? priceUnit() : f.unit;
    control = `<div class="num-wrap"><input type="number" id="f_${f.key}" data-key="${f.key}" value="${esc(v)}" step="${f.step}" min="${f.min}" max="${f.max}"><span class="unit">${esc(unit)}</span></div>`;
  } else if (f.type === "bool") {
    control = `<label class="switch"><input type="checkbox" id="f_${f.key}" data-key="${f.key}" ${v ? "checked" : ""}><span class="slider"></span></label>`;
  } else if (f.type === "select") {
    control = `<select id="f_${f.key}" data-key="${f.key}">${f.options.map((o) => `<option value="${esc(o.value)}" ${o.value === v ? "selected" : ""}>${esc(o.label)}</option>`).join("")}</select>`;
  } else if (f.type === "option") {
    const src = state.draft[f.source];
    const e = src ? entityInfo(src) : null;
    const opts = [...((e && e.options) || [])];
    if (v && !opts.includes(v)) opts.push(v);
    const hint = !state.entities ? "Hämtar…" : opts.length ? "Välj…" : "Inga alternativ hittades";
    const suffix = Object.keys(state.optionLabels || {}).find((sfx) => (src || "").endsWith(sfx));
    const labels = suffix ? state.optionLabels[suffix] : {};
    control = `<select id="f_${f.key}" data-key="${f.key}"><option value="">${hint}</option>${opts.map((o) =>
      `<option value="${esc(o)}" ${o === v ? "selected" : ""}>${esc(labels[o] ? o + " = " + labels[o] : o)}</option>`).join("")}</select>`;
    if (!state.entities && !loadEntities.busy) { loadEntities.busy = true; loadEntities().finally(() => (loadEntities.busy = false)); }
  } else if (f.type === "time") {
    control = `<input type="time" id="f_${f.key}" data-key="${f.key}" value="${esc(v)}">`;
  } else if (f.type === "entity") {
    return `<div class="field entity ${err ? "invalid" : ""}"><div class="field-row">${label}${renderPicker(f, v)}</div>${help}${errHtml}</div>`;
  }
  return `<div class="field ${err ? "invalid" : ""}"><div class="field-row">${label}${control}</div>${help}${errHtml}</div>`;
}

function entityInfo(id) {
  return (state.entities || []).find((e) => e.id === id);
}
function renderPicker(f, v) {
  const e = v ? entityInfo(v) : null;
  const isScene = f.domains.includes("scene");
  const stTxt = e && !isScene ? `${esc(e.state)}${e.unit ? " " + esc(e.unit) : ""}` : (v && state.entities && !e ? "saknas!" : "");
  return `<div class="picker" data-key="${f.key}">
    <button type="button" class="picker-btn ${v ? "" : "empty"}" data-picker="${f.key}">
      <span class="main"><div class="nm">${v ? esc(e ? e.name : v) : "Välj " + f.domains.join("/") + "…"}</div>${v ? `<div class="id">${esc(v)}</div>` : ""}</span>
      <span class="st">${stTxt}</span>
    </button>
    ${isScene && v ? `<button type="button" class="btn sm ghost" data-test="${esc(v)}" title="Aktivera scenen nu">Testa</button>` : ""}
  </div>`;
}

function bindFields() {
  $$("[data-key]").forEach((el) => {
    if (el.classList.contains("picker")) return;
    const key = el.dataset.key;
    const f = findField(key);
    const ev = el.type === "checkbox" || el.tagName === "SELECT" ? "change" : "input";
    el.addEventListener(ev, () => {
      state.draft[key] = el.type === "checkbox" ? el.checked : el.value;
      if (f.type === "number" && el.value !== "") state.draft[key] = Number(el.value);
      delete state.errors[key];
      if (f.type === "bool" || f.type === "select") renderSettings();
      else updateSavebar();
    });
  });
  $$("[data-picker]").forEach((b) => b.addEventListener("click", (e) => { e.stopPropagation(); openPicker(b.dataset.picker); }));
  $$("[data-test]").forEach((b) => b.addEventListener("click", async () => {
    if (!confirm(`Aktivera ${b.dataset.test} nu? Detta påverkar invertern direkt.`)) return;
    try { await api("api/test_scene", { entity_id: b.dataset.test }); toast("Scen aktiverad"); }
    catch (e) { toast(e.message, true); }
  }));
}
function findField(key) {
  for (const s of state.sections) for (const f of s.fields) if (f.key === key) return f;
  return null;
}

function closePicker() {
  const p = $(".pop");
  if (p) p.remove();
  state.openPicker = null;
}
function openPicker(key) {
  if (state.openPicker === key) { closePicker(); return; }
  closePicker();
  const f = findField(key);
  const wrap = $(`.picker[data-key="${key}"]`);
  const pop = document.createElement("div");
  pop.className = "pop";
  pop.innerHTML = `<input type="text" placeholder="Sök namn eller entitets-id…" autocomplete="off"><ul></ul>
    <div class="pop-foot"><span class="count"></span><button class="link" data-clear>Rensa val</button></div>`;
  wrap.appendChild(pop);
  state.openPicker = key;
  const input = $("input", pop), ul = $("ul", pop);
  let hl = 0, items = [];
  const draw = () => {
    if (!state.entities) { ul.innerHTML = `<li class="muted">Hämtar entiteter…</li>`; return; }
    const q = input.value.trim().toLowerCase();
    items = state.entities.filter((e) => f.domains.includes(e.id.split(".")[0]) &&
      (!q || e.id.toLowerCase().includes(q) || String(e.name).toLowerCase().includes(q)));
    hl = Math.min(hl, Math.max(0, items.length - 1));
    ul.innerHTML = items.slice(0, 300).map((e, i) => `<li data-id="${esc(e.id)}" class="${i === hl ? "hl" : ""}">
      <div><div>${esc(e.name)}</div><div class="id">${esc(e.id)}</div></div>
      <span class="st">${f.domains.includes("scene") ? "" : esc(e.state) + (e.unit ? " " + esc(e.unit) : "")}</span></li>`).join("") ||
      `<li class="muted">Inga träffar</li>`;
    $(".count", pop).textContent = `${items.length} st`;
  };
  const choose = (id) => {
    state.draft[key] = id;
    delete state.errors[key];
    closePicker();
    renderSettings();
  };
  input.addEventListener("input", () => { hl = 0; draw(); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { hl = Math.min(items.length - 1, hl + 1); draw(); e.preventDefault(); }
    else if (e.key === "ArrowUp") { hl = Math.max(0, hl - 1); draw(); e.preventDefault(); }
    else if (e.key === "Enter" && items[hl]) choose(items[hl].id);
    else if (e.key === "Escape") closePicker();
  });
  ul.addEventListener("click", (e) => { const li = e.target.closest("li[data-id]"); if (li) choose(li.dataset.id); });
  $("[data-clear]", pop).addEventListener("click", () => choose(""));
  pop.addEventListener("click", (e) => e.stopPropagation());
  draw();
  input.focus();
  if (!state.entities) loadEntities().then(draw);
}
document.addEventListener("click", () => closePicker());

$("#saveBtn").addEventListener("click", async () => {
  try {
    const res = await api("api/settings", state.draft);
    state.saved = { ...res.values };
    state.draft = { ...res.values };
    state.errors = {};
    renderSettings();
    toast("Inställningarna är sparade");
    setTimeout(refresh, 500);
  } catch (e) {
    state.errors = (e.data && e.data.errors) || {};
    renderSettings();
    const n = Object.keys(state.errors).length;
    toast(n ? `${n} fält behöver rättas` : e.message, true);
  }
});
$("#revertBtn").addEventListener("click", () => {
  state.draft = { ...state.saved };
  state.errors = {};
  renderSettings();
});
$("#suggestBtn").addEventListener("click", async () => {
  try {
    const found = await api("api/suggest", {});
    let n = 0;
    for (const [k, v] of Object.entries(found)) {
      if (!state.draft[k] || (k === "solar_source" && state.draft[k] !== v)) { state.draft[k] = v; n++; }
    }
    if (!state.entities) await loadEntities();
    renderSettings();
    toast(n ? `Fyllde i ${n} fält – kontrollera och spara` : "Hittade inget nytt att fylla i");
  } catch (e) { toast(e.message, true); }
});
window.addEventListener("beforeunload", (e) => { if (isDirty()) { e.preventDefault(); e.returnValue = ""; } });

/* ---------------------------------------------------------------- start */
refresh();
setInterval(refresh, 3000);
const tabFromHash = () => {
  const t = location.hash.slice(1);
  if (["overview", "strategy", "entities", "log"].includes(t) && t !== state.tab) setTab(t);
};
tabFromHash();
window.addEventListener("hashchange", tabFromHash);
$$("#tabs button").forEach((b) => b.addEventListener("click", () => history.replaceState(null, "", "#" + b.dataset.tab)));
