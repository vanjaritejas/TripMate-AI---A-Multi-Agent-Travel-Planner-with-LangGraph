"use strict";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const rich = (s) => esc(s).replace(/\*\*([^*]+?)\*\*/g, "<b>$1</b>"); // **place names** from the planner
const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? esc(u) : "#");
// Prices are stored in USD; show them in the chosen currency (home by default) using the plan's exchange rates.
const CUR_KEY = "tripmate-currency";
function priceCurrency() {
  const m = current.state.money;
  if (!m || !m.rates) return { cur: "USD", rate: 1 };
  let pick = null;
  try { pick = localStorage.getItem(CUR_KEY); } catch { /* storage blocked */ }
  const cur = pick && m.rates[pick] ? pick : m.home;
  return { cur, rate: m.rates[cur] || 1 };
}
const money = (n) => {
  const { cur, rate } = priceCurrency();
  const v = Math.round((Number(n) || 0) * rate);
  try { return new Intl.NumberFormat(undefined, { style: "currency", currency: cur, maximumFractionDigits: 0 }).format(v); }
  catch { return `${cur} ${v.toLocaleString()}`; }
};
const CUR_NAMES = { EUR: "euro", GBP: "pound", JPY: "yen", INR: "rupee", CHF: "franc", USD: "US dollar" };
function moneyPanel(s) {
  const m = s.money;
  if (!m || !m.rates) return "";
  const { cur } = priceCurrency();
  const chips = Object.keys(m.rates).map((code) => {
    const tag = code === m.home && code === m.local ? "home · local" : code === m.home ? "home" : code === m.local ? "local" : "";
    return `<button type="button" class="chip chip-sm${code === cur ? " active" : ""}" data-cur="${esc(code)}">${esc(code)}${tag ? ` <span class="muted">${tag}</span>` : ""}</button>`;
  }).join("");
  const fmt = (code) => { const r = m.rates[code]; return r >= 100 ? Math.round(r).toLocaleString() : r.toFixed(r >= 10 ? 1 : 2); };
  const local = m.local
    ? `${esc(m.country)} uses the ${esc(CUR_NAMES[m.local] ? `${CUR_NAMES[m.local]} (${m.local})` : m.local)}` +
      (m.local !== "USD" ? ` · 1 USD = ${fmt(m.local)} ${esc(m.local)}` : "") +
      (m.home !== m.local && m.home !== "USD" ? ` · 1 ${esc(m.home)} = ${(m.rates[m.local] / m.rates[m.home]).toFixed(2)} ${esc(m.local)}` : "")
    : (m.local_known ? `Live rates don't cover ${esc(m.country)}'s currency, so check it before you go` : "");
  return `<div class="cur-row"><span class="small muted">Show prices in</span>${chips}</div>` +
    (local ? `<p class="small cur-note">💱 ${local}.</p>` : "") +
    `<div class="source">Converted from USD estimates · ${esc(m.source)}${m.date ? `, ${esc(m.date)}` : ""}</div>`;
}
const fmtDate = (iso, opts = { month: "short", day: "numeric" }) => (iso ? new Date(iso + "T12:00:00").toLocaleDateString(undefined, opts) : "");

const NODES = [
  ["guardrail", "Guardrail", "🛡️"], ["supervisor", "Supervisor", "🧭"], ["flight", "Flights", "✈️"],
  ["hotel", "Hotels", "🏨"], ["weather", "Weather", "⛅"], ["budget", "Budget", "💰"],
  ["itinerary", "Itinerary", "🗺️"], ["review", "Your review", "👤"], ["final", "Final plan", "📄"],
];
const RESEARCH = ["flight", "hotel", "weather"];

let current = { threadId: null, state: {}, busy: false, status: null };

// Anonymous id for this browser: the sidebar lists only trips made here, and only this browser can
// review or delete them. Nothing personal is stored — it's a random string kept in localStorage.
const OWNER = (() => {
  const make = () => (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + Math.random().toString(36).slice(2, 12) + Math.random().toString(36).slice(2, 12));
  try {
    let id = localStorage.getItem("tripmate-owner");
    if (!/^[A-Za-z0-9-]{16,64}$/.test(id || "")) { id = make(); localStorage.setItem("tripmate-owner", id); }
    return id;
  } catch { return make(); } // private mode: trips last for this visit only
})();
const api = (url, opts = {}) => fetch(url, { ...opts, headers: { ...(opts.headers || {}), "X-TripMate-Owner": OWNER } });

// ------------------------------------------------------------------ helpers
function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), 2600);
}

function setNode(name, cls) {
  const el = document.querySelector(`.node[data-node="${name}"]`);
  if (!el) return;
  el.classList.remove("running", "done", "waiting", "blocked", "skipped");
  if (cls) el.classList.add(cls);
}

function resetPipeline() {
  $("nodes").innerHTML = NODES.map(([k, label, icon]) =>
    `<li class="node" data-node="${k}"><span class="n-icon" aria-hidden="true">${icon}</span>${label}</li>`).join("");
  $("logList").innerHTML = "";
  $("llmCalls").textContent = "";
}

function addLog(entries) {
  for (const e of entries || []) {
    const li = document.createElement("li");
    li.innerHTML = `<b>${esc(e.agent)}</b><span class="lt">${esc(e.summary)}${e.tool ? ` <span class="muted">· ${esc(e.tool)}${e.transport === "mcp" ? " via MCP" : ""}</span>` : ""}</span><span class="lms">${e.ms ?? 0} ms</span>`;
    $("logList").appendChild(li);
  }
}

function weatherIcon(code) {
  if (code == null) return "🌡️";
  if (code === 0) return "☀️";
  if (code <= 2) return "🌤️";
  if (code === 3) return "☁️";
  if (code <= 48) return "🌫️";
  if (code <= 67 || (code >= 80 && code <= 82)) return "🌧️";
  if (code <= 77 || code === 85 || code === 86) return "❄️";
  return "⛈️";
}

// ------------------------------------------------------------------ render
function renderAll(state) {
  const s = state || {};
  const dest = s.destination_place;
  const blocked = s.guardrail && s.guardrail.allowed === false;
  $("results").classList.toggle("hidden", !dest || blocked);
  if (!dest || blocked) return;
  renderHero(s);
  renderFlights(s);
  renderHotels(s);
  renderWeather(s);
  renderBudget(s);
  renderItinerary(s);
  renderMap(s);
  renderPacking(s);
}

function renderPacking(s) {
  const p = s.packing, el = $("packingCard");
  el.classList.toggle("hidden", !p);
  if (!p) return;
  const key = `tripmate-pack-${current.threadId}`;
  let ticked;
  try { ticked = new Set(JSON.parse(localStorage.getItem(key) || "[]")); } catch { ticked = new Set(); }
  el.onchange = (e) => {
    const box = e.target.closest("input[data-pack]");
    if (!box) return;
    box.checked ? ticked.add(box.dataset.pack) : ticked.delete(box.dataset.pack);
    try { localStorage.setItem(key, JSON.stringify([...ticked])); } catch { /* storage full or blocked */ }
  };
  el.innerHTML = cardHead("🧳", "var(--c-hotel)", "Packing list") +
    `<p class="small" style="margin:0 0 12px">${esc(p.basis)}</p><div class="pack-groups">` +
    p.groups.map((g) => `<div class="pack-group"><h4>${esc(g.title)}</h4><ul>` +
      g.items.map((x) => `<li><label><input type="checkbox" data-pack="${esc(x.item)}"${ticked.has(x.item) ? " checked" : ""} /> <span>${esc(x.item)}${x.why ? ` <span class="muted">· ${esc(x.why)}</span>` : ""}</span></label></li>`).join("") +
      `</ul></div>`).join("") + `</div>`;
}

const photoCache = {};
async function loadDestPhoto(d, key) {
  photoCache[key] = null; // pending or none
  try {
    const q = new URLSearchParams({ name: d.name, country: d.country || "", lat: d.latitude, lon: d.longitude });
    const res = await fetch("/api/photo?" + q);
    if (!res.ok) return;
    photoCache[key] = await res.json();
    if (current.state.destination_place && `${current.state.destination_place.name}|${current.state.destination_place.country}` === key) renderHero(current.state);
  } catch { /* gradient-free fallback: no photo */ }
}

function renderHero(s) {
  const c = s.constraints || {}, d = s.destination_place;
  const stops = s.stops || [];
  const facts = [
    stops.length ? stops.map((x) => `${x.name} ${x.nights}n`).join(" → ") : null,
    `${fmtDate(c.start_date)} – ${fmtDate(c.end_date, { month: "short", day: "numeric", year: "numeric" })}`,
    `${c.nights} night${c.nights === 1 ? "" : "s"}`,
    `${c.travelers} traveller${c.travelers === 1 ? "" : "s"}`,
    `${c.hotel_style} stay`, `${c.pace} pace`,
    s.origin_place ? `from ${s.origin_place.name}` : null,
    c.budget_total ? `budget ${c.currency} ${Number(c.budget_total).toLocaleString()}` : null,
    ...(c.interests || []),
  ].filter(Boolean);
  const photoKey = `${d.name}|${d.country}`;
  const photo = photoCache[photoKey];
  if (photo === undefined) loadDestPhoto(d, photoKey);
  $("tripHero").classList.toggle("has-photo", !!photo);
  $("destPhoto").innerHTML = photo ? `<img src="${safeUrl(photo.url)}" alt="${esc(photo.subject || d.name)}" />
    <div class="dest-title"><small>${esc(d.country)}</small><b>${esc(d.name)}</b></div>
    <a class="pop-credit" href="${safeUrl(photo.source)}" target="_blank" rel="noopener">Photo: ${esc(photo.author)} · ${esc(photo.license)}</a>` : "";
  $("destPhoto").classList.toggle("hidden", !photo);
  $("tripHero").innerHTML = `
    <div>
      <div class="hero-name"><div class="small muted">${esc(d.country)}</div>
      <h2>${esc(stops.length ? stops.map((x) => x.name).join(" · ") : d.name)}</h2></div>
      <div class="facts">${facts.map((f) => `<span class="fact">${esc(f)}</span>`).join("")}</div>
    </div>
    ${s.revision_count ? `<span class="tag accent">Revision ${s.revision_count}</span>` : ""}
    ${(s.assumptions || []).length ? `<ul class="assumptions">${s.assumptions.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>` : ""}`;
}

function cardHead(icon, color, title, tag) {
  return `<div class="card-head"><span class="card-icon" style="background:color-mix(in srgb, ${color} 15%, transparent)">${icon}</span><h3>${title}</h3>${tag || ""}</div>`;
}
const skeleton = () => `<div class="skeleton"></div><div class="skeleton" style="width:80%"></div><div class="skeleton" style="width:60%"></div>`;

function renderFlights(s) {
  const f = s.flight_results;
  const el = $("flightsCard");
  if (!s.origin_place) {
    el.innerHTML = cardHead("✈️", "var(--c-flight)", "Flights") + `<p class="empty">Add a departure city (e.g. “from Boston”) to include flights.</p>`;
    return;
  }
  if (!f || !f.options) { el.innerHTML = cardHead("✈️", "var(--c-flight)", "Flights") + skeleton(); return; }
  el.innerHTML = cardHead("✈️", "var(--c-flight)", "Flights", `<span class="tag">${esc(f.distance_km.toLocaleString())} km</span>`) +
    `<div class="small muted" style="margin:-6px 0 10px">${esc(f.route)} · round trip</div>` +
    f.options.map((o, i) => `
      <div class="option ${i === f.recommended_index ? "best" : ""}">
        <div class="o-main">
          <div class="o-title">${esc(o.label)} ${i === f.recommended_index ? '<span class="tag accent">Recommended</span>' : ""}</div>
          <div class="o-sub">~${o.duration_hours} h each way${o.airline ? ` · ${esc(o.airline)} ${esc(o.flight_number)}${o.departure_time ? " at " + esc(o.departure_time) : ""}` : ""}</div>
        </div>
        <div class="o-price">${money(o.price_total)}<small>${money(o.price_per_person)} pp · est.</small></div>
      </div>`).join("") +
    `<a class="small" href="${safeUrl(f.options[0].booking_link)}" target="_blank" rel="noopener">Check live fares ↗</a>
     <div class="source">${esc(f.source)}. ${esc(f.note)}</div>`;
}

function hotelOption(o, best) {
  return `
      <div class="option ${best ? "best" : ""}">
        <div class="o-main">
          <div class="o-title"><a href="${safeUrl(o.url)}" target="_blank" rel="noopener" style="color:inherit">${esc(o.name)}</a></div>
          <div class="o-sub">${esc([o.area, o.why].filter(Boolean).join(" · "))}</div>
        </div>
        <div class="o-price">${money(o.price_per_night)}<small>/night · ${money(o.total)} total</small></div>
      </div>`;
}

function renderHotels(s) {
  const h = s.hotel_results, el = $("hotelsCard");
  if (!h || !h.options) { el.innerHTML = cardHead("🏨", "var(--c-hotel)", "Stay") + skeleton(); return; }
  if ((h.by_stop || []).length) {
    const legs = s.transfers || [];
    el.innerHTML = cardHead("🏨", "var(--c-hotel)", "Stay", `<span class="tag">${h.by_stop.length} cities · ${h.rooms} room${h.rooms > 1 ? "s" : ""}</span>`) +
      h.by_stop.map((c) => `
        <div class="city-stay">
          <div class="city-head"><b>${esc(c.city)}</b><span class="muted small">${c.nights} night${c.nights === 1 ? "" : "s"} · ${esc(fmtDate(c.check_in))} – ${esc(fmtDate(c.check_out))}</span>
            <a class="small" href="${safeUrl(c.search_link)}" target="_blank" rel="noopener">Search ↗</a></div>
          ${c.options.slice(0, 2).map((o, i) => hotelOption(o, i === (c.recommended_index || 0))).join("")}
        </div>`).join("") +
      (legs.length ? `<ul class="legs">${legs.map((t) => `<li>${t.mode === "Flight" ? "✈️" : "🚆"} <b>${esc(t.from)} → ${esc(t.to)}</b>
        <span class="muted">${esc(fmtDate(t.date))} · ${esc(t.mode)} · ~${Math.round(t.hours * 10) / 10} h · ${money(t.cost_total)}</span></li>`).join("")}</ul>` : "") +
      `<div class="source">${esc(h.source)}. ${esc(h.note)} Travel between cities is a distance-based estimate.</div>`;
    return;
  }
  el.innerHTML = cardHead("🏨", "var(--c-hotel)", "Stay", `<span class="tag">${h.nights} nights · ${h.rooms} room${h.rooms > 1 ? "s" : ""}</span>`) +
    h.options.slice(0, 4).map((o, i) => `
      <div class="option ${i === (h.recommended_index || 0) ? "best" : ""}">
        <div class="o-main">
          <div class="o-title"><a href="${safeUrl(o.url)}" target="_blank" rel="noopener" style="color:inherit">${esc(o.name)}</a></div>
          <div class="o-sub">${esc([o.area, o.why].filter(Boolean).join(" · "))}</div>
        </div>
        <div class="o-price">${money(o.price_per_night)}<small>/night · ${money(o.total)} total</small></div>
      </div>`).join("") +
    `<a class="small" href="${safeUrl(h.search_link)}" target="_blank" rel="noopener">Search availability ↗</a>
     <div class="source">${esc(h.source)}. ${esc(h.note)}</div>`;
}

function renderWeather(s) {
  const w = s.weather, el = $("weatherCard");
  if (!w) { el.innerHTML = cardHead("⛅", "var(--c-weather)", "Weather") + skeleton(); return; }
  const tag = w.kind === "forecast" ? '<span class="tag ok">Live forecast</span>' : '<span class="tag">Seasonal guide</span>';
  el.innerHTML = cardHead("⛅", "var(--c-weather)", "Weather", tag) +
    (w.days.length ? `<div class="wx">${w.days.map((d) => `
      <div class="wx-day" title="${esc([d.city, d.condition].filter(Boolean).join(" · "))}">
        <div class="muted">${esc(fmtDate(d.date, { weekday: "short", day: "numeric" }))}</div>
        <span class="wx-i" aria-hidden="true">${weatherIcon(d.code)}</span>
        <b>${Math.round(d.temp_max_c)}°</b> <span class="muted">${Math.round(d.temp_min_c)}°</span>
        ${d.precip_mm >= 1 ? `<div class="muted">${Number(d.precip_mm).toFixed(0)} mm</div>` : ""}
      </div>`).join("")}</div>` : "") +
    `<p class="small" style="margin:10px 0 0">${esc(w.summary)}</p>` +
    (w.alerts.length ? `<ul class="alerts">${w.alerts.slice(0, 4).map((a) => `<li>${esc(a)}</li>`).join("")}</ul>` : "") +
    `<div class="source">${esc(w.source)}</div>`;
}

const BUDGET_COLORS = ["var(--c-flight)", "var(--c-hotel)", "var(--c-weather)", "var(--c-itin)", "var(--c-budget)", "var(--muted)"];
function renderBudget(s) {
  const b = s.budget, el = $("budgetCard");
  if (!b) { el.innerHTML = cardHead("💰", "var(--c-budget)", "Budget") + skeleton(); return; }
  const status = { within: ["ok", "Within budget"], tight: ["warn", "Close to budget"], slightly_over: ["warn", `${b.over_pct}% over`],
    over: ["danger", `${b.over_pct}% over budget`], far_over: ["danger", `${b.over_pct}% over budget`], no_budget: ["", "No budget set"] }[b.status] || ["", ""];
  const total = b.lines.reduce((a, l) => a + l.amount, 0) || 1;
  el.innerHTML = cardHead("💰", "var(--c-budget)", "Budget", `<span class="tag ${status[0]}">${status[1]}</span>`) +
    `<div class="bar" role="img" aria-label="Cost breakdown">${b.lines.map((l, i) => `<span style="width:${(l.amount / total) * 100}%;background:${BUDGET_COLORS[i % 6]}" title="${esc(l.category)}"></span>`).join("")}</div>
     <ul class="b-lines">${b.lines.map((l, i) => `<li><span class="sw" style="background:${BUDGET_COLORS[i % 6]}"></span>${esc(l.category)}<span class="amt">${money(l.amount)}</span></li>`).join("")}</ul>
     <div class="b-total"><span>Estimated total <span class="small muted">(${money(b.per_person_usd)} pp)</span></span><strong>${money(b.total_usd)}</strong></div>
     ${b.budget_usd ? `<div class="small muted" style="text-align:right">Your budget ≈ ${money(b.budget_usd)} · ${b.difference_usd >= 0 ? money(b.difference_usd) + " to spare" : money(-b.difference_usd) + " over"}</div>` : ""}
     ${b.message && b.status !== "no_budget" ? `<p class="budget-msg ${esc(b.status)}">${esc(b.message)}</p>` : ""}
     ${b.suggestions.length ? `<ul class="suggest">${b.suggestions.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
     ${(b.alternatives || []).length ? `<div class="alt-list">${optionButtons(b.alternatives)}</div>` : ""}
     ${moneyPanel(s) || `<div class="source">All amounts are USD estimates.</div>`}`;
  if ((b.alternatives || []).length) wireOptions(el, b.alternatives);
  el.querySelectorAll("[data-cur]").forEach((btn) => btn.addEventListener("click", () => {
    try { localStorage.setItem(CUR_KEY, btn.dataset.cur); } catch { /* storage blocked */ }
    renderAll(current.state);
  }));
}

function renderItinerary(s) {
  const it = s.itinerary, el = $("itineraryCard");
  if (!it || !it.days) { el.innerHTML = cardHead("🗺️", "var(--c-itin)", "Day by day") + skeleton() + skeleton(); return; }
  el.innerHTML = cardHead("🗺️", "var(--c-itin)", "Day by day", `<span class="tag">${it.days.length} days</span>`) +
    `<p class="overview">${esc(it.overview)}</p>
     ${it.last_edit ? `<p class="edit-note" role="status">✏️ ${esc(it.last_edit.summary)}${(it.last_edit.days || []).length ? ` <span class="muted">Other days are unchanged.</span>` : ""}</p>` : ""}
     <div class="days">${it.days.map((d) => `
       <div class="day${(it.last_edit?.days || []).includes(d.day) ? " edited" : ""}">
         <div class="day-num"><b>${d.day}</b><span>${esc(fmtDate(d.date, { weekday: "short", month: "short", day: "numeric" }))}</span>${d.city ? `<span class="day-city">${esc(d.city)}</span>` : ""}</div>
         <div class="day-body">
           <h4>${rich(d.title)}</h4>
           <div class="slots">
             <div class="slot"><em>Morning</em>${rich(d.morning)}</div>
             <div class="slot"><em>Afternoon</em>${rich(d.afternoon)}</div>
             <div class="slot"><em>Evening</em>${rich(d.evening)}</div>
           </div>
           ${d.tip ? `<div class="day-tip">${rich(d.tip)}</div>` : ""}
         </div>
       </div>`).join("")}</div>` +
    ((it.research_links || []).length || (it.sights || []).length ? `<div class="links">${[
      ...(it.research_links || []).map((l) => `<a href="${safeUrl(l.url)}" target="_blank" rel="noopener">${esc(l.title)} ↗</a>`),
      ...(it.sights || []).slice(0, 6).map((l) => `<a href="${safeUrl(l.url)}" target="_blank" rel="noopener">${esc(l.name)} ↗</a>`),
    ].join("")}</div>` : "") +
    `<div class="source">${esc(it.source)}</div>`;
}

// ------------------------------------------------------------------ day map
// Leaflet + OpenStreetMap tiles, loaded only when a plan has places to show.
const DAY_COLORS = ["#e11d48", "#2563eb", "#0d9488", "#ea580c", "#7c3aed", "#db2777", "#0891b2", "#65a30d"];
const LEAFLET = "https://unpkg.com/leaflet@1.9.4/dist/leaflet";
let mapView = null, leafletLoading = null;

function loadLeaflet() {
  if (window.L) return Promise.resolve();
  if (leafletLoading) return leafletLoading;
  leafletLoading = new Promise((ok, fail) => {
    document.head.appendChild(Object.assign(document.createElement("link"), {
      rel: "stylesheet", href: LEAFLET + ".css", integrity: "sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=", crossOrigin: "" }));
    document.head.appendChild(Object.assign(document.createElement("script"), {
      src: LEAFLET + ".js", integrity: "sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=", crossOrigin: "",
      onload: ok, onerror: () => { leafletLoading = null; fail(new Error("Map library failed to load")); } }));
  });
  return leafletLoading;
}

function renderMap(s) {
  const el = $("mapCard"), m = s.itinerary && s.itinerary.map;
  if (!m || !(m.points || []).length) { el.classList.add("hidden"); el.dataset.key = ""; return; }
  el.classList.remove("hidden");
  const key = JSON.stringify(m);
  if (el.dataset.key === key && el.querySelector(".leaflet-container")) return; // unchanged: keep the user's zoom
  el.dataset.key = key;
  const days = [...new Set(m.points.filter((p) => p.day).map((p) => p.day))].sort((a, b) => a - b);
  const nearby = m.points.some((p) => !p.day);
  const chip = (val, label, color) => `<button type="button" class="chip chip-sm${val === "all" ? " active" : ""}" data-mapday="${val}">` +
    `${color ? `<i class="dot" style="background:${color}"></i>` : ""}${label}</button>`;
  el.innerHTML = cardHead("📍", "var(--c-itin)", "Map", `<span class="tag">${m.points.length} places</span>`) +
    `<div class="map-filters">${chip("all", "All")}${days.map((d) => chip(d, "Day " + d, DAY_COLORS[(d - 1) % DAY_COLORS.length])).join("")}` +
    `${nearby ? chip("nearby", "Also nearby", "#94a3b8") : ""}</div>` +
    `<div class="map" id="mapBox" role="region" aria-label="Map of places in this plan"></div>` +
    `<div class="source">Numbered pins are on that day's plan; grey pins are other sights nearby. Places from Wikipedia · map © OpenStreetMap contributors</div>`;
  loadLeaflet().then(() => drawMap(m)).catch(() => { const b = $("mapBox"); if (b) b.innerHTML = '<p class="muted small map-error">The map could not load. Check your connection and reopen the trip.</p>'; });
}

function drawMap(m) {
  const box = $("mapBox");
  if (!box || !window.L) return;
  if (mapView) { mapView.remove(); mapView = null; }
  mapView = L.map(box, { scrollWheelZoom: false }).setView([m.center.lat, m.center.lon], 13);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors' }).addTo(mapView);
  const markers = m.points.map((p) => {
    const color = p.day ? DAY_COLORS[(p.day - 1) % DAY_COLORS.length] : "#94a3b8";
    const icon = L.divIcon({ className: "pin", html: `<span style="background:${color}">${p.day || ""}</span>`, iconSize: [26, 26], iconAnchor: [13, 13], popupAnchor: [0, -12] });
    const mk = L.marker([p.lat, p.lon], { icon, title: p.name, alt: p.name }).bindPopup(
      `<b>${esc(p.name)}</b> <span class="muted">${p.day ? "· Day " + p.day : "· nearby"}</span>` +
      (p.description ? `<br>${esc(p.description)}` : "") +
      (p.url ? `<br><a href="${safeUrl(p.url)}" target="_blank" rel="noopener">Wikipedia ↗</a>` : ""));
    mk.day = p.day;
    return mk;
  });
  if ((m.route || []).length > 1) {
    const line = m.route.map((c) => [c.lat, c.lon]);
    L.polyline(line, { color: "#2563eb", weight: 3, opacity: 0.6, dashArray: "6 8" }).addTo(mapView);
    m.route.forEach((c, i) => L.marker([c.lat, c.lon], { icon: L.divIcon({ className: "city-pin", html: `<span>${i + 1}. ${esc(c.name)}</span>`, iconSize: null }), title: c.name, keyboard: false, interactive: false }).addTo(mapView));
    markers.push(...m.route.map((c) => ({ getLatLng: () => L.latLng(c.lat, c.lon), day: -1 })));
  }
  const layer = L.layerGroup(markers.filter((mk) => mk.day !== -1)).addTo(mapView);
  const fit = (list) => { if (list.length) mapView.fitBounds(L.latLngBounds(list.map((x) => x.getLatLng())).pad(0.15), { maxZoom: 15 }); };
  fit(markers);
  $("mapCard").querySelectorAll("[data-mapday]").forEach((btn) => btn.addEventListener("click", () => {
    const d = btn.dataset.mapday;
    $("mapCard").querySelectorAll("[data-mapday]").forEach((b) => b.classList.toggle("active", b === btn));
    const shown = markers.filter((mk) => mk.day !== -1 && (d === "all" || (d === "nearby" ? !mk.day : String(mk.day) === d)));
    layer.clearLayers();
    shown.forEach((mk) => layer.addLayer(mk));
    fit(shown);
  }));
}

function renderFinal(text) {
  const box = $("final");
  if (!text) { box.classList.add("hidden"); return; }
  const html = window.marked ? window.marked.parse(text) : `<pre>${esc(text)}</pre>`;
  $("finalBody").innerHTML = window.DOMPurify ? window.DOMPurify.sanitize(html) : esc(text);
  $("finalBody").querySelectorAll("a").forEach((a) => { a.target = "_blank"; a.rel = "noopener"; });
  box.classList.remove("hidden");
}

function optionButtons(options) {
  return options.map((o, i) => `<button type="button" class="alt-btn" data-alt="${i}">
      <b>${esc(o.label)}</b><span>${esc(o.detail)}</span><em>Plan this ↗</em></button>`).join("");
}

function wireOptions(container, options) {
  container.querySelectorAll("[data-alt]").forEach((btn) => btn.addEventListener("click", () => {
    const o = options[+btn.dataset.alt];
    if (!o || current.busy) return;
    $("query").value = o.query;
    window.scrollTo({ top: 0, behavior: "smooth" });
    startTrip(o.query);
  }));
}

function showNotice(text, kind, options) {
  const n = $("notice");
  n.className = "notice " + (kind || "");
  const title = kind === "blocked" ? "Request blocked" : kind === "error" ? "Something went wrong"
    : kind === "budget" ? "That budget is too low for this trip" : "One more thing";
  n.innerHTML = `<strong>${title}</strong><p style="margin:6px 0 0">${esc(text)}</p>` +
    ((options || []).length ? `<div class="alt-list">${optionButtons(options)}</div>` : "");
  if (options) wireOptions(n, options);
}

function applyStatus(snap) {
  current.status = snap.status;
  const s = snap.state || {};
  current.state = s;
  renderAll(s);
  const blocked = snap.status === "blocked" || snap.status === "needs_info";
  $("notice").classList.toggle("hidden", !blocked);
  const cat = s.guardrail?.category;
  if (blocked) showNotice(s.final_response || s.guardrail?.reason,
    cat === "budget_too_low" ? "budget" : cat === "missing_info" ? "" : "blocked", cat === "budget_too_low" ? s.budget_options : null);
  $("review").classList.toggle("hidden", snap.status !== "awaiting_review");
  if (snap.status === "awaiting_review") {
    const r = snap.pending_review || {};
    $("reviewMeta").textContent = `Approve it, or tell TripMate what to change (${r.max_revisions - r.revision} revisions left).`;
    setNode("review", "waiting");
    $("pipelineStatus").textContent = "Waiting for your review";
  }
  if (snap.status === "completed") {
    renderFinal(s.final_response);
    $("pipelineStatus").textContent = "Plan approved ✓";
    setTimeout(() => $("final").scrollIntoView({ behavior: "smooth", block: "start" }), 150);
  } else renderFinal("");
  $("llmCalls").textContent = s.llm_calls ? `· ${s.llm_calls} LLM call${s.llm_calls > 1 ? "s" : ""}` : "";
}

// ------------------------------------------------------------------ streaming
function onNode(evt) {
  const { data, trace } = evt;
  const node = evt.node === "edit" ? "itinerary" : evt.node; // a day edit updates the itinerary step
  addLog(trace);
  Object.assign(current.state, data);
  const blocked = data.guardrail && data.guardrail.allowed === false;
  setNode(node, blocked ? "blocked" : "done");
  if (blocked) { $("pipelineStatus").textContent = data.guardrail.category === "budget_too_low" ? "Budget too low — see options" : data.guardrail.category === "missing_info" ? "Needs more info" : "Stopped"; return; }
  const picked = current.state.selected_agents || [];
  const sel = picked.includes("edit") ? ["itinerary"] : picked;
  if (node === "guardrail") setNode("supervisor", "running");
  if (node === "supervisor") {
    NODES.forEach(([k]) => { if (["flight", "hotel", "weather", "budget", "itinerary"].includes(k)) setNode(k, sel.includes(k) ? null : "skipped"); });
    const research = RESEARCH.filter((a) => sel.includes(a));
    (research.length ? research : [sel.includes("budget") ? "budget" : "itinerary"]).forEach((a) => setNode(a, "running"));
  }
  if (RESEARCH.includes(node)) {
    const pending = RESEARCH.filter((a) => sel.includes(a) && !document.querySelector(`.node[data-node="${a}"]`).classList.contains("done"));
    if (!pending.length) setNode(sel.includes("budget") ? "budget" : "itinerary", "running");
  }
  if (node === "budget") setNode(sel.includes("itinerary") ? "itinerary" : "review", sel.includes("itinerary") ? "running" : "waiting");
  if (node === "itinerary") setNode("review", "waiting");
  if (node === "review") setNode(current.state.approved ? "final" : "supervisor", "running");
  renderAll(current.state);
  const cardFor = { flight: "flightsCard", hotel: "hotelsCard", weather: "weatherCard", budget: "budgetCard", itinerary: "itineraryCard" }[node];
  if (cardFor) { const c = $(cardFor); c.classList.remove("updated"); void c.offsetWidth; c.classList.add("updated"); }
}

async function streamRequest(url, body) {
  current.busy = true;
  setBusy(true);
  try {
    const res = await api(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(typeof err.detail === "string" ? err.detail : `Request failed (${res.status})`);
    }
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let nl;
      while ((nl = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, nl).trim();
        buf = buf.slice(nl + 1);
        if (!line) continue;
        const evt = JSON.parse(line);
        if (evt.type === "start") {
          if (current.threadId !== evt.thread_id) {
            current.threadId = evt.thread_id;
            history.pushState({}, "", "/trip/" + evt.thread_id);
          }
        } else if (evt.type === "node") onNode(evt);
        else if (evt.type === "done") applyStatus(evt);
        else if (evt.type === "error") { showNotice(evt.message, "error"); $("notice").classList.remove("hidden"); }
      }
    }
  } catch (e) {
    showNotice(e.message, "error");
    $("notice").classList.remove("hidden");
    document.querySelectorAll(".node.running").forEach((n) => n.classList.remove("running"));
  } finally {
    current.busy = false;
    setBusy(false);
    loadTrips();
  }
}

function setBusy(b) {
  $("planBtn").disabled = b;
  if ($("searchBtn")) $("searchBtn").disabled = b;
  $("approveBtn").disabled = b;
  $("reviseBtn").disabled = b;
  $("planBtn").innerHTML = b ? "Planning…" : '<span aria-hidden="true">✦</span> Plan with AI';
  if (b) $("review").classList.add("hidden");
}

// ------------------------------------------------------------------ actions
function startTrip(query) {
  if (current.busy) return;
  current = { threadId: null, state: {}, busy: false, status: null };
  resetPipeline();
  $("pipeline").classList.remove("hidden");
  $("notice").classList.add("hidden");
  $("results").classList.add("hidden");
  $("final").classList.add("hidden");
  $("composer").classList.add("compact");
  $("pipelineStatus").textContent = "Working…";
  setNode("guardrail", "running");
  streamRequest("/api/trips", { query });
}

function sendReview(action, feedback = "") {
  if (current.busy || !current.threadId) return;
  if (action === "revise") {
    if (!feedback.trim()) { $("feedback").focus(); toast("Tell TripMate what to change first."); return; }
    addLog([{ agent: "you", summary: `Requested: “${feedback}”`, ms: 0 }]);
    document.querySelectorAll(".node").forEach((n) => n.classList.remove("done", "waiting", "running", "skipped"));
    ["guardrail", "review"].forEach((n) => setNode(n, "done"));
    setNode("supervisor", "running");
    $("pipelineStatus").textContent = "Revising…";
  } else {
    setNode("review", "done");
    setNode("final", "running");
    $("pipelineStatus").textContent = "Writing your final plan…";
  }
  $("feedback").value = "";
  streamRequest(`/api/trips/${current.threadId}/review`, { action, feedback });
}

async function openTrip(id) {
  if (current.busy) return;
  try {
    const res = await api("/api/trips/" + id);
    if (!res.ok) throw new Error("Trip not found");
    const snap = await res.json();
    current = { threadId: id, state: {}, busy: false, status: null };
    resetPipeline();
    $("query").value = snap.trip.query;
    $("composer").classList.add("compact");
    $("pipeline").classList.remove("hidden");
    $("final").classList.add("hidden");
    addLog(snap.state.trace);
    const done = new Set((snap.state.trace || []).map((t) => (t.agent === "edit" ? "itinerary" : t.agent)));
    NODES.forEach(([k]) => setNode(k, done.has(k) ? "done" : null));
    $("pipelineStatus").textContent = { completed: "Plan approved ✓", awaiting_review: "Waiting for your review", blocked: "Stopped", needs_info: "Needs more info — edit your request above", running: "Interrupted — start again", error: "Failed" }[snap.status] || "";
    current.mine = snap.mine !== false;
    applyStatus(snap);
    if (!current.mine) {
      $("review").classList.add("hidden");
      if (snap.status === "awaiting_review") $("pipelineStatus").textContent = "Shared plan — view only";
    }
    highlightTrip();
    closeSidebar();
  } catch (e) {
    toast(e.message);
    history.replaceState({}, "", "/");
  }
}

function newTrip() {
  if (current.busy) return;
  current = { threadId: null, state: {}, busy: false, status: null };
  history.pushState({}, "", "/");
  ["pipeline", "results", "final", "notice", "review"].forEach((id) => $(id).classList.add("hidden"));
  $("composer").classList.remove("compact");
  $("query").value = "";
  $("query").focus();
  highlightTrip();
  closeSidebar();
}

async function loadPrefs() {
  try {
    const p = await (await api("/api/preferences")).json();
    const has = (p.summary || []).length;
    $("prefsText").innerHTML = has
      ? `<span class="muted">Learned from your last ${p.based_on} approved trip${p.based_on === 1 ? "" : "s"}:</span> ${p.summary.map(esc).join(" · ")}`
      : `<span class="muted">Approve a couple of trips and TripMate will remember your usual departure city, group size, hotel style, pace and interests.</span>`;
    $("prefsToggle").checked = !!p.enabled;
    $("prefsForget").classList.toggle("hidden", !has);
    if (p.enabled && has) prefillForm(p.preferences);
  } catch { $("prefsCard").classList.add("hidden"); }
}

// Start the search form from the traveller's usual choices (once per page load; anything they change wins).
let formPrefilled = false;
function prefillForm(prefs) {
  if (formPrefilled || !prefs) return;
  formPrefilled = true;
  const set = (sel) => { const el = document.querySelector(sel); if (el) el.checked = true; };
  if (prefs.origin && !$("fromInput").value.trim()) {
    $("fromInput").value = prefs.origin;
    $("fromSub").textContent = "Your usual departure city";
  }
  if (prefs.travelers) { sf.adults = Math.max(1, Math.min(9, prefs.travelers)); sf.children = 0; sfTravellers(); }
  if (prefs.hotel_style) set(`input[name="style"][value="${prefs.hotel_style}"]`);
  if (prefs.pace) set(`input[name="pace"][value="${prefs.pace}"]`);
  (prefs.interests || []).forEach((i) => set(`.interests input[value="${CSS.escape(i)}"]`));
}

async function loadTrips() {
  loadPrefs();
  try {
    const trips = await (await api("/api/trips")).json();
    const list = $("tripList");
    if (!trips.length) { list.innerHTML = '<li class="muted small">No trips yet in this browser.</li>'; return; }
    const label = { completed: "Approved", awaiting_review: "Needs review", needs_info: "Needs info", blocked: "Blocked", running: "Running", error: "Error" };
    list.innerHTML = trips.map((t) => `
      <li class="trip-item" data-id="${esc(t.thread_id)}">
        <div class="t-main">
          <div class="t-title">${esc(t.destination || t.title)}</div>
          <div class="t-meta"><span class="status-dot ${esc(t.status)}"></span>${esc(label[t.status] || t.status)} · ${esc(new Date(t.updated_at).toLocaleDateString())}</div>
        </div>
        <button class="icon-btn t-del" data-del="${esc(t.thread_id)}" aria-label="Delete trip" title="Delete">✕</button>
      </li>`).join("");
    highlightTrip();
  } catch { /* offline */ }
}

function highlightTrip() {
  document.querySelectorAll(".trip-item").forEach((el) => el.classList.toggle("active", el.dataset.id === current.threadId));
}

function closeSidebar() { $("sidebar").classList.remove("open"); $("scrim").classList.add("hidden"); }

// ------------------------------------------------------------------ wire up
document.addEventListener("DOMContentLoaded", async () => {
  resetPipeline();
  $("tripForm")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = $("query").value.trim();
    if (q.length < 8) { toast("Describe your trip in a few more words."); return; }
    startTrip(q);
  });
  $("examples")?.addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (chip) { $("query").value = chip.textContent; $("query").focus(); }
  });
  $("reviewForm")?.addEventListener("submit", (e) => { e.preventDefault(); sendReview("revise", $("feedback").value); });
  $("approveBtn")?.addEventListener("click", () => sendReview("approve"));
  $("quickFixes")?.addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (chip) sendReview("revise", chip.textContent);
  });
  $("newTripBtn")?.addEventListener("click", newTrip);
  $("homeLink")?.addEventListener("click", (e) => { e.preventDefault(); newTrip(); });
  $("tripList")?.addEventListener("click", async (e) => {
    const del = e.target.closest("[data-del]");
    if (del) {
      e.stopPropagation();
      if (!confirm("Delete this trip and its saved history? This can't be undone.")) return;
      await api("/api/trips/" + del.dataset.del, { method: "DELETE" });
      if (current.threadId === del.dataset.del) newTrip();
      loadTrips();
      return;
    }
    const item = e.target.closest(".trip-item");
    if (item) { history.pushState({}, "", "/trip/" + item.dataset.id); openTrip(item.dataset.id); }
  });
  $("menuBtn")?.addEventListener("click", () => { $("sidebar").classList.add("open"); $("scrim").classList.remove("hidden"); });
  $("closeSidebar")?.addEventListener("click", closeSidebar);
  $("scrim")?.addEventListener("click", closeSidebar);
  $("copyBtn")?.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(current.state.final_response || ""); toast("Copied to clipboard"); } catch { toast("Copy failed"); }
  });
  $("downloadBtn")?.addEventListener("click", () => {
    const blob = new Blob([current.state.final_response || ""], { type: "text/markdown" });
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `tripmate-${(current.state.destination_place?.name || "trip").toLowerCase().replace(/\s+/g, "-")}.md` });
    a.click();
    URL.revokeObjectURL(a.href);
  });
  $("pdfBtn")?.addEventListener("click", (e) => {
    if (!current.threadId) { e.preventDefault(); return; }
    $("pdfBtn").href = `/api/trips/${current.threadId}/pdf`;
  });
  $("icsBtn")?.addEventListener("click", (e) => {
    if (!current.threadId) { e.preventDefault(); return; }
    $("icsBtn").href = `/api/trips/${current.threadId}/ics`;
  });
  $("shareBtn")?.addEventListener("click", async () => {
    if (!current.threadId) return;
    const link = `${location.origin}/trip/${current.threadId}`;
    try { await navigator.clipboard.writeText(link); toast("Link copied: anyone with it can view this plan"); }
    catch { window.prompt("Copy this link:", link); }
  });
  window.addEventListener("popstate", () => {
    const m = location.pathname.match(/^\/trip\/([\w-]+)/);
    m ? openTrip(m[1]) : newTrip();
  });

  try {
    const h = await (await fetch("/api/health")).json();
    const pill = $("modePill");
    const live = [h.tools.tavily && "Tavily", h.tools.aviationstack && "AviationStack", "Open-Meteo", "Wikipedia"].filter(Boolean);
    pill.textContent = `${h.llm} · ${live.join(", ")}${h.mcp ? " · MCP" : ""}`;
    pill.classList.toggle("live", !h.llm.startsWith("Rule"));
    $("dbNote").textContent = h.database_note
      ? `⚠️ ${h.database_note}`
      : `Trips made in this browser are listed here (no sign-in). Send a trip's link to share it view-only. Saved in ${h.database === "postgres" ? "PostgreSQL" : "SQLite"}.`;
    $("dbNote").classList.toggle("warn-note", !!h.database_note);
  } catch { $("modePill").textContent = "Offline"; }

  $("prefsToggle")?.addEventListener("change", async (e) => {
    await api("/api/preferences", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled: e.target.checked }) });
    toast(e.target.checked ? "New trips will use your preferences" : "Preferences turned off for new trips");
    loadPrefs();
  });
  $("prefsForget")?.addEventListener("click", async () => {
    if (!confirm("Forget your learned preferences? Only trips you approve from now on will count.")) return;
    await api("/api/preferences", { method: "DELETE" });
    toast("Preferences forgotten");
    loadPrefs();
  });
  loadTrips();
  const m = location.pathname.match(/^\/trip\/([\w-]+)/);
  if (m) openTrip(m[1]);
});

// ------------------------------------------------------------------ search card
const sf = { adults: 2, children: 0, place: { from: null, to: null } };
const isoDay = (d) => d.toISOString().slice(0, 10);
const addDays = (iso, n) => { const d = new Date(iso + "T12:00:00"); d.setDate(d.getDate() + n); return isoDay(d); };
const nightsBetween = (a, b) => Math.round((new Date(b + "T12:00:00") - new Date(a + "T12:00:00")) / 864e5);

function sfDates() {
  const dep = $("departInput").value, ret = $("returnInput").value;
  const big = (iso) => { if (!iso) return "Pick a date"; const d = new Date(iso + "T12:00:00");
    return `${d.getDate()} ${d.toLocaleDateString("en", { month: "short" })} '${String(d.getFullYear()).slice(2)}`; };
  $("departLabel").textContent = big(dep);
  $("returnLabel").textContent = big(ret);
  $("departSub").textContent = dep ? fmtDate(dep, { weekday: "long" }) : "";
  const n = dep && ret ? nightsBetween(dep, ret) : 0;
  $("returnSub").textContent = n > 0 ? `${n} night${n > 1 ? "s" : ""}` : (ret ? "Before departure" : "");
  if (dep) $("returnInput").min = addDays(dep, 1);
}

function sfTravellers() {
  const total = sf.adults + sf.children;
  $("adultsVal").textContent = sf.adults;
  $("childrenVal").textContent = sf.children;
  $("travBtn").textContent = `${total} Traveller${total > 1 ? "s" : ""}`;
  $("travSub").textContent = `${sf.adults} adult${sf.adults > 1 ? "s" : ""}` + (sf.children ? `, ${sf.children} child${sf.children > 1 ? "ren" : ""}` : "");
}

function sfTripType() {
  const stay = document.querySelector('input[name="tripType"]:checked').value === "stay";
  $("fromField").classList.toggle("disabled", stay);
  $("fromInput").disabled = stay;
  $("swapBtn").disabled = stay;
  $("fromSub").textContent = stay ? "Not needed — no flights" : (sf.place.from ? placeSub(sf.place.from) : "Where you start");
}

const placeSub = (p) => [p.iata, p.region && p.region !== p.name ? p.region : "", p.country].filter(Boolean).join(" · ");

function setupSuggest(key) {
  const input = $(key + "Input"), list = $(key + "List"), sub = $(key + "Sub");
  let timer = null, items = [], active = -1, seq = 0;
  const close = () => { list.classList.add("hidden"); active = -1; };
  const choose = (p) => {
    sf.place[key] = p;
    input.value = p.name;
    sub.textContent = placeSub(p);
    close();
    if (key === "from") $("toInput").focus();
    else if (!$("departInput").value) $("departInput").focus();
  };
  const render = () => {
    list.innerHTML = items.map((p, i) => `<li role="option" data-i="${i}" class="${i === active ? "active" : ""}">
      <span class="s-main"><b>${esc(p.name)}</b><small>${esc([p.region, p.country].filter(Boolean).join(", "))}</small></span>
      ${p.iata ? `<span class="s-code">${esc(p.iata)}</span>` : ""}</li>`).join("");
    list.classList.toggle("hidden", !items.length);
  };
  input.addEventListener("input", () => {
    sf.place[key] = null;
    sub.textContent = key === "to" ? "City you'll stay in" : "Where you start";
    clearTimeout(timer);
    const q = input.value.trim();
    if (q.length < 2) { items = []; render(); return; }
    timer = setTimeout(async () => {
      const mine = ++seq;
      try {
        const res = await (await fetch("/api/places?q=" + encodeURIComponent(q))).json();
        if (mine === seq) { items = res; active = -1; render(); }
      } catch { /* offline: free text still works */ }
    }, 220);
  });
  input.addEventListener("keydown", (e) => {
    if (list.classList.contains("hidden")) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      active = (active + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
      render();
    } else if (e.key === "Enter" && active >= 0) { e.preventDefault(); choose(items[active]); }
    else if (e.key === "Escape") close();
  });
  list.addEventListener("mousedown", (e) => {
    const li = e.target.closest("li");
    if (li) { e.preventDefault(); choose(items[+li.dataset.i]); }
  });
  input.addEventListener("blur", () => setTimeout(close, 120));
}

function buildQuery() {
  const stay = document.querySelector('input[name="tripType"]:checked').value === "stay";
  const from = $("fromInput").value.trim(), to = $("toInput").value.trim();
  const dep = $("departInput").value, ret = $("returnInput").value;
  if (!to) return { error: "Choose a destination." };
  if (!stay && !from) return { error: "Add where you're starting from, or switch to Stay only." };
  if (!dep || !ret) return { error: "Pick both dates." };
  if (nightsBetween(dep, ret) < 1) return { error: "The return date must be after the departure date." };
  if (nightsBetween(dep, ret) > 21) return { error: "Trips can be up to 21 nights." };
  const style = document.querySelector('input[name="style"]:checked').value;
  const pace = document.querySelector('input[name="pace"]:checked').value;
  const interests = [...document.querySelectorAll(".interests input:checked")].map((i) => i.value);
  const budget = Number($("budgetInput").value);
  const total = sf.adults + sf.children;
  const toName = sf.place.to ? `${sf.place.to.name} (${sf.place.to.country})` : to;
  const parts = [
    stay ? `Trip to ${toName}` : `Round trip from ${sf.place.from ? sf.place.from.name : from} to ${toName}`,
    `dates ${dep} to ${ret}`,
    `for ${total} travellers` + (sf.children ? ` (${sf.adults} adults and ${sf.children} children)` : ""),
    { budget: "budget-friendly hotel", mid: "mid-range hotel", luxury: "luxury hotel" }[style],
    `${pace} pace`,
  ];
  if (budget > 0) parts.push(`total budget ${budget} ${$("currencyInput").value}`);
  if (interests.length) parts.push(`interests: ${interests.join(", ")}`);
  return { query: parts.join(", ") + "." };
}

function initSearchCard() {
  if (!$("searchForm")) return;
  const dep = addDays(isoDay(new Date()), 30);
  $("departInput").value = dep;
  $("departInput").min = isoDay(new Date());
  $("returnInput").value = addDays(dep, 4);
  sfDates();
  sfTravellers();
  setupSuggest("from");
  setupSuggest("to");
  $("departInput").addEventListener("change", () => {
    const d = $("departInput").value, r = $("returnInput").value;
    if (d && (!r || nightsBetween(d, r) < 1)) $("returnInput").value = addDays(d, 4);
    sfDates();
  });
  $("returnInput").addEventListener("change", sfDates);
  document.querySelectorAll(".sf-datefield").forEach((f) => f.addEventListener("click", (e) => {
    const input = f.querySelector("input");
    if (e.target !== input) { try { input.showPicker(); } catch { input.focus(); } }
  }));
  document.querySelectorAll('input[name="tripType"]').forEach((r) => r.addEventListener("change", sfTripType));
  $("swapBtn").addEventListener("click", () => {
    [$("fromInput").value, $("toInput").value] = [$("toInput").value, $("fromInput").value];
    [sf.place.from, sf.place.to] = [sf.place.to, sf.place.from];
    [$("fromSub").textContent, $("toSub").textContent] = [
      sf.place.from ? placeSub(sf.place.from) : "Where you start", sf.place.to ? placeSub(sf.place.to) : "City you'll stay in"];
  });
  const pop = $("travPop");
  const togglePop = (open) => { pop.classList.toggle("hidden", !open); $("travBtn").setAttribute("aria-expanded", String(open)); };
  $("travBtn").addEventListener("click", () => togglePop(pop.classList.contains("hidden")));
  $("travDone").addEventListener("click", () => togglePop(false));
  pop.addEventListener("click", (e) => {
    const b = e.target.closest("[data-step]");
    if (!b) return;
    const [k, d] = b.dataset.step.split(":");
    sf[k] = Math.max(k === "adults" ? 1 : 0, Math.min(k === "adults" ? 9 : 8, sf[k] + Number(d)));
    if (sf.adults + sf.children > 12) sf[k] -= Number(d);
    sfTravellers();
  });
  document.addEventListener("click", (e) => { if (!e.target.closest(".sf-travellers")) togglePop(false); });
  $("searchForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const { query, error } = buildQuery();
    $("sfError").textContent = error || "";
    $("sfError").classList.toggle("hidden", !error);
    if (error) return;
    $("query").value = query;
    startTrip(query);
  });
  document.querySelector(".pop-grid")?.addEventListener("click", (e) => {
    if (e.target.closest(".pop-credit")) return;
    const card = e.target.closest(".pop-card");
    if (!card) return;
    $("toInput").value = card.dataset.to;
    sf.place.to = null;
    $("toSub").textContent = "Popular pick";
    $("returnInput").value = addDays($("departInput").value, Number(card.dataset.nights));
    sfDates();
    const want = (card.dataset.interests || "").split(",");
    document.querySelectorAll(".interests input").forEach((i) => { i.checked = want.includes(i.value); });
    document.querySelector(`input[name="style"][value="${card.dataset.style || "mid"}"]`).checked = true;
    document.querySelector(`input[name="pace"][value="${card.dataset.pace || "balanced"}"]`).checked = true;
    // Plan right away. Without a starting city, plan the stay only (no flights).
    if (!$("fromInput").value.trim()) {
      document.querySelector('input[name="tripType"][value="stay"]').checked = true;
      sfTripType();
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
    $("searchForm").requestSubmit();
  });
  // AI bar: grow with text, Enter to send (Shift+Enter for a new line)
  const q = $("query");
  const grow = () => { q.style.height = "auto"; q.style.height = Math.min(q.scrollHeight, 120) + "px"; };
  q.addEventListener("input", grow);
  q.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("tripForm").requestSubmit(); }
  });
}
document.addEventListener("DOMContentLoaded", initSearchCard);

// ------------------------------------------------------------------ theme (light by default)
function applyTheme(t) {
  const dark = t === "dark";
  if (dark) document.documentElement.dataset.theme = "dark"; else delete document.documentElement.dataset.theme;
  const b = $("themeBtn");
  if (b) {
    b.textContent = dark ? "☀️" : "🌙";
    b.title = b.ariaLabel = dark ? "Switch to light mode" : "Switch to dark mode";
  }
}
document.addEventListener("DOMContentLoaded", () => {
  applyTheme(document.documentElement.dataset.theme === "dark" ? "dark" : "light");
  $("themeBtn")?.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    applyTheme(next);
    try { localStorage.setItem("tripmate-theme", next); } catch { /* private mode */ }
  });
});
