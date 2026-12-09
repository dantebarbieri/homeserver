"use strict";

// Textures and the End portal are drawn here from our own palettes; no game assets are used.
(() => {
  try {
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let seed = 1;
    const random = () => (seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296;
    const pick = (list) => list[Math.floor(random() * list.length)];
    const root = document.documentElement.style;

    function texture(size, paint) {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = size;
      const ctx = canvas.getContext("2d");
      for (let y = 0; y < size; y++) {
        for (let x = 0; x < size; x++) {
          const colour = paint(x, y);
          if (colour) { ctx.fillStyle = colour; ctx.fillRect(x, y, 1, 1); }
        }
      }
      return canvas;
    }

    seed = 7;
    const frame = texture(16, (x, y) => {
      const edge = Math.min(x, y, 15 - x, 15 - y);
      if (edge <= 1) return pick(["#dedc9f", "#d3d192", "#e9e8b9", "#c4c084", "#d9d79a"]);
      if (edge === 2) return "#2a4a3e";
      if (x >= 4 && x <= 11 && y >= 4 && y <= 11) {
        return x === 4 || x === 11 || y === 4 || y === 11 ? "#1f3b33" : "#122520";
      }
      return pick(["#3d6b58", "#467a63", "#335c4c", "#58907a", "#3d6b58"]);
    });
    root.setProperty("--frame-tex", `url(${frame.toDataURL()})`);
    document.documentElement.classList.add("textured");

    // A stand-in eye of ender for servers that don't publish an icon.
    seed = 5;
    const eye = texture(16, (x, y) => {
      const d = Math.hypot(x - 7.5, y - 7.5);
      if (d > 7) return null;
      if (d > 6) return "#0b2a22";
      if (Math.abs(x - 7.5) < 1.6 && Math.abs(y - 7.5) < 3.2) return "#08140f";
      if (Math.abs(x - 7.5) < 2.6 && Math.abs(y - 7.5) < 4.2) return "#1d5e4a";
      if (x + y < 9 && d > 4) return pick(["#9ff5c8", "#7fe0b0"]);
      return pick(["#2f8f6a", "#36a07a", "#2a7d5d", "#3cae86"]);
    }).toDataURL();
    for (const logo of document.querySelectorAll("img.logo")) {
      const swap = () => { logo.src = eye; logo.classList.add("generic"); };
      if (logo.complete && !logo.naturalWidth) swap();
      else logo.addEventListener("error", swap, { once: true });
    }

    // Nether portal: two counter-rotating vortices that spin in place. The frames are stacked in one
    // strip (each four tiles tall, so a button never shows two frames) and stepped through by CSS.
    seed = 11;
    const shades = ["#3b0a7a", "#4f13a0", "#6420c4", "#7b33e0", "#9450f5", "#b06bff"];
    const grain = Array.from({ length: 256 }, () => random() * 0.8);
    const FRAMES = 32, STACK = 4;
    const swirl = (f) => (x, y) => {
      const phase = (f / FRAMES) * Math.PI * 2;
      let v = 0;
      for (const [cx, cy, spin] of [[7.5, 7.5, 1], [15.5, 15.5, -1]]) {
        let dx = x - cx, dy = y - cy;
        dx -= 16 * Math.round(dx / 16);
        dy -= 16 * Math.round(dy / 16);
        const r = Math.hypot(dx, dy);
        v += Math.sin(2 * spin * Math.atan2(dy, dx) + r * 0.75 - phase) / (1 + r * 0.12);
      }
      v += grain[y * 16 + x];
      return shades[Math.max(0, Math.min(shades.length - 1, Math.floor((v + 1.4) * 1.6)))];
    };
    const strip = document.createElement("canvas");
    strip.width = 16;
    strip.height = 16 * STACK * FRAMES;
    const sctx = strip.getContext("2d");
    for (let f = 0; f < FRAMES; f++) {
      const tile = texture(16, swirl(f));
      for (let s = 0; s < STACK; s++) sctx.drawImage(tile, 0, (f * STACK + s) * 16);
    }
    root.setProperty("--nether-tex", `url(${texture(16, swirl(0)).toDataURL()})`);
    root.setProperty("--nether-anim", `url(${strip.toDataURL()})`);

    function layers(count, specks, colours) {
      const result = [];
      for (let i = 0; i < count; i++) {
        const tile = document.createElement("canvas");
        tile.width = tile.height = 64;
        const ctx = tile.getContext("2d");
        for (let n = 0; n < specks; n++) {
          ctx.globalAlpha = 0.4 + random() * 0.6;
          ctx.fillStyle = pick(colours);
          ctx.fillRect(Math.floor(random() * 64), Math.floor(random() * 64), random() < 0.2 ? 2 : 1, 1);
        }
        const angle = random() * Math.PI * 2;
        const speed = 1.5 + random() * 5;
        result.push({ tile, dx: Math.cos(angle) * speed, dy: Math.sin(angle) * speed,
          scale: 0.7 + random() * 0.8, alpha: 0.35 + random() * 0.55 });
      }
      return result;
    }

    const colours = ["#11524f", "#1f8a7e", "#3cc8ae", "#9ff5e0", "#2a6f94", "#1f8a7e", "#4a2f7a"];
    const portals = [];

    function portal(canvas, { base, texel, count, specks }) {
      const ctx = canvas.getContext("2d");
      const set = layers(count, specks, colours);
      const patterns = set.map((layer) => ctx.createPattern(layer.tile, "repeat"));
      const item = { canvas, ctx, base, texel: texel(canvas), set, patterns };
      const resize = () => {
        canvas.width = Math.max(1, Math.round(canvas.clientWidth));
        canvas.height = Math.max(1, Math.round(canvas.clientHeight));
        item.texel = texel(canvas);
        draw(item, performance.now());
      };
      new ResizeObserver(resize).observe(canvas);
      portals.push(item);
    }

    function draw(item, now) {
      const { canvas, ctx, set, patterns, texel } = item;
      const t = now / 1000;
      ctx.imageSmoothingEnabled = false;
      ctx.globalCompositeOperation = "source-over";
      ctx.globalAlpha = 1;
      ctx.fillStyle = item.base;
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.globalCompositeOperation = "lighter";
      set.forEach((layer, i) => {
        const s = texel * layer.scale;
        const period = 64 * s;
        const x = ((layer.dx * t * s) % period + period) % period;
        const y = ((layer.dy * t * s) % period + period) % period;
        patterns[i].setTransform(new DOMMatrix([s, 0, 0, s, x, y]));
        ctx.globalAlpha = layer.alpha;
        ctx.fillStyle = patterns[i];
        ctx.fillRect(0, 0, canvas.width, canvas.height);
      });
    }

    seed = 23;
    const backdrop = document.querySelector("canvas.end-portal");
    if (backdrop) portal(backdrop, { base: "#020607", texel: () => 3, count: 7, specks: 7 });
    const core = document.querySelector("canvas.portal-core");
    if (core) portal(core, { base: "#051512", texel: (c) => Math.max(2, c.clientWidth / 48), count: 10, specks: 34 });

    if (!reduced && portals.length) {
      let last = 0;
      const tick = (now) => {
        if (now - last >= 33 && !document.hidden) {
          last = now;
          for (const item of portals) draw(item, now);
        }
        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    }
  } catch (error) {
    console.warn("Portal effects are off:", error);
  }
})();

(() => {
  const data = JSON.parse(document.getElementById("portal-data").textContent);
  const $ = (id) => document.getElementById(id);

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value === false || value == null) continue;
      if (key === "text") node.textContent = value;
      else if (key === "class") node.className = value;
      else node.setAttribute(key, value === true ? "" : value);
    }
    for (const child of children) if (child) node.append(child);
    return node;
  }

  async function copy(text, button) {
    try {
      await navigator.clipboard.writeText(text);
      const label = button.textContent;
      button.textContent = "Copied";
      setTimeout(() => { button.textContent = label; }, 1500);
    } catch {
      window.prompt("Copy this:", text);
    }
  }

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-copy]");
    if (button) copy(button.dataset.copy, button);
  });

  for (const logo of document.querySelectorAll("img.logo:not(.generic)")) {
    const hide = () => { if (!logo.classList.contains("generic")) logo.hidden = true; };
    if (logo.complete && !logo.naturalWidth && !logo.src.startsWith("data:")) hide();
    else logo.addEventListener("error", hide);
  }

  const LABELS = { online: "Online", starting: "Starting", unreachable: "Unreachable", offline: "Offline" };
  const DETAILS = { starting: "Starting up…", unreachable: "Running, but not answering", offline: "Offline" };
  const countText = (s) => s.online ? `${s.players.online} / ${s.players.max} players` : DETAILS[s.state];

  function setBadge(badge, state) {
    badge.className = "badge " + state;
    badge.textContent = LABELS[state];
  }

  async function status(id) {
    const response = await fetch(`/api/${id}/status`, { cache: "no-store" });
    if (!response.ok) throw new Error(`status ${response.status}`);
    return response.json();
  }

  function every(seconds, task) {
    setInterval(() => { if (!document.hidden) task().catch(() => {}); }, seconds * 1000);
  }

  if (data.page === "index") {
    const pairs = (id) => document.querySelectorAll(`[data-eye="${id}"], [data-server="${id}"]`);
    const ring = document.querySelector(".ring");
    const core = document.querySelector(".core-link");
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let current = null, leaving = 0;

    // The hovered server's eye flies into the portal and the centre becomes its door.
    function enter(id) {
      clearTimeout(leaving);
      if (!core || id === current) return;
      const eye = document.querySelector(`[data-eye="${id}"]`);
      if (!eye) return;
      for (const other of document.querySelectorAll(".frame.eye.away")) other.classList.remove("away");
      current = id;
      const from = eye.querySelector(".eye-icon");
      const icon = core.querySelector(".core-icon");
      icon.src = from.src;
      icon.classList.toggle("generic", from.classList.contains("generic"));
      core.querySelector(".core-name").textContent = eye.querySelector(".tooltip strong").textContent;
      core.href = eye.href;
      core.setAttribute("aria-label", `Enter ${eye.querySelector(".tooltip strong").textContent}`);
      core.removeAttribute("aria-hidden");
      core.tabIndex = 0;
      core.classList.toggle("down", eye.classList.contains("down"));
      core.classList.add("open");
      eye.classList.add("away");
      if (still || !icon.animate) return;
      const a = from.getBoundingClientRect(), b = icon.getBoundingClientRect();
      if (!b.width) return;
      icon.animate([
        { transform: `translate(${a.left - b.left}px, ${a.top - b.top}px) scale(${a.width / b.width})`,
          transformOrigin: "0 0", opacity: 0.6 },
        { transform: "none", transformOrigin: "0 0", opacity: 1 },
      ], { duration: 380, easing: "cubic-bezier(0.2, 0.8, 0.3, 1)" });
    }

    function leave() {
      clearTimeout(leaving);
      leaving = setTimeout(() => {
        if (!core || ring.matches(":hover") || ring.contains(document.activeElement)) return;
        current = null;
        core.classList.remove("open");
        core.setAttribute("aria-hidden", "true");
        core.tabIndex = -1;
        for (const other of document.querySelectorAll(".frame.eye.away")) other.classList.remove("away");
      }, 500);
    }

    for (const node of document.querySelectorAll("[data-eye], [data-server]")) {
      const id = node.dataset.eye || node.dataset.server;
      const light = (on) => () => {
        for (const other of pairs(id)) other.classList.toggle("lit", on && other !== node);
        if (on) enter(id); else leave();
      };
      node.addEventListener("mouseenter", light(true));
      node.addEventListener("mouseleave", light(false));
      node.addEventListener("focus", light(true));
      node.addEventListener("blur", light(false));
    }
    if (ring) {
      ring.addEventListener("mouseleave", leave);
      ring.addEventListener("focusout", leave);
    }

    // Signal bars as in the game's server list: your round trip to the host the servers run on,
    // using the game's thresholds. The servers share this machine, so the portal stands in for them.
    const bars = (ms) => ms < 150 ? 5 : ms < 300 ? 4 : ms < 600 ? 3 : ms < 1000 ? 2 : 1;
    let latency = null;
    async function measure() {
      let best = Infinity;
      for (let i = 0; i < 3; i++) {
        const start = performance.now();
        const response = await fetch("/healthz", { cache: "no-store" });
        await response.arrayBuffer();
        best = Math.min(best, performance.now() - start);
      }
      latency = Math.round(best);
    }
    const STATES = Object.keys(LABELS);
    const stateOf = (ping) => STATES.find((s) => ping.classList.contains(s)) || "offline";
    const TIPS = { ...DETAILS, offline: "Can't connect to server" };
    function showPing(ping, state) {
      ping.classList.remove("measuring", ...STATES, "bars-1", "bars-2", "bars-3", "bars-4", "bars-5");
      ping.classList.add(state);
      let label = DETAILS[state];
      let tip = TIPS[state];
      if (state === "online" && latency == null) {
        ping.classList.add("measuring");
        label = "Online, pinging…";
        tip = "Pinging…";
      } else if (state === "online") {
        ping.classList.add(`bars-${bars(latency)}`);
        label = `Online, ${latency} ms from you`;
        tip = `${latency} ms`;
      }
      ping.setAttribute("aria-label", label);
      const tooltip = ping.querySelector(".tooltip");
      if (tooltip) {
        tooltip.querySelector("strong").textContent = LABELS[state];
        tooltip.querySelector(".eye-count").textContent = tip;
      }
    }
    const pings = () => document.querySelectorAll("[data-server] .ping");
    for (const ping of pings()) showPing(ping, stateOf(ping));
    const ping = () => measure()
      .then(() => { for (const p of pings()) showPing(p, stateOf(p)); });
    ping().catch(() => {});

    every(60, async () => {
      await measure().catch(() => {});
      for (const row of document.querySelectorAll("[data-server]")) {
        const s = await status(row.dataset.server);
        row.querySelector(".count").textContent = s.online ? `${s.players.online}/${s.players.max}` : LABELS[s.state];
        showPing(row.querySelector(".ping"), s.state);
        const eye = document.querySelector(`[data-eye="${row.dataset.server}"]`);
        if (eye) {
          eye.classList.toggle("down", !s.online);
          eye.querySelector(".eye-count").textContent = countText(s);
        }
      }
    });
    return;
  }

  const id = data.server;

  every(30, async () => {
    const s = await status(id);
    setBadge($("badge"), s.state);
    $("player-count").textContent = countText(s);
    if (s.version) $("version").textContent = `Minecraft ${s.version}`;
    if (s.online) $("motd").innerHTML = s.motd_html; // escaped by the server
    const list = $("player-list");
    list.replaceChildren(...(s.players.list.length
      ? s.players.list.map((name) => el("li", {},
          el("img", { src: `https://mc-heads.net/avatar/${encodeURIComponent(name)}/32`, alt: "", width: 32, height: 32 }),
          el("span", { text: name })))
      : [el("li", { class: "muted", text: s.online ? "Nobody is online." : "—" })]));
    if (s.plugins.length) {
      $("plugins").hidden = false;
      $("software").textContent = s.software || "";
      $("plugin-list").replaceChildren(...s.plugins.map((p) => el("li", { text: p })));
    }
  });

  const form = $("pack-form");
  if (!form) return;

  const selected = new Set();
  let shaders = [];  // in the order they were ticked; the first starts switched on
  let options = null;
  let hovered = null;
  const inputs = new Map();
  const shaderInputs = new Map();
  const list = (names) => names.length < 2 ? names.join("")
    : names.slice(0, -1).join(", ") + " and " + names[names.length - 1];

  function update() {
    const query = [];
    if (selected.size) query.push("addons=" + [...selected].sort().join(","));
    if (shaders.length) query.push("shaders=" + shaders.join(","));
    const path = `/${id}/pack.mrpack` + (query.length ? "?" + query.join("&") : "");
    $("download").href = path;
    $("import-url").textContent = location.origin + path;
    for (const [addon, input] of inputs) {
      if (!input.disabled) input.checked = selected.has(addon);
    }
    for (const [shader, input] of shaderInputs) {
      input.checked = shaders.includes(shader);
      input.closest(".addon").classList.toggle("starts", shaders[0] === shader);
    }
    const addons = Object.fromEntries((options ? options.addons : []).map((a) => [a.id, a]));
    const shaderInfo = Object.fromEntries((options ? options.shaders : []).map((s) => [s.id, s]));
    const heavy = [...selected].filter((a) => addons[a] && addons[a].heavy).map((a) => addons[a].name)
      .concat(shaders.map((s) => shaderInfo[s].name));
    const memory = data.memory || {};
    const more = (memory.heavy || 0) > (memory.base || 0);
    $("memory-gb").textContent = `${heavy.length && more ? memory.heavy : memory.base} GB`;
    $("memory-why").textContent = heavy.length && more ? " for " + list(heavy) : "";
    let note = memory.note || "";
    if (!note && more && options) {
      const needy = options.addons.filter((a) => a.heavy && a.available && !a.included).map((a) => a.name);
      if (options.shaders.some((s) => s.available)) needy.push("shaders");
      if (needy.length) note = `${list(needy)} need ${memory.heavy} GB.`;
    }
    $("memory-note").textContent = heavy.length ? "" : note;
    const dh = addons.distanthorizons;
    $("dh-tip").hidden = !(selected.has("distanthorizons") || (dh && dh.included));
    const extras = selected.size + shaders.length;
    $("pack-summary").textContent = !extras ? "Just the server"
      : [selected.size && `${selected.size} add-on${selected.size > 1 ? "s" : ""}`,
         shaders.length && `${shaders.length} shader${shaders.length > 1 ? "s" : ""}`].filter(Boolean).join(" and ");
    showPreview();
  }

  function showPreview() {
    const figure = $("shader-preview");
    if (!figure || !options) return;
    const byId = Object.fromEntries(options.shaders.map((s) => [s.id, s]));
    const ids = [hovered, shaders[shaders.length - 1], ...options.shaders.map((s) => s.id)];
    const shader = ids.map((s) => byId[s]).find((s) => s && s.preview);
    figure.hidden = !shader;
    if (!shader) return;
    const img = figure.querySelector("img");
    if (img.getAttribute("src") !== shader.preview.url) img.src = shader.preview.url;
    figure.querySelector("figcaption").textContent =
      shader.name + (shader.preview.title ? `: ${shader.preview.title}` : "");
  }

  function addonRow(addon, kind) {
    const unavailable = !addon.available;
    const input = el("input", {
      type: "checkbox",
      name: kind,
      value: addon.id,
      disabled: unavailable || addon.included,
      checked: addon.included,
    });
    let note = addon.summary;
    if (addon.included) note = "Already in the pack.";
    else if (unavailable) note = `No build for ${kind === "shader" ? "Iris" : options.loader || "this"} ${options.minecraft} yet.`;
    else if (addon.untagged) note += " Not tagged for this version; may not work.";
    const name = addon.url
      ? el("a", { href: addon.url, target: "_blank", rel: "noopener", text: addon.name })
      : el("span", { text: addon.name });
    const row = el("label", { class: "addon" + (unavailable ? " unavailable" : "") },
      input,
      addon.icon ? el("img", { src: addon.icon, alt: "", width: 32, height: 32, loading: "lazy" }) : el("span", { class: "noicon" }),
      el("span", { class: "addon-text" }, name,
        addon.version ? el("span", { class: "muted", text: " " + addon.version }) : null,
        kind === "shader" ? el("span", { class: "tag", text: "starts on" }) : null,
        addon.server ? el("span", { class: "tag server", text: "server", title: "The server runs this too, so it does more" }) : null,
        el("small", { text: note })));
    if (kind === "shader") {
      shaderInputs.set(addon.id, input);
      const preview = (on) => () => { hovered = on ? addon.id : null; showPreview(); };
      row.addEventListener("mouseenter", preview(true));
      row.addEventListener("mouseleave", preview(false));
      input.addEventListener("focus", preview(true));
      input.addEventListener("blur", preview(false));
      input.addEventListener("change", () => {
        shaders = shaders.filter((s) => s !== addon.id);
        if (input.checked) shaders.push(addon.id);
        update();
      });
    } else {
      inputs.set(addon.id, input);
      input.addEventListener("change", () => {
        if (input.checked) {
          if (addon.exclusive) {
            for (const other of options.addons) if (other.exclusive === addon.exclusive) selected.delete(other.id);
          }
          selected.add(addon.id);
        } else {
          selected.delete(addon.id);
        }
        update();
      });
    }
    return row;
  }

  function preset(name) {
    selected.clear();
    if (name === "none") shaders = [];
    for (const addon of (options && options.presets[name]) || []) selected.add(addon);
    for (const button of document.querySelectorAll("[data-preset]")) {
      button.classList.toggle("active", button.dataset.preset === name);
    }
    update();
  }

  for (const button of document.querySelectorAll("[data-preset]")) {
    button.addEventListener("click", () => preset(button.dataset.preset));
  }
  $("copy-import").addEventListener("click", (event) => copy($("import-url").textContent, event.currentTarget));
  update();

  if ($("addon-area").hidden) return;
  fetch(`/api/${id}/addons?v=${encodeURIComponent(data.version || "")}`)
    .then((response) => response.json().then((body) => {
      if (!response.ok) throw new Error(body.error || "Add-ons are unavailable");
      return body;
    }))
    .then((body) => {
      options = body;
      const area = $("addons");
      area.replaceChildren();
      for (const group of options.groups) {
        const items = options.addons.filter((a) => a.group === group);
        if (!items.length) continue;
        area.append(el("fieldset", {}, el("legend", { text: group }), ...items.map((a) => addonRow(a, "addon"))));
      }
      if (options.shaders.length) {
        $("shader-list").replaceChildren(...options.shaders.map((s) => addonRow(s, "shader")));
        $("shaders").hidden = false;
      }
      for (const button of document.querySelectorAll("[data-preset]")) {
        const name = button.dataset.preset;
        if (name !== "none" && !(options.presets[name] || []).length) button.hidden = true;
      }
      preset(options.presets.recommended.length ? "recommended" : "none");
    })
    .catch((error) => {
      $("addons").replaceChildren(el("p", { class: "muted",
        text: `${error.message}. The download still has everything the server needs.` }));
      $("presets").hidden = true;
    });
})();
