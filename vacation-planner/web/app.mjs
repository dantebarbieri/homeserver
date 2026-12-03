import { forecast, holidaysFor, migrate, validate, yearTotals } from "./engine/index.mjs";
import { dtoMigrate, dtoValidate } from "./engine/dto.mjs";
import { renderChart } from "./chart.mjs";
import { installHelpers, toast } from "./helpers.mjs";
import { collection, editor } from "./editor.mjs";
import { linkHooks, partnerPlan } from "./link.mjs";
import { saveQueue } from "./save.mjs";
import { dateLabel, dateSpan, escape as e, holidayHint, hours, localDate, title, help, tripWarnings } from "./ui.mjs";

const $ = id => document.getElementById(id);
let state, result, queue, day = localDate();
let holidayYear = day.slice(0, 4);
function change(next) {
  const asOf = localDate();
  const candidate = forecast(next, { today:asOf });
  if (!candidate.ok) throw new RangeError(candidate.errors[0].message);
  state = next; day = asOf; result = candidate; queue.edit(next); route();
}
const link = linkHooks({
  partner: partnerPlan({ api:"/api/microsoft/state", migrate:dtoMigrate, validate:dtoValidate, today:localDate }),
  owner: "Dante’s Microsoft plan",
  setLinkId(id, linkId) {
    const next = structuredClone(state), trip = next.vacations.find(v => v.id === id);
    if (!trip || trip.linkId === linkId) return;
    trip.linkId = linkId; change(next);
  },
  notify: (message, error) => error ? announce(message) : toast(message),
});
const modal = editor({ getState: () => state, getForecast: () => result, today: localDate, change, link });
function announce(message, retry = false) {
  $("notice").hidden = false;
  $("notice").textContent = message;
  if (retry) {
    const b = document.createElement("button");
    b.textContent = "Reload"; b.onclick = () => location.reload(); $("notice").append(" ", b);
  }
}
const statusNames = { pending:"Unsaved", saving:"Saving…", saved:"Saved", error:"Retrying save", "too-large":"Plan too large to save", conflict:"Plan reloaded", ready:"Up to date" };
function status(value, detail) {
  for (const id of ["save","edit-save"]) {
    const el = $(id);
    el.textContent = statusNames[value] ?? value;
    el.dataset.status = value;
    el.title = value === "too-large" ? "Remove unused entries or shorten notes. Your edits are still here."
      : detail ? `${detail} Your changes are still here. Retrying automatically.` : "";
  }
}
function decode(data) {
  if (!data || !Number.isSafeInteger(data.revision) || data.revision < 0 || !Object.hasOwn(data, "state")) throw new Error("Unrecognized server response.");
  const next = migrate(data.state, localDate());
  const check = validate(next);
  if (!check.ok) throw new Error(`Invalid stored plan: ${check.errors[0].path} — ${check.errors[0].message}`);
  return next;
}
async function load() {
  try {
    const response = await fetch("/api/state", { cache:"no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    state = decode(data);
    queue = saveQueue({ revision:data.revision, status, conflict(remote) {
      state = decode(remote); modal.close(); refresh();
      announce("Someone else saved first. Their plan has been loaded; your conflicting edits were not saved. Re-enter any changes you still want.");
    }, async put(baseRevision, snapshot, keepalive) {
      const body = JSON.stringify({ baseRevision, state:snapshot });
      const r = await fetch("/api/state", { method:"PUT", headers:{"Content-Type":"application/json"}, body,
        keepalive:keepalive && new Blob([body]).size < 64000 });
      return { code:r.status, data:[200,409].includes(r.status) ? await r.json() : null };
    } });
    status(data.revision ? "saved" : "ready"); refresh();
  } catch (error) {
    status("Load failed");
    announce(`Could not open your plan. ${error.message} Reload the page to try again.`, true);
  }
}

const editButton = (type, i, name) => `<button data-edit="${type}" data-index="${i}" aria-label="Edit ${e(name)}">Edit</button>`;
const empty = text => `<p class="empty">${text}</p>`;
const warning = w => `<div class="notice ${e(w.severity)}">${e(w.message)}</div>`;
const isAnchor = w => w.kind.includes("checkpoint");
const row = (a,b,btn = "") => `<div class="row"><div>${a}</div><div class="push">${b}</div>${btn}</div>`;
function chart() {
  if (!result || $("plan").hidden) return;
  renderChart($("chart"), $("readout"), result, state.settings.reserveHours, +$("range").value);
}
function overview() {
  const { summary:s, warnings, anchor, through } = result;
  $("today").textContent = dateLabel(day);
  $("range").querySelector('[value="0"]').textContent = `Full forecast · ${through.slice(0,4)}`;
  const metric = (label, value, sub) => `<div class="metric"><div class="label">${label}</div><strong>${e(value)}</strong><small>${e(sub)}</small></div>`;
  const next = s.nextAccrual;
  $("metrics").innerHTML = metric("Available today", anchor.implicit ? "—" : hours(s.balanceToday), anchor.implicit ? "No balance recorded" : `As of ${dateLabel(day, "short")}`)
    + metric("Planned PTO", hours(s.plannedHours), `Through ${dateLabel(through)}`)
    + metric("Next accrual" + help("next accrual", "Scheduled credit before any loss at the cap."), next ? hours(next.hours) : "—", next ? dateLabel(next.date) : "None scheduled");
  $("anchor-warning").innerHTML = warnings.filter(isAnchor).map(warning).join("");
  $("forecast-warnings").innerHTML = warnings.filter(w => !isAnchor(w) && !w.vacationId).map(warning).join("");
  const byId = new Map(state.vacations.map((v, i) => [v.id, i]));
  $("vacations").innerHTML = [...result.vacations].sort((a,b) => a.start.localeCompare(b.start)).map(v => {
    const label = v.label || "Vacation", linked = state.vacations[byId.get(v.id)]?.linkId;
    return row(`<strong>${e(label)}</strong><span class="secondary">${dateLabel(v.start)}${v.end === v.start ? "" : ` – ${dateLabel(v.end)}`}</span><span class="tag">${title(v.status)}</span>${linked ? ` <span class="tag" title="Also on Dante’s Microsoft plan">Linked</span>` : ""}`,
      `<strong>${hours(v.hours)}</strong><span class="secondary">${v.balanceAfter == null ? "Outside forecast" : `${hours(v.balanceAfter)} after`}</span>`, editButton("vacations",byId.get(v.id),label))
      + tripWarnings(warnings,v.id).map(warning).join("");
  }).join("") || empty("No vacations planned.");
  years();
  renderDates();
  const ledger = state.checkpoints.map((item,i) => ({item,i})).sort((a,b) => b.item.date.localeCompare(a.item.date));
  $("ledger").innerHTML = ledger.map(({item,i}) => row(`<strong>${dateLabel(item.date)}</strong><span class="secondary">${[item.id === anchor.id ? "Forecast anchor" : "", e(item.note)].filter(Boolean).join(" · ")}</span>`,
    hours(item.hours), editButton("checkpoints",i,`balance for ${dateLabel(item.date)}`))).join("") || empty("No balance entries.");
  chart();
}
// Taken counts every vacation day; balances exist only from the forecast anchor on.
function years() {
  const thisYear = +day.slice(0, 4);
  const signed = v => `${v > 0 ? "+" : "−"}${hours(Math.abs(v))}`;
  const body = yearTotals(result).map(y => {
    const note = y.from === null ? "Vacations only" : y.from > `${y.year}-01-01` ? `Balance from ${dateLabel(y.from, "short")}` : y.to < `${y.year}-12-31` ? `Through ${dateLabel(y.to, "short")}` : "";
    return `<tr${y.year === thisYear ? ' class="current"' : ""}><th scope="row">${y.year}${note ? `<small>${note}</small>` : ""}</th><td data-label="Taken">${y.taken ? hours(y.taken) : "—"}</td>`
      + `<td data-label="Planned">${y.planned ? hours(y.planned) : "—"}${y.tentative ? `<small>${hours(y.tentative)} tentative</small>` : ""}</td>`
      + `<td data-label="Earned">${y.earned === null ? "—" : hours(y.earned)}${y.adjusted ? `<small>${signed(y.adjusted)} adjusted</small>` : ""}</td>`
      + `<td data-label="Lost at cap"${y.forfeited ? ' class="lost"' : ""}>${y.forfeited === null ? "—" : y.forfeited ? hours(y.forfeited) : "None"}</td>`
      + `<td class="key" data-label="${y.to !== null && y.to < `${y.year}-12-31` ? `Balance ${dateLabel(y.to, "short")}` : "Year-end balance"}">${y.endBalance === null ? "—" : hours(y.endBalance)}</td></tr>`;
  }).join("");
  $("years").innerHTML = body ? `<div class="table-wrap"><table class="years"><thead><tr><th scope="col">Year</th><th scope="col">Taken</th><th scope="col">Planned</th>`
    + `<th scope="col">Earned</th><th scope="col">Lost at cap</th><th scope="col">Year-end balance</th></tr></thead><tbody>${body}</tbody></table></div>` : empty("No years to show yet.");
}
function renderDates() {
  const keyDates = result.summary.keyDates;
  const yearEnds = new Set(keyDates.filter(d => d.kind === "year-end").map(d => d.date));
  $("dates").innerHTML = keyDates.map(d => {
    if (d.kind === "through" && yearEnds.has(d.date)) return "";
    if (d.kind === "holiday") {
      if (!$("show-holidays").checked) return "";
      const source = d.estimated ? "Estimated" : d.sources.includes("template") ? "Template" : "";
      return `<div class="date-row holiday-date"><time datetime="${e(d.date)}">${dateSpan(d.date,d.end)}</time><strong>${e(d.label)} ${help(`${d.label} time off`,holidayHint(d))}</strong><span>${d.daysOff} ${d.daysOff === 1 ? "day" : "days"} off${source ? `<small>${source}</small>` : ""}</span></div>`;
    }
    const cap = d.kind === "cap-reached", zero = d.kind === "zero-reached";
    const helper = cap ? help("reaching the cap","Reaching the cap does not itself lose hours. Make room before the next credit that would exceed it.")
      : zero ? help("reaching zero","The first day from today that ends with no PTO left or a negative balance.") : "";
    return `<div class="date-row${cap ? " cap-date" : zero ? " zero-date" : ""}"><time datetime="${e(d.date)}">${dateLabel(d.date)}</time><strong>${e(d.label)}${helper}</strong><span>${hours(d.balance)}</span></div>`;
  }).join("");
}
function policy() {
  const s = state.settings;
  const entries = [
    ["Annual accrual",hours(s.hoursPerYear)], ["Accrual cap",s.capHours == null ? "No cap" : hours(s.capHours)],
    ["Schedule",{semimonthly:"15th and month end",monthly:`Monthly · day ${s.accrualDay}`,biweekly:`Every two weeks · from ${dateLabel(s.accrualAnchor)}`, "first-friday":"First Friday of each month (assumed)"}[s.accrualFrequency]],
    ["Workweek",`${s.workdays.map(n => ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"][n-1]).join(", ")} · ${hours(s.hoursPerDay)} / day`],
    ["Reserve",hours(s.reserveHours)],["Near-cap margin",hours(s.nearCapHours)],["Negative balance",s.allowNegative ? "Allowed with warning" : "Critical warning"],
    ["Utilization window",`${s.utilizationHorizonDays} days`],["Balance reminder",`${s.staleCheckpointDays} days`],
    ["Approval reminder",s.approvalReminderWeekdays ? `${s.approvalReminderWeekdays} weekdays away` : "Off"],
  ];
  $("rules").innerHTML = `<dl class="rule-grid">${entries.map(([key,v]) => `<div><dt>${key}</dt><dd>${e(v)}</dd></div>`).join("")}</dl>`;
  const sorted = type => collection(state,type).map((v,i) => ({v,i})).sort((a,b) => a.v.date.localeCompare(b.v.date));
  $("rates").innerHTML = sorted("rateChanges").map(({v,i}) => row(dateLabel(v.date), `${hours(v.hoursPerYear)} / year · ${v.capHours == null ? "No cap" : `${hours(v.capHours)} cap`}`, editButton("rateChanges",i,"rate change"))).join("") || empty("No scheduled rate changes.");
  const horizonYears = [];
  for (let y = +day.slice(0,4); y <= Math.min(2200,+result.through.slice(0,4)+1); y++) horizonYears.push(String(y));
  const years = [...new Set([holidayYear,...horizonYears,...s.holidays.map(h => h.date.slice(0,4)),...s.noHolidayYears.map(String)])].sort();
  $("year").innerHTML = years.map(y => `<option ${y === holidayYear ? "selected" : ""}>${e(y)}</option>`).join("");
  $("holidays").innerHTML = holidaysFor(s,+holidayYear).slice().sort((a,b) => a.date.localeCompare(b.date)).map(v => row(
    `<strong>${e(v.name || "Holiday")}</strong><span class="secondary">${dateLabel(v.date)}</span>`, v.source !== "user" ? `${v.source === "estimate" ? "Estimate" : "Template"}${help("holiday date","Estimated date, not PwC’s official calendar. Edit to match your firm holidays.")}` : "", `<button data-holiday="${e(v.date)}" aria-label="Edit ${e(v.name || "holiday")}">Edit</button>`)).join("") || empty("No holidays in this year.");
}
function route() {
  if (!state) return;
  const isPolicy = location.hash === "#policy";
  $("plan").hidden = isPolicy; $("policy").hidden = !isPolicy;
  for (const k of ["plan","policy"]) {
    const current = k === (isPolicy ? "policy" : "plan");
    if (current) $(`${k}-link`).setAttribute("aria-current","page");
    else $(`${k}-link`).removeAttribute("aria-current");
  }
  if (isPolicy) policy(); else overview();
}
function refresh() {
  day = localDate();
  result = forecast(state, { today:day });
  route();
}
installHelpers();
document.addEventListener("click", event => {
  const b = event.target.closest("button");
  if (!b) return;
  if (b.dataset.holiday) modal.open("holidays",-1,holidaysFor(state.settings,+holidayYear).find(h => h.date === b.dataset.holiday));
  if (b.dataset.add) modal.open(b.dataset.add);
  if (b.dataset.edit) modal.open(b.dataset.edit, b.hasAttribute("data-index") ? +b.dataset.index : -1);
});
$("year").onchange = e => { holidayYear = e.target.value; policy(); };
$("range").onchange = chart;
$("show-holidays").onchange = renderDates;
window.addEventListener("hashchange", route);
let chartWidth = 0;
new ResizeObserver(([entry]) => {
  if (entry.contentRect.width && chartWidth !== entry.contentRect.width) { chartWidth = entry.contentRect.width; chart(); }
}).observe($("chart"));
window.addEventListener("beforeunload", ev => { if (queue?.dirty || modal.incomplete) { ev.preventDefault(); ev.returnValue = ""; } });
window.addEventListener("pagehide", () => queue?.flush(true));
window.addEventListener("online", () => queue?.flush());
document.addEventListener("visibilitychange", () => {
  if (document.hidden) queue?.flush(true); else if (state && day !== localDate()) refresh();
});
setInterval(() => { if (state && day !== localDate()) refresh(); }, 60000);
load();
