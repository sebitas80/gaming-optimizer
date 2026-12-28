"use strict";

const ICONS = {
  bolt: "M13 2 4 14h7l-1 8 9-12h-7z",
  home: "M3 11 12 3l9 8M5 10v10h5v-6h4v6h5V10",
  sliders: "M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0M16 4v4M10 10v4M18 16v4",
  pad: "M7 7h10a5 5 0 0 1 5 5v1a4 4 0 0 1-7 2.6H9A4 4 0 0 1 2 13v-1a5 5 0 0 1 5-5zM7 10v4M5 12h4M16 11h0M18 13h0",
  shield: "M12 3 4 6v6c0 5 3.4 8 8 9 4.6-1 8-4 8-9V6zM8.5 12l2.5 2.5 4.5-5",
  check: "M5 12.5 10 17l9-10",
  power: "M12 3v9M6.5 6.5a8 8 0 1 0 11 0",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l5 5",
  cross: "M6 6l12 12M18 6 6 18",
  layers: "M12 3 3 8l9 5 9-5zM3 13l9 5 9-5",
  pulse: "M3 12h4l3-8 4 16 3-8h4",
  chart: "M4 20V10M10 20V4M16 20v-7M22 20H2",
  download: "M12 3v12M7 10l5 5 5-5M4 20h16",
};

const VIEWS = [
  ["home", "Inicio", "home"],
  ["optimize", "Optimizar", "sliders"],
  ["games", "Juegos", "pad"],
  ["diagnose", "Diagnóstico", "pulse"],
  ["measure", "Medir FPS", "chart"],
  ["apps", "Instalar", "download"],
  ["backups", "Back ups", "shield"],
];

let state = null;
let view = "home";
let selected = new Set();
let filter = "Todos";
let moduleQuery = "";
let query = "";
const covers = new Map();           // id -> Promise<dataURI|null>

const $ = (s, root = document) => root.querySelector(s);
const api = () => window.pywebview.api;

/* -- ayudas ---------------------------------------------------------------- */

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

/* el("button.btn.primary", {onclick}, "texto", hijo) — siempre como texto, nunca HTML */
function el(spec, props, ...children) {
  const [tag, ...classes] = spec.split(".");
  const node = document.createElement(tag || "div");
  if (classes.length) node.className = classes.join(" ");
  for (const [key, value] of Object.entries(props || {})) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node) node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== false && c !== undefined));
  return node;
}

const button = (cls, text, onclick, ico) =>
  el("button.btn." + cls, { type: "button", onclick }, ico ? icon(ico) : null, text);

function head(title, subtitle, ...actions) {
  return el("header.head", null,
    el("div", null, el("h1", null, title), el("p", null, subtitle)),
    el("div.actions", null, actions));
}

let toastTimer;
function toast(text) {
  const box = $("#toast");
  box.textContent = text;
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (box.hidden = true), 2600);
}

/* -- portadas --------------------------------------------------------------- */

function cover(id) {
  if (!covers.has(id)) covers.set(id, api().cover(id).catch(() => null));
  return covers.get(id);
}

function hue(text) {
  let h = 0;
  for (const c of text) h = (h * 31 + c.charCodeAt(0)) % 360;
  return h;
}

const lazy = new IntersectionObserver((entries) => {
  for (const entry of entries) {
    if (!entry.isIntersecting) continue;
    lazy.unobserve(entry.target);
    cover(entry.target.dataset.id).then((src) => {
      if (src) entry.target.append(el("img", { src, alt: "" }));
    });
  }
}, { rootMargin: "300px" });

function art(game, flags = true) {
  const h = hue(game.name);
  const box = el("div.art", { "data-id": game.id },
    el("div.fallback", null, game.name));
  box.style.background = `linear-gradient(155deg, hsl(${h} 55% 34%), hsl(${(h + 55) % 360} 60% 16%))`;
  if (flags && state.session === game.name) box.append(el("span.flag.live", null, "ACTIVO"));
  else if (flags && game.new) box.append(el("span.flag", null, "NUEVO"));
  if (flags && game.installed) box.append(el("span.flag.own", null, "INSTALADO"));
  lazy.observe(box);
  return box;
}

function gameCard(game) {
  return el("button.card", { type: "button", onclick: () => openGame(game), title: game.name },
    art(game), el("strong", null, game.name), el("small", null, game.category));
}

/* -- diagnostico ------------------------------------------------------------ */

let diag = null;                     // ultimo diagnostico; null = hay que hacerlo
let diagLoading = false;

async function loadDiagnosis() {
  if (diagLoading) return;
  diagLoading = true;
  try {
    diag = await api().diagnose();
  } catch (e) {
    diag = { checks: [], ok: 0, total: 0, cpu: "", gpu: "", error: true };
  }
  diagLoading = false;
  if (view === "home" || view === "diagnose") render();
}

const pending = () => (diag ? diag.checks.filter((c) => c.level === "warn").length : 0);

function runAction(check) {
  const [kind, value] = check.action;
  if (kind === "module") confirmRun([value]);
  else api().open_target(value);
}

function viewDiagnose() {
  const again = button("glass-btn", "Volver a revisar", () => { diag = null; render(); }, "pulse");
  const title = head("Diagnóstico",
    "Problemas reales que frenan un PC. Revisar no cambia nada.", again);
  if (!diag) {
    loadDiagnosis();
    again.disabled = true;
    return [title, el("div.group.glass", null, el("p.empty", null, "Revisando tu PC…"))];
  }
  const share = diag.total ? Math.round((100 * diag.ok) / diag.total) : 0;
  const ring = el("div.ring", null, el("span", null, `${diag.ok}/${diag.total}`));
  ring.style.setProperty("--share", share);
  const names = { ok: ["green", "check"], warn: ["orange", "cross"], info: ["blue", "shield"] };
  return [
    title,
    el("div.score.glass", null, ring,
      el("div", null,
        el("strong", null, diag.error ? "No se pudo revisar el PC"
          : pending() ? `${pending()} cosa${pending() > 1 ? "s" : ""} por mejorar` : "Todo en orden"),
        el("small", null, diag.cpu), el("small", null, diag.gpu))),
    el("div.group.glass", null, diag.checks.map((c) => el("div.row", null,
      el("span.badge." + names[c.level][0], null, icon(names[c.level][1])),
      el("div.info", null, el("strong", null, c.title), el("small", null, c.detail)),
      c.action ? button("glass-btn.small", c.button, () => runAction(c)) : null))),
  ];
}

/* -- medir FPS --------------------------------------------------------------- */

let history = null, runningApps = null, measureSeconds = 60, measureExe = "";

async function loadMeasure() {
  [history, runningApps] = await Promise.all([api().measurements(), api().running_apps()]);
  if (view === "measure") render();
}

function change(now, before) {
  const delta = (100 * (now - before)) / before;
  const cls = Math.abs(delta) < 3 ? "same" : delta > 0 ? "up" : "down";
  return el("span.delta." + cls, null, (delta > 0 ? "+" : "") + delta.toFixed(1) + " %");
}

function comparison() {
  const [now] = history;
  const before = now && history.slice(1).find((m) => m.exe === now.exe);
  if (!before) return null;
  const delta = Math.abs(now.fps - before.fps) / before.fps;
  const column = (label, key) => el("div", null, el("small", null, label),
    el("strong", null, now[key]), change(now[key], before[key]));
  return el("div.compare.glass", null,
    el("h3", null, `${now.exe} · última frente a la anterior`),
    el("div.columns", null, column("FPS medios", "fps"), column("1 % low", "low1"),
      column("0,1 % low", "low01")),
    el("p", null, delta < 0.03
      ? "Menos de un 3 % de diferencia: está dentro de lo que varía una partida a otra."
      : "Repite las dos mediciones en la misma escena antes de darlo por bueno."));
}

function viewMeasure() {
  const title = head("Medir FPS",
    "Mide antes y después de un ajuste, en la misma escena. Así sabes si sirvió.",
    button("glass-btn", "Actualizar lista", () => { runningApps = null; render(); }, "search"));
  if (!history || !runningApps) {
    loadMeasure();
    return [title, el("div.group.glass", null, el("p.empty", null, "Buscando programas abiertos…"))];
  }
  if (!runningApps.some((a) => a.exe === measureExe)) measureExe = runningApps[0]?.exe || "";
  const select = el("select", { "aria-label": "Juego a medir",
    onchange: (e) => (measureExe = e.target.value) },
    runningApps.map((a) => el("option", { value: a.exe, selected: a.exe === measureExe },
      `${a.title.slice(0, 60)}  (${a.exe})`)));
  const seconds = el("div.segmented", null, [30, 60, 120].map((s) =>
    el("button" + (s === measureSeconds ? ".active" : ""), { type: "button", onclick: (e) => {
      measureSeconds = s;
      for (const b of seconds.children) b.classList.toggle("active", b === e.currentTarget);
    } }, `${s} s`)));
  const start = button("primary", "Medir", () =>
    job(() => api().measure(measureExe, measureSeconds, 10)), "chart");
  start.disabled = !measureExe;

  return [
    title,
    el("div.measure.glass", null, select, seconds, start,
      el("p", null, "Tienes 10 segundos para volver al juego. Usa PresentMon de Intel " +
        "(se descarga la primera vez); no toca el juego.")),
    comparison(),
    el("h2.section", null, "Historial"),
    el("div.group.glass", null, history.length ? history.map((m) => el("div.row", null,
      el("span.badge.blue", null, icon("chart")),
      el("div.info", null, el("strong", null, m.exe),
        el("small", null, `${m.date}  ·  ${m.profile ? "perfil " + m.profile : "sin perfil"}`)),
      el("div.figures", null, el("strong", null, `${m.fps} FPS`),
        el("small", null, `1 % low ${m.low1}`)),
      button("danger.small", "Borrar", async () => {
        await api().delete_measurement(m.id);
        history = null;
        render();
      }))) : el("p.empty", null, "Todavía no hay mediciones.")),
  ];
}

/* -- instalar ---------------------------------------------------------------- */

let catalog = null;

function viewApps() {
  const title = head("Instalar", "Launchers y utilidades con un clic, desde los paquetes oficiales (winget).",
    ["nvidia", "amd", "intel"].map((key) => button("glass-btn.small",
      "Drivers " + { nvidia: "NVIDIA", amd: "AMD", intel: "Intel" }[key], () => api().open_target(key))));
  if (!catalog) {
    api().apps().then((data) => { catalog = data; if (view === "apps") render(); });
    return [title];
  }
  const groups = [...new Set(catalog.apps.map((a) => a.group))];
  return [
    title,
    catalog.winget ? null : el("div.group.glass", null, el("p.empty", null,
      "Falta winget. Instala «Instalador de aplicación» desde Microsoft Store.")),
    groups.map((group) => [
      el("h2.section", null, group),
      el("div.group.glass", null, catalog.apps.filter((a) => a.group === group).map((a) => {
        const install = button("glass-btn.small", "Instalar", () =>
          ask(`¿Instalar ${a.name}?`, "Se descarga el paquete oficial con winget y se " +
            "aceptan sus condiciones de uso.", "Instalar", () => job(() => api().install_app(a.id))),
          "download");
        install.disabled = !catalog.winget;
        return el("div.row", null,
          el("div.info", null, el("strong", null, a.name), el("small", null, a.desc)), install);
      })),
    ]),
  ];
}

/* -- medidores en vivo -------------------------------------------------------- */

let meterBusy = false;

function meters() {
  const meter = (id, label) => el("div.meter.glass", { id: "m-" + id },
    el("small", null, label), el("strong", null, "–"), el("div.bar", null, el("i")),
    el("span", null, "\u00a0"));
  return el("div.meters", null, meter("cpu", "Procesador"), meter("ram", "Memoria"),
    meter("gpu", "Gráfica"), meter("disk", "Disco del sistema"));
}

function setMeter(id, percent, text, extra = "\u00a0") {
  const box = $("#m-" + id);
  if (!box) return;
  box.querySelector("strong").textContent = text;
  box.querySelector("i").style.width = (percent ?? 0) + "%";
  box.querySelector("span").textContent = extra;
}

async function tick() {
  if (view !== "home" || document.hidden || meterBusy || !api().live) return;
  meterBusy = true;
  try {
    const now = await api().live();
    setMeter("cpu", now.cpu, now.cpu === null ? "–" : now.cpu + " %");
    setMeter("ram", now.ram, now.ram + " %", now.ram_gb + " GB en uso");
    setMeter("gpu", now.gpu?.load, now.gpu ? now.gpu.load + " %" : "–",
      now.gpu ? now.gpu.temp + " °C" : "Solo NVIDIA");
    setMeter("disk", now.disk, now.disk + " %", "ocupado");
  } finally {
    meterBusy = false;
  }
}

/* -- vistas ------------------------------------------------------------------ */

function viewHome() {
  const recommended = state.modules.filter((m) => m.recommended);
  const fresh = state.games.filter((g) => g.new || g.id === "fivem").slice(0, 12);
  const count = state.backups.length;
  const stat = (color, ico, title, text) =>
    el("div.stat.glass", null, el("span.badge." + color, null, icon(ico)),
      el("div", null, el("strong", null, title), el("small", null, text)));

  if (!diag) loadDiagnosis();
  return [
    el("section.hero.glass", null,
      el("div", null,
        el("h1", null, "Tu PC, listo ", el("span", null, "para jugar.")),
        el("p", null, `Aplica ${recommended.length} ajustes recomendados, todos reversibles. ` +
          "Cada cambio queda guardado antes de hacerse."),
        el("div.actions", null,
          button("primary.big", "Optimización recomendada",
            () => confirmRun(recommended.map((m) => m.label)), "bolt"),
          button("glass-btn.big", "Elegir juego", () => go("games"), "pad"))),
      el("div.orb", null, icon("bolt"))),
    meters(),
    el("div.stats", null,
      state.session
        ? stat("green", "pad", state.session, "Perfil de juego activo")
        : stat("blue", "pad", "Sin perfil activo", `${state.games.length} juegos disponibles`),
      stat("orange", "shield", count ? `${count} back up${count > 1 ? "s" : ""}` : "Sin back ups",
        count ? `Último: ${state.backups[0].created.slice(0, 10)}` : "Se crean solos al optimizar"),
      el("button.statlink", { type: "button", onclick: () => go("diagnose") },
        stat(pending() ? "orange" : "green", "pulse",
          !diag ? "Revisando…" : pending() ? `${pending()} por mejorar` : "Todo en orden",
          "Diagnóstico del PC"))),
    el("h2.section", null, "Novedades",
      el("button", { type: "button", onclick: () => go("games") }, "Ver todos")),
    el("div.shelf", null, fresh.map(gameCard)),
  ];
}

/* lo que un preset puede activar solo: sin riesgos, sin borrar y con algun respaldo */
const targets = (m, tag) => m.tags.includes(tag) && m.available && !m.fix && !m.irreversible &&
  m.evidence !== "no";

const presets = {
  "Ninguno": () => [],
  "Recomendado": () => state.modules.filter((m) => m.recommended && m.available),
  "Input lag": () => state.modules.filter((m) => targets(m, "lag")),
  "FPS": () => state.modules.filter((m) => targets(m, "fps")),
  "Completo": () => state.modules.filter((m) => !m.irreversible && !m.fix && m.available),
};

function currentPreset() {
  return Object.keys(presets).find((name) => {
    const set = presets[name]();
    return set.length === selected.size && set.every((m) => selected.has(m.label));
  });
}

function viewOptimize() {
  const count = el("strong");
  const run = button("primary", "Ejecutar", () => confirmRun([...selected]), "bolt");
  const save = button("glass-btn", "Guardar config", askConfigName);
  const segmented = el("div.segmented", null, Object.keys(presets).map((name) =>
    el("button", { type: "button", "data-preset": name, onclick: () => {
      selected = new Set(presets[name]().map((m) => m.label));
      document.querySelectorAll(".switch").forEach((s) => (s.checked = selected.has(s.value)));
      refresh();
    } }, name)));

  function refresh() {
    count.textContent = `${selected.size} módulo${selected.size === 1 ? "" : "s"}`;
    run.disabled = save.disabled = !selected.size;
    const active = currentPreset();
    for (const b of segmented.children) b.classList.toggle("active", b.dataset.preset === active);
  }

  const row = (m) => el("label.row", null,
    el("div.info", null,
      el("strong", null, m.title,
        m.applied ? el("span.tag.on", null, "✓ Ya activo") : null,
        m.available ? null : el("span.tag.pc", null, "No aplica aquí"),
        m.tags.includes("lag") ? el("span.tag.lag", null, "Input lag") : null,
        m.tags.includes("fps") ? el("span.tag.fps", null, "FPS") : null,
        m.recommended ? el("span.tag.rec", null, "Recomendado") : null,
        m.evidence ? el("span.tag." + m.evidence, null,
          { doc: "Documentado", pc: "Según el PC", no: "Sin pruebas" }[m.evidence]) : null,
        m.irreversible ? el("span.tag.warn", null, "Borra archivos") : null),
      el("small", null, m.desc)),
    el("input.switch", { type: "checkbox", value: m.label, checked: selected.has(m.label),
      disabled: !m.available,
      onchange: (e) => {
        e.target.checked ? selected.add(m.label) : selected.delete(m.label);
        if (e.target.checked && m.conflicts && selected.delete(m.conflicts)) {
          document.querySelectorAll(".switch").forEach((s) => (s.checked = selected.has(s.value)));
        }
        refresh();
      } }));

  const sections = state.groups.map((group) => {
    const modules = state.modules.filter((m) => m.group === group);
    const rows = modules.map(row);
    const box = el("section", null, el("h2.section", null, group), el("div.group.glass", null, rows));
    return { box, modules, rows };
  });
  const nothing = el("p.empty", { hidden: true }, "Ningún módulo coincide.");
  function search() {
    const text = moduleQuery.trim().toLowerCase();
    for (const { box, modules, rows } of sections) {
      modules.forEach((m, i) => (rows[i].hidden =
        !`${m.title} ${m.desc} ${m.group}`.toLowerCase().includes(text)));
      box.hidden = rows.every((r) => r.hidden);
    }
    nothing.hidden = sections.some((s) => !s.box.hidden);
  }
  const finder = el("label.search", null, icon("search"),
    el("input", { type: "search", placeholder: "Buscar módulo", value: moduleQuery,
      "aria-label": "Buscar módulo",
      oninput: (e) => { moduleQuery = e.target.value; search(); } }));
  search();

  const nodes = [
    head("Optimizar", "Elige qué cambiar. Lo que borra archivos no se puede deshacer."),
    el("div.toolbar", null, segmented, finder),
    state.configs.length ? el("div.chips", { style: "margin-top:12px" }, state.configs.map((c) =>
      el("span.chip", null,
        el("button", { type: "button", onclick: () => {
          selected = new Set(c.modules.filter((l) => state.modules.some((m) => m.label === l)));
          render();
          toast(`Config "${c.name}" cargada`);
        } }, c.name), " ",
        el("button", { type: "button", title: "Eliminar config", onclick: () =>
          ask(`¿Eliminar la config "${c.name}"?`, "", "Eliminar", async () => {
            await api().delete_config(c.name);
            await reload();
          }, true) }, "×")))) : null,
    sections.map((s) => s.box),
    nothing,
    el("div.dock.glass", null, el("span.count", null, count, " seleccionados"), save, run),
  ];
  refresh();
  return nodes;
}

function viewGames() {
  const categories = ["Todos",
    ...(state.games.some((g) => g.installed) ? ["Instalados"] : []),
    "Nuevos", ...new Set(state.games.map((g) => g.category))];
  const grid = el("div.games");

  function refresh() {
    const text = query.trim().toLowerCase();
    const found = state.games.filter((g) =>
      (filter === "Todos" || (filter === "Nuevos" ? g.new
        : filter === "Instalados" ? g.installed : g.category === filter)) &&
      g.name.toLowerCase().includes(text))
      .sort((a, b) => b.installed - a.installed || a.name.localeCompare(b.name));
    grid.replaceChildren(...(found.length ? found.map(gameCard)
      : [el("p.empty", null, "No hay juegos con ese nombre.")]));
  }

  const chips = el("div.chips", null, categories.map((name) =>
    el("button.chip", { type: "button", onclick: (e) => {
      filter = name;
      for (const c of chips.children) c.classList.toggle("active", c === e.currentTarget);
      refresh();
    }, className: "chip" + (name === filter ? " active" : "") }, name)));

  const search = el("label.search", null, icon("search"),
    el("input", { type: "search", placeholder: "Buscar juego", value: query,
      "aria-label": "Buscar juego",
      oninput: (e) => { query = e.target.value; refresh(); } }));

  refresh();
  return [
    head("Juegos", "Perfiles temporales: se revierten solos al reiniciar.", search),
    chips,
    grid,
  ];
}

function viewBackups() {
  const rows = state.backups.map((b) => el("div.row", null,
    el("span.badge." + (b.label === "manual" ? "blue" : "orange"), null, icon("shield")),
    el("div.info", null,
      el("strong", null, b.label === "manual" ? "Back up manual"
        : b.label.startsWith("game-session:") ? "Perfil de " + gameName(b.label.slice(13))
        : b.label || "Optimización"),
      el("small", null, `${b.created}  ·  ${b.count} valores  ·  back_up${b.number}`)),
    button("glass-btn.small", "Restaurar", () =>
      ask("¿Restaurar este back up?", "Se revierte solo lo que este back up contiene.",
        "Restaurar", () => job(() => api().restore_backup(b.number)))),
    button("danger.small", "Eliminar", () =>
      ask(`¿Eliminar back_up${b.number}?`, "No podrás restaurar desde él.", "Eliminar",
        async () => { await api().delete_backup(b.number); await reload(); }, true))));

  const original = button("glass-btn", "Restaurar original", () =>
    ask("¿Volver a la configuración original?",
      "Registro, servicios y plan de energía vuelven a como estaban antes de optimizar. " +
      "Los archivos borrados por las limpiezas no se recuperan.",
      "Restaurar", () => job(() => api().restore_original())), "power");
  original.disabled = !state.has_original;

  return [
    head("Back ups", "El estado anterior a cada cambio, guardado en la carpeta back_ups.",
      original,
      button("primary", "Crear back up", () => job(() => api().create_backup()), "shield")),
    rows.length ? el("div.group.glass", null, rows)
      : el("div.group.glass", null, el("p.empty", null,
          "Todavía no hay back ups. Se crean solos cuando optimizas.")),
  ];
}

const gameName = (id) => (state.games.find((g) => g.id === id) || { name: id }).name;
const builders = { home: viewHome, optimize: viewOptimize, games: viewGames, backups: viewBackups,
  diagnose: viewDiagnose, measure: viewMeasure, apps: viewApps };

function render() {
  $("#version").textContent = "Versión " + state.version;
  for (const b of $("#nav").children) b.classList.toggle("active", b.dataset.view === view);
  $("#sessionPill").hidden = !state.session;
  $("#sessionName").textContent = state.session;
  const main = $("#main");
  const scroll = main.dataset.view === view ? main.scrollTop : 0;
  lazy.disconnect();
  main.dataset.view = view;
  main.replaceChildren(el("div.view", null, builders[view]()));
  main.scrollTop = scroll;
  tick();
}

function go(name) { view = name; render(); }

async function reload() {
  state = await api().state();
  render();
}

/* -- hojas ------------------------------------------------------------------- */

let sheetLocked = false;

function sheet(node, locked = false) {
  sheetLocked = locked;
  const overlay = $("#overlay");
  overlay.replaceChildren(node);
  overlay.hidden = false;
  node.tabIndex = -1;
  node.focus({ preventScroll: true });
}

function closeSheet() {
  sheetLocked = false;
  $("#overlay").hidden = true;
  $("#overlay").replaceChildren();
}

function ask(title, text, action, onyes, danger = false, extra = null) {
  sheet(el("div.sheet.glass", { role: "dialog" },
    el("h2", null, title),
    text ? el("p", null, text) : null,
    extra,
    el("div.foot", null,
      button("glass-btn", "Cancelar", closeSheet),
      button(danger ? "danger" : "primary", action, () => { closeSheet(); onyes(); }))));
}

function confirmRun(labels) {
  const chosen = state.modules.filter((m) => labels.includes(m.label));
  const lost = chosen.filter((m) => m.irreversible);
  const note = lost.length ? el("div.lost", null,
    el("strong", null, "Borran archivos y no se pueden deshacer:"),
    lost.map((m) => el("div", null, "• " + m.title))) : null;
  ask(`¿Aplicar ${chosen.length} módulo${chosen.length === 1 ? "" : "s"}?`,
    "Se guarda un back up antes de cada cambio." +
      (state.session ? " La sesión de juego activa se revierte primero." : ""),
    "Aplicar", () => job(() => api().run_modules(labels)), false, note);
}

function askConfigName() {
  const input = el("input", { type: "text", placeholder: "Nombre de la configuración", maxLength: 60 });
  const save = async () => {
    if (!input.value.trim()) return input.focus();
    const ok = await api().save_config(input.value, [...selected]);
    closeSheet();
    toast(ok ? "Configuración guardada" : "Ese nombre no sirve");
    if (ok) await reload();
  };
  input.addEventListener("keydown", (e) => e.key === "Enter" && save());
  sheet(el("div.sheet.glass", { role: "dialog" },
    el("h2", null, "Guardar configuración"),
    el("p", null, `${selected.size} módulos seleccionados.`),
    input,
    el("div.foot", null, button("glass-btn", "Cancelar", closeSheet), button("primary", "Guardar", save))));
  input.focus();
}

function openGame(game) {
  const active = state.session === game.name;
  const backdrop = el("div.backdrop");
  cover(game.id).then((src) => src && (backdrop.style.backgroundImage = `url("${src}")`));
  const picture = art(game, false);
  sheet(el("div.sheet.game.glass", { role: "dialog" },
    backdrop,
    picture,
    el("div.body", null,
      el("h2", null, game.name),
      el("p.meta", null, game.category + (active ? "  ·  Perfil activo" : "")),
      el("ul.scroll", null, game.tweaks.map((t) =>
        el("li" + (t.reboot ? ".reboot" : ""), null, icon(t.reboot ? "power" : "check"),
          el("span", null, t.text + (t.reboot ? " · tras reiniciar" : ""))))),
      el("p.note", null, game.reboot
        ? "Reinicia para activar lo marcado en naranja. El perfil dura ese arranque y se revierte en el segundo reinicio."
        : "Se revierte solo al reiniciar el PC."),
      el("div.foot", null,
        button("glass-btn", "Cerrar", closeSheet),
        active
          ? button("danger", "Revertir ahora", () => { closeSheet(); job(() => api().revert_game()); })
          : button("primary", "Activar perfil", () => {
              closeSheet();
              job(() => api().activate_game(game.id));
            }, "bolt")))));
}

/* -- trabajos ------------------------------------------------------------------ */

function lineClass(line) {
  if (line.startsWith("OK")) return "ok";
  if (line.startsWith("ERR")) return "err";
  if (line.startsWith("[BAK")) return "bak";
  if (line.startsWith("--")) return "hdr";
  return "";
}

async function job(start) {
  if (!(await start())) return toast("Hay otro proceso en marcha");
  const title = el("h2", null, "Trabajando…");
  const status = el("p", null, " ");
  const bar = el("div.progress", null, el("i"));
  const log = el("div.log.scroll");
  const foot = el("div.foot");
  sheet(el("div.sheet.job.glass", { role: "dialog" }, title, status, bar, log, foot), true);

  let seen = 0;
  for (;;) {
    const s = await api().poll(seen);
    seen = s.total;
    for (const line of s.lines) log.append(el("div." + (lineClass(line) || "line"), null, line));
    if (s.lines.length) log.scrollTop = log.scrollHeight;
    title.textContent = s.title;
    status.textContent = s.status || " ";
    if (s.result) {
      bar.remove();
      title.textContent = s.result.ok ? "Completado" : "Revisa esto";
      status.replaceWith(el("div.result", null,
        el("span.badge." + (s.result.ok ? "green" : "orange"), null,
          icon(s.result.ok ? "check" : "cross")),
        el("span", null, s.result.message)));
      foot.append(button("primary", "Listo", closeSheet));
      sheetLocked = false;
      state = await api().state();
      diag = history = null;          // pueden haber cambiado
      render();
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
}

/* -- arranque -------------------------------------------------------------------- */

async function start() {
  document.querySelectorAll("[data-icon]").forEach((n) => n.append(icon(n.dataset.icon)));
  $("#nav").append(...VIEWS.map(([id, label, ico]) =>
    el("button", { type: "button", "data-view": id, onclick: () => go(id) }, icon(ico), label)));
  $("#revertBtn").addEventListener("click", () =>
    ask("¿Revertir el perfil ahora?", "Lo que se lee al arrancar termina de revertirse al reiniciar.",
      "Revertir", () => job(() => api().revert_game())));
  $("#overlay").addEventListener("mousedown", (e) => {
    if (e.target.id === "overlay" && !sheetLocked) closeSheet();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !sheetLocked) closeSheet();
  });
  await reload();
  setInterval(tick, 2000);
}

window.addEventListener("pywebviewready", start);
