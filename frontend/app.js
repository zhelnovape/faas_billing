const API = "https://faas-billing.onrender.com/api/v1";
const state = { clients: [], tariffs: [], functions: [], metrics: [], stats: [], costs: new Map(), billingStats: [], billingCosts: new Map(), functionDefaults: new Map(), rejected: [], eventsLimit: 10, period: "month", clientId: "", functionId: "", selectedEvent: null, page: "dashboard", eventMode: "accepted", autoPaused: false, loading: false };
const $ = (selector) => document.querySelector(selector);
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (value, digits = 6) => `${Number(value || 0).toLocaleString("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: digits })} ₽`;
const num = (value) => Number(value || 0).toLocaleString("ru-RU");
const fnName = (id) => state.functions.find((x) => x.id === Number(id))?.name || `Функция ${id}`;
const clientName = (id) => state.clients.find((x) => x.id === Number(id))?.name || `Клиент ${id}`;
const tariffFor = (fn) => state.tariffs.find((x) => x.id === fn?.tariff_id);

document.querySelectorAll("select").forEach((select) => {
  const wrapper = document.createElement("span");
  wrapper.className = `select-wrap${select.id ? ` select-wrap-${select.id}` : ""}`;
  select.parentNode.insertBefore(wrapper, select);
  wrapper.appendChild(select);
});

function showMessage(text, type = "ok") {
  const box = $("#message"); box.textContent = text; box.className = `message ${type}`; box.hidden = false;
  clearTimeout(showMessage.timer); showMessage.timer = setTimeout(() => { box.hidden = true; }, 5000);
}
async function request(path, { method = "GET", body, params } = {}) {
  const query = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null))}` : "";
  const response = await fetch(API + path + query, { method, headers: body ? { "Content-Type": "application/json" } : undefined, body: body ? JSON.stringify(body) : undefined });
  let data; try { data = await response.json(); } catch { data = null; }
  if (!response.ok) {
    const detail = typeof data?.detail === "string" ? data.detail : Array.isArray(data?.detail) ? data.detail.map((e) => `${e.loc?.slice(1).join(".") || "поле"}: ${e.msg}`).join("; ") : response.statusText;
    const error = new Error(`${response.status}: ${detail}`); error.status = response.status; error.detail = detail; throw error;
  }
  return data;
}
function monthInputValue(date = new Date()) { return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`; }
function monthParams(value) {
  if (!value) return {};
  const [year, month] = value.split("-").map(Number);
  return { date_from: new Date(Date.UTC(year, month - 1, 1)).toISOString(), date_to: new Date(Date.UTC(year, month, 1)).toISOString() };
}
function currentPeriodParams() { return state.period === "month" ? monthParams(monthInputValue()) : {}; }
function fillSelect(el, items, emptyLabel, label, selected = "") {
  if (!el) return;
  el.innerHTML = `<option value="">${esc(emptyLabel)}</option>` + items.map((x) => `<option value="${x.id}">${esc(label(x))}</option>`).join("");
  if (selected && items.some((x) => String(x.id) === String(selected))) el.value = String(selected);
}
function enhanceDropdowns(root = document) {
  root.querySelectorAll("select:not([data-dropdown-ready])").forEach((select) => {
    const wrapper = document.createElement("span");
    wrapper.className = "dropdown-control";
    select.parentNode.insertBefore(wrapper, select);
    wrapper.appendChild(select);
    const caret = document.createElement("span");
    caret.className = "dropdown-caret";
    caret.setAttribute("aria-hidden", "true");
    wrapper.appendChild(caret);
    select.dataset.dropdownReady = "true";
    select.addEventListener("pointerdown", () => wrapper.classList.add("is-open"));
    select.addEventListener("keydown", (event) => {
      if (["ArrowDown", "ArrowUp", " ", "Enter"].includes(event.key)) wrapper.classList.add("is-open");
      if (event.key === "Escape") wrapper.classList.remove("is-open");
    });
    select.addEventListener("change", () => wrapper.classList.remove("is-open"));
    select.addEventListener("blur", () => wrapper.classList.remove("is-open"));
    document.addEventListener("pointerdown", (event) => {
      if (!wrapper.contains(event.target)) wrapper.classList.remove("is-open");
    });
  });
}
function renderTable(el, columns, rows, empty = "Нет данных") {
  const header = `<thead><tr>${columns.map((c) => `<th>${esc(c.title)}</th>`).join("")}</tr></thead>`;
  const body = rows.length ? rows.map((row) => `<tr ${row._id ? `data-function="${esc(row._id)}"` : ""} ${row._event ? `data-event="${esc(row._event)}"` : ""}>${columns.map((c) => `<td>${c.render ? c.render(row) : esc(c.value(row))}</td>`).join("")}</tr>`).join("") : `<tr><td class="empty" colspan="${columns.length}">${esc(empty)}</td></tr>`;
  el.innerHTML = header + `<tbody>${body}</tbody>`;
}
function selectedFunctions(includeFunctionFilter = false) {
  return state.functions.filter((f) => !state.clientId || String(f.client_id) === state.clientId).filter((f) => !includeFunctionFilter || !state.functionId || String(f.id) === state.functionId);
}
function inSelectedMonth(metric, month) {
  if (!month) return true;
  const d = new Date(metric.occurred_at);
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}` === month;
}
function ago(value) {
  if (!value) return "Нет событий";
  const seconds = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 1000));
  return seconds < 60 ? `${seconds} с назад` : seconds < 3600 ? `${Math.floor(seconds / 60)} мин назад` : seconds < 86400 ? `${Math.floor(seconds / 3600)} ч назад` : `${Math.floor(seconds / 86400)} дн. назад`;
}
function localizedDate(value) { return value ? new Date(value).toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "medium", timeZone: "UTC" }) : "—"; }

enhanceDropdowns();

async function loadBase() {
  [state.clients, state.tariffs, state.functions] = await Promise.all([request("/clients"), request("/tariffs"), request("/functions")]);
  fillSelect($("#client-filter"), state.clients, "Все клиенты", (x) => x.name, state.clientId);
  fillSelect($("#function-filter"), state.functions, "Все функции", (x) => x.name, state.functionId);
  fillSelect($("#events-function"), state.functions, "Все функции", (x) => x.name);
  fillSelect($("#form-metric [name=function_id]"), state.functions, "Выберите функцию", (x) => x.name);
  fillSelect($("#form-test-event [name=function_id]"), state.functions, "Выберите функцию", (x) => `${x.name} · ${clientName(x.client_id)}`);
  fillSelect($("#form-function [name=client_id]"), state.clients, "Выберите клиента", (x) => x.name);
  fillSelect($("#form-function [name=tariff_id]"), state.tariffs, "Выберите тариф", (x) => x.name);
  renderFunctions(); updateClientMode(); updateCodeExamples();
}
async function loadData() {
  const params = currentPeriodParams();
  const [metrics, stats] = await Promise.all([request("/metrics"), request("/metrics/stats", params)]);
  state.metrics = metrics; state.stats = stats;
  const fns = state.functions.filter((f) => !state.clientId || String(f.client_id) === state.clientId);
  const entries = await Promise.all(fns.map(async (f) => {
    try { return [f.id, await request(`/billing/functions/${f.id}/cost`, params)]; }
    catch (error) { return [f.id, null]; }
  }));
  state.costs = new Map(entries.filter(([, value]) => value).map(([id, value]) => [id, value]));
  renderDashboard(); renderFunctions(); renderEvents(); renderRejected(); await loadBillingData();
  $("#current-client").textContent = state.clientId ? clientName(state.clientId) : "Все клиенты";
  const visibleIds = new Set(selectedFunctions(true).map((f) => f.id));
  const visibleMetrics = state.metrics.filter((m) => visibleIds.has(m.function_id) && (state.period !== "month" || inSelectedMonth(m, monthInputValue())));
  const latest = visibleMetrics.reduce((last, m) => !last || new Date(m.received_at || m.occurred_at) > new Date(last) ? (m.received_at || m.occurred_at) : last, null);
  $("#refresh-status").textContent = `Обновление каждые 5 с · последнее событие: ${latest ? ago(latest) : "пока нет"}`;
}
async function loadBillingData() {
  const params = monthParams($("#billing-month").value);
  const functions = state.functions.filter((f) => !state.clientId || String(f.client_id) === state.clientId);
  const [entries, stats] = await Promise.all([
    Promise.all(functions.map(async (f) => { try { return [f.id, await request(`/billing/functions/${f.id}/cost`, params)]; } catch { return [f.id, null]; } })),
    request("/metrics/stats", params),
  ]);
  state.billingCosts = new Map(entries.filter(([, value]) => value).map(([id, value]) => [id, value]));
  state.billingStats = stats; renderBilling();
}
async function refresh() {
  if (state.loading) return;
  state.loading = true;
  try { await loadData(); }
  catch (error) { showMessage(`Не удалось загрузить данные: ${error.message}`, "error"); }
  finally { state.loading = false; }
}

function renderDashboard() {
  const fns = selectedFunctions(true), ids = new Set(fns.map((f) => f.id));
  const stats = state.stats.filter((s) => ids.has(s.function_id));
  const costs = [...state.costs].filter(([id]) => ids.has(id)).map(([, cost]) => cost);
  const sum = (key) => costs.reduce((total, c) => total + Number(c[key] || 0), 0);
  const calls = stats.reduce((total, s) => total + s.calls_count, 0);
  const eventCount = stats.reduce((total, s) => total + s.events_count, 0);
  const cold = stats.reduce((total, s) => total + s.cold_starts, 0);
  const duration = stats.reduce((total, s) => total + s.total_duration_ms, 0);
  $("#kpi-cost").textContent = money(sum("total_cost")); $("#kpi-calls").textContent = num(calls);
  $("#kpi-duration").textContent = eventCount ? `${(duration / eventCount).toLocaleString("ru-RU", { maximumFractionDigits: 0 })} мс` : "—";
  $("#kpi-cold").textContent = eventCount ? `${(cold / eventCount * 100).toLocaleString("ru-RU", { maximumFractionDigits: 1 })} %` : "—";
  $("#kpi-cold-count").textContent = `${num(cold)} cold start · ${num(eventCount)} событий`;
  const charges = [["Начислено", sum("calls_cost") + sum("time_cost") + sum("resource_cost") + sum("cold_start_cost")], ["Бесплатный лимит", null], ["К оплате · оценка", sum("total_cost")]];
  $("#bill-lines").innerHTML = charges.map(([label, value]) => `<div class="bill-line"><span>${esc(label)}</span><strong>${value === null ? "Не настроен" : money(value)}</strong></div>`).join("");
  const rows = fns.map((fn) => {
    const stat = stats.find((x) => x.function_id === fn.id), cost = state.costs.get(fn.id);
    return { ...fn, _id: fn.id, calls: stat?.calls_count || 0, avg: stat ? stat.avg_duration_ms : null, cold: stat?.cold_starts ?? null, cost: cost?.total_cost ?? null };
  }).sort((a, b) => Number(b.cost || 0) - Number(a.cost || 0));
  renderTable($("#cost-table"), [
    { title: "Функция", value: (r) => r.name }, { title: "Вызовы", value: (r) => num(r.calls) },
    { title: "Ср. время", value: (r) => r.avg == null ? "—" : `${Number(r.avg).toFixed(0)} мс` },
    { title: "Cold start", value: (r) => r.cold == null ? "—" : num(r.cold) },
    { title: "Ошибки", value: () => "—" }, { title: "Стоимость ↓", value: (r) => r.cost == null ? "—" : money(r.cost) },
    { title: "Доля", value: (r) => sum("total_cost") && r.cost != null ? `${(r.cost / sum("total_cost") * 100).toFixed(1)} %` : "—" },
  ], rows, "Нет функций для выбранных фильтров");
  renderChart(ids);
}
function renderChart(functionIds) {
  const month = state.period === "month" ? monthInputValue() : "";
  let metrics = state.metrics.filter((m) => functionIds.has(m.function_id) && inSelectedMonth(m, month));
  const byDay = new Map();
  for (const m of metrics) { const key = new Date(m.occurred_at).toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit", timeZone: "UTC" }); byDay.set(key, (byDay.get(key) || 0) + m.calls_count); }
  let points = [...byDay.entries()].slice(-7); if (points.length === 1) points = [[points[0][0], points[0][1]]];
  const max = Math.max(1, ...points.map(([, count]) => count));
  $("#chart").innerHTML = points.length ? points.map(([day, count]) => `<div class="bar-col"><div class="bar" title="${num(count)} вызовов" style="height:${Math.max(8, count / max * 100)}%"></div><small>${esc(day)}</small></div>`).join("") : `<span class="chart-empty">Нет событий за период</span>`;
}

function renderFunctions() {
  const rows = state.functions.filter((f) => !state.clientId || String(f.client_id) === state.clientId).map((fn) => {
    const latest = state.metrics.filter((m) => m.function_id === fn.id).sort((a, b) => new Date(b.occurred_at) - new Date(a.occurred_at))[0];
    const cost = state.costs.get(fn.id);
    const age = latest ? Date.now() - new Date(latest.received_at || latest.occurred_at).getTime() : Infinity;
    return { ...fn, _id: fn.id, calls: cost?.calls_count ?? "—", amount: cost ? money(cost.total_cost) : "—", last: latest ? ago(latest.received_at || latest.occurred_at) : "Нет событий", status: !latest ? "Нет событий" : age > 86400000 ? "Отключена" : "Активна" };
  });
  renderTable($("#functions-table"), [
    { title: "Функция", value: (r) => r.name }, { title: "Вызовы", value: (r) => num(r.calls) },
    { title: "Стоимость по тарифу", value: (r) => r.amount }, { title: "Последнее событие", value: (r) => r.last }, { title: "Статус", value: (r) => r.status },
  ], rows, "Функций пока нет");
}

function filteredEvents() {
  const month = $("#events-month").value, fn = $("#events-function").value, cold = $("#events-cold").value, search = $("#events-search").value.trim().toLowerCase();
  return state.metrics.filter((m) => (!fn || String(m.function_id) === fn) && inSelectedMonth(m, month) && (cold === "all" || (cold === "yes") === Boolean(m.is_cold_start)) && (!search || m.event_id.toLowerCase().includes(search)));
}
function renderEvents() {
  if (!$("#events-table")) return;
  const status = $("#events-status").value, accepted = filteredEvents();
  const rows = state.eventMode === "accepted" && status === "all" ? accepted.slice(0, state.eventsLimit).map((event) => ({ ...event, _event: event.event_id })) : [];
  renderTable($("#events-table"), [
    { title: "Время UTC", value: (r) => localizedDate(r.occurred_at) }, { title: "Функция", value: (r) => fnName(r.function_id) },
    { title: "Длит.", value: (r) => `${num(r.duration_ms)} мс` }, { title: "Cold start", value: (r) => r.is_cold_start ? "Да" : "—" },
    { title: "Память", value: (r) => `${num(r.memory_mb)} МБ` }, { title: "Статус", render: () => `<span class="status-pill success">Принято</span>` },
    { title: "Стоимость", value: (r) => { const trace = eventCost(r); return trace ? money(trace.total) : "—"; } },
  ], rows, state.eventMode === "rejected" ? "Отклонённые попытки за время жизни backend не журналируются" : status !== "all" ? "Этот фильтр применяется к локальным отклонённым отправкам" : "Событий за выбранный период нет");
  $("#events-table-panel").hidden = state.eventMode === "rejected";
  $("#events-more").hidden = state.eventMode === "rejected" || status !== "all" || accepted.length <= state.eventsLimit;
  renderRejected();
}
function renderRejected() {
  const panel = $("#rejected-panel"); if (!panel) return;
  const status = $("#events-status").value;
  panel.hidden = state.eventMode !== "rejected";
  const month = $("#events-month").value, fn = $("#events-function").value, cold = $("#events-cold").value, search = $("#events-search").value.trim().toLowerCase();
  const rows = state.rejected.filter((r) => (!fn || String(r.function_id) === fn) && inSelectedMonth({ occurred_at: r.occurred_at || r.at }, month) && (cold === "all" || (cold === "yes") === Boolean(r.is_cold_start)) && (!search || r.event_id.toLowerCase().includes(search)) && (status === "all" || String(r.status) === status)).slice().reverse().map((r) => ({ ...r, _event: r.event_id }));
  renderTable($("#rejected-table"), [
    { title: "Попытка", value: (r) => localizedDate(r.at) }, { title: "event_id", value: (r) => r.event_id },
    { title: "Функция", value: (r) => fnName(r.function_id) }, { title: "Причина", value: (r) => r.reason },
  ], rows, "Отклонённых попыток в этой вкладке пока нет");
}
function round6(value) { return Math.round((Number(value) + Number.EPSILON) * 1e6) / 1e6; }
function eventCost(event) {
  const fn = state.functions.find((f) => f.id === event.function_id), tariff = tariffFor(fn);
  if (!tariff) return null;
  const duration = Math.max(event.duration_ms, 100), memory = Math.max(event.memory_mb, 128);
  const gbSeconds = memory / 1024 * duration / 1000;
  const calls = round6(event.calls_count * Number(tariff.price_per_call));
  const time = round6(duration * Number(tariff.price_per_ms));
  const resources = round6(gbSeconds * Number(tariff.price_per_gb_second));
  const cold = round6((event.is_cold_start ? 1 : 0) * Number(tariff.cold_start_surcharge));
  return { fn, tariff, duration, memory, gbSeconds, calls, time, resources, cold, total: calls + time + resources + cold };
}
function showEvent(eventId) {
  const event = state.metrics.find((m) => m.event_id === eventId); if (!event) return;
  state.selectedEvent = event; const calc = eventCost(event), received = event.received_at;
  if (!calc) { showMessage("Тариф для этой функции не найден", "error"); return; }
  $("#event-detail-content").innerHTML = `
    <div class="event-heading"><div><h2>${esc(calc.fn.name)}${event.is_cold_start ? " · холодный запуск" : ""}</h2><p>${esc(clientName(calc.fn.client_id))} · версия текущего тарифа</p></div><span class="status-pill success">Принято</span></div>
    <dl class="detail-list">
      <div><dt>Время события</dt><dd>${esc(localizedDate(event.occurred_at))} UTC</dd></div>
      <div><dt>event_id</dt><dd><code>${esc(event.event_id)}</code> <button class="text-button" data-copy="${esc(event.event_id)}">Копировать</button></dd></div>
      <div><dt>Количество вызовов</dt><dd>${num(event.calls_count)}</dd></div>
      <div><dt>Память</dt><dd>${num(event.memory_mb)} МБ = ${(event.memory_mb / 1024).toFixed(4)} ГБ · для тарифа ${num(calc.memory)} МБ</dd></div>
      <div><dt>Выполнение</dt><dd>${num(event.duration_ms)} мс${event.duration_ms < 100 ? ` · оплачиваемый минимум ${calc.duration} мс` : ""}</dd></div>
      <div><dt>ГБ·с</dt><dd>${calc.memory}/1024 × ${calc.duration}/1000 = ${calc.gbSeconds.toFixed(6)} ГБ·с</dd></div>
      <div><dt>Начислено за вызовы</dt><dd>${num(event.calls_count)} × ${esc(calc.tariff.price_per_call)} ₽ = ${money(calc.calls)}</dd></div>
      <div><dt>Начислено за время</dt><dd>${num(calc.duration)} × ${esc(calc.tariff.price_per_ms)} ₽ = ${money(calc.time)}</dd></div>
      <div><dt>Начислено за ресурсы</dt><dd>${calc.gbSeconds.toFixed(6)} × ${esc(calc.tariff.price_per_gb_second)} ₽ = ${money(calc.resources)}</dd></div>
      <div><dt>Cold start</dt><dd>${event.is_cold_start ? `Доплата тарифа: ${money(calc.cold)}` : "Не применён"}</dd></div>
      <div class="detail-total"><dt>Стоимость · оценка</dt><dd>${money(calc.total)}</dd></div>
      <div><dt>Получено сервером</dt><dd>${esc(localizedDate(received))}</dd></div>
    </dl>
    <p class="footnote">Расчёт строки повторяет формулу backend, но использует текущую версию тарифа: API не возвращает версию, действовавшую в момент события. Суммы отдельных компонентов округляются до 6 знаков.</p>`;
  navigate("event-detail");
}

function renderBilling() {
  const month = $("#billing-month").value, params = monthParams(month);
  const functions = state.functions.filter((fn) => !state.clientId || String(fn.client_id) === state.clientId);
  const rows = functions.map((fn) => {
    const cost = state.billingCosts.get(fn.id), stats = state.billingStats.find((s) => s.function_id === fn.id), tariff = tariffFor(fn);
    return { ...fn, _id: fn.id, calls: cost?.calls_count ?? 0, duration: cost?.billable_duration_ms ?? 0, gb: cost?.gb_seconds ?? 0, coldCount: cost?.cold_starts ?? 0, callsCost: cost?.calls_cost ?? 0, timeCost: cost?.time_cost ?? 0, resourceCost: cost?.resource_cost ?? 0, coldCost: cost?.cold_start_cost ?? 0, total: cost?.total_cost ?? 0, tariff, events: stats?.events_count ?? 0 };
  });
  const total = rows.reduce((sum, row) => sum + Number(row.total), 0);
  const range = month ? new Date(`${month}-01T00:00:00`).toLocaleDateString("ru-RU", { month: "long", year: "numeric" }) : "за всё время";
  $("#billing-title").textContent = `${state.clientId ? clientName(state.clientId) : "Все клиенты"} · ${range} · предварительный счёт`;
  renderTable($("#billing-table"), [
    { title: "Функция", value: (r) => r.name }, { title: "Вызовы", value: (r) => num(r.calls) },
    { title: "Время", value: (r) => `${num(r.duration)} мс` }, { title: "ГБ·с", value: (r) => Number(r.gb).toFixed(4) },
    { title: "Начислено за вызовы", value: (r) => money(r.callsCost) }, { title: "Время", value: (r) => money(r.timeCost) },
    { title: "Ресурсы", value: (r) => money(r.resourceCost) }, { title: "Cold start", value: (r) => money(r.coldCost) },
    { title: "Итого", value: (r) => money(r.total) },
  ], rows, "Функций для расчёта пока нет");
  $("#billing-total").textContent = money(total);
  $("#billing-note").textContent = `API рассчитал стоимость по последней версии тарифа каждой функции. ${params.date_from ? `Период: ${range}.` : "Выбран весь период."} Бесплатные лимиты, НДС и платежи не поддерживаются.`;
  renderTable($("#function-breakdown"), [
    { title: "Функция", value: (r) => r.name }, { title: "Вызовы", value: (r) => num(r.calls) },
    { title: "ГБ·с", value: (r) => Number(r.gb).toFixed(4) }, { title: "Начислено", value: (r) => money(r.total) },
    { title: "Доля", value: (r) => total ? `${(r.total / total * 100).toFixed(1)} %` : "—" },
  ], rows, "Функций пока нет");
  const selected = rows[0] && state.billingCosts.get(rows[0].id);
  const cost = selected || [...state.billingCosts.values()][0];
  const chosenFn = cost && state.functions.find((f) => f.id === cost.function_id), tariff = tariffFor(chosenFn);
  $("#explain-calls").textContent = cost ? `Начислено за вызовы: ${num(cost.calls_count)} × ${tariff?.price_per_call ?? "—"} ₽ = ${money(cost.calls_cost)}` : "Начислено за вызовы: —";
  $("#explain-duration").textContent = cost ? `Начислено за время: ${num(cost.billable_duration_ms)} мс × ${tariff?.price_per_ms ?? "—"} ₽ = ${money(cost.time_cost)}` : "Начислено за время: —";
  $("#explain-resources").textContent = cost ? `Начислено за ресурсы: ${Number(cost.gb_seconds).toFixed(6)} ГБ·с × ${tariff?.price_per_gb_second ?? "—"} ₽ = ${money(cost.resource_cost)}` : "Начислено за ресурсы: —";
  $("#explain-cold").textContent = cost ? `Доплата за cold start: ${num(cost.cold_starts)} × ${tariff?.cold_start_surcharge ?? "—"} ₽ = ${money(cost.cold_start_cost)}` : "Доплата за cold start: —";
  $("#explain-total").textContent = cost ? `Итого по функции ${chosenFn?.name}: ${money(cost.total_cost)}` : "Итого: —";
}

const pageTitles = {
  dashboard: ["Дашборд", "Потребление функций и оценка счёта за выбранный период"],
  billing: ["Детализация счёта", "Предварительный расчёт по функциям и тарифам"],
  explanation: ["Как это считается", "Пояснение статей начисления по данным API"],
  events: ["События", "Список принятых событий и проверка стоимости отдельного вызова"],
  "event-detail": ["Как посчитана стоимость события", "Паспорт начисления · исходные метрики и применённая формула"],
  functions: ["Функции и подключение", "Список функций и состояние подключения"],
};
function navigate(page) {
  state.page = page;
  document.querySelectorAll(".page").forEach((section) => { section.hidden = section.id !== `page-${page}`; });
  document.querySelectorAll(".nav-item").forEach((button) => button.classList.toggle("active", button.dataset.page === (page === "explanation" ? "billing" : page === "event-detail" ? "events" : page)));
  $("#page-title").textContent = pageTitles[page][0]; $("#page-subtitle").textContent = pageTitles[page][1];
}
function updateClientMode() {
  const clientMode = $("#role").value === "Клиент";
  document.body.classList.toggle("client-mode", clientMode);
  if (clientMode && state.page === "functions") showFunctionView("list");
}
function showFunctionView(name) {
  $("#functions-list-view").hidden = name !== "list";
  $("#function-create-view").hidden = name !== "create";
  $("#function-connect-view").hidden = name !== "connect";
  $("#function-list-controls").hidden = name !== "list";
  navigate("functions");
  if (name === "create") { $("#page-title").textContent = "Новая функция"; $("#page-subtitle").textContent = "Оператор → создание функции → назначение тарифа"; }
  if (name === "connect") { $("#page-title").textContent = "Подключить функцию"; $("#page-subtitle").textContent = "Пример отправки события через API"; updateCodeExamples(); }
}
function newEventId() { return `evt-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`; }
function eventBody(form, idOverride) {
  const data = Object.fromEntries(new FormData(form));
  return { event_id: idOverride || data.event_id, function_id: Number(data.function_id), occurred_at: data.occurred_at ? new Date(data.occurred_at).toISOString() : new Date().toISOString(), duration_ms: Number(data.duration_ms || 245), memory_mb: Number(data.memory_mb || 256), calls_count: Number(data.calls_count || 1), is_cold_start: Boolean(form.elements.is_cold_start?.checked) };
}
function recordRejected(body, reason, status) {
  state.rejected.push({ ...body, at: new Date().toISOString(), reason, status }); renderRejected();
}
async function submitMetric(body) {
  try { await request("/metrics", { method: "POST", body }); return true; }
  catch (error) { if (error.status) recordRejected(body, error.detail || error.message, error.status); throw error; }
}
function updateCodeExamples() {
  const fnId = $("#form-test-event [name=function_id]")?.value || state.functions[0]?.id || 1;
  const body = { event_id: "demo-01", function_id: Number(fnId), occurred_at: new Date().toISOString(), duration_ms: 245, memory_mb: state.functionDefaults.get(Number(fnId)) || 256, calls_count: 1, is_cold_start: false };
  $("#curl-example").textContent = [
    "curl -X POST http://localhost:8000/api/v1/metrics",
    "  -H 'Content-Type: application/json'",
    `  -d '${JSON.stringify(body)}'`,
  ].join(" \\\n");
  $("#python-example").textContent = `import requests\n\npayload = {\n    "event_id": "${body.event_id}",\n    "function_id": ${body.function_id},\n    "occurred_at": "${body.occurred_at}",\n    "duration_ms": ${body.duration_ms},\n    "memory_mb": ${body.memory_mb},\n    "calls_count": ${body.calls_count},\n    "is_cold_start": ${body.is_cold_start ? "True" : "False"},\n}\n\nresponse = requests.post("http://localhost:8000/api/v1/metrics", json=payload)\nprint(response.status_code, response.json())`;
}

$("#nav").addEventListener("click", (event) => { const button = event.target.closest("[data-page]"); if (!button) return; if (button.dataset.page === "functions") showFunctionView("list"); else navigate(button.dataset.page); });
document.addEventListener("click", async (event) => {
  const go = event.target.closest("[data-go]");
  if (go) { if (go.dataset.go === "explanation") navigate("explanation"); else if (go.dataset.go === "functions") showFunctionView("list"); else navigate(go.dataset.go); }
  const eventRow = event.target.closest("tr[data-event]"); if (eventRow && !event.target.closest("button")) showEvent(eventRow.dataset.event);
  const copy = event.target.closest("[data-copy]"); if (copy) { try { await navigator.clipboard.writeText(copy.dataset.copy); showMessage("Скопировано"); } catch { showMessage("Не удалось скопировать", "error"); } }
});
$("#client-filter").addEventListener("change", async (event) => { state.clientId = event.target.value; await refresh(); });
$("#function-filter").addEventListener("change", async (event) => { state.functionId = event.target.value; await refresh(); });
$("#period-filter").addEventListener("change", async (event) => { state.period = event.target.value; await refresh(); });
$("#reset-filters").addEventListener("click", async () => { $("#client-filter").value = ""; $("#function-filter").value = ""; $("#period-filter").value = "month"; state.clientId = state.functionId = ""; state.period = "month"; await refresh(); });
$("#events-refresh").addEventListener("click", refresh);
$("#auto-toggle").addEventListener("click", () => { state.autoPaused = !state.autoPaused; $("#auto-toggle").textContent = state.autoPaused ? "Продолжить" : "Пауза"; $("#refresh-status").textContent = state.autoPaused ? "Автообновление на паузе" : "Обновление каждые 5 с"; });
setInterval(() => { if (!state.autoPaused && state.page === "dashboard") refresh(); }, 5000);
for (const selector of ["#events-month", "#events-function", "#events-cold", "#events-search", "#events-status"]) { $(selector).addEventListener("input", () => { state.eventsLimit = 10; renderEvents(); }); $(selector).addEventListener("change", () => { state.eventsLimit = 10; renderEvents(); }); }
document.querySelectorAll("[data-event-mode]").forEach((button) => button.addEventListener("click", () => {
  state.eventMode = button.dataset.eventMode;
  document.querySelectorAll("[data-event-mode]").forEach((item) => { const active = item === button; item.classList.toggle("active", active); item.setAttribute("aria-pressed", String(active)); });
  renderEvents();
}));
$("#events-more").addEventListener("click", () => { state.eventsLimit += 10; renderEvents(); });
$("#cost-table").addEventListener("click", async (event) => {
  const row = event.target.closest("tr[data-function]"); if (!row) return;
  state.functionId = row.dataset.function; $("#function-filter").value = state.functionId; navigate("dashboard"); await refresh();
});
$("#function-breakdown").addEventListener("click", async (event) => {
  const row = event.target.closest("tr[data-function]"); if (!row) return;
  state.functionId = row.dataset.function; $("#function-filter").value = state.functionId; navigate("dashboard"); await refresh();
});
$("#functions-table").addEventListener("click", (event) => {
  const row = event.target.closest("tr[data-function]"); if (!row) return;
  $("#events-function").value = row.dataset.function; navigate("events"); renderEvents();
});
$("#role").addEventListener("change", async () => {
  updateClientMode();
  if ($("#role").value === "Клиент" && !state.clientId && state.clients.length) {
    state.clientId = String(state.clients[0].id); $("#client-filter").value = state.clientId; await refresh();
  }
  showMessage($("#role").value === "Клиент" ? "Режим просмотра. Выбор клиента и скрытие действий — только интерфейс; backend не имеет авторизации." : "Режим оператора");
});
$("#show-create").addEventListener("click", () => showFunctionView("create")); $("#show-connect").addEventListener("click", () => showFunctionView("connect"));
$("#cancel-create").addEventListener("click", () => showFunctionView("list"));
$("#cancel-connect").addEventListener("click", () => showFunctionView("list"));
$("#form-function").addEventListener("submit", async (event) => {
  event.preventDefault(); const data = Object.fromEntries(new FormData(event.currentTarget));
  try { const created = await request("/functions", { method: "POST", body: { client_id: Number(data.client_id), tariff_id: Number(data.tariff_id), name: data.name.trim() } }); state.functionDefaults.set(created.id, Number(data.memory_mb) || 256); event.currentTarget.reset(); showMessage("Функция создана"); await loadBase(); await refresh(); showFunctionView("list"); }
  catch (error) { showMessage(error.message, "error"); }
});
$("#form-client").addEventListener("submit", async (event) => {
  event.preventDefault(); const name = new FormData(event.currentTarget).get("name").trim();
  try { await request("/clients", { method: "POST", body: { name } }); event.currentTarget.reset(); showMessage("Клиент создан"); await loadBase(); }
  catch (error) { showMessage(error.message, "error"); }
});
$("#form-tariff").addEventListener("submit", async (event) => {
  event.preventDefault(); const d = Object.fromEntries(new FormData(event.currentTarget));
  try { await request("/tariffs", { method: "POST", body: { name: d.name.trim(), price_per_call: d.price_per_call, price_per_ms: d.price_per_ms, price_per_gb_second: d.price_per_gb_second, cold_start_surcharge: d.cold_start_surcharge } }); showMessage("Тариф создан"); await loadBase(); }
  catch (error) { showMessage(error.message, "error"); }
});
$("#form-metric").addEventListener("submit", async (event) => {
  event.preventDefault(); const form = event.currentTarget, body = eventBody(form);
  try { await submitMetric(body); form.elements.event_id.value = newEventId(); showMessage("Событие принято"); await refresh(); }
  catch (error) { showMessage(error.message, "error"); }
});
$("#btn-demo").addEventListener("click", async () => {
  const id = Number($("#form-metric [name=function_id]").value); if (!id) return showMessage("Сначала выберите функцию", "error");
  try { for (let i = 0; i < 10; i++) await submitMetric({ event_id: newEventId(), function_id: id, occurred_at: new Date(Date.now() - i * 60000).toISOString(), duration_ms: Math.floor(100 + Math.random() * 600), memory_mb: [128, 256, 512][Math.floor(Math.random() * 3)], calls_count: 1, is_cold_start: Math.random() < 0.15 }); showMessage("Добавлено 10 синтетических событий"); await refresh(); }
  catch (error) { showMessage(error.message, "error"); }
});
$("#form-test-event").addEventListener("submit", async (event) => {
  event.preventDefault(); const id = Number(new FormData(event.currentTarget).get("function_id")); if (!id) return;
  const body = { event_id: newEventId(), function_id: id, occurred_at: new Date().toISOString(), duration_ms: 245, memory_mb: state.functionDefaults.get(id) || 256, calls_count: 1, is_cold_start: false };
  const result = $("#connection-result");
  try { await submitMetric(body); result.className = "connection-result success-result"; result.innerHTML = `<strong>✓ Принято → <button class="text-button" data-go="dashboard">Посмотреть на дашборде</button></strong><p>event_id: <code>${esc(body.event_id)}</code></p>`; showMessage("Тестовое событие принято API"); await loadData(); }
  catch (error) { result.className = "connection-result error-result"; result.innerHTML = `<strong>✕ Отклонено: ${esc(error.detail || error.message)}</strong><p>${error.status === 409 ? "Такой event_id уже принят. Повторите с новым идентификатором." : "Проверьте поля события и доступность API."}</p>`; showMessage(error.message, "error"); }
});
$("#form-test-event [name=function_id]").addEventListener("change", updateCodeExamples);
document.querySelectorAll("[data-code-tab]").forEach((tab) => tab.addEventListener("click", () => {
  const language = tab.dataset.codeTab;
  document.querySelectorAll("[data-code-tab]").forEach((item) => { const active = item === tab; item.classList.toggle("active", active); item.setAttribute("aria-selected", String(active)); });
  $("#curl-example").hidden = language !== "curl"; $("#python-example").hidden = language !== "python";
}));
$("#copy-code").addEventListener("click", async () => {
  const text = $("#curl-example").hidden ? $("#python-example").textContent : $("#curl-example").textContent;
  try { await navigator.clipboard.writeText(text); showMessage("Пример скопирован"); } catch { showMessage("Не удалось скопировать пример", "error"); }
});
$("#copy-integration-address").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("#integration-address").value); showMessage("Адрес API скопирован"); } catch { showMessage("Не удалось скопировать адрес", "error"); }
});
$("#billing-month").addEventListener("change", async () => { try { await loadBillingData(); } catch (error) { showMessage(error.message, "error"); } });
$("#billing-csv").addEventListener("click", () => showMessage("Экспорт CSV пока не предоставляется API"));
$("#show-tariff-info").addEventListener("click", () => showMessage("Параметры тарифа доступны в настройках функции. Историю версий API для счёта не возвращает."));

const now = new Date(); $("#billing-month").value = monthInputValue(now); $("#events-month").value = monthInputValue(now);
const localNow = new Date(now.getTime() - now.getTimezoneOffset() * 60000); $("#form-metric [name=occurred_at]").value = localNow.toISOString().slice(0, 16); $("#form-metric [name=event_id]").value = newEventId();
(async () => { try { await loadBase(); await loadData(); } catch (error) { showMessage(`Не удалось подключиться к API: ${error.message}`, "error"); } })();
