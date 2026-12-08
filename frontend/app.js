const LOCAL = ["localhost", "127.0.0.1"].includes(location.hostname);
const API_ORIGIN = LOCAL ? location.origin : "https://faas-billing.onrender.com";
const API = `${API_ORIGIN}/api/v1`;

const state = {
  role: "operator",
  me: "",
  clients: [],
  tariffs: [],
  functions: [],
  versions: new Map(),
  route: "dashboard",
  sub: "",
  events: [],
  eventsShown: 20,
  audit: [],
  auditOffset: 0,
};

const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (v, digits = 0) => Number(v || 0).toLocaleString("ru-RU", { maximumFractionDigits: digits });
const money = (v) => `${Number(v || 0).toLocaleString("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 6 })} ₽`;
const price = (v) => `${Number(v || 0).toLocaleString("ru-RU", { maximumFractionDigits: 9 })} ₽`;
const toDate = (v) => new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(v) ? v : `${v}Z`);
const dateTime = (v) => v ? toDate(v).toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "medium", timeZone: "UTC" }) : "-";
const round6 = (v) => Math.round((v + Number.EPSILON) * 1e6) / 1e6;
const isClient = () => state.role === "client";
const fnById = (id) => state.functions.find((f) => f.id === Number(id));
const clientById = (id) => state.clients.find((c) => c.id === Number(id));
const tariffById = (id) => state.tariffs.find((t) => t.id === Number(id));
const fnName = (id) => fnById(id)?.name || `Функция ${id}`;
const clientName = (id) => clientById(id)?.name || `Клиент ${id}`;
const tariffName = (id) => tariffById(id)?.name || `Тариф ${id}`;

function message(text, type = "ok") {
  const box = $("#message");
  box.textContent = text;
  box.className = `message ${type}`;
  box.hidden = false;
  clearTimeout(message.timer);
  message.timer = setTimeout(() => { box.hidden = true; }, 5000);
}

async function request(path, { method = "GET", body, params } = {}) {
  const query = params ? new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null)).toString() : "";
  const response = await fetch(API + path + (query ? `?${query}` : ""), {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = null;
  try { data = await response.json(); } catch { data = null; }
  if (!response.ok) {
    const detail = Array.isArray(data?.detail) ? data.detail.map((e) => `${e.loc?.slice(1).join(".") || "поле"}: ${e.msg}`).join("; ") : data?.detail || response.statusText;
    throw new Error(`${response.status}: ${detail}`);
  }
  return data;
}

function visibleFunctions() {
  return state.functions.filter((f) => !isClient() || String(f.client_id) === state.me);
}

function fillSelect(el, items, empty, label) {
  const value = el.value;
  el.innerHTML = (empty ? `<option value="">${esc(empty)}</option>` : "") + items.map((x) => `<option value="${x.id}">${esc(label(x))}</option>`).join("");
  if (items.some((x) => String(x.id) === value)) el.value = value;
}

function table(el, columns, rows, empty = "Нет данных", rowAttr = () => "") {
  const head = `<thead><tr>${columns.map((c) => `<th class="${c.cls || ""}">${esc(c.title)}</th>`).join("")}</tr></thead>`;
  const body = rows.length
    ? rows.map((r) => `<tr ${rowAttr(r)}>${columns.map((c) => `<td class="${c.cls || ""}">${c.html ? c.html(r) : esc(c.value(r))}</td>`).join("")}</tr>`).join("")
    : `<tr><td class="empty" colspan="${columns.length}">${esc(empty)}</td></tr>`;
  el.innerHTML = head + `<tbody>${body}</tbody>`;
}

const PERIODS = [["month", "Текущий месяц"], ["prev", "Прошлый месяц"], ["7d", "Последние 7 дней"], ["30d", "Последние 30 дней"], ["all", "За всё время"], ["custom", "Произвольный период"]];

function initPeriods() {
  $$("[data-period]").forEach((box) => {
    const key = box.dataset.period;
    box.innerHTML = `<select id="${key}-period" aria-label="Период">${PERIODS.map(([v, t]) => `<option value="${v}">${t}</option>`).join("")}</select>
      <span class="custom-range" id="${key}-range" hidden><input type="date" id="${key}-from" aria-label="С"> по <input type="date" id="${key}-to" aria-label="По"></span>`;
    $(`#${key}-period`).addEventListener("change", () => { $(`#${key}-range`).hidden = $(`#${key}-period`).value !== "custom"; });
  });
}

function periodRange(key) {
  const preset = $(`#${key}-period`).value;
  const now = new Date();
  const day = (y, m, d) => new Date(Date.UTC(y, m, d));
  const today = day(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  const plusDays = (d, n) => new Date(d.getTime() + n * 86400000);
  let from = null, to = null;
  if (preset === "month") { from = day(now.getUTCFullYear(), now.getUTCMonth(), 1); to = day(now.getUTCFullYear(), now.getUTCMonth() + 1, 1); }
  if (preset === "prev") { from = day(now.getUTCFullYear(), now.getUTCMonth() - 1, 1); to = day(now.getUTCFullYear(), now.getUTCMonth(), 1); }
  if (preset === "7d") { from = plusDays(today, -6); to = plusDays(today, 1); }
  if (preset === "30d") { from = plusDays(today, -29); to = plusDays(today, 1); }
  if (preset === "custom") {
    const f = $(`#${key}-from`).value, t = $(`#${key}-to`).value;
    if (f) from = new Date(`${f}T00:00:00Z`);
    if (t) to = plusDays(new Date(`${t}T00:00:00Z`), 1);
  }
  return { date_from: from?.toISOString() || "", date_to: to?.toISOString() || "" };
}

function periodLabel(key) {
  const preset = $(`#${key}-period`).value;
  if (preset !== "custom") return PERIODS.find(([v]) => v === preset)[1].toLowerCase();
  const f = $(`#${key}-from`).value, t = $(`#${key}-to`).value;
  return `${f ? `с ${f}` : ""} ${t ? `по ${t}` : ""}`.trim() || "весь период";
}

function resetPeriod(key) {
  $(`#${key}-period`).value = "month";
  $(`#${key}-from`).value = "";
  $(`#${key}-to`).value = "";
  $(`#${key}-range`).hidden = true;
}

async function loadVersions(tariffId) {
  const list = await request(`/tariffs/${tariffId}/versions`);
  state.versions.set(tariffId, list);
  return list;
}

function currentVersion(tariffId) {
  const list = state.versions.get(tariffId) || [];
  const now = Date.now();
  const active = list.filter((v) => new Date(v.valid_from).getTime() <= now);
  return active.length ? active[active.length - 1] : list[0];
}

function versionForEvent(tariffId, occurredAt) {
  const list = [...(state.versions.get(tariffId) || [])].sort((a, b) => new Date(a.valid_from) - new Date(b.valid_from) || a.version_number - b.version_number);
  const suitable = list.filter((v) => new Date(v.valid_from) <= new Date(occurredAt));
  if (suitable.length) return suitable[suitable.length - 1];
  return list.reduce((min, v) => (!min || v.version_number < min.version_number ? v : min), null);
}

function priceEvent(event) {
  const fn = fnById(event.function_id);
  const version = fn ? versionForEvent(fn.tariff_id, event.occurred_at) : null;
  const duration = Math.max(event.duration_ms, 100);
  const memory = Math.max(event.memory_mb, 128);
  const gbs = memory / 1024 * duration / 1000;
  const result = { fn, version, duration, memory, gbs, actualGbs: event.memory_mb / 1024 * event.duration_ms / 1000 };
  if (!version) return { ...result, total: 0 };
  result.calls = round6(Number(version.price_per_call));
  result.time = round6(duration * Number(version.price_per_ms));
  result.resources = round6(gbs * Number(version.price_per_gb_second));
  result.cold = round6((event.is_cold_start ? 1 : 0) * Number(version.cold_start_surcharge));
  result.total = round6(result.calls + result.time + result.resources + result.cold);
  return result;
}

async function loadMetrics(range, functionId) {
  const all = [];
  for (let offset = 0; offset < 50000; offset += 1000) {
    const page = await request("/metrics", { params: { ...range, function_id: functionId, limit: 1000, offset } });
    all.push(...page);
    if (page.length < 1000) break;
  }
  const ids = new Set(visibleFunctions().map((f) => f.id));
  return all.filter((m) => ids.has(m.function_id));
}

async function loadCosts(fns, range) {
  const list = await Promise.all(fns.map((f) => request(`/billing/functions/${f.id}/cost`, { params: range }).catch(() => null)));
  return list.filter(Boolean);
}

function sumCosts(costs) {
  const keys = ["events_count", "billable_duration_ms", "gb_seconds", "cold_starts", "calls_cost", "time_cost", "resource_cost", "cold_start_cost", "total_cost"];
  return Object.fromEntries(keys.map((k) => [k, costs.reduce((s, c) => s + Number(c[k] || 0), 0)]));
}

function chargeRows(total) {
  return [
    { name: "Вызовы", volume: `${num(total.events_count)} выз.`, cost: total.calls_cost },
    { name: "Время выполнения", volume: `${num(total.billable_duration_ms)} мс`, cost: total.time_cost },
    { name: "Потребление ресурсов", volume: `${num(total.gb_seconds, 6)} ГБ·с`, cost: total.resource_cost },
    { name: "Cold start", volume: `${num(total.cold_starts)} шт.`, cost: total.cold_start_cost },
  ];
}

function formatDuration(ms) {
  if (ms < 1000) return `${num(ms)} мс`;
  if (ms < 60000) return `${num(ms / 1000, 2)} с`;
  if (ms < 3600000) return `${num(ms / 60000, 1)} мин`;
  return `${num(ms / 3600000, 1)} ч`;
}

async function loadBase() {
  [state.clients, state.tariffs, state.functions] = await Promise.all([request("/clients"), request("/tariffs"), request("/functions")]);
  await Promise.all(state.tariffs.map((t) => loadVersions(t.id).catch(() => [])));
  fillSelect($("#me"), state.clients, "", (c) => c.name);
  if (!state.me && state.clients.length) state.me = String(state.clients[0].id);
  $("#me").value = state.me;
  fillFilters();
}

function fillFilters() {
  const fns = visibleFunctions();
  fillSelect($("#dash-function"), fns, "Все функции", (f) => f.name);
  fillSelect($("#ev-function"), fns, "Все функции", (f) => f.name);
  fillSelect($("#bill-client"), state.clients, "Выберите клиента", (c) => c.name);
  fillBillFunctions();
}

function billClientId() {
  return isClient() ? state.me : $("#bill-client").value;
}

function fillBillFunctions() {
  const clientId = billClientId();
  fillSelect($("#bill-function"), state.functions.filter((f) => String(f.client_id) === clientId), "Все функции", (f) => f.name);
}

async function renderDashboard() {
  const fnId = $("#dash-function").value;
  const fns = fnId ? [fnById(fnId)] : visibleFunctions();
  const range = periodRange("dash");
  const [costs, stats, metrics] = await Promise.all([
    loadCosts(fns, range),
    request("/metrics/stats", { params: { ...range, function_id: fnId, client_id: isClient() ? state.me : "" } }),
    loadMetrics(range, fnId),
  ]);
  const total = sumCosts(costs);
  const ids = new Set(fns.map((f) => f.id));
  const actual = stats.filter((s) => ids.has(s.function_id));
  const actualMs = actual.reduce((s, x) => s + Number(x.total_duration_ms), 0);
  const actualGbs = actual.reduce((s, x) => s + Number(x.gb_seconds), 0);

  $("#kpi-cost").textContent = money(total.total_cost);
  $("#kpi-calls").textContent = num(total.events_count);
  $("#kpi-duration").textContent = formatDuration(total.billable_duration_ms);
  $("#kpi-duration-note").textContent = `Тарифицируемое, фактически ${formatDuration(actualMs)}`;
  $("#kpi-gbs").textContent = `${num(total.gb_seconds, 4)} ГБ·с`;
  $("#kpi-gbs-note").textContent = `Тарифицируемое, фактически ${num(actualGbs, 4)}`;
  $("#kpi-cold").textContent = num(total.cold_starts);
  $("#kpi-cold-note").textContent = total.events_count ? `${num(total.cold_starts / total.events_count * 100, 1)} % вызовов` : "Холодные запуски";

  const byDay = new Map();
  for (const m of metrics) {
    const key = m.occurred_at.slice(0, 10);
    const p = priceEvent(m);
    const day = byDay.get(key) || { gbs: 0, cost: 0 };
    day.gbs += p.gbs;
    day.cost += p.total;
    byDay.set(key, day);
  }
  const days = dayAxis(range, [...byDay.keys()]);
  comboChart($("#chart-usage"), days.map((d) => ({ day: d, gbs: byDay.get(d)?.gbs || 0, cost: byDay.get(d)?.cost || 0 })));
  donut($("#dash-donut"), chargeRows(total), total.total_cost);
  $("#dash-updated").textContent = `Обновлено ${new Date().toLocaleTimeString("ru-RU")}`;
}

function dayAxis(range, keys) {
  const sorted = [...keys].sort();
  const from = range.date_from ? range.date_from.slice(0, 10) : sorted[0];
  let to = range.date_to ? new Date(new Date(range.date_to).getTime() - 86400000).toISOString().slice(0, 10) : sorted[sorted.length - 1];
  const today = new Date().toISOString().slice(0, 10);
  if (to > today && (!sorted.length || sorted[sorted.length - 1] <= today)) to = today;
  if (!from || !to) return [];
  const days = [];
  for (let d = new Date(`${from}T00:00:00Z`); d <= new Date(`${to}T00:00:00Z`) && days.length < 400; d = new Date(d.getTime() + 86400000)) days.push(d.toISOString().slice(0, 10));
  return days;
}

function comboChart(el, points) {
  if (!points.length || points.every((p) => !p.gbs && !p.cost)) { el.innerHTML = `<span class="chart-empty">Нет данных за период</span>`; return; }
  const W = 760, H = 250, L = 56, R = 64, T = 26, B = 26;
  const w = W - L - R, h = H - T - B;
  const maxG = Math.max(...points.map((p) => p.gbs)) || 1;
  const maxC = Math.max(...points.map((p) => p.cost)) || 1;
  const slot = w / points.length;
  const x = (i) => L + slot * i + slot / 2;
  const yG = (v) => T + h - v / maxG * h;
  const yC = (v) => T + h - v / maxC * h;
  const step = Math.ceil(points.length / 10);
  const grid = [0, 0.25, 0.5, 0.75, 1].map((k) => {
    const y = T + h - k * h;
    return `<line x1="${L}" x2="${W - R}" y1="${y}" y2="${y}" class="grid"/>
      <text x="${L - 8}" y="${y + 4}" text-anchor="end">${esc(num(maxG * k, 2))}</text>
      <text x="${W - R + 8}" y="${y + 4}">${esc(num(maxC * k, 4))}</text>`;
  }).join("");
  const bars = points.map((p, i) => {
    const bw = Math.max(2, Math.min(28, slot * 0.6));
    const date = p.day.split("-").reverse().join(".");
    return `<g><title>${esc(date)}: ${esc(num(p.gbs, 4))} ГБ·с, ${esc(money(p.cost))}</title>
      <rect x="${x(i) - slot / 2}" y="${T}" width="${slot}" height="${h}" class="hit"/>
      <rect x="${x(i) - bw / 2}" y="${yG(p.gbs)}" width="${bw}" height="${T + h - yG(p.gbs)}" rx="3" class="bar"/>
      ${i % step === 0 ? `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${esc(p.day.slice(8, 10) + "." + p.day.slice(5, 7))}</text>` : ""}</g>`;
  }).join("");
  const line = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${yC(p.cost).toFixed(1)}`).join(" ");
  const dots = points.length <= 45 ? points.map((p, i) => `<circle cx="${x(i)}" cy="${yC(p.cost)}" r="3" class="dot"/>`).join("") : "";
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Потребление ресурсов и стоимость по дням">
    ${grid}${bars}<path d="${line}" class="line"/>${dots}
    <text x="${L - 8}" y="${T - 14}" text-anchor="end" class="axis-title">ГБ·с</text>
    <text x="${W - R + 8}" y="${T - 14}" class="axis-title">₽</text>
  </svg>`;
}

function donut(el, rows, total) {
  const colors = ["#111111", "#5c5c5c", "#9a9a9a", "#d0d0d0"];
  const r = 60, c = 2 * Math.PI * r;
  let offset = 0;
  const arcs = total ? rows.map((row, i) => {
    const len = row.cost / total * c;
    const arc = `<circle cx="80" cy="80" r="${r}" stroke="${colors[i]}" stroke-dasharray="${len} ${c - len}" stroke-dashoffset="${-offset}"><title>${esc(row.name)}: ${esc(money(row.cost))}</title></circle>`;
    offset += len;
    return arc;
  }).join("") : "";
  el.innerHTML = `<div class="donut">
      <svg viewBox="0 0 160 160" role="img" aria-label="Распределение стоимости по статьям">
        <circle cx="80" cy="80" r="${r}" stroke="#eeeeee"/>
        <g transform="rotate(-90 80 80)">${arcs}</g>
      </svg>
      <div class="donut-center"><small>Итого</small><strong>${money(total)}</strong></div>
    </div>
    <ul class="legend">${rows.map((row, i) => `<li><i style="background:${colors[i]}"></i><span>${esc(row.name)}</span><strong>${money(row.cost)}</strong><small>${total ? num(row.cost / total * 100, 1) : 0} %</small></li>`).join("")}</ul>`;
}

async function renderBilling() {
  const clientId = billClientId();
  $("#bill-empty").hidden = Boolean(clientId);
  $("#bill-content").hidden = !clientId;
  if (!clientId) return;
  const fnId = $("#bill-function").value;
  const fns = state.functions.filter((f) => String(f.client_id) === clientId && (!fnId || String(f.id) === fnId));
  const costs = await loadCosts(fns, periodRange("bill"));
  const total = sumCosts(costs);
  $("#bill-title").textContent = `Начисления: ${clientName(clientId)}, ${periodLabel("bill")}`;
  const rows = chargeRows(total);
  table($("#bill-charges"), [
    { title: "Статья", value: (r) => r.name },
    { title: "Тарифицируемый объём", value: (r) => r.volume, cls: "num" },
    { title: "Стоимость", value: (r) => money(r.cost), cls: "num" },
  ], rows);
  $("#bill-charges tbody").insertAdjacentHTML("beforeend", `<tr class="total"><td>Итоговая стоимость</td><td></td><td class="num">${money(total.total_cost)}</td></tr>`);

  const byFn = fns.map((f) => ({ fn: f, cost: costs.find((c) => c.function_id === f.id) })).sort((a, b) => Number(b.cost?.total_cost || 0) - Number(a.cost?.total_cost || 0));
  table($("#bill-functions"), [
    { title: "", html: () => `<span class="caret">▸</span>`, cls: "caret-cell" },
    { title: "Функция", value: (r) => r.fn.name },
    { title: "Итоговая стоимость", value: (r) => r.cost ? money(r.cost.total_cost) : "-", cls: "num" },
  ], byFn, "У клиента нет функций", (r) => `data-bill-fn="${r.fn.id}" class="clickable"`);
  state.billCosts = new Map(byFn.map((r) => [r.fn.id, r.cost]));
}

function toggleBillRow(row) {
  const next = row.nextElementSibling;
  if (next?.classList.contains("detail-row")) { next.remove(); row.classList.remove("open"); return; }
  const id = Number(row.dataset.billFn);
  const cost = state.billCosts.get(id);
  const inner = cost ? chargeRows(cost).map((r) => `<tr><td>${esc(r.name)}</td><td class="num">${esc(r.volume)}</td><td class="num">${money(r.cost)}</td></tr>`).join("") : `<tr><td colspan="3">Не удалось рассчитать стоимость</td></tr>`;
  row.classList.add("open");
  row.insertAdjacentHTML("afterend", `<tr class="detail-row"><td></td><td colspan="2">
    <table class="inner"><thead><tr><th>Статья</th><th class="num">Тарифицируемый объём</th><th class="num">Стоимость</th></tr></thead><tbody>${inner}</tbody></table>
    <button class="text-link" data-events-for="${id}">Перейти к событиям функции</button></td></tr>`);
}

function openEventsFor(fnId, periodKey) {
  $("#ev-function").value = String(fnId);
  $("#ev-cold").value = "all";
  $("#ev-search").value = "";
  if (periodKey) {
    $("#ev-period").value = $(`#${periodKey}-period`).value;
    $("#ev-from").value = $(`#${periodKey}-from`).value;
    $("#ev-to").value = $(`#${periodKey}-to`).value;
    $("#ev-range").hidden = $("#ev-period").value !== "custom";
  }
  closeCard();
  if (location.hash === "#events") show(); else location.hash = "#events";
}

async function loadEvents() {
  state.events = await loadMetrics(periodRange("ev"), $("#ev-function").value);
  state.eventsShown = 20;
  renderEvents();
}

function renderEvents() {
  const cold = $("#ev-cold").value;
  const search = $("#ev-search").value.trim().toLowerCase();
  const list = state.events.filter((e) => (cold === "all" || (cold === "yes") === e.is_cold_start) && (!search || e.event_id.toLowerCase().includes(search)));
  table($("#ev-table"), [
    { title: "ID события", html: (e) => `<code>${esc(e.event_id)}</code>` },
    { title: "Время (UTC)", value: (e) => dateTime(e.occurred_at) },
    { title: "Функция", value: (e) => fnName(e.function_id) },
    { title: "Длительность, мс", value: (e) => num(e.duration_ms), cls: "num" },
    { title: "Память, МБ", value: (e) => num(e.memory_mb), cls: "num" },
    { title: "Cold start", html: (e) => e.is_cold_start ? `<span class="pill">Да</span>` : "Нет" },
  ], list.slice(0, state.eventsShown), "Событий за выбранный период нет", (e) => `data-event="${e.id}" class="clickable"`);
  $("#ev-more").hidden = list.length <= state.eventsShown;
  $("#ev-count").textContent = `Найдено: ${num(list.length)}`;
}

const AUDIT_LABELS = {
  EVENT_CONFLICT: "Конфликт события",
  EVENT_DUPLICATE: "Дубликат события",
  HASH_MISMATCH: "Нарушение целостности тарифа",
  CLIENT_CREATED: "Регистрация клиента",
  FUNCTION_CREATED: "Регистрация функции",
  TARIFF_CREATED: "Создание тарифа",
  TARIFF_VERSION_CREATED: "Публикация версии тарифа",
};
const EVENT_ACTIONS = ["EVENT_CONFLICT", "EVENT_DUPLICATE", "HASH_MISMATCH"];

async function loadAudit(more = false) {
  if (!more) { state.audit = []; state.auditOffset = 0; }
  const action = $("#audit-action").value;
  const params = { ...periodRange("audit"), limit: 100, offset: state.auditOffset };
  let page;
  if (action === "events") {
    const parts = await Promise.all(EVENT_ACTIONS.map((a) => request("/audit-log", { params: { ...params, action: a } })));
    page = parts.flat().sort((a, b) => new Date(b.ts) - new Date(a.ts) || b.id - a.id);
    state.auditHasMore = parts.some((p) => p.length === 100);
  } else {
    page = await request("/audit-log", { params: { ...params, action } });
    state.auditHasMore = page.length === 100;
  }
  state.audit.push(...page);
  state.auditOffset += 100;
  renderAudit();
}

function auditSummary(a) {
  const d = a.details || {};
  if (a.action === "EVENT_CONFLICT" || a.action === "EVENT_DUPLICATE") return `event_id ${d.event_id ?? "-"}, ${clientName(d.client_id)}`;
  if (a.action === "HASH_MISMATCH") return `версия тарифа #${a.entity_id}, функция ${fnName(d.function_id)}`;
  if (a.action === "TARIFF_VERSION_CREATED") return `${tariffName(d.tariff_id)}, версия ${d.version_number}`;
  if (d.name) return d.name;
  return "";
}

function renderAudit() {
  table($("#audit-table"), [
    { title: "Время (UTC)", value: (a) => dateTime(a.ts) },
    { title: "Результат / операция", html: (a) => `<span class="pill ${EVENT_ACTIONS.includes(a.action) ? "warn" : ""}">${esc(AUDIT_LABELS[a.action] || a.action)}</span>` },
    { title: "Объект", value: (a) => `${a.entity_type}${a.entity_id != null ? ` #${a.entity_id}` : ""}` },
    { title: "Подробности", value: auditSummary },
  ], state.audit, "Записей за выбранный период нет", (a) => `data-audit="${a.id}" class="clickable"`);
  $("#audit-more").hidden = !state.auditHasMore;
}

function renderFunctions() {
  const cols = [
    { title: "ID", value: (f) => f.id, cls: "num-left" },
    { title: "Наименование", value: (f) => f.name },
    { title: "Клиент", value: (f) => clientName(f.client_id) },
    { title: "Тариф", value: (f) => tariffName(f.tariff_id) },
  ];
  table($("#fn-table"), isClient() ? cols.filter((c) => c.title !== "Клиент") : cols, visibleFunctions(), "Функций пока нет", (f) => `data-fn="${f.id}" class="clickable"`);
}

function renderClients() {
  table($("#clients-table"), [
    { title: "ID", value: (c) => c.id, cls: "num-left" },
    { title: "Наименование", value: (c) => c.name },
    { title: "Функций", value: (c) => state.functions.filter((f) => f.client_id === c.id).length, cls: "num" },
  ], state.clients, "Клиентов пока нет", (c) => `data-client="${c.id}" class="clickable"`);
}

function visibleTariffs() {
  if (!isClient()) return state.tariffs;
  const ids = new Set(visibleFunctions().map((f) => f.tariff_id));
  return state.tariffs.filter((t) => ids.has(t.id));
}

function renderTariffs() {
  table($("#tariffs-table"), [
    { title: "ID", value: (t) => t.id, cls: "num-left" },
    { title: "Наименование", value: (t) => t.name },
    { title: "Действующая версия", value: (t) => currentVersion(t.id)?.version_number ?? "-", cls: "num" },
    { title: "Действует с (UTC)", value: (t) => versionStart(currentVersion(t.id)) },
    { title: "Всего версий", value: (t) => (state.versions.get(t.id) || []).length, cls: "num" },
  ], visibleTariffs(), "Тарифов пока нет", (t) => `data-tariff="${t.id}" class="clickable"`);
}

function versionStart(v) {
  if (!v) return "-";
  return new Date(v.valid_from).getUTCFullYear() <= 1970 ? "с момента создания" : dateTime(v.valid_from);
}

function openCard(html) {
  $("#card-body").innerHTML = html;
  if (!$("#card").open) $("#card").showModal();
}

function closeCard() {
  if ($("#card").open) $("#card").close();
}

function details(pairs) {
  return `<dl class="details">${pairs.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${v}</dd></div>`).join("")}</dl>`;
}

function priceList(v) {
  return details([
    ["Стоимость вызова", price(v.price_per_call)],
    ["Стоимость 1 мс выполнения", price(v.price_per_ms)],
    ["Стоимость 1 ГБ·с", price(v.price_per_gb_second)],
    ["Доплата за cold start", price(v.cold_start_surcharge)],
  ]);
}

function showEvent(id) {
  const e = state.events.find((x) => x.id === Number(id));
  if (!e) return;
  const p = priceEvent(e);
  const extra = Object.entries(e.extra_metrics || {});
  const metricsTable = `<table class="inner"><thead><tr><th>Метрика</th><th class="num">Фактически</th><th class="num">Тарифицируется</th></tr></thead><tbody>
    <tr><td>Вызовы</td><td class="num">1</td><td class="num">1</td></tr>
    <tr><td>Длительность выполнения, мс</td><td class="num">${num(e.duration_ms)}</td><td class="num">${num(p.duration)}</td></tr>
    <tr><td>Объём памяти, МБ</td><td class="num">${num(e.memory_mb)}</td><td class="num">${num(p.memory)}</td></tr>
    <tr><td>Потребление ресурсов, ГБ·с</td><td class="num">${num(p.actualGbs, 6)}</td><td class="num">${num(p.gbs, 6)}</td></tr>
    <tr><td>Cold start</td><td class="num">${e.is_cold_start ? "Да" : "Нет"}</td><td class="num">${e.is_cold_start ? 1 : 0}</td></tr>
  </tbody></table>`;
  const v = p.version;
  const costTable = v ? `<table class="inner"><thead><tr><th>Статья</th><th class="num">Расчёт</th><th class="num">Стоимость</th></tr></thead><tbody>
    <tr><td>Вызовы</td><td class="num">1 × ${price(v.price_per_call)}</td><td class="num">${money(p.calls)}</td></tr>
    <tr><td>Время выполнения</td><td class="num">${num(p.duration)} мс × ${price(v.price_per_ms)}</td><td class="num">${money(p.time)}</td></tr>
    <tr><td>Потребление ресурсов</td><td class="num">${num(p.gbs, 6)} ГБ·с × ${price(v.price_per_gb_second)}</td><td class="num">${money(p.resources)}</td></tr>
    <tr><td>Cold start</td><td class="num">${e.is_cold_start ? 1 : 0} × ${price(v.cold_start_surcharge)}</td><td class="num">${money(p.cold)}</td></tr>
    <tr class="total"><td>Итоговая стоимость</td><td></td><td class="num">${money(p.total)}</td></tr>
  </tbody></table>` : `<p class="panel-note">Тариф функции не найден.</p>`;
  openCard(`<h2>Событие <code>${esc(e.event_id)}</code></h2>
    <h3>Общая информация</h3>
    ${details([
      ["ID события", `<code>${esc(e.event_id)}</code>`],
      ["Функция", esc(fnName(e.function_id))],
      ["Клиент", esc(clientName(p.fn?.client_id))],
      ["Время события (UTC)", esc(dateTime(e.occurred_at))],
      ["Получено сервером (UTC)", esc(dateTime(e.received_at))],
      ...extra.map(([k, val]) => [`Доп. метрика «${k}»`, esc(num(val, 6))]),
    ])}
    <h3>Значения метрик</h3>${metricsTable}
    <h3>Применённый тариф</h3>
    ${v ? details([["Тариф", esc(tariffName(v.tariff_id))], ["Версия", `№ ${v.version_number}, действует ${esc(versionStart(v))}`]]) : ""}
    <h3>Стоимость</h3>${costTable}
    <p class="panel-note">Расчёт по версии тарифа, действовавшей на момент события. <a class="text-link" href="#docs/pricing">Модель тарификации</a></p>`);
}

function showFunction(id) {
  const f = fnById(id);
  if (!f) return;
  const v = currentVersion(f.tariff_id);
  openCard(`<h2>Функция «${esc(f.name)}»</h2>
    <h3>Общая информация</h3>
    ${details([["ID функции", f.id], ["Наименование", esc(f.name)], ["Клиент", esc(clientName(f.client_id))]])}
    <h3>Назначенный тариф</h3>
    ${details([["Тариф", `<button class="text-link" data-open-tariff="${f.tariff_id}">${esc(tariffName(f.tariff_id))}</button>`], ["Действующая версия", v ? `№ ${v.version_number}, действует ${esc(versionStart(v))}` : "-"]])}
    ${v ? priceList(v) : ""}
    <div class="card-actions"><button class="button" data-events-for="${f.id}">События функции</button></div>`);
}

function showClient(id) {
  const c = clientById(id);
  if (!c) return;
  const fns = state.functions.filter((f) => f.client_id === c.id);
  openCard(`<h2>Клиент «${esc(c.name)}»</h2>
    ${details([["ID клиента", c.id], ["Наименование", esc(c.name)], ["Функций", fns.length]])}
    <h3>Функции клиента</h3>
    <table class="inner"><thead><tr><th>ID</th><th>Наименование</th><th>Тариф</th></tr></thead><tbody>
      ${fns.length ? fns.map((f) => `<tr class="clickable" data-fn="${f.id}"><td>${f.id}</td><td>${esc(f.name)}</td><td>${esc(tariffName(f.tariff_id))}</td></tr>`).join("") : `<tr><td colspan="3" class="empty">Функций пока нет</td></tr>`}
    </tbody></table>`);
}

async function showTariff(id) {
  const t = tariffById(id);
  if (!t) return;
  const list = await loadVersions(t.id);
  const v = currentVersion(t.id);
  const now = Date.now();
  const status = (x) => new Date(x.valid_from).getTime() > now ? `<span class="pill">Запланирована</span>` : x.id === v?.id ? `<span class="pill ok">Действует</span>` : `<span class="pill muted">Архив</span>`;
  const local = new Date(now + 86400000 - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  openCard(`<h2>Тариф «${esc(t.name)}»</h2>
    ${details([["ID тарифа", t.id], ["Функций с тарифом", state.functions.filter((f) => f.tariff_id === t.id).length]])}
    <h3>Параметры действующей версии${v ? ` (№ ${v.version_number})` : ""}</h3>
    ${v ? priceList(v) : "<p>Нет данных</p>"}
    <h3>История версий</h3>
    <div class="table-wrap"><table class="inner"><thead><tr><th>№</th><th>Действует с (UTC)</th><th class="num">Вызов</th><th class="num">1 мс</th><th class="num">1 ГБ·с</th><th class="num">Cold start</th><th>Статус</th></tr></thead><tbody>
      ${[...list].reverse().map((x) => `<tr><td>${x.version_number}</td><td>${esc(versionStart(x))}</td><td class="num">${price(x.price_per_call)}</td><td class="num">${price(x.price_per_ms)}</td><td class="num">${price(x.price_per_gb_second)}</td><td class="num">${price(x.cold_start_surcharge)}</td><td>${status(x)}</td></tr>`).join("")}
    </tbody></table></div>
    ${isClient() ? "" : `<h3>Новая версия тарифа</h3>
    <form id="version-form" class="form-grid" data-tariff-id="${t.id}">
      ${priceInputs(v)}
      <label>Начало действия (местное время)<input name="valid_from" type="datetime-local" required value="${local}"></label>
      <div class="form-actions"><button class="button primary">Опубликовать версию</button></div>
      <p class="panel-note">Дата начала должна быть в будущем и позже последней версии. Стоимость уже принятых событий не изменится.</p>
    </form>`}`);
}

function priceInputs(v) {
  const field = (name, label, value) => `<label>${label}<input name="${name}" type="number" step="any" min="0" required value="${value ?? ""}"></label>`;
  return field("price_per_call", "Стоимость вызова, ₽", v ? Number(v.price_per_call) : "")
    + field("price_per_ms", "Стоимость 1 мс выполнения, ₽", v ? Number(v.price_per_ms) : "")
    + field("price_per_gb_second", "Стоимость 1 ГБ·с ресурсов, ₽", v ? Number(v.price_per_gb_second) : "")
    + field("cold_start_surcharge", "Доплата за cold start, ₽", v ? Number(v.cold_start_surcharge) : "");
}

function showTariffForm() {
  openCard(`<h2>Новый тариф</h2>
    <form id="tariff-form" class="form-grid">
      <label class="wide">Наименование тарифа<input name="name" required maxlength="255"></label>
      ${priceInputs(null)}
      <div class="form-actions"><button class="button primary">Создать тариф</button></div>
      <p class="panel-note">Первая версия тарифа действует с момента создания. Параметры соответствуют <a class="text-link" href="#docs/pricing">модели тарификации</a>.</p>
    </form>`);
}

function showFunctionForm() {
  const opts = (items, empty) => `<option value="">${empty}</option>` + items.map((x) => `<option value="${x.id}">${esc(x.name)}</option>`).join("");
  openCard(`<h2>Регистрация функции</h2>
    <form id="function-form" class="form-grid one">
      <label>Наименование функции<input name="name" required maxlength="255" placeholder="Например, resize-image"></label>
      <label>Клиент<select name="client_id" required>${opts(state.clients, "Выберите клиента")}</select></label>
      <label>Тариф<select name="tariff_id" required>${opts(state.tariffs, "Выберите тариф")}</select></label>
      <div class="form-actions"><button class="button primary">Зарегистрировать</button></div>
      <p class="panel-note">После регистрации передайте клиенту ID функции. <a class="text-link" href="#docs/api">Инструкция по интеграции с API</a></p>
    </form>`);
}

function showAudit(id) {
  const a = state.audit.find((x) => x.id === Number(id));
  if (!a) return;
  openCard(`<h2>${esc(AUDIT_LABELS[a.action] || a.action)}</h2>
    ${details([["Время (UTC)", esc(dateTime(a.ts))], ["Код операции", `<code>${esc(a.action)}</code>`], ["Объект", esc(`${a.entity_type}${a.entity_id != null ? ` #${a.entity_id}` : ""}`)], ["Инициатор", esc(a.actor)], ["ID запроса", `<code>${esc(a.request_id || "-")}</code>`]])}
    <h3>Данные записи</h3><pre class="code">${esc(JSON.stringify(a.details, null, 2))}</pre>`);
}

function prices(data) {
  return {
    price_per_call: data.price_per_call,
    price_per_ms: data.price_per_ms,
    price_per_gb_second: data.price_per_gb_second,
    cold_start_surcharge: data.cold_start_surcharge,
  };
}

async function submitForm(form) {
  const data = Object.fromEntries(new FormData(form));
  if (form.id === "function-form") {
    await request("/functions", { method: "POST", body: { name: data.name.trim(), client_id: Number(data.client_id), tariff_id: Number(data.tariff_id) } });
    message("Функция зарегистрирована");
  }
  if (form.id === "tariff-form") {
    await request("/tariffs", { method: "POST", body: { name: data.name.trim(), ...prices(data) } });
    message("Тариф создан");
  }
  if (form.id === "version-form") {
    const id = Number(form.dataset.tariffId);
    await request(`/tariffs/${id}/versions`, { method: "POST", body: { ...prices(data), valid_from: new Date(data.valid_from).toISOString() } });
    message("Новая версия тарифа опубликована");
    await loadBase();
    await showTariff(id);
    show();
    return;
  }
  if (form.id === "client-form") {
    await request("/clients", { method: "POST", body: { name: data.name.trim() } });
    form.reset();
    message("Клиент зарегистрирован");
  }
  closeCard();
  await loadBase();
  show();
}

const TITLES = {
  dashboard: ["Дашборд", "Потребление функций и стоимость за выбранный период"],
  billing: ["Детализация счёта", "Начисления по статьям и функциям"],
  events: ["События", "Журнал принятых событий"],
  "events/audit": ["События", "Журнал аудита: результаты обработки событий"],
  functions: ["Функции", "Зарегистрированные FaaS-функции"],
  "manage/clients": ["Управление", "Клиенты"],
  "manage/tariffs": ["Управление", "Тарифные планы и их версии"],
  docs: ["Документация", "Справочные материалы по системе"],
};

function parseRoute() {
  const [section, sub = ""] = location.hash.replace(/^#/, "").split("/");
  state.route = TITLES[section] || section === "manage" || section === "docs" ? section : "dashboard";
  state.sub = sub;
  if (state.route === "manage" && (!sub || (sub === "clients" && isClient()))) state.sub = "tariffs";
  if (state.route === "events" && sub === "audit" && isClient()) state.sub = "";
  if (state.route === "docs" && !sub) state.sub = "about";
}

async function show() {
  parseRoute();
  const { route, sub } = state;
  $$(".page").forEach((p) => { p.hidden = p.id !== `page-${route}`; });
  $$(".nav-item").forEach((a) => a.classList.toggle("active", a.dataset.section === route));
  $$(".nav-sub").forEach((s) => { s.hidden = s.dataset.sub !== route; });
  $$(".nav-sub a").forEach((a) => a.classList.toggle("active", a.getAttribute("href") === `#${route}/${sub}`));
  const key = route === "docs" ? "docs" : sub ? `${route}/${sub}` : route;
  [$("#page-title").textContent, $("#page-subtitle").textContent] = TITLES[key] || TITLES.dashboard;
  try {
    if (route === "dashboard") await renderDashboard();
    if (route === "billing") await renderBilling();
    if (route === "events") {
      $("#events-view").hidden = sub === "audit";
      $("#audit-view").hidden = sub !== "audit";
      $$("#page-events .tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === (sub === "audit" ? "audit" : "events")));
      if (sub === "audit") await loadAudit(); else await loadEvents();
    }
    if (route === "functions") renderFunctions();
    if (route === "manage") {
      $("#clients-view").hidden = sub !== "clients";
      $("#tariffs-view").hidden = sub !== "tariffs";
      $$("#page-manage .tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === sub));
      if (sub === "clients") renderClients(); else renderTariffs();
    }
    if (route === "docs") {
      $$(".doc").forEach((d) => { d.hidden = d.id !== `doc-${sub}`; });
    }
  } catch (error) {
    message(`Не удалось загрузить данные: ${error.message}`, "error");
  }
}

function applyRole() {
  state.role = $("#role").value;
  document.body.classList.toggle("client-mode", isClient());
  $("#dash-function").value = "";
  $("#ev-function").value = "";
  fillFilters();
  parseRoute();
  const fixed = `#${state.route}${state.sub ? `/${state.sub}` : ""}`;
  if (location.hash !== fixed && state.route !== "dashboard") location.hash = fixed; else show();
}

function fillExamples() {
  const fnId = state.functions[0]?.id || 1;
  const now = new Date().toISOString().replace(/\.\d+Z$/, "Z");
  const event = { event_id: "evt-0001", function_id: fnId, occurred_at: now, duration_ms: 245, memory_mb: 256, is_cold_start: false };
  $("#ex-curl").textContent = `curl -X POST ${API}/metrics \\\n  -H "Content-Type: application/json" \\\n  -d '${JSON.stringify(event)}'`;
  $("#ex-python").textContent = `import requests\n\nevent = {\n    "event_id": "evt-0001",\n    "function_id": ${fnId},\n    "occurred_at": "${now}",\n    "duration_ms": 245,\n    "memory_mb": 256,\n    "is_cold_start": False,\n}\n\nresponse = requests.post("${API}/metrics", json=event)\nprint(response.status_code, response.json())`;
  const batch = { events: [event, { ...event, event_id: "evt-0002", duration_ms: 80, memory_mb: 128, is_cold_start: true }] };
  $("#ex-batch").textContent = `curl -X POST ${API}/metrics/batch \\\n  -H "Content-Type: application/json" \\\n  -d '${JSON.stringify(batch, null, 2)}'`;
}

document.addEventListener("click", async (event) => {
  const target = event.target;
  if (target.closest("a[href^='#']") && $("#card").open) closeCard();
  const evRow = target.closest("tr[data-event]");
  if (evRow) return showEvent(evRow.dataset.event);
  const fnRow = target.closest("[data-fn]");
  if (fnRow) return showFunction(fnRow.dataset.fn);
  const clientRow = target.closest("tr[data-client]");
  if (clientRow) return showClient(clientRow.dataset.client);
  const tariffEl = target.closest("[data-tariff], [data-open-tariff]");
  if (tariffEl) return showTariff(tariffEl.dataset.tariff || tariffEl.dataset.openTariff).catch((e) => message(e.message, "error"));
  const auditRow = target.closest("tr[data-audit]");
  if (auditRow) return showAudit(auditRow.dataset.audit);
  const eventsFor = target.closest("[data-events-for]");
  if (eventsFor) return openEventsFor(eventsFor.dataset.eventsFor, state.route === "billing" ? "bill" : null);
  const billRow = target.closest("tr[data-bill-fn]");
  if (billRow) return toggleBillRow(billRow);
});

document.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.target.querySelector("button");
  button.disabled = true;
  try { await submitForm(event.target); }
  catch (error) { message(error.message, "error"); }
  finally { button.disabled = false; }
});

initPeriods();
$("#card-close").addEventListener("click", closeCard);
$("#card").addEventListener("click", (e) => { if (e.target === $("#card")) closeCard(); });
$("#role").addEventListener("change", applyRole);
$("#me").addEventListener("change", () => { state.me = $("#me").value; applyRole(); });
$("#fn-create").addEventListener("click", showFunctionForm);
$("#tariff-create").addEventListener("click", showTariffForm);

for (const id of ["#dash-function", "#dash-period", "#dash-from", "#dash-to"]) $(id).addEventListener("change", show);
$("#dash-reset").addEventListener("click", () => { $("#dash-function").value = ""; resetPeriod("dash"); show(); });

$("#bill-client").addEventListener("change", () => { $("#bill-function").value = ""; fillBillFunctions(); show(); });
for (const id of ["#bill-function", "#bill-period", "#bill-from", "#bill-to"]) $(id).addEventListener("change", show);

for (const id of ["#ev-function", "#ev-period", "#ev-from", "#ev-to"]) $(id).addEventListener("change", show);
$("#ev-cold").addEventListener("change", () => { state.eventsShown = 20; renderEvents(); });
$("#ev-search").addEventListener("input", () => { state.eventsShown = 20; renderEvents(); });
$("#ev-more").addEventListener("click", () => { state.eventsShown += 20; renderEvents(); });
$("#ev-reset").addEventListener("click", () => { $("#ev-function").value = ""; $("#ev-cold").value = "all"; $("#ev-search").value = ""; resetPeriod("ev"); show(); });

for (const id of ["#audit-action", "#audit-period", "#audit-from", "#audit-to"]) $(id).addEventListener("change", show);
$("#audit-more").addEventListener("click", () => loadAudit(true).catch((e) => message(e.message, "error")));
$("#audit-reset").addEventListener("click", () => { $("#audit-action").value = "events"; resetPeriod("audit"); show(); });

window.addEventListener("hashchange", show);
setInterval(() => { if (state.route === "dashboard" && !$("#card").open && !document.hidden) renderDashboard().catch(() => {}); }, 15000);

$("#api-origin").textContent = API_ORIGIN.replace(/^https?:\/\//, "");
$("#swagger-link").href = `${API_ORIGIN}/docs`;
(async () => {
  try {
    await loadBase();
    fillExamples();
  } catch (error) {
    message(`Не удалось подключиться к API: ${error.message}`, "error");
  }
  show();
})();
