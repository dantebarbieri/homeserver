const fingerprint = state => JSON.stringify(state, (_, v) => v && typeof v === "object" && !Array.isArray(v)
  ? Object.fromEntries(Object.keys(v).sort().map(k => [k, v[k]])) : v);

// Only one writer at a time; a successful response acknowledges its own snapshot,
// never a newer edit that arrived while the request was in flight.
export function saveQueue({ revision, put, status, conflict, later = setTimeout, cancel = clearTimeout }) {
  let pending = null, tooLarge = null, busy = false, timer, failures = 0, unconfirmed = [];
  const schedule = delay => { cancel(timer); timer = later(() => flush(), delay); };
  async function flush(keepalive = false) {
    cancel(timer);
    if (busy || !pending || pending === tooLarge) return;
    const sent = pending;
    busy = true;
    status("saving");
    try {
      const { code, data } = await put(revision, sent, keepalive);
      if (code === 413) {
        if (pending === sent) {
          tooLarge = sent;
          status("too-large");
        } else schedule(0);
        return;
      }
      if (code === 409) {
        // A dropped response can hide a successful PUT. Don't discard newer
        // local edits if the server is confirming our own previous snapshot.
        const remote = unconfirmed.length ? fingerprint(data.state) : null;
        if (data.revision === revision + 1 && unconfirmed.includes(remote)) {
          revision = data.revision;
          if (fingerprint(pending) === remote) pending = null;
          unconfirmed = []; failures = 0;
          status(pending ? "pending" : "saved");
          if (pending) schedule(0);
          return;
        }
        conflict(data);
        revision = data.revision;
        pending = null;
        failures = 0; unconfirmed = [];
        status("conflict");
        return;
      }
      if (code !== 200 || data?.revision !== revision + 1) throw new Error(`Save not confirmed (HTTP ${code}).`);
      revision = data.revision;
      failures = 0; unconfirmed = [];
      if (sent === pending) pending = null;
      status(pending ? "pending" : "saved");
      if (pending) schedule(0);
    } catch (error) {
      const snapshot = fingerprint(sent);
      if (!unconfirmed.includes(snapshot)) unconfirmed.push(snapshot);
      status("error", error.message);
      schedule(Math.min(30000, 1000 * 2 ** Math.min(failures++, 5)));
    } finally { busy = false; }
  }
  return {
    edit(state) { tooLarge = null; pending = structuredClone(state); status("pending"); schedule(850); },
    flush, get dirty() { return pending !== null; },
  };
}
