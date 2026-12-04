(() => {
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

  const EFFECTS = [
    ["paint", "Paint"],
    ["rainbow", "Rainbow"],
    ["plasma", "Plasma"],
    ["fire", "Fire"],
    ["rain", "Rain"],
    ["sparkle", "Sparkle"],
    ["scanner", "Scanner"],
    ["life", "Life"],
    ["ripple", "Ripple"],
    ["vu", "VU"],
    ["spiral", "Spiral"],
    ["breathe", "Breathe"],
    ["strobe", "Strobe"],
    ["wipe", "Wipe"],
  ];

  const state = {
    connected: false,
    demo: false,
    device: "",
    pads: [],
    tracks: [0, 0, 0, 0, 0, 0, 0, 0],
    scenes: [0, 0, 0, 0, 0, 0, 0, 0],
    faders: [0, 0, 0, 0, 0, 0, 0, 0, 0],
    shift: false,
    channel: 6,
    color: { vel: 5, hex: "#FF0000", rgb: [255, 0, 0], snap: true },
    paint_mode: "paint",
    effect: "paint",
    speed: 1,
    intensity: 1,
    behaviors: [],
    named: [],
    palette: [],
    track_labels: [],
    scene_labels: [],
  };

  let painting = false;
  let lastPaint = -1;

  async function api(path, body) {
    const res = await fetch(path, {
      method: body ? "POST" : "GET",
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    return res.json();
  }

  function applySnapshot(s) {
    Object.assign(state, s);
    if (s.color) state.color = s.color;
    renderAll();
  }

  function renderAll() {
    renderStatus();
    renderPads();
    renderButtons();
    renderFaders();
    renderPalette();
    renderNamed();
    renderTools();
    renderBehavior();
    renderEffects();
    syncInputs();
  }

  function renderStatus() {
    const dot = $("#dot");
    const text = $("#status-text");
    dot.className = "dot" + (state.connected ? (state.demo ? " demo" : " on") : "");
    if (!state.connected) text.textContent = state.error || "disconnected";
    else if (state.demo) text.textContent = "demo (no APC attached)";
    else text.textContent = state.device || state.hw || "APC mini mk2";
  }

  function renderPads() {
    const root = $("#pads");
    if (!root.childElementCount) {
      for (let row = 7; row >= 0; row--) {
        for (let col = 0; col < 8; col++) {
          const i = row * 8 + col;
          const el = document.createElement("button");
          el.type = "button";
          el.className = "pad";
          el.dataset.index = String(i);
          el.title = `Pad ${i}  (row ${row} col ${col})`;
          root.appendChild(el);
        }
      }
    }
    for (const el of root.children) {
      const i = Number(el.dataset.index);
      const pad = (state.pads && state.pads[i]) || { hex: "#000000", on: false };
      const hex = pad.on ? pad.hex : "#16181e";
      el.style.setProperty("--c", hex);
      el.classList.toggle("lit", Boolean(pad.on));
    }
  }

  function renderButtons() {
    const scenes = $("#scenes");
    const tracks = $("#tracks");
    if (!scenes.childElementCount) {
      for (let i = 0; i < 8; i++) {
        const b = document.createElement("button");
        b.type = "button";
        b.dataset.index = String(i);
        scenes.appendChild(b);
      }
    }
    if (!tracks.childElementCount) {
      for (let i = 0; i < 8; i++) {
        const b = document.createElement("button");
        b.type = "button";
        b.dataset.index = String(i);
        tracks.appendChild(b);
      }
    }
    [...scenes.children].forEach((el, i) => {
      el.textContent = (state.scene_labels && state.scene_labels[i]) || `S${i + 1}`;
      el.classList.toggle("on", Boolean(state.scenes[i]));
    });
    [...tracks.children].forEach((el, i) => {
      el.textContent = (state.track_labels && state.track_labels[i]) || `T${i + 1}`;
      el.classList.toggle("on", Boolean(state.tracks[i]));
    });
    $("#shift").classList.toggle("on", Boolean(state.shift));
  }

  function renderFaders() {
    const root = $("#faders");
    if (!root.childElementCount) {
      for (let i = 0; i < 9; i++) {
        const el = document.createElement("div");
        el.className = "fader" + (i === 8 ? " master" : "");
        el.title = i === 8 ? "Master" : `Fader ${i + 1}`;
        el.innerHTML = "<i></i>";
        root.appendChild(el);
      }
    }
    [...root.children].forEach((el, i) => {
      const v = state.faders[i] || 0;
      el.querySelector("i").style.setProperty("--h", `${(v / 127) * 100}%`);
    });
  }

  function renderPalette() {
    const root = $("#palette");
    const pal = state.palette.length ? state.palette : new Array(128).fill("#111");
    if (!root.childElementCount) {
      pal.forEach((hex, i) => {
        const el = document.createElement("span");
        el.style.background = hex;
        el.dataset.vel = String(i);
        el.title = `${i} ${hex}`;
        root.appendChild(el);
      });
    }
    [...root.children].forEach((el, i) => {
      if (pal[i]) el.style.background = pal[i];
      el.classList.toggle("on", state.color.snap && state.color.vel === i);
    });
  }

  function renderNamed() {
    const root = $("#named");
    if (!root.childElementCount && state.named.length) {
      state.named.forEach((c) => {
        const b = document.createElement("button");
        b.type = "button";
        b.dataset.vel = String(c.vel);
        b.innerHTML = `<span class="swatch" style="background:${c.hex}"></span>${c.name}`;
        root.appendChild(b);
      });
    }
  }

  function renderTools() {
    $$("#tools [data-tool]").forEach((b) => {
      b.classList.toggle("on", b.dataset.tool === state.paint_mode);
    });
  }

  function renderBehavior() {
    const kind = (state.behaviors[state.channel] || {}).kind || "solid";
    $$("#kind [data-kind]").forEach((b) => b.classList.toggle("on", b.dataset.kind === kind));
    const rates = $("#rates");
    const wanted = state.behaviors.filter((b) => b.kind === kind);
    const key = wanted.map((b) => b.ch).join(",");
    if (rates.dataset.key !== key) {
      rates.dataset.key = key;
      rates.innerHTML = "";
      wanted.forEach((b) => {
        const el = document.createElement("button");
        el.type = "button";
        el.dataset.ch = String(b.ch);
        el.textContent = b.kind === "solid" ? b.rate : b.rate;
        rates.appendChild(el);
      });
    }
    $$("#rates button").forEach((b) => b.classList.toggle("on", Number(b.dataset.ch) === state.channel));
  }

  function renderEffects() {
    const root = $("#effects");
    if (!root.childElementCount) {
      EFFECTS.forEach(([id, label]) => {
        const b = document.createElement("button");
        b.type = "button";
        b.dataset.effect = id;
        b.textContent = label;
        root.appendChild(b);
      });
    }
    $$("#effects button").forEach((b) => b.classList.toggle("on", b.dataset.effect === state.effect));
  }

  function syncInputs() {
    $("#picker").value = toColorInput(state.color.hex);
    $("#hex").value = state.color.hex;
    $("#snap").checked = Boolean(state.color.snap);
    $("#listen").checked = state.listen_hw !== false;
    $("#mapfaders").checked = Boolean(state.map_faders);
    $("#speed").value = String(Math.round(state.speed * 100));
    $("#intensity").value = String(Math.round((state.intensity ?? 1) * 100));
  }

  function toColorInput(hex) {
    const h = (hex || "#000000").replace("#", "");
    return "#" + h.slice(0, 6).toLowerCase();
  }

  function paintIndex(i) {
    if (i < 0 || i > 63 || i === lastPaint) return;
    lastPaint = i;
    if (state.paint_mode === "erase") {
      if (state.pads[i]) {
        state.pads[i] = { ...state.pads[i], on: false, hex: "#000000", vel: 0, rgb: [0, 0, 0] };
      }
      renderPads();
      api("/api/pad-off", { index: i });
      return;
    }
    if (state.paint_mode === "pick") {
      api("/api/paint", { notes: [i] });
      return;
    }
    if (state.paint_mode === "toggle") {
      api("/api/paint", { notes: [i] });
      return;
    }
    if (state.pads[i]) {
      state.pads[i] = {
        ...state.pads[i],
        on: true,
        hex: state.color.hex,
        vel: state.color.vel,
        rgb: state.color.rgb,
      };
    }
    renderPads();
    api("/api/paint", { notes: [i] });
  }

  function wire() {
    const pads = $("#pads");
    pads.addEventListener("pointerdown", (e) => {
      const btn = e.target.closest(".pad");
      if (!btn) return;
      painting = true;
      lastPaint = -1;
      btn.classList.add("pressed");
      pads.setPointerCapture(e.pointerId);
      paintIndex(Number(btn.dataset.index));
    });
    pads.addEventListener("pointerup", (e) => {
      painting = false;
      lastPaint = -1;
      $$(".pad.pressed").forEach((el) => el.classList.remove("pressed"));
    });
    pads.addEventListener("pointercancel", () => {
      painting = false;
    });
    pads.addEventListener("pointermove", (e) => {
      if (!painting) return;
      const el = document.elementFromPoint(e.clientX, e.clientY);
      const btn = el && el.closest && el.closest(".pad");
      if (btn) paintIndex(Number(btn.dataset.index));
    });

    $("#palette").addEventListener("click", (e) => {
      const el = e.target.closest("[data-vel]");
      if (!el) return;
      api("/api/color", { vel: Number(el.dataset.vel) });
    });
    $("#named").addEventListener("click", (e) => {
      const el = e.target.closest("[data-vel]");
      if (!el) return;
      api("/api/color", { vel: Number(el.dataset.vel) });
    });
    $("#picker").addEventListener("input", (e) => {
      api("/api/color", { hex: e.target.value, snap: $("#snap").checked });
    });
    $("#hex").addEventListener("change", (e) => {
      let v = e.target.value.trim();
      if (v && v[0] !== "#") v = "#" + v;
      api("/api/color", { hex: v, snap: $("#snap").checked });
    });
    $("#snap").addEventListener("change", (e) => {
      api("/api/flags", { snap: e.target.checked });
      state.color.snap = e.target.checked;
    });

    $("#kind").addEventListener("click", (e) => {
      const b = e.target.closest("[data-kind]");
      if (!b) return;
      const kind = b.dataset.kind;
      const match = state.behaviors.find((x) => x.kind === kind);
      if (match) api("/api/behavior", { channel: match.ch });
    });
    $("#rates").addEventListener("click", (e) => {
      const b = e.target.closest("[data-ch]");
      if (!b) return;
      api("/api/behavior", { channel: Number(b.dataset.ch) });
    });
    $("#tools").addEventListener("click", (e) => {
      const b = e.target.closest("[data-tool]");
      if (!b) return;
      api("/api/tool", { mode: b.dataset.tool });
    });
    $("#effects").addEventListener("click", (e) => {
      const b = e.target.closest("[data-effect]");
      if (!b) return;
      api("/api/effect", { name: b.dataset.effect });
    });
    $("#speed").addEventListener("input", (e) => {
      api("/api/speed", { speed: Number(e.target.value) / 100 });
    });
    $("#intensity").addEventListener("input", (e) => {
      api("/api/intensity", { intensity: Number(e.target.value) / 100 });
    });
    $("#listen").addEventListener("change", (e) => api("/api/flags", { listen_hw: e.target.checked }));
    $("#mapfaders").addEventListener("change", (e) => api("/api/flags", { map_faders: e.target.checked }));

    document.querySelector(".top-actions").addEventListener("click", (e) => {
      const b = e.target.closest("[data-act]");
      if (!b) return;
      runAct(b.dataset.act);
    });
    document.querySelector("[data-act='fill']").addEventListener("click", () => runAct("fill"));

    $("#tracks").addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      const i = Number(b.dataset.index);
      if (i < 4) {
        api("/api/tool", { mode: ["paint", "erase", "toggle", "pick"][i] });
      } else if (i === 4) runAct("fill");
      else if (i === 5) runAct("random");
      else if (i === 6) runAct("clear");
      else runAct("identify");
    });
    $("#scenes").addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      const names = ["paint", "rainbow", "plasma", "fire", "rain", "sparkle", "scanner", "life"];
      api("/api/effect", { name: names[Number(b.dataset.index)] });
    });

    renderPresetButtons();
  }

  function renderPresetButtons() {
    const root = $("#presets");
    root.innerHTML = "";
    for (let i = 1; i <= 8; i++) {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = "Slot " + i;
      b.addEventListener("click", async (ev) => {
        const name = "slot" + i;
        if (ev.shiftKey) {
          await api("/api/preset", { action: "save", name });
          b.classList.add("on");
        } else {
          await api("/api/preset", { action: "load", name });
        }
      });
      b.title = "Click to load · Shift-click to save";
      root.appendChild(b);
    }
  }

  async function runAct(name) {
    if (name === "clear") return api("/api/clear");
    if (name === "fill") return api("/api/fill");
    if (name === "random") return api("/api/random");
    if (name === "identify") return api("/api/identify");
  }

  function onEvent(ev) {
    const t = ev.type;
    if (t === "hello" && ev.state) applySnapshot(ev.state);
    else if (t === "connected") {
      state.connected = true;
      state.demo = ev.demo;
      state.hw = ev.hw;
      state.device = ev.device;
      renderStatus();
    } else if (t === "error") {
      state.error = ev.error;
      state.connected = false;
      renderStatus();
    } else if (t === "pad_state" && ev.pad) {
      state.pads[ev.pad.i] = ev.pad;
      renderPads();
    } else if (t === "grid") {
      if (ev.pads) state.pads = ev.pads;
      if (ev.tracks) state.tracks = ev.tracks;
      if (ev.scenes) state.scenes = ev.scenes;
      renderPads();
      renderButtons();
    } else if (t === "color") {
      state.color = ev.color;
      syncInputs();
      renderPalette();
    } else if (t === "behavior") {
      state.channel = ev.channel;
      renderBehavior();
    } else if (t === "tool") {
      state.paint_mode = ev.paint_mode;
      renderTools();
      renderButtons();
    } else if (t === "effect") {
      state.effect = ev.effect;
      if (ev.speed) state.speed = ev.speed;
      renderEffects();
      renderButtons();
    } else if (t === "tracks") {
      state.tracks = ev.tracks;
      renderButtons();
    } else if (t === "scenes") {
      state.scenes = ev.scenes;
      renderButtons();
    } else if (t === "fader" || t === "faders") {
      if (ev.faders) state.faders = ev.faders;
      if (typeof ev.index === "number") state.faders[ev.index] = ev.value;
      renderFaders();
    } else if (t === "shift") {
      state.shift = ev.pressed;
      renderButtons();
    } else if (t === "pad") {
      const el = $(`.pad[data-index="${ev.index}"]`);
      if (el) el.classList.toggle("pressed", ev.pressed);
    }
  }

  function connectSSE() {
    const es = new EventSource("/api/events");
    es.onmessage = (m) => {
      try {
        onEvent(JSON.parse(m.data));
      } catch (_) {}
    };
    es.onerror = () => {
      es.close();
      setTimeout(connectSSE, 1200);
    };
  }

  async function boot() {
    wire();
    try {
      const s = await api("/api/state");
      applySnapshot(s);
    } catch (err) {
      $("#status-text").textContent = "server offline";
    }
    connectSSE();
  }

  boot();
})();
