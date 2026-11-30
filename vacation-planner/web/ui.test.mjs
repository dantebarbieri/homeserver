import test from "node:test";
import assert from "node:assert/strict";
import { dateLabel, escape, holidayHint, hours, localDate, rangeError, tripWarnings } from "./ui.mjs";
import { scale, stepPath } from "./chart.mjs";
import { saveQueue } from "./save.mjs";

test("holiday help describes the entire cross-year run and distinguishes estimated from user dates", () => {
  const d = {names:["Winter break","New Year"],offStart:"2026-12-30",offEnd:"2027-01-03",daysOff:5,sources:["user"]};
  assert.match(holidayHint(d),/Winter break, New Year.*2026.*2027.*5 days off without PTO/);
  assert.doesNotMatch(holidayHint(d),/estimated/);
  assert.match(holidayHint({...d,sources:["template","user"]}),/estimated/);
});

test("each vacation in a joined absence shows its approval reminder", () => {
  const grouped = {kind:"long-absence",vacationId:"a",vacationIds:["a","b"]};
  const overlap = {kind:"vacation-overlap",vacationId:"b",otherVacationId:"a"};
  const warnings = [grouped,overlap,{kind:"near-cap",vacationId:null}];
  for (const id of ["a","b"]) assert.deepEqual(tripWarnings(warnings,id),[grouped,overlap]);
  assert.deepEqual(tripWarnings(warnings,"c"),[]);
});

test("inclusive vacation range accepts a leap day and rejects impossible or reversed dates", () => {
  assert.equal(rangeError("2028-02-29","2028-02-29"), "");
  assert.equal(rangeError("2028-01-01","2029-01-01"), "");
  for (const [a,b] of [["",""],["2027-02-29","2027-03-01"],["2027-10-10","2027-10-09"],["2028-01-01","2029-01-02"]]) assert.ok(rangeError(a,b));
});
test("labels preserve zero, negative and missing hours; date input uses local calendar parts", () => {
  assert.equal(hours(null), "—"); assert.equal(hours(0), "0 h"); assert.equal(hours(-2.506), `${new Intl.NumberFormat(undefined,{maximumFractionDigits:2}).format(-2.506)} h`);
  assert.equal(localDate(new Date(2028,1,29,23,59)), "2028-02-29");
  assert.match(dateLabel("2027-01-01"), /2027/);
  assert.equal(escape(`<&"'>`), "&lt;&amp;&quot;&#39;&gt;");
});
test("chart includes deficits, reserve and cap; equal balances remain horizontal until the next event", () => {
  const series = [{balance:-2,cap:null},{balance:-2,cap:70},{balance:10,cap:null},{balance:10,cap:60}];
  const s = scale(series,90,480);
  assert.ok(s.min <= -2 && s.max >= 90);
  assert.equal(s.x(0), s.left); assert.equal(s.x(3), s.right);
  const p = stepPath(series,"balance",s);
  assert.equal(p,`M${s.left.toFixed(2)},${s.y(-2).toFixed(2)}H${s.x(2).toFixed(2)}V${s.y(10).toFixed(2)}H${s.right.toFixed(2)}`);
  assert.equal(stepPath(series,"cap",s).match(/M/g).length,2);
  assert.doesNotMatch(stepPath([{balance:0}],"balance",scale([{balance:0}],0,320)),/NaN|Infinity/);
});

function harness(put) {
  let scheduled, conflict;
  const calls = [], statuses = [];
  const q = saveQueue({ revision:2, put:(...args) => { calls.push(args); return put(...args); },
    status:s => statuses.push(s), conflict:data => {conflict = data;},
    later:(fn,delay) => scheduled = {fn,delay}, cancel:() => {scheduled = null;},
  });
  return {q, calls, statuses, run:() => scheduled.fn(), get delay() {return scheduled?.delay;}, get conflict() {return conflict;}};
}
test("debounces and serializes updates; edits during a PUT are sent against its new revision",async () => {
  let reply;
  const h = harness(() => new Promise(resolve => {reply = resolve;}));
  h.q.edit({n:1}); h.q.edit({n:2});
  const a = h.run(); h.q.edit({n:3}); await h.q.flush();
  assert.equal(h.calls.length,1); assert.deepEqual(h.calls[0].slice(0,2),[2,{n:2}]);
  reply({code:200,data:{revision:3}}); await a;
  assert.ok(h.q.dirty); const b = h.run();
  assert.deepEqual(h.calls[1].slice(0,2),[3,{n:3}]);
  reply({code:200,data:{revision:4}}); await b; assert.equal(h.q.dirty,false);
});
test("network failure retains edits for retry; unrelated concurrent save replaces the stale plan",async () => {
  const remote = {revision:3,state:{n:40}};
  let count = 0;
  const h = harness(() => {
    if (!count++) throw Error("offline");
    if (count === 2) return {code:409,data:remote};
    return {code:200,data:{revision:4}};
  });
  h.q.edit({n:2}); await h.run();
  assert.ok(h.q.dirty); assert.equal(h.delay,1000); assert.equal(h.statuses.at(-1),"error");
  await h.run(); assert.equal(h.q.dirty,false); assert.deepEqual(h.conflict,remote);
  h.q.edit({n:41}); await h.q.flush(true); assert.deepEqual(h.calls.at(-1),[3,{n:41},true]);
});
test("a size rejection stays unsaved without retrying until the user edits again",async () => {
  const h = harness((revision,state) => state.n > 1 ? {code:413} : {code:200,data:{revision:revision+1}});
  h.q.edit({n:3}); await h.run();
  assert.equal(h.q.dirty,true); assert.equal(h.statuses.at(-1),"too-large");
  assert.equal(h.delay,undefined); await h.q.flush(true); assert.equal(h.calls.length,1);
  h.q.edit({n:1}); await h.run(); assert.equal(h.q.dirty,false);
});
test("a size rejection for an older in-flight edit does not block a newer one",async () => {
  let reply;
  const h = harness(() => new Promise(resolve => {reply = resolve;}));
  h.q.edit({n:3}); const sent = h.run(); h.q.edit({n:1}); await h.run();
  reply({code:413}); await sent; const latest = h.run();
  assert.deepEqual(h.calls.at(-1).slice(0,2),[2,{n:1}]);
  reply({code:200,data:{revision:3}}); await latest; assert.equal(h.q.dirty,false);
});
test("if a successful PUT's response was lost, retry preserves subsequent local edits",async () => {
  let n = 0;
  const h = harness(() => {
    if (!n++) throw Error("response lost");
    if (n === 2) return {code:409,data:{revision:3,state:{b:2,a:1}}};
    return {code:200,data:{revision:4}};
  });
  h.q.edit({a:1,b:2}); await h.run(); h.q.edit({a:3,b:2}); await h.run();
  assert.ok(h.q.dirty); await h.run(); assert.equal(h.conflict,undefined);
  assert.deepEqual(h.calls.at(-1).slice(0,2),[3,{a:3,b:2}]); assert.equal(h.q.dirty,false);
});
