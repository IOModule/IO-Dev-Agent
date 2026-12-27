/* IO Dev Agent Studio — Interactive HTML5/SVG Wiring Canvas & Multi-Agent Frontend */

const state = {
  project: {
    schema_version: "1.0",
    project_name: "New Electronics Project",
    slug: "new-electronics-project",
    author: "",
    notes: "",
    options: {
      enable_erc: true,
      enable_auto_suggest: true,
      pdf_include_worksheet: true,
      pdf_include_code: true,
      pdf_clean_power_rails: true,
      show_pin_numbers: true,
      show_wire_notes: true,
    },
    components: [],
    wires: [],
  },
  devIndex: [],         // Summary array from /api/dev
  specCache: {},        // dev_id -> full spec.json
  svgCache: {},         // dev_id -> raw svg string
  erc: { ok: true, counts: { errors: 0, warnings: 0, tips: 0 }, issues: [] },
  code: { arduino: "", micropython: "" },
  codeLang: "arduino",
  canvasTheme: "dark",
  view: { tx: 20, ty: 20, scale: 1.0 },
  selectedComp: null,
  activePinStart: null, // { label, pin } for click-to-wire directly on canvas
  undoStack: [],
  redoStack: [],
  inspectingDevId: null,
  aiSettings: {
    use_ollama: true,
    ollama_url: "http://127.0.0.1:11434",
    ollama_model: "",
    active_model: "",
    running: false,
    models: [],
  },
};

const $ = (id) => document.getElementById(id);

function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), 3000);
}

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  if (!res.ok) {
    let errMsg = `HTTP ${res.status}`;
    try {
      const j = await res.json();
      if (j.error) errMsg = j.error;
    } catch {}
    throw new Error(errMsg);
  }
  return res.json();
}

function pushUndo() {
  state.undoStack.push(JSON.stringify(state.project));
  if (state.undoStack.length > 40) state.undoStack.shift();
  state.redoStack = [];
}

function undo() {
  if (!state.undoStack.length) return;
  state.redoStack.push(JSON.stringify(state.project));
  state.project = JSON.parse(state.undoStack.pop());
  syncAllUI();
}

function redo() {
  if (!state.redoStack.length) return;
  state.undoStack.push(JSON.stringify(state.project));
  state.project = JSON.parse(state.redoStack.pop());
  syncAllUI();
}

// ---- Dev Library Loading ----
async function refreshDevLibrary() {
  const q = $("libSearchInput").value.trim();
  const cat = $("libCategoryFilter").value;
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (cat && cat !== "all") params.set("category", cat);
  const data = await api(`/api/dev?${params.toString()}`);
  state.devIndex = data.components || [];
  $("libCountBadge").textContent = String(state.devIndex.length);
  renderDevLibraryList();
}

async function ensureSpecLoaded(devId) {
  if (!state.specCache[devId]) {
    const data = await api(`/api/dev/${encodeURIComponent(devId)}`);
    state.specCache[devId] = data.spec;
  }
  if (!state.svgCache[devId]) {
    const res = await fetch(`/api/dev/${encodeURIComponent(devId)}/svg`);
    state.svgCache[devId] = res.ok ? await res.text() : "";
  }
  return state.specCache[devId];
}

async function ensureAllProjectSpecs() {
  const ids = [...new Set(state.project.components.map((c) => c.dev_id))];
  await Promise.all(ids.map((id) => ensureSpecLoaded(id)));
}

async function refreshProjectList() {
  const data = await api("/api/projects");
  const sel = $("projectSelect");
  sel.innerHTML = '<option value="">Load Project…</option>';
  for (const p of data.projects || []) {
    const opt = document.createElement("option");
    opt.value = p.slug;
    opt.textContent = `${p.project_name} (${p.component_count}p / ${p.wire_count}w)`;
    sel.appendChild(opt);
  }
}

function renderAiSettingsUI() {
  const ai = state.aiSettings || {};
  const chk = $("optUseOllama");
  const sel = $("selOllamaModel");
  const badge = $("ollamaStatusBadge");
  const hint = $("ollamaHint");
  if (!chk || !sel || !badge || !hint) return;

  chk.checked = Boolean(ai.use_ollama);
  const models = Array.isArray(ai.models) ? ai.models : [];
  sel.innerHTML = "";
  const autoOpt = document.createElement("option");
  autoOpt.value = "";
  autoOpt.textContent = ai.active_model ? `Auto (${ai.active_model})` : "Auto-detect best local model";
  sel.appendChild(autoOpt);
  for (const m of models) {
    const opt = document.createElement("option");
    opt.value = m;
    opt.textContent = m;
    sel.appendChild(opt);
  }
  sel.value = models.includes(ai.ollama_model) ? ai.ollama_model : "";
  sel.disabled = !ai.use_ollama || !ai.running || !models.length;

  if (!ai.use_ollama) {
    badge.className = "pill";
    badge.textContent = "OFF";
    hint.textContent = "Local Ollama disabled — using Dev/ cache, Verified KB & Internet web parser only.";
  } else if (ai.running && models.length) {
    badge.className = "pill pill-ok";
    badge.textContent = `ON • ${models.length}`;
    hint.textContent = `Hybrid mode active: Internet datasheets + local Ollama (${ai.ollama_model || ai.active_model}).`;
  } else if (ai.running) {
    badge.className = "pill pill-warn";
    badge.textContent = "No Models";
    hint.textContent = "Ollama is running, but no models are installed. Run: ollama pull llama3.2:3b";
  } else {
    badge.className = "pill pill-warn";
    badge.textContent = "Not Running";
    hint.textContent = "Ollama not detected on localhost:11434 — falling back to Internet parser. Start with: ollama serve";
  }
}

async function refreshAiSettings() {
  try {
    state.aiSettings = await api("/api/ai/settings");
    renderAiSettingsUI();
  } catch {}
}

async function saveAiSettings(updates) {
  try {
    state.aiSettings = await api("/api/ai/settings", {
      method: "POST",
      body: JSON.stringify(updates),
    });
    renderAiSettingsUI();
  } catch (err) {
    showToast(`Could not save Local AI setting: ${err.message}`);
  }
}

// ---- Geometry Helpers ----
function rotatedPinXY(comp, pin, spec) {
  const w = comp.width || (spec.canvas_size && spec.canvas_size.width) || 160;
  const h = comp.height || (spec.canvas_size && spec.canvas_size.height) || 140;
  const nx = pin.nx ?? 0.5;
  const ny = pin.ny ?? 0.5;
  const rot = ((comp.rotation || 0) % 360 + 360) % 360;
  const lx = (nx - 0.5) * w;
  const ly = (ny - 0.5) * h;
  const rad = (rot * Math.PI) / 180;
  const rx = lx * Math.cos(rad) - ly * Math.sin(rad);
  const ry = lx * Math.sin(rad) + ly * Math.cos(rad);
  return { x: comp.x + w / 2 + rx, y: comp.y + h / 2 + ry };
}

function resolvePin(spec, pinName) {
  if (!spec || !spec.pins) return null;
  const target = (pinName || "").toUpperCase();
  return (
    spec.pins.find((p) => p.name.toUpperCase() === target) ||
    spec.pins.find((p) => (p.aliases || []).some((a) => a.toUpperCase() === target)) ||
    null
  );
}

function pinExitVector(comp, pin) {
  const side = (pin.side || "right").toLowerCase();
  const base = side === "left" ? [-1, 0] : side === "top" ? [0, -1] : side === "bottom" ? [0, 1] : [1, 0];
  const rot = ((comp.rotation || 0) % 360 + 360) % 360;
  const rad = (rot * Math.PI) / 180;
  return {
    dx: base[0] * Math.cos(rad) - base[1] * Math.sin(rad),
    dy: base[0] * Math.sin(rad) + base[1] * Math.cos(rad),
  };
}

// ---- SVG Canvas Rendering ----
function applyViewportTransform() {
  const vp = $("viewport");
  vp.setAttribute("transform", `translate(${state.view.tx.toFixed(1)}, ${state.view.ty.toFixed(1)}) scale(${state.view.scale.toFixed(3)})`);
  $("zoomReadout").textContent = `${Math.round(state.view.scale * 100)}%`;
}

function svgEl(tag, attrs = {}) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) {
    el.setAttribute(k, String(v));
  }
  return el;
}

function renderCanvas() {
  const layerC = $("layerComponents");
  const layerW = $("layerWires");
  const layerO = $("layerOverlay");
  layerC.innerHTML = "";
  layerW.innerHTML = "";
  layerO.innerHTML = "";

  const isLight = state.canvasTheme === "light";
  const fg = isLight ? "#0F172A" : "#F8FAFC";
  const halo = isLight ? "#FFFFFF" : "#0E1219";

  // 1. Render Components
  for (const comp of state.project.components) {
    const spec = state.specCache[comp.dev_id];
    if (!spec) continue;
    const w = comp.width || (spec.canvas_size && spec.canvas_size.width) || 160;
    const h = comp.height || (spec.canvas_size && spec.canvas_size.height) || 140;
    const rot = comp.rotation || 0;

    const g = svgEl("g", {
      class: `comp-group${state.selectedComp === comp.label ? " selected" : ""}`,
      "data-label": comp.label,
      transform: `translate(${comp.x}, ${comp.y})`,
    });

    // Label Pill above component
    const lblText = `${comp.label} (${spec.short_name || spec.name})`;
    const pillW = Math.max(78, lblText.length * 6.5 + 16);
    g.appendChild(svgEl("rect", {
      x: w / 2 - pillW / 2, y: -24, width: pillW, height: 19, rx: 5,
      fill: isLight ? "#0F172A" : "#1E293B", stroke: "#38BDF8", "stroke-width": 1,
    }));
    const t = svgEl("text", {
      x: w / 2, y: -11, "text-anchor": "middle", fill: "#F8FAFC",
      "font-family": "sans-serif", "font-size": 10.5, "font-weight": 700,
    });
    t.textContent = lblText;
    g.appendChild(t);

    // Rotated inner board SVG
    const inner = svgEl("g", {
      transform: `rotate(${rot} ${w / 2} ${h / 2})`,
    });

    // Embed the Board Artist SVG cleanly via <image> data URI for crisp performance + isolation
    const rawSvg = state.svgCache[comp.dev_id] || "";
    const img = svgEl("image", {
      x: 0, y: 0, width: w, height: h,
      href: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(rawSvg)}`,
    });
    inner.appendChild(img);

    // Selection outline
    inner.appendChild(svgEl("rect", {
      class: "comp-outline", x: -2, y: -2, width: w + 4, height: h + 4, rx: 10,
      fill: "none", stroke: "transparent", "stroke-width": 2,
    }));

    // Interactive Pin Hit Targets
    for (const pin of spec.pins || []) {
      const px = (pin.nx ?? 0.5) * w;
      const py = (pin.ny ?? 0.5) * h;
      const isStart = state.activePinStart && state.activePinStart.label === comp.label && state.activePinStart.pin === pin.name;
      const hit = svgEl("circle", {
        class: `pin-hit${isStart ? " pin-active" : ""}`,
        cx: px, cy: py, r: 7.5,
        fill: "transparent",
        "data-comp": comp.label,
        "data-pin": pin.name,
      });

      hit.addEventListener("mouseenter", (e) => showPinTooltip(e, comp.label, spec, pin));
      hit.addEventListener("mouseleave", hidePinTooltip);
      hit.addEventListener("mousedown", (e) => e.stopPropagation());
      hit.addEventListener("click", (e) => {
        e.stopPropagation();
        handlePinClick(comp.label, pin.name);
      });
      inner.appendChild(hit);
    }

    g.appendChild(inner);

    // Drag board handler
    g.addEventListener("mousedown", (e) => {
      if (e.button !== 0) return;
      e.stopPropagation();
      state.selectedComp = comp.label;
      startBoardDrag(e, comp);
    });

    layerC.appendChild(g);
  }

  // 2. Render Clean Orthogonal Wires (or Power/GND Flags when Clean Rails is enabled)
  const compByLabel = Object.fromEntries(state.project.components.map((c) => [c.label, c]));
  const cleanRails = state.project.options.pdf_clean_power_rails !== false;
  const drawnFlags = new Set();

  function classifyRail(fpin, tpin) {
    const fc = new Set(fpin.capabilities || []);
    const tc = new Set(tpin.capabilities || []);
    const ft = (fpin.type || "").toLowerCase();
    const tt = (tpin.type || "").toLowerCase();
    if (ft === "gnd" || tt === "gnd" || fc.has("GND") || tc.has("GND")) {
      if (ft === "power" || tt === "power") return null;
      return "GND";
    }
    if (ft === "power" || tt === "power" || [...fc, ...tc].some((x) => x.startsWith("POWER"))) {
      const names = `${fpin.name} ${tpin.name}`.toUpperCase();
      return names.includes("5V") || names.includes("VBUS") ? "+5V" : "+3.3V";
    }
    return null;
  }

  function drawRailFlag(p, v, rail, key) {
    if (drawnFlags.has(key)) return;
    drawnFlags.add(key);
    const stub = 18;
    const ex = p.x + v.dx * stub, ey = p.y + v.dy * stub;
    if (rail === "GND") {
      const col = isLight ? "#111827" : "#E2E8F0";
      layerW.appendChild(svgEl("line", { x1: p.x, y1: p.y, x2: ex, y2: ey, stroke: col, "stroke-width": 2 }));
      let gx = ex, gy = ey;
      if (Math.abs(v.dx) > 0.5) {
        gy = ey + 8;
        layerW.appendChild(svgEl("line", { x1: ex, y1: ey, x2: gx, y2: gy, stroke: col, "stroke-width": 2 }));
      }
      const dir = v.dy < -0.5 ? -1 : 1;
      layerW.appendChild(svgEl("line", { x1: gx - 8, y1: gy, x2: gx + 8, y2: gy, stroke: col, "stroke-width": 2 }));
      layerW.appendChild(svgEl("line", { x1: gx - 5, y1: gy + 3.5 * dir, x2: gx + 5, y2: gy + 3.5 * dir, stroke: col, "stroke-width": 1.6 }));
      layerW.appendChild(svgEl("line", { x1: gx - 2, y1: gy + 7 * dir, x2: gx + 2, y2: gy + 7 * dir, stroke: col, "stroke-width": 1.3 }));
      const t = svgEl("text", { x: gx, y: gy + (dir > 0 ? 16 : -10), "text-anchor": "middle", fill: col, "font-family": "sans-serif", "font-size": 8.5, "font-weight": 700 });
      t.textContent = "GND";
      layerW.appendChild(t);
    } else {
      const col = rail === "+5V" ? "#DC2626" : "#EF4444";
      layerW.appendChild(svgEl("line", { x1: p.x, y1: p.y, x2: ex, y2: ey, stroke: col, "stroke-width": 2 }));
      const pw = 34, ph = 14;
      const bx = v.dx < -0.5 ? ex - pw : v.dx > 0.5 ? ex : ex - pw / 2;
      const by = v.dy < -0.5 ? ey - ph : v.dy > 0.5 ? ey : ey - ph / 2;
      layerW.appendChild(svgEl("rect", { x: bx, y: by, width: pw, height: ph, rx: 3, fill: col }));
      const t = svgEl("text", { x: bx + pw / 2, y: by + 10, "text-anchor": "middle", fill: "#FFFFFF", "font-family": "sans-serif", "font-size": 8.5, "font-weight": 700 });
      t.textContent = rail;
      layerW.appendChild(t);
    }
  }

  const signalEntries = [];
  state.project.wires.forEach((wire, idx) => {
    const fc = compByLabel[wire.from_c];
    const tc = compByLabel[wire.to_c];
    if (!fc || !tc) return;
    const fspec = state.specCache[fc.dev_id];
    const tspec = state.specCache[tc.dev_id];
    if (!fspec || !tspec) return;
    const fpin = resolvePin(fspec, wire.from_p);
    const tpin = resolvePin(tspec, wire.to_p);
    if (!fpin || !tpin) return;
    const p1 = rotatedPinXY(fc, fpin, fspec);
    const p2 = rotatedPinXY(tc, tpin, tspec);
    const v1 = pinExitVector(fc, fpin);
    const v2 = pinExitVector(tc, tpin);
    const rail = cleanRails ? classifyRail(fpin, tpin) : null;
    if (rail) {
      drawRailFlag(p1, v1, rail, `${fc.label}.${fpin.name}`);
      drawRailFlag(p2, v2, rail, `${tc.label}.${tpin.name}`);
    } else {
      signalEntries.push({ num: idx + 1, wire, p1, p2, v1, v2 });
    }
  });

  signalEntries.forEach((entry, sIdx) => {
    const { num, wire, p1, p2, v1, v2 } = entry;
    const stub = 18;
    const s1x = p1.x + v1.dx * stub, s1y = p1.y + v1.dy * stub;
    const s2x = p2.x + v2.dx * stub, s2y = p2.y + v2.dy * stub;
    const spread = (sIdx - (signalEntries.length - 1) / 2) * 14;
    const midX = (s1x + s2x) / 2 + (wire.elbow_dx || 0) + spread;
    const midY = (s1y + s2y) / 2;
    const pts = `${p1.x},${p1.y} ${s1x},${s1y} ${midX},${s1y} ${midX},${s2y} ${s2x},${s2y} ${p2.x},${p2.y}`;

    const col = wire.color || "#2563EB";
    const isDarkGnd = !isLight && (col.toLowerCase() === "#111827" || col.toLowerCase() === "#111111" || col.toLowerCase() === "#000000");

    layerW.appendChild(svgEl("polyline", {
      points: pts, fill: "none", stroke: isDarkGnd ? "#94A3B8" : halo,
      "stroke-width": isDarkGnd ? 5.5 : 5.2, "stroke-linecap": "round", "stroke-linejoin": "round",
    }));
    layerW.appendChild(svgEl("polyline", {
      points: pts, fill: "none", stroke: col,
      "stroke-width": 2.8, "stroke-linecap": "round", "stroke-linejoin": "round",
    }));

    layerW.appendChild(svgEl("circle", { cx: p1.x, cy: p1.y, r: 3.5, fill: col, stroke: "#FFFFFF", "stroke-width": 1 }));
    layerW.appendChild(svgEl("circle", { cx: p2.x, cy: p2.y, r: 3.5, fill: col, stroke: "#FFFFFF", "stroke-width": 1 }));

    const pillTxt = wire.note ? `#${num} ${wire.note}` : `#${num}`;
    const nw = Math.max(26, pillTxt.length * 6.0 + 12);
    layerW.appendChild(svgEl("rect", {
      x: midX - nw / 2, y: midY - 9, width: nw, height: 16, rx: 4,
      fill: isLight ? "#FFFFFF" : "#0F172A", stroke: col, "stroke-width": 1.2,
    }));
    const nt = svgEl("text", {
      x: midX, y: midY + 2.5, "text-anchor": "middle", fill: fg,
      "font-family": "sans-serif", "font-size": 9.2, "font-weight": 700,
    });
    nt.textContent = pillTxt;
    layerW.appendChild(nt);

    const handle = svgEl("polygon", {
      class: "wire-handle",
      points: `${midX},${midY - 16} ${midX + 5},${midY - 11} ${midX},${midY - 6} ${midX - 5},${midY - 11}`,
      fill: col, stroke: "#FFFFFF", "stroke-width": 1.1,
    });
    const titleEl = svgEl("title");
    titleEl.textContent = `#${num} ${wire.from_c}.${wire.from_p} → ${wire.to_c}.${wire.to_p} (Drag horizontally to adjust wire lane)`;
    handle.appendChild(titleEl);
    handle.addEventListener("mousedown", (e) => {
      e.stopPropagation();
      startWireElbowDrag(e, wire);
    });
    layerO.appendChild(handle);
  });

  applyViewportTransform();
}

// ---- Pin Tooltip & Click-to-Wire ----
function showPinTooltip(event, compLabel, spec, pin) {
  const tip = $("pinTooltip");
  const caps = (pin.capabilities || []).join(", ");
  const flags = [
    pin.strapping ? "⚠ Strapping Pin" : "",
    pin.flash_pin ? "🚫 Flash Pin" : "",
    pin.input_only ? "ℹ Input Only" : "",
  ].filter(Boolean).join(" • ");
  tip.innerHTML = `
    <div style="font-weight:700;color:#38BDF8">${compLabel}.${pin.name} <span style="color:#94A3B8">(#${pin.num || "?"})</span></div>
    <div style="color:#E2E8F0;margin-top:2px">Voltage: <b>${pin.voltage || spec.logic_level || "?"}</b> • ${caps || pin.type || ""}</div>
    ${flags ? `<div style="color:#FBBF24;margin-top:2px;font-weight:600">${flags}</div>` : ""}
    ${pin.notes ? `<div style="color:#CBD5E1;margin-top:3px">${pin.notes}</div>` : ""}
    <div style="color:#64748B;margin-top:3px;font-size:10px">Click pin to start/finish wire</div>
  `;
  const wrapRect = $("canvasWrap").getBoundingClientRect();
  tip.style.left = `${Math.min(wrapRect.width - 270, event.clientX - wrapRect.left + 14)}px`;
  tip.style.top = `${Math.max(8, event.clientY - wrapRect.top - 10)}px`;
  tip.classList.remove("hidden");
}

function hidePinTooltip() {
  $("pinTooltip").classList.add("hidden");
}

async function handlePinClick(label, pinName) {
  if (!state.activePinStart) {
    state.activePinStart = { label, pin: pinName };
    $("canvasStatus").textContent = `Wiring from ${label}.${pinName} — click a destination pin (or press Esc to cancel)`;
    renderCanvas();
    return;
  }
  const start = state.activePinStart;
  state.activePinStart = null;
  $("canvasStatus").textContent = "Drag boards to arrange • Click two pins to wire • Drag diamond handle on any wire to route";
  if (start.label === label && start.pin === pinName) {
    renderCanvas();
    return;
  }
  pushUndo();
  const res = await api("/api/wire/parse", {
    method: "POST",
    body: JSON.stringify({
      project: state.project,
      text: `${start.label} ${start.pin} to ${label} ${pinName}`,
      default_color: $("wireColorInput").value,
    }),
  });
  state.project = res.project;
  showToast(`Wired ${start.label}.${start.pin} → ${label}.${pinName}`);
  await syncAllUI();
}

// ---- Drag Interactions (Board, Wire Elbow, Pan, Zoom) ----
function startBoardDrag(e, comp) {
  pushUndo();
  const startX = e.clientX;
  const startY = e.clientY;
  const origX = comp.x;
  const origY = comp.y;

  function onMove(ev) {
    const dx = (ev.clientX - startX) / state.view.scale;
    const dy = (ev.clientY - startY) / state.view.scale;
    comp.x = Math.round((origX + dx) / 6) * 6;
    comp.y = Math.round((origY + dy) / 6) * 6;
    renderCanvas();
  }
  function onUp() {
    window.removeEventListener("mousemove", onMove);
    window.removeEventListener("mouseup", onUp);
  }
  window.addEventListener("mousemove", onMove);
  window.addEventListener("mouseup", onUp);
  renderCanvas();
}

function startWireElbowDrag(e, wire) {
  pushUndo();
  const startX = e.clientX;
  const origDx = wire.elbow_dx || 0;
  function onMove(ev) {
    wire.elbow_dx = Math.round(origDx + (ev.clientX - startX) / state.view.scale);
    renderCanvas();
  }
  function onUp() {
    window.removeEventListener("mousemove", onMove);
    window.removeEventListener("mouseup", onUp);
  }
  window.addEventListener("mousemove", onMove);
  window.addEventListener("mouseup", onUp);
}

function setupCanvasPanZoom() {
  const svg = $("wiringSvg");
  svg.addEventListener("mousedown", (e) => {
    if (e.button !== 0) return;
    state.selectedComp = null;
    svg.classList.add("dragging-pan");
    const sx = e.clientX, sy = e.clientY;
    const otx = state.view.tx, oty = state.view.ty;
    function onMove(ev) {
      state.view.tx = otx + (ev.clientX - sx);
      state.view.ty = oty + (ev.clientY - sy);
      applyViewportTransform();
    }
    function onUp() {
      svg.classList.remove("dragging-pan");
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    }
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    renderCanvas();
  });

  svg.addEventListener("wheel", (e) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.1 : 0.9;
    const next = Math.max(0.35, Math.min(2.6, state.view.scale * factor));
    const rect = svg.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    state.view.tx = mx - ((mx - state.view.tx) * next) / state.view.scale;
    state.view.ty = my - ((my - state.view.ty) * next) / state.view.scale;
    state.view.scale = next;
    applyViewportTransform();
  }, { passive: false });
}

function fitView() {
  if (!state.project.components.length) {
    state.view = { tx: 20, ty: 20, scale: 1 };
    applyViewportTransform();
    return;
  }
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const c of state.project.components) {
    const spec = state.specCache[c.dev_id] || {};
    const w = c.width || (spec.canvas_size && spec.canvas_size.width) || 160;
    const h = c.height || (spec.canvas_size && spec.canvas_size.height) || 140;
    minX = Math.min(minX, c.x - 30);
    minY = Math.min(minY, c.y - 36);
    maxX = Math.max(maxX, c.x + w + 30);
    maxY = Math.max(maxY, c.y + h + 30);
  }
  const rect = $("canvasWrap").getBoundingClientRect();
  const scale = Math.min((rect.width - 40) / Math.max(200, maxX - minX), (rect.height - 40) / Math.max(200, maxY - minY), 1.35);
  state.view.scale = Math.max(0.4, scale);
  state.view.tx = (rect.width - (maxX - minX) * state.view.scale) / 2 - minX * state.view.scale;
  state.view.ty = (rect.height - (maxY - minY) * state.view.scale) / 2 - minY * state.view.scale;
  applyViewportTransform();
}

// ---- Sidebar Renderers ----
function renderDevLibraryList() {
  const wrap = $("devLibList");
  wrap.innerHTML = "";
  for (const item of state.devIndex) {
    const card = document.createElement("div");
    card.className = "lib-card";
    card.innerHTML = `
      <div class="lib-thumb"><img src="/api/dev/${encodeURIComponent(item.id)}/svg" alt="${item.name}" /></div>
      <div class="lib-info">
        <div class="lib-name">${item.name}</div>
        <div class="lib-meta">
          <span class="badge-cat">${item.category}</span>
          ${item.verified ? "" : '<span class="badge-cat badge-draft">DRAFT</span>'}
          <span>${item.pin_count} pins • ${item.logic_level || ""}</span>
        </div>
        <div class="row gap-xs">
          <button class="btn btn-xs btn-primary" data-act="add">+ Add to Project</button>
          <button class="btn btn-xs" data-act="inspect">Pins &amp; Spec</button>
        </div>
      </div>
    `;
    card.querySelector('[data-act="add"]').addEventListener("click", () => addDevToProject(item));
    card.querySelector('[data-act="inspect"]').addEventListener("click", () => openSpecModal(item.id));
    wrap.appendChild(card);
  }
}

async function addDevToProject(item) {
  const spec = await ensureSpecLoaded(item.id);
  const existing = new Set(state.project.components.map((c) => c.label));
  let defLbl = item.default_label || item.id.toUpperCase().slice(0, 5);
  let candidate = defLbl, n = 2;
  while (existing.has(candidate)) candidate = `${defLbl}${n++}`;
  const label = prompt(`Short project label for "${item.name}" (e.g., C3, S3, Bzr, OLED):`, candidate);
  if (!label || !label.trim()) return;
  const clean = label.trim();
  if (existing.has(clean)) {
    showToast(`Label "${clean}" already exists in project!`);
    return;
  }
  pushUndo();
  const cs = spec.canvas_size || { width: 160, height: 140 };
  state.project.components.push({
    label: clean,
    dev_id: item.id,
    x: 120 + (state.project.components.length % 4) * 210,
    y: 90 + Math.floor(state.project.components.length / 4) * 190,
    rotation: 0,
    width: cs.width,
    height: cs.height,
  });
  showToast(`Added ${clean} (${item.name})`);
  await syncAllUI();
}

function renderProjectCompList() {
  const wrap = $("projectCompList");
  wrap.innerHTML = "";
  for (const comp of state.project.components) {
    const spec = state.specCache[comp.dev_id];
    const row = document.createElement("div");
    row.className = "list-row";
    row.innerHTML = `
      <div class="list-row-main">
        <div class="list-row-title">${comp.label} — ${spec ? spec.name : comp.dev_id}</div>
        <div class="list-row-sub">${spec ? `${spec.pins.length} pins • ${spec.logic_level}` : ""} • rot ${comp.rotation || 0}°</div>
      </div>
      <div class="row gap-xs">
        <button class="btn btn-xs" title="Rotate 90°" data-act="rot">↻</button>
        <button class="btn btn-xs" title="Inspect Spec" data-act="spec">ℹ</button>
        <button class="btn btn-xs btn-danger" title="Remove" data-act="del">✕</button>
      </div>
    `;
    row.querySelector('[data-act="rot"]').addEventListener("click", () => {
      pushUndo();
      comp.rotation = ((comp.rotation || 0) + 90) % 360;
      renderProjectCompList();
      renderCanvas();
    });
    row.querySelector('[data-act="spec"]').addEventListener("click", () => openSpecModal(comp.dev_id));
    row.querySelector('[data-act="del"]').addEventListener("click", async () => {
      pushUndo();
      state.project.components = state.project.components.filter((c) => c.label !== comp.label);
      state.project.wires = state.project.wires.filter((w) => w.from_c !== comp.label && w.to_c !== comp.label);
      await syncAllUI();
    });
    wrap.appendChild(row);
  }
}

function renderWireDropdowns() {
  const labels = state.project.components.map((c) => c.label);
  for (const selId of ["selFromComp", "selToComp"]) {
    const sel = $(selId);
    const prev = sel.value;
    sel.innerHTML = labels.map((l) => `<option value="${l}">${l}</option>`).join("");
    if (labels.includes(prev)) sel.value = prev;
    else if (selId === "selToComp" && labels.length > 1) sel.value = labels[1];
  }
  refreshPinDropdowns();
}

function refreshPinDropdowns() {
  for (const [cSel, pSel] of [["selFromComp", "selFromPin"], ["selToComp", "selToPin"]]) {
    const lbl = $(cSel).value;
    const comp = state.project.components.find((c) => c.label === lbl);
    const spec = comp && state.specCache[comp.dev_id];
    const sel = $(pSel);
    const pins = (spec && spec.pins) || [];
    sel.innerHTML = pins.map((p) => `<option value="${p.name}">${p.name} (${p.type || ""})</option>`).join("");
  }
}

function renderWireList() {
  $("wireCountBadge").textContent = String(state.project.wires.length);
  const wrap = $("wireList");
  wrap.innerHTML = "";
  state.project.wires.forEach((w, idx) => {
    const row = document.createElement("div");
    row.className = "list-row";
    row.innerHTML = `
      <span class="color-dot" style="background:${w.color}"></span>
      <div class="list-row-main">
        <div class="list-row-title">${w.from_c}.${w.from_p} → ${w.to_c}.${w.to_p}</div>
        <div class="list-row-sub">${w.note || "No note"}</div>
      </div>
      <button class="btn btn-xs btn-danger" title="Delete Wire">✕</button>
    `;
    row.querySelector("button").addEventListener("click", async () => {
      pushUndo();
      state.project.wires.splice(idx, 1);
      await syncAllUI();
    });
    wrap.appendChild(row);
  });
}

async function refreshErcAndCode() {
  const ercBadge = $("ercCountBadge");
  if (state.project.options.enable_erc) {
    const res = await api("/api/erc", { method: "POST", body: JSON.stringify({ project: state.project }) });
    state.erc = res.erc;
    const { errors, warnings } = state.erc.counts;
    ercBadge.className = "pill " + (errors > 0 ? "pill-err" : warnings > 0 ? "pill-warn" : "pill-ok");
    ercBadge.textContent = errors > 0 ? `${errors}E` : warnings > 0 ? `${warnings}W` : "OK";
  } else {
    state.erc = { ok: true, counts: { errors: 0, warnings: 0, tips: 0 }, issues: [] };
    ercBadge.className = "pill";
    ercBadge.textContent = "OFF";
  }
  renderErcAndBom();

  const codeRes = await api("/api/code", { method: "POST", body: JSON.stringify({ project: state.project }) });
  state.code = codeRes.code;
  $("codePreview").textContent = state.code[state.codeLang] || "";
}

function renderErcAndBom() {
  const wrap = $("ercList");
  wrap.innerHTML = "";
  if (!state.project.options.enable_erc) {
    wrap.innerHTML = '<div class="hint">Electrical Safety Checks are toggled off. Enable them in the Agent tab anytime.</div>';
  } else if (!state.erc.issues.length) {
    wrap.innerHTML = '<div class="erc-item erc-ok"><div class="erc-title">✓ All Electrical Safety Checks Passed</div><div class="erc-detail">No voltage conflicts, short circuits, or missing common grounds detected.</div></div>';
  } else {
    for (const iss of state.erc.issues) {
      const div = document.createElement("div");
      div.className = `erc-item erc-${iss.severity}`;
      div.innerHTML = `<div class="erc-title">[${iss.severity.toUpperCase()}] ${iss.title}</div><div class="erc-detail">${iss.detail}</div>`;
      wrap.appendChild(div);
    }
  }

  // BOM + recommended passives
  const bom = $("bomList");
  bom.innerHTML = "";
  for (const c of state.project.components) {
    const spec = state.specCache[c.dev_id];
    if (!spec) continue;
    const row = document.createElement("div");
    row.className = "list-row";
    row.innerHTML = `<div class="list-row-main"><div class="list-row-title">${c.label}: ${spec.name}</div><div class="list-row-sub">${spec.variant || ""} • ${spec.operating_voltage || ""}</div></div>`;
    bom.appendChild(row);
    for (const p of spec.recommended_passives || []) {
      const pr = document.createElement("div");
      pr.className = "list-row";
      pr.style.borderColor = "#78350F";
      pr.innerHTML = `<div class="list-row-main"><div class="list-row-title" style="color:#FDE68A">+ ${p.qty || 1}× ${p.value} ${p.type}</div><div class="list-row-sub">${p.purpose}</div></div>`;
      bom.appendChild(pr);
    }
  }
}

async function syncAllUI() {
  $("projectNameInput").value = state.project.project_name || "";
  $("optErc").checked = !!state.project.options.enable_erc;
  $("optCleanRails").checked = state.project.options.pdf_clean_power_rails !== false;
  $("optAutoSuggest").checked = !!state.project.options.enable_auto_suggest;
  $("optPdfWorksheet").checked = !!state.project.options.pdf_include_worksheet;
  $("optPdfCode").checked = !!state.project.options.pdf_include_code;
  await ensureAllProjectSpecs();
  renderProjectCompList();
  renderWireDropdowns();
  renderWireList();
  renderCanvas();
  await refreshErcAndCode();
}

// ---- Spec Inspector / Visual Pin Editor & Unsaved Preview Modal ----
let editingSpecObj = null;
let specEditMode = "visual";
let specIsUnsavedPreview = false;

async function refreshLivePreviewSvg() {
  if (!editingSpecObj) return;
  try {
    const res = await api("/api/dev/preview-svg", {
      method: "POST",
      body: JSON.stringify({ spec: editingSpecObj }),
    });
    const uri = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(res.svg)}`;
    $("specPreviewSvg").innerHTML = `<img src="${uri}" alt="${editingSpecObj.name || "Preview"}" />`;
  } catch {}
}

function inferCapsForType(pinType, pinName) {
  const n = (pinName || "").trim().toUpperCase();
  if (pinType === "gnd" || n === "-" || n === "GND") return ["GND"];
  if (pinType === "power") return n.includes("5V") ? ["POWER_5V"] : n.includes("3V") || n.includes("3.3") ? ["POWER_3V3"] : ["POWER_IN"];
  if (pinType === "pwm") return ["PWM_IN"];
  if (pinType === "i2c") return n.includes("SCL") ? ["I2C_SCL"] : ["I2C_SDA"];
  if (pinType === "uart") return n.includes("RX") ? ["UART_RX"] : ["UART_TX"];
  if (pinType === "spi") {
    if (n.includes("MOSI")) return ["SPI_MOSI"];
    if (n.includes("MISO")) return ["SPI_MISO"];
    if (n.includes("SCK") || n.includes("CLK")) return ["SPI_SCK"];
    return ["SPI_CS"];
  }
  return ["GPIO", "DIGITAL_IN"];
}

function renderVisualPinEditor() {
  if (!editingSpecObj) return;
  $("edSpecName").value = editingSpecObj.name || "";
  $("edSpecStyle").value = (editingSpecObj.visual && editingSpecObj.visual.style) || "generic";
  const pins = editingSpecObj.pins || [];
  $("edPinCount").textContent = String(pins.length);
  const wrap = $("edPinRows");
  wrap.innerHTML = "";
  pins.forEach((p, idx) => {
    const row = document.createElement("div");
    row.className = "pin-ed-row";
    row.innerHTML = `
      <input type="text" value="${p.num ?? idx + 1}" title="Pin #" data-f="num" />
      <input type="text" value="${p.name || ""}" placeholder="Pin Name (e.g. R, G, B, -)" data-f="name" />
      <select data-f="side">
        ${["bottom", "left", "right", "top"].map((s) => `<option value="${s}" ${(p.side || "bottom") === s ? "selected" : ""}>${s}</option>`).join("")}
      </select>
      <select data-f="type">
        ${["pwm", "gnd", "power", "gpio", "signal", "i2c", "spi", "uart", "adc", "reset"].map((t) => `<option value="${t}" ${(p.type || "gpio") === t ? "selected" : ""}>${t}</option>`).join("")}
      </select>
      <input type="text" value="${p.voltage || "3.3V-5V"}" placeholder="Voltage" data-f="voltage" />
      <button class="btn btn-xs btn-danger" title="Delete Pin">✕</button>
    `;
    row.querySelectorAll("input, select").forEach((el) => {
      el.addEventListener("change", () => {
        const field = el.dataset.f;
        if (field === "num") p.num = parseInt(el.value, 10) || idx + 1;
        else p[field] = el.value.trim();
        if (field === "type" || field === "name") {
          p.capabilities = inferCapsForType(p.type, p.name);
        }
        $("specJsonEditor").value = JSON.stringify(editingSpecObj, null, 2);
        refreshLivePreviewSvg();
      });
    });
    row.querySelector("button").addEventListener("click", () => {
      editingSpecObj.pins.splice(idx, 1);
      editingSpecObj.pins.forEach((pin, i) => { pin.num = i + 1; });
      $("specJsonEditor").value = JSON.stringify(editingSpecObj, null, 2);
      renderVisualPinEditor();
      refreshLivePreviewSvg();
    });
    wrap.appendChild(row);
  });
}

function syncVisualEditsIntoSpec() {
  if (!editingSpecObj) return;
  editingSpecObj.name = $("edSpecName").value.trim() || editingSpecObj.name;
  editingSpecObj.short_name = editingSpecObj.name.slice(0, 14);
  const prevStyle = (editingSpecObj.visual && editingSpecObj.visual.style) || "generic";
  const nextStyle = $("edSpecStyle").value;
  editingSpecObj.visual = { ...(editingSpecObj.visual || {}), style: nextStyle };
  if (nextStyle !== prevStyle) {
    delete editingSpecObj.visual.pcb_color;
  }
  $("specJsonEditor").value = JSON.stringify(editingSpecObj, null, 2);
  refreshLivePreviewSvg();
}

async function openSpecModal(devId, previewData = null) {
  let spec;
  let previewSvg = null;
  specIsUnsavedPreview = Boolean(previewData && previewData.status === "preview");
  if (previewData && previewData.spec) {
    spec = previewData.spec;
    previewSvg = previewData.svg || null;
  } else {
    spec = await ensureSpecLoaded(devId);
  }
  state.inspectingDevId = spec.id;
  editingSpecObj = JSON.parse(JSON.stringify(spec));
  specEditMode = "visual";
  $("btnSpecModeVisual").classList.add("active");
  $("btnSpecModeJson").classList.remove("active");
  $("specVisualEditor").classList.remove("hidden");
  $("specJsonEditor").classList.add("hidden");
  $("specPreviewBadge")?.classList.toggle("hidden", !specIsUnsavedPreview);

  const isAdmin = !window.IOCloud || !window.IOCloud.state || !window.IOCloud.state.db || window.IOCloud.state.isAdmin;
  $("btnDeleteSpec")?.classList.toggle("hidden", !isAdmin || specIsUnsavedPreview);
  if ($("btnSaveSpecJson")) {
    $("btnSaveSpecJson").textContent = isAdmin
      ? (specIsUnsavedPreview ? "Approve & Save to Official Dev/" : "Save Changes to Official Dev/")
      : "Submit Proposal to Admin for Approval";
  }

  $("specModalTitle").textContent = `${spec.name} (${spec.id})`;
  if (previewSvg) {
    $("specPreviewSvg").innerHTML = `<img src="data:image/svg+xml;charset=utf-8,${encodeURIComponent(previewSvg)}" alt="${spec.name}" />`;
  } else {
    $("specPreviewSvg").innerHTML = `<img src="/api/dev/${encodeURIComponent(spec.id)}/svg?t=${Date.now()}" alt="${spec.name}" />`;
  }
  const srcNote = previewData && previewData.source ? `<div><b>Source:</b> ${previewData.source}</div>` : "";
  $("specMeta").innerHTML = `
    ${srcNote}
    <div><b>Variant:</b> ${spec.variant || "-"}</div>
    <div><b>Voltage:</b> ${spec.operating_voltage || "-"} | <b>Logic:</b> ${spec.logic_level || "-"}</div>
    <div><b>Default Label:</b> ${spec.default_label || "-"} | <b>Pins:</b> ${(spec.pins || []).length}</div>
  `;
  const notesEl = $("specNotes");
  notesEl.innerHTML = "";
  for (const n of spec.notes || []) {
    const li = document.createElement("li");
    li.textContent = n;
    notesEl.appendChild(li);
  }
  for (const s of spec.trusted_sources || []) {
    const li = document.createElement("li");
    li.innerHTML = `Source: <a href="${s.url}" target="_blank" rel="noopener">${s.name || s.url}</a>`;
    notesEl.appendChild(li);
  }
  $("specJsonEditor").value = JSON.stringify(editingSpecObj, null, 2);
  renderVisualPinEditor();
  $("specModal").classList.remove("hidden");
}

// ---- Export Actions ----
async function exportLandscapePdf() {
  state.project.project_name = $("projectNameInput").value.trim() || "Untitled Project";
  if (window.IOCloud && window.IOCloud.state && window.IOCloud.state.profile) {
    const p = window.IOCloud.state.profile;
    state.project.author = `${p.name} (${window.IOCloud.state.isAdmin ? "Admin" : p.role})`;
  }
  showToast("Generating A4 Landscape PDF…");
  const res = await fetch("/api/export/pdf", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project: state.project }),
  });
  if (!res.ok) {
    showToast("PDF export failed!");
    return;
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${(state.project.slug || "wiring-map")}_landscape.pdf`;
  a.click();
  URL.revokeObjectURL(url);
  showToast("Landscape PDF downloaded!");
}

function exportSvgFile() {
  const svgClone = $("wiringSvg").cloneNode(true);
  const blob = new Blob([new XMLSerializer().serializeToString(svgClone)], { type: "image/svg+xml" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${state.project.slug || "wiring-map"}.svg`;
  a.click();
  URL.revokeObjectURL(url);
}

// ---- Event Wiring ----
function bindEvents() {
  // Sidebar tabs
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $(`panel-${btn.dataset.tab}`).classList.add("active");
    });
  });

  $("projectNameInput").addEventListener("input", (e) => {
    state.project.project_name = e.target.value;
  });

  // Options toggles
  const syncOpt = async () => {
    state.project.options.enable_erc = $("optErc").checked;
    state.project.options.pdf_clean_power_rails = $("optCleanRails").checked;
    state.project.options.enable_auto_suggest = $("optAutoSuggest").checked;
    state.project.options.pdf_include_worksheet = $("optPdfWorksheet").checked;
    state.project.options.pdf_include_code = $("optPdfCode").checked;
    renderCanvas();
    await refreshErcAndCode();
  };
  ["optErc", "optCleanRails", "optAutoSuggest", "optPdfWorksheet", "optPdfCode"].forEach((id) => $(id).addEventListener("change", syncOpt));

  // Local AI (Ollama + Internet) settings on main page
  $("optUseOllama")?.addEventListener("change", async () => {
    const enabled = $("optUseOllama").checked;
    await saveAiSettings({ use_ollama: enabled, ollama_model: $("selOllamaModel")?.value || "" });
    showToast(enabled ? "Local Ollama AI enabled (beside Internet)" : "Local Ollama AI disabled (Internet only)");
  });
  $("selOllamaModel")?.addEventListener("change", async () => {
    const model = $("selOllamaModel").value;
    await saveAiSettings({ use_ollama: $("optUseOllama").checked, ollama_model: model });
    showToast(model ? `Local AI model set to ${model}` : "Local AI model set to Auto-detect");
  });
  $("btnRefreshOllama")?.addEventListener("click", async () => {
    await refreshAiSettings();
    showToast(state.aiSettings.running ? `Ollama connected (${(state.aiSettings.models || []).length} model(s))` : "Ollama not detected on localhost:11434");
  });

  // New Project Wizard
  $("btnNewWizard").addEventListener("click", () => $("wizardModal").classList.remove("hidden"));
  $("btnCloseWizard").addEventListener("click", () => $("wizardModal").classList.add("hidden"));
  $("btnCancelWizard").addEventListener("click", () => $("wizardModal").classList.add("hidden"));
  $("btnCreateFromWizard").addEventListener("click", async () => {
    const name = $("wizProjectName").value.trim() || "Untitled Electronics Project";
    const comps = $("wizComponents").value.trim();
    const wires = $("wizWires").value.trim();
    const autoS = $("wizAutoSuggest").checked;
    $("btnCreateFromWizard").disabled = true;
    $("btnCreateFromWizard").textContent = "Building…";
    try {
      const res = await api("/api/project/create", {
        method: "POST",
        body: JSON.stringify({
          project_name: name,
          components_prompt: comps,
          wiring_text: wires,
          auto_suggest: autoS,
          use_ollama: Boolean(state.aiSettings.use_ollama),
          ollama_model: state.aiSettings.ollama_model || "",
        }),
      });
      state.project = res.project;
      $("wizardModal").classList.add("hidden");
      await refreshDevLibrary();
      await refreshProjectList();
      await syncAllUI();
      fitView();
      const logHtml = (res.scout_report || [])
        .map((s) => `<div class="ok">• ${s.name} → ${s.status} (${s.source})</div>`)
        .join("");
      $("agentLog").innerHTML = logHtml;
      window.IOCloud?.notifyProjectJoined(name);
      showToast(`Project "${name}" ready!`);
    } catch (err) {
      showToast(`Error: ${err.message}`);
    } finally {
      $("btnCreateFromWizard").disabled = false;
      $("btnCreateFromWizard").textContent = "Build Project Map";
    }
  });

  // Agent Quick Add Components (cache-first)
  $("btnAgentAddComps").addEventListener("click", async () => {
    const text = $("agentCompPrompt").value.trim();
    if (!text) return showToast("Type one or more components first!");
    const lines = text.split(/[\n,;]+/).map((s) => s.trim()).filter(Boolean);
    $("btnAgentAddComps").disabled = true;
    const log = [];
    pushUndo();
    try {
      for (const chunk of lines) {
        const m = chunk.match(/^(.*?)\s+(?:as|=|:)\s+([A-Za-z0-9_\-]+)$/i);
        const query = m ? m[1].trim() : chunk;
        const customLbl = m ? m[2].trim() : "";
        const res = await api("/api/dev/scout", {
          method: "POST",
          body: JSON.stringify({
            query,
            use_ollama: Boolean(state.aiSettings.use_ollama),
            ollama_model: state.aiSettings.ollama_model || "",
          }),
        });
        const spec = res.spec;
        state.specCache[spec.id] = spec;
        const existing = new Set(state.project.components.map((c) => c.label));
        let lbl = customLbl || spec.default_label || spec.id.toUpperCase().slice(0, 5);
        let n = 2;
        while (existing.has(lbl)) lbl = `${lbl.replace(/\d+$/, "")}${n++}`;
        const cs = spec.canvas_size || { width: 160, height: 140 };
        state.project.components.push({
          label: lbl, dev_id: spec.id, x: 120, y: 120, rotation: 0, width: cs.width, height: cs.height,
        });
        log.push(`<div class="ok">✓ ${lbl} (${spec.name}) — ${res.status} [${res.source}]</div>`);
      }
      const arr = await api("/api/project/arrange", { method: "POST", body: JSON.stringify({ project: state.project }) });
      state.project = arr.project;
      $("agentCompPrompt").value = "";
      $("agentLog").innerHTML = log.join("");
      await refreshDevLibrary();
      await syncAllUI();
      fitView();
    } catch (err) {
      $("agentLog").innerHTML = `<div class="err">Error: ${err.message}</div>`;
    } finally {
      $("btnAgentAddComps").disabled = false;
    }
  });

  // Dev Library Research & Preview (NEVER auto-saves before user inspects/edits!)
  $("btnScoutNew").addEventListener("click", async () => {
    const query = $("scoutQueryInput").value.trim();
    if (!query) return;
    $("btnScoutNew").disabled = true;
    $("btnScoutNew").textContent = "Researching…";
    try {
      const res = await api("/api/dev/scout", {
        method: "POST",
        body: JSON.stringify({
          query,
          save: false,
          use_ollama: Boolean(state.aiSettings.use_ollama),
          ollama_model: state.aiSettings.ollama_model || "",
        }),
      });
      $("scoutQueryInput").value = "";
      if (res.status === "cached") {
        showToast(`Found "${res.spec.name}" already verified in Dev/ (${(res.spec.pins || []).length} pins).`);
        openSpecModal(res.spec.id);
      } else {
        showToast(`Preview ready: ${res.spec.name} (${(res.spec.pins || []).length} pins) — review or edit, then Save!`);
        openSpecModal(res.spec.id, res);
      }
    } catch (err) {
      showToast(`Research failed: ${err.message}`);
    } finally {
      $("btnScoutNew").disabled = false;
      $("btnScoutNew").textContent = "Research & Preview";
    }
  });
  $("libSearchInput").addEventListener("input", refreshDevLibrary);
  $("libCategoryFilter").addEventListener("change", refreshDevLibrary);

  // Spec Modal (Visual Pin Editor + Raw JSON + Delete)
  $("btnCloseSpec").addEventListener("click", () => $("specModal").classList.add("hidden"));
  $("btnSpecModeVisual").addEventListener("click", () => {
    try {
      editingSpecObj = JSON.parse($("specJsonEditor").value);
    } catch {}
    specEditMode = "visual";
    $("btnSpecModeVisual").classList.add("active");
    $("btnSpecModeJson").classList.remove("active");
    $("specVisualEditor").classList.remove("hidden");
    $("specJsonEditor").classList.add("hidden");
    renderVisualPinEditor();
  });
  $("btnSpecModeJson").addEventListener("click", () => {
    syncVisualEditsIntoSpec();
    specEditMode = "json";
    $("btnSpecModeJson").classList.add("active");
    $("btnSpecModeVisual").classList.remove("active");
    $("specVisualEditor").classList.add("hidden");
    $("specJsonEditor").classList.remove("hidden");
  });
  $("edSpecName").addEventListener("change", syncVisualEditsIntoSpec);
  $("edSpecStyle").addEventListener("change", syncVisualEditsIntoSpec);
  $("btnAddPinRow").addEventListener("click", () => {
    if (!editingSpecObj) return;
    editingSpecObj.pins = editingSpecObj.pins || [];
    const nextNum = editingSpecObj.pins.length + 1;
    editingSpecObj.pins.push({
      num: nextNum,
      name: `PIN${nextNum}`,
      aliases: [],
      side: "bottom",
      type: "gpio",
      voltage: "3.3V-5V",
      capabilities: ["GPIO"],
      notes: "",
    });
    $("specJsonEditor").value = JSON.stringify(editingSpecObj, null, 2);
    renderVisualPinEditor();
    refreshLivePreviewSvg();
  });
  $("btnDeleteSpec").addEventListener("click", async () => {
    if (!state.inspectingDevId) return;
    if (!confirm(`Delete "${state.inspectingDevId}" from Dev/ library (local + Cloud)?`)) return;
    await api(`/api/dev/${encodeURIComponent(state.inspectingDevId)}`, { method: "DELETE" });
    if (window.IOCloud && window.IOCloud.state && window.IOCloud.state.isAdmin && window.IOCloud.deleteOfficialDev) {
      try { await window.IOCloud.deleteOfficialDev(state.inspectingDevId); } catch {}
    }
    delete state.specCache[state.inspectingDevId];
    delete state.svgCache[state.inspectingDevId];
    $("specModal").classList.add("hidden");
    await refreshDevLibrary();
    showToast(`Deleted ${state.inspectingDevId} from local & Cloud Dev/`);
  });
  $("btnSaveSpecJson").addEventListener("click", async () => {
    try {
      if (specEditMode === "visual") syncVisualEditsIntoSpec();
      const parsed = JSON.parse($("specJsonEditor").value);
      if (window.IOCloud && window.IOCloud.state && window.IOCloud.state.db && !window.IOCloud.state.isAdmin) {
        await window.IOCloud.submitForApproval(parsed);
        $("specModal").classList.add("hidden");
        showToast(`Submitted "${parsed.name || parsed.id}" to Admin for Dev/ approval!`);
        return;
      }
      const res = await api("/api/dev/save", { method: "POST", body: JSON.stringify({ spec: parsed }) });
      if (window.IOCloud && window.IOCloud.state && window.IOCloud.state.isAdmin && window.IOCloud.state.db) {
        await window.IOCloud.publishOfficialDev(res.spec);
      }
      delete state.svgCache[res.spec.id];
      state.specCache[res.spec.id] = res.spec;
      await refreshDevLibrary();
      await syncAllUI();
      $("specModal").classList.add("hidden");
      showToast(`Saved ${res.spec.name} to Official Dev/ & regenerated SVG!`);
    } catch (err) {
      showToast(`Invalid JSON / Save Error: ${err.message}`);
    }
  });

  // Project Save / Load / Arrange
  $("btnSaveProject").addEventListener("click", async () => {
    state.project.project_name = $("projectNameInput").value.trim() || "Untitled Project";
    const res = await api("/api/project/save", { method: "POST", body: JSON.stringify({ project: state.project }) });
    state.project.slug = res.slug;
    await refreshProjectList();
    showToast(`Saved project "${state.project.project_name}"`);
  });

  $("projectSelect").addEventListener("change", async (e) => {
    const slug = e.target.value;
    if (!slug) return;
    const res = await api(`/api/projects/${encodeURIComponent(slug)}`);
    state.project = res.project;
    await syncAllUI();
    fitView();
    window.IOCloud?.notifyProjectJoined(state.project.project_name);
    showToast(`Loaded "${state.project.project_name}"`);
  });

  $("btnArrange").addEventListener("click", async () => {
    pushUndo();
    const res = await api("/api/project/arrange", { method: "POST", body: JSON.stringify({ project: state.project }) });
    state.project = res.project;
    renderCanvas();
    fitView();
  });

  // Wiring
  $("selFromComp").addEventListener("change", refreshPinDropdowns);
  $("selToComp").addEventListener("change", refreshPinDropdowns);

  $("btnAddWire").addEventListener("click", async () => {
    const fc = $("selFromComp").value, fp = $("selFromPin").value;
    const tc = $("selToComp").value, tp = $("selToPin").value;
    if (!fc || !fp || !tc || !tp) return showToast("Select both devices & pins");
    const note = $("wireNoteInput").value.trim();
    const line = note ? `${fc} ${fp} to ${tc} ${tp} [${note}]` : `${fc} ${fp} to ${tc} ${tp}`;
    pushUndo();
    const res = await api("/api/wire/parse", {
      method: "POST",
      body: JSON.stringify({ project: state.project, text: line, default_color: $("wireColorInput").value }),
    });
    state.project = res.project;
    $("wireNoteInput").value = "";
    await syncAllUI();
  });

  $("btnParseWires").addEventListener("click", async () => {
    const text = $("quickWireText").value.trim();
    if (!text) return;
    pushUndo();
    const res = await api("/api/wire/parse", {
      method: "POST",
      body: JSON.stringify({ project: state.project, text, default_color: $("wireColorInput").value }),
    });
    state.project = res.project;
    const msgs = [];
    if (res.added.length) msgs.push(`<div class="ok">✓ Mapped ${res.added.length} wire(s)</div>`);
    for (const err of res.errors || []) msgs.push(`<div class="err">! ${err}</div>`);
    $("wireFeedback").innerHTML = msgs.join("");
    if (res.added.length && !res.errors.length) $("quickWireText").value = "";
    await syncAllUI();
  });

  const runAutoWire = async () => {
    pushUndo();
    const res = await api("/api/wire/auto", {
      method: "POST",
      body: JSON.stringify({ project: state.project, replace_existing: false }),
    });
    state.project = res.project;
    const log = (res.explanations || []).map((x) => `<div class="ok">• ${x}</div>`).join("");
    $("wireFeedback").innerHTML = log || '<div class="ok">Auto-wiring complete.</div>';
    $("agentLog").innerHTML = log || '<div class="ok">Auto-wiring complete.</div>';
    showToast(`Auto-wired ${res.wires.length} connection(s)!`);
    await syncAllUI();
  };
  $("btnAutoWire").addEventListener("click", runAutoWire);
  $("btnAutoWireQuick").addEventListener("click", runAutoWire);

  $("btnClearWires").addEventListener("click", async () => {
    pushUndo();
    state.project.wires = [];
    await syncAllUI();
  });

  // Code & ERC
  $("btnRunErc").addEventListener("click", refreshErcAndCode);
  document.querySelectorAll(".code-tab").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll(".code-tab").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      state.codeLang = b.dataset.lang;
      $("codePreview").textContent = state.code[state.codeLang] || "";
    });
  });
  $("btnCopyCode").addEventListener("click", async () => {
    await navigator.clipboard.writeText($("codePreview").textContent);
    showToast("Code copied to clipboard!");
  });

  // Canvas toolbar
  $("btnBgDark").addEventListener("click", () => {
    state.canvasTheme = "dark";
    $("canvasWrap").className = "canvas-wrap theme-dark";
    $("canvasBgRect").setAttribute("fill", "url(#gridPatternDark)");
    $("btnBgDark").classList.add("active");
    $("btnBgLight").classList.remove("active");
    renderCanvas();
  });
  $("btnBgLight").addEventListener("click", () => {
    state.canvasTheme = "light";
    $("canvasWrap").className = "canvas-wrap theme-light";
    $("canvasBgRect").setAttribute("fill", "url(#gridPatternLight)");
    $("btnBgLight").classList.add("active");
    $("btnBgDark").classList.remove("active");
    renderCanvas();
  });
  $("btnZoomIn").addEventListener("click", () => { state.view.scale = Math.min(2.6, state.view.scale * 1.15); applyViewportTransform(); });
  $("btnZoomOut").addEventListener("click", () => { state.view.scale = Math.max(0.35, state.view.scale / 1.15); applyViewportTransform(); });
  $("btnFitView").addEventListener("click", fitView);
  $("btnUndo").addEventListener("click", undo);
  $("btnRedo").addEventListener("click", redo);

  // Exports
  $("btnExportPdf").addEventListener("click", exportLandscapePdf);
  $("btnPrintPdf").addEventListener("click", () => {
    const prev = state.canvasTheme;
    if (prev !== "light") $("btnBgLight").click();
    fitView();
    setTimeout(() => {
      window.print();
      if (prev === "dark") $("btnBgDark").click();
    }, 120);
  });
  $("btnExportSvg").addEventListener("click", exportSvgFile);

  // Keyboard shortcuts
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      state.activePinStart = null;
      $("wizardModal").classList.add("hidden");
      $("specModal").classList.add("hidden");
      renderCanvas();
    }
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z") {
      if (document.activeElement.tagName === "INPUT" || document.activeElement.tagName === "TEXTAREA") return;
      e.preventDefault();
      if (e.shiftKey) redo();
      else undo();
    }
  });
}

// ---- Boot ----
async function init() {
  bindEvents();
  setupCanvasPanZoom();

  // Reset search/category filters on boot so Firefox form-restore never hides Dev/ items
  if ($("libSearchInput")) $("libSearchInput").value = "";
  if ($("libCategoryFilter")) $("libCategoryFilter").value = "all";

  // Register cloud-sync & auth listeners BEFORE any await so early events are never missed
  window.addEventListener("io-dev-synced", async () => {
    state.specCache = {};
    state.svgCache = {};
    await refreshDevLibrary();
    await syncAllUI();
    showToast("Synced latest official Dev/ library from Cloud!");
  });

  const handleAuthReady = async () => {
    await refreshDevLibrary();
    if (!state.project.components.length) {
      $("wizardModal").classList.remove("hidden");
    }
  };
  window.addEventListener("io-auth-ready", handleAuthReady);

  let health = {};
  try {
    health = await api("/api/health");
    await refreshDevLibrary();
    await refreshProjectList();
    await refreshAiSettings();
  } catch (err) {
    showToast(`Local server unreachable: ${err.message}`);
    return;
  }

  if (health.initial_project) {
    try {
      const res = await api(`/api/projects/${encodeURIComponent(health.initial_project)}`);
      state.project = res.project;
      await syncAllUI();
      fitView();
      return;
    } catch {}
  }

  await syncAllUI();
  if (window.IOCloud && window.IOCloud.state && window.IOCloud.state.ready) {
    await handleAuthReady();
  }
}

init();
