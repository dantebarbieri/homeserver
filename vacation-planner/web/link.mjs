// Linked trips: the same trip on both plans, joined by a shared linkId. The
// browser writes the partner plan through its normal API, with the same
// revision check as any other save. Hours, notes and overrides stay separate.
import { newId } from "./engine/state.mjs";
import { choose } from "./choice.mjs";

export const SHARED_FIELDS = Object.freeze(["label", "start", "end", "status", "kind"]);
const shared = (trip) => Object.fromEntries(SHARED_FIELDS.map((key) => [key, trip[key]]));
export const sharedChanged = (before, after) => SHARED_FIELDS.some((key) => before[key] !== after[key]);
export const newLinkId = () => newId("link");

export function partnerCopy(trip) {
  return { id: newId("vacation"), linkId: trip.linkId, ...shared(trip), note: "", hoursPerDay: null, totalHours: null, dayHours: {} };
}

// Day overrides outside the new dates would no longer validate.
function moveTo(target, trip) {
  Object.assign(target, shared(trip));
  target.dayHours = Object.fromEntries(Object.entries(target.dayHours ?? {}).filter(([day]) => day >= trip.start && day <= trip.end));
}

// Each change runs against a fresh copy of the partner plan and returns
// "saved", "linked" (joined an existing trip with the same dates) or
// "missing" (the linked trip is no longer there; nothing was written).
export function partnerPlan({ api, migrate, validate, today, fetch = globalThis.fetch, attempts = 3 }) {
  async function write(change) {
    for (let attempt = 0; attempt < attempts; attempt += 1) {
      const response = await fetch(api, { cache: "no-store" });
      if (!response.ok) throw new Error(`Couldn't open the other plan (HTTP ${response.status}).`);
      const data = await response.json();
      const state = migrate(data.state, today());
      const outcome = change(state);
      if (outcome === "missing") return outcome;
      const check = validate(state);
      if (!check.ok) throw new Error(`The other plan rejected the change: ${check.errors[0].path} ${check.errors[0].message}.`);
      const put = await fetch(api, {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ baseRevision: data.revision, state }),
      });
      if (put.status === 200) return outcome;
      if (put.status !== 409) throw new Error(`Couldn't save the other plan (HTTP ${put.status}).`);
    }
    throw new Error("The other plan kept changing. Try again in a moment.");
  }
  const find = (state, linkId) => state.vacations.find((v) => v.linkId === linkId);
  return {
    add: (trip) => write((state) => {
      const linked = find(state, trip.linkId);
      if (linked) { moveTo(linked, trip); return "saved"; }
      const same = state.vacations.find((v) => !v.linkId && v.start === trip.start && v.end === trip.end);
      if (same) { same.linkId = trip.linkId; return "linked"; }
      state.vacations.push(partnerCopy(trip));
      return "saved";
    }),
    update: (trip) => write((state) => {
      const linked = find(state, trip.linkId);
      if (!linked) return "missing";
      moveTo(linked, trip);
      return "saved";
    }),
    remove: (linkId) => write((state) => {
      const index = state.vacations.findIndex((v) => v.linkId === linkId);
      if (index < 0) return "missing";
      state.vacations.splice(index, 1);
      return "saved";
    }),
    unlink: (linkId) => write((state) => {
      const linked = find(state, linkId);
      if (!linked) return "missing";
      linked.linkId = null;
      return "saved";
    }),
  };
}

// The editor's hooks. `owner` names the other plan ("Anjali's PwC plan");
// `notify(message, isError)` reports the outcome; `ask` confirms.
export function linkHooks({ partner, owner, setLinkId, notify, ask = choose }) {
  async function run(action, done) {
    try {
      const outcome = await action();
      if (outcome !== "superseded") notify(done(outcome));
    }
    catch (error) { notify(`${error.message} Your plan is saved; the trip on ${owner} wasn't changed.`, true); }
  }
  return {
    label: `Also on ${owner}`,
    owner,
    async closed(before, after, wanted) {
      if (!after) return;
      if (wanted && !after.linkId) {
        const linkId = newLinkId();
        await run(() => partner.add({ ...after, linkId }), (outcome) => {
          setLinkId(after.id, linkId);
          return outcome === "linked" ? `Linked to the matching trip on ${owner}.` : `Added to ${owner}.`;
        });
      } else if (!wanted && after.linkId) {
        const answer = await ask({ title: "Unlink this trip?", description: `Choose what happens to the trip on ${owner}.`,
          actions: [["cancel", "Keep linked"], ["unlink", "Keep separate trip"], ["remove", "Delete other trip", true]] });
        if (answer !== "remove" && answer !== "unlink") return;
        const drop = answer === "remove";
        await run(() => (drop ? partner.remove(after.linkId) : partner.unlink(after.linkId)), (outcome) => {
          setLinkId(after.id, null);
          if (outcome === "missing") return `Unlinked. It wasn't on ${owner}.`;
          return drop ? `Deleted from ${owner} too.` : `Unlinked. The trip stays on ${owner}.`;
        });
      } else if (wanted && before && sharedChanged(before, after)) {
        if (await ask({ title: "Update linked trip?", description: `Apply the shared trip changes to ${owner} too.`,
          actions: [["skip", "Only this plan"], ["update", "Update both plans"]] }) !== "update") return;
        await run(async () => {
          const outcome = await partner.update(after);
          if (outcome !== "missing") return outcome;
          const answer = await ask({ title: "Restore linked trip?", description: `This trip is no longer on ${owner}.`,
            actions: [["skip", "Keep on this plan only"], ["add", "Add it back"]] });
          if (answer !== "add") return answer === "skip" ? outcome : "superseded";
          await partner.add(after);
          return "added";
        }, (outcome) => {
          if (outcome === "missing") { setLinkId(after.id, null); return `Not on ${owner} anymore, so it's no longer linked.`; }
          return outcome === "added" ? `Added back to ${owner}.` : `Updated on ${owner} too.`;
        });
      }
    },
    async removed(trip, scope) {
      if (!trip.linkId) return;
      const drop = scope === "both";
      await run(() => (drop ? partner.remove(trip.linkId) : partner.unlink(trip.linkId)),
        (outcome) => (outcome === "missing" ? `It wasn't on ${owner}.` : drop ? `Deleted from ${owner} too.` : `It stays on ${owner}, unlinked.`));
    },
  };
}
