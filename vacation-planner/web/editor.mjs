import { FREQUENCIES, VACATION_STATUSES, newId, vacationDays, validate } from "./engine/index.mjs";
import { writeHoliday } from "./calendar.mjs";
import { choose } from "./choice.mjs";
import { escape as e, help, hours, rangeError, title, tripWarnings } from "./ui.mjs";

const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const $ = id => document.getElementById(id);

// Form controls shared by both plans. Each takes the value being edited.
export function fieldKit(value) {
  const field = (key, label, input, hint = "") => `<div class="field"><label for="f-${key}">${label}</label>${hint ? help(label, hint) : ""}
    ${input.replace("NAME", `id="f-${key}" name="${key}"`)}</div>`;
  const num = (key, label, attrs = 'min="0" max="10000" required', hint = "") =>
    field(key, label, `<input NAME type="number" step="any" ${attrs} value="${e(value[key])}">`, hint);
  const text = (key, label) => field(key, label, `<input NAME maxlength="200" value="${e(value[key])}">`);
  const date = (key, label, hint) => field(key, label, `<input NAME type="date" min="1900-01-01" max="2200-12-31" required value="${e(value[key])}">`, hint);
  const pick = (key, label, values, labels = {}, hint = "") => field(key, label, `<select NAME>${values.map(v =>
    `<option value="${v}" ${value[key] === v ? "selected" : ""}>${labels[v] ?? title(v)}</option>`).join("")}</select>`, hint);
  const workweek = () => `<fieldset><legend>Workdays</legend><div class="checks">${weekdays.map((name, i) => `<label><input type="checkbox" name="workdays" value="${i + 1}" ${value.workdays.includes(i+1) ? "checked" : ""}>${name}</label>`).join("")}</div></fieldset>`;
  return { field, num, text, date, pick, workweek };
}

export const pwcForms = {
  unit: "PTO",
  names: { checkpoints: "balance", vacations: "vacation", settings: "policy settings", holidays: "holiday", rateChanges: "rate change" },
  collection: (state, type) => ["holidays", "rateChanges"].includes(type) ? state.settings[type] : state[type],
  validate,
  preview: (v, state) => vacationDays(v, state.settings),
  writeHoliday,
  initial(type, today) {
    if (type === "holidays") return { date: "", name: "", source: "user" };
    const id = newId(type);
    if (type === "vacations") return { id, label: "", start: "", end: "", note: "", status: "tentative", kind: "vacation", dayHours: {}, hoursPerDay: null, totalHours: null, linkId: null };
    if (type === "rateChanges") return { id, date: "", hoursPerYear: null, capHours: null };
    return { id, date: today, hours: null, note: "" };
  },
  fields(type, value) {
    const { num, text, date, pick, workweek } = fieldKit(value);
    const cap = () => num("capHours", "Accrual cap (h)", 'min="0" max="10000" placeholder="No cap"', "176 h is reported, not confirmed. Leave blank for no cap.");
    if (type === "vacations") return text("label", "Vacation name") + pick("status", "Status", VACATION_STATUSES)
      + date("start", "Start date") + date("end", "End date")
      + num("totalHours", "Total override (h)", 'min="0" max="10000" placeholder="Automatic"', "Optional. Replaces the calculated hours for this entire vacation.")
      + num("hoursPerDay", "Hours per workday", 'min="0" max="24" placeholder="Policy default"', "Use fewer hours for partial days. A total override takes precedence.")
      + text("note", "Note");
    if (type === "holidays") return date("date", "Date") + text("name", "Holiday name");
    if (type === "rateChanges") return date("date", "Effective date") + num("hoursPerYear", "Annual accrual (h)") + cap();
    if (type === "checkpoints") return date("date", "As of date", "Use the statement’s end date. The latest dated entry anchors the forecast.")
      + num("hours", "Balance (h)", 'required min="-10000" max="10000"', "Enter the total on your statement. Don’t add hours that are already included.") + text("note", "Note");
    return num("hoursPerYear", "Annual accrual (h)", undefined, "PwC publishes 15–22 workdays per year. Use the rate on your statement.") + cap()
      + pick("accrualFrequency", "Accrual schedule", FREQUENCIES, { semimonthly:"Twice monthly", biweekly:"Every two weeks", "first-friday":"First Friday of each month" }, "Posting dates are unconfirmed. First Friday is a planning assumption, not a verified PwC credit date. Check your statement.")
      + num("accrualDay", "Day of month", 'min="1" max="31" required', "31 uses the last day of shorter months.")
      + date("accrualAnchor", "Known pay date") + num("hoursPerDay", "Hours per workday", 'min="0" max="24" required')
      + workweek()
      + num("reserveHours", "Reserve (h)", undefined, "Warn when a vacation leaves less than this. Zero turns it off.")
      + num("nearCapHours", "Near-cap margin (h)")
      + num("utilizationHorizonDays", "Utilization window (days)", 'min="30" max="1100" required')
      + num("staleCheckpointDays", "Balance reminder (days)", 'min="1" max="1100" required')
      + num("approvalReminderWeekdays", "Approval reminder (weekdays)", 'min="0" max="260" required', "Remind after this many weekdays away, including holidays. Three weeks has needed partner approval before; this is not a published rule. Zero turns it off.")
      + `<div class="field wide"><label><input name="allowNegative" type="checkbox" ${value.allowNegative ? "checked" : ""}> Allow negative balances</label>${help("negative balances", "Borrowing policy is unverified. When enabled, a negative balance still shows a warning.")}</div>`;
  },
  conditional(type, form) {
    if (type !== "settings") return;
    for (const [k, f] of [["accrualDay","monthly"],["accrualAnchor","biweekly"]]) {
      const el = form.elements[k];
      el.disabled = form.elements.accrualFrequency.value !== f;
      el.closest(".field").hidden = el.disabled;
    }
  },
};
export const collection = pwcForms.collection;

// `link` (optional) shares trips with the other plan on completion or deletion.
export function editor({ getState, getForecast, today, change, forms = pwcForms, link = null }) {
  const dialog = $("editor"), form = $("form");
  const { names, collection } = forms;
  const ui = new Set(["workdays", "linked"]);
  let type, index, original, opened, opener, incomplete = false;
  function close(linked = false) {
    incomplete = false;
    const pending = linked && link && type === "vacations" ? { id: original.id, before: opened, wanted: form.elements.linked.checked } : null;
    if (dialog.open) dialog.close();
    if (opener && !opener.isConnected) {
      const { edit, add, holiday, index: row } = opener.dataset;
      const replacement = [...document.querySelectorAll("button[data-edit],button[data-add],button[data-holiday]")]
        .find(b => edit ? b.dataset.edit === edit && b.dataset.index === row : holiday ? b.dataset.holiday === holiday : b.dataset.add === add);
      (replacement ?? document.querySelector(`button[data-add="${type}"]`))?.focus();
    }
    if (pending) link.closed(pending.before, collection(getState(), type).find(v => v.id === pending.id) ?? null, pending.wanted);
  }
  const conditional = () => forms.conditional?.(type, form);
  function open(t, i = -1, holiday = null) {
    type = t; index = i; incomplete = false; opener = document.activeElement;
    original = holiday ?? (type === "settings" ? getState().settings : i < 0 ? forms.initial(t, today()) : collection(getState(), t)[i]);
    opened = type === "vacations" && i >= 0 ? structuredClone(original) : null;
    $("edit-title").textContent = `${holiday || i >= 0 || type === "settings" ? "Edit" : type === "checkpoints" ? "Record" : "Add"} ${names[t]}`;
    $("fields").innerHTML = forms.fields(t, original) + (link && type === "vacations"
      ? `<div class="field wide"><label><input name="linked" type="checkbox" ${original.linkId ? "checked" : ""}> ${e(link.label)}</label>${help("linked trips", "Done adds or updates the same trip there. Hours, notes and overrides stay separate.")}</div>` : "");
    $("form-error").textContent = ""; $("preview").textContent = "";
    $("discard").hidden = true; $("remove").hidden = !holiday && (index < 0 || type === "settings");
    conditional();
    if (type === "vacations" && i >= 0) preview(original);
    dialog.showModal();
  }
  function preview(v) {
    const p = forms.preview(v, getState());
    const box = $("preview");
    box.textContent = `${hours(p.hours)} ${forms.unit} · ${p.workdays} workday${p.workdays === 1 ? "" : "s"}`;
    const estimates = p.days.filter(d => d.holidayEstimated);
    if (estimates.length) box.append(` · ${estimates.length} estimated holiday${estimates.length === 1 ? "" : "s"}`);
    for (const w of tripWarnings(getForecast().warnings, v.id)) {
      const notice = document.createElement("div");
      notice.className = `notice ${w.severity}`;
      notice.textContent = w.message;
      box.append(notice);
    }
  }
  function invalid(message) {
    incomplete = true;
    $("discard").hidden = false;
    $("form-error").textContent = `${message} Incomplete changes aren’t saved.`;
    $("preview").textContent = "";
    return false;
  }
  function apply(next) {
    try { change(next); return true; }
    catch (error) {
      if (!(error instanceof RangeError)) throw error;
      return invalid(`Cannot forecast this plan: ${error.message}.`);
    }
  }
  function update() {
    conditional();
    const v = { ...original };
    for (const el of form.elements) {
      if (!el.name || el.disabled || ui.has(el.name)) continue;
      if (!el.validity.valid) return invalid(`${el.labels[0]?.textContent ?? el.name}: ${el.validationMessage}`);
      v[el.name] = el.type === "number" ? el.value === "" ? null : el.valueAsNumber : el.type === "checkbox" ? el.checked : el.value;
    }
    if (type === "settings") v.workdays = [...form.querySelectorAll('[name="workdays"]:checked')].map(el => +el.value);
    if (type === "vacations") {
      const err = rangeError(v.start, v.end);
      if (err) return invalid(err);
    }
    if (type === "holidays") {
      if (original.date === v.date && original.name === v.name) {
        $("form-error").textContent = ""; $("discard").hidden = true; incomplete = false; return true;
      }
      v.source = "user";
    }
    const next = structuredClone(getState());
    if (type === "settings") next.settings = v;
    else if (type === "holidays") {
      try { forms.writeHoliday(next.settings,original.date,v); }
      catch (err) { if (err instanceof RangeError) return invalid(err.message); throw err; }
    } else {
      const list = collection(next, type);
      list[index < 0 ? list.length : index] = v;
    }
    const check = forms.validate(next);
    if (!check.ok) return invalid(`${check.errors[0].path.split(".").at(-1)}: ${check.errors[0].message}.`);
    if ((type !== "settings" && index < 0) || JSON.stringify(v) !== JSON.stringify(original)) {
      if (!apply(next)) return false;
      if (type !== "settings" && index < 0) index = collection(next, type).length - 1;
      original = v;
    }
    if (type === "vacations") preview(v);
    $("remove").hidden = type === "settings"; $("discard").hidden = true;
    $("form-error").textContent = ""; incomplete = false;
    return true;
  }
  form.addEventListener("input", update);
  async function dismiss() {
    if (!incomplete) close(true);
    else if (await choose({ title: "Discard incomplete edit?", description: "Previously autosaved changes will remain.",
      actions: [["keep", "Keep editing"], ["discard", "Discard incomplete edit", true]] }) === "discard" && dialog.open) close();
  }
  $("dismiss-editor").onclick = dismiss;
  form.addEventListener("submit", ev => {
    ev.preventDefault();
    if (update()) close(true);
    else form.querySelector(":invalid")?.focus();
  });
  dialog.addEventListener("cancel", ev => {
    ev.preventDefault();
    // Browsers stop blocking repeated Escape presses; then the editor closes regardless.
    if (ev.cancelable) dismiss();
    else close(!incomplete);
  });
  $("discard").onclick = () => close();
  $("remove").onclick = async () => {
    if (index < 0 && !(type === "holidays" && original.date)) return;
    const linked = type === "vacations" && original.linkId && link;
    const scope = await choose({ title: `Delete this ${names[type]}?`,
      description: linked ? `This trip is also on ${link.owner}.` : "This removes the entry from this plan.",
      actions: linked ? [["cancel", "Cancel"], ["local", "Delete from this plan", true], ["both", "Delete from both plans", true]]
        : [["cancel", "Cancel"], ["local", `Delete ${names[type]}`, true]] });
    if (!["local", "both"].includes(scope) || !dialog.open) return;
    const next = structuredClone(getState());
    const removed = type === "vacations" ? collection(next, type)[index] : null;
    if (type === "holidays") forms.writeHoliday(next.settings,original.date,null);
    else collection(next, type).splice(index, 1);
    if (!apply(next)) return;
    close();
    if (removed && link) link.removed(removed, scope);
  };
  return { open, close: () => {
    for (const choice of document.querySelectorAll("dialog.choice[open]")) choice.close("superseded");
    close();
  }, get incomplete() { return incomplete; } };
}
