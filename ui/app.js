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
};

const VIEWS = [
  ["home", "Inicio", "home"],
  ["optimize", "Optimizar", "sliders"],
  ["games", "Juegos", "pad"],
  ["backups", "Back ups", "shield"],
];

let state = null;
let view = "home";
let selected = new Set();
let filter = "Todos";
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
  lazy.observe(box);
  return box;
}

function gameCard(game) {
  return el("button.card", { type: "button", onclick: () => openGame(game), title: game.name },
    art(game), el("strong", null, game.name), el("small", null, game.category));
}

/* -- vistas ------------------------------------------------------------------ */

function viewHome() {
  const recommended = state.modules.filter((m) => m.recommended);
  const fresh = state.games.filter((g) => g.new || g.id === "fivem");
  const count = state.backups.length;
  const stat = (color, ico, title, text) =>
    el("div.stat.glass", null, el("span.badge." + color, null, icon(ico)),
      el("div", null, el("strong", null, title), el("small", null, text)));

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
    el("div.stats", null,
      state.session
        ? stat("green", "pad", state.session, "Perfil de juego activo")
        : stat("blue", "pad", "Sin perfil activo", `${state.games.length} juegos disponibles`),
      stat("orange", "shield", count ? `${count} back up${count > 1 ? "s" : ""}` : "Sin back ups",
        count ? `Último: ${state.backups[0].created.slice(0, 10)}` : "Se crean solos al optimizar"),
      stat("blue", "layers", `${state.modules.length} módulos`, "Activa solo lo que quieras")),
    el("h2.section", null, "Novedades",
      el("button", { type: "button", onclick: () => go("games") }, "Ver todos")),
    el("div.shelf", null, fresh.map(gameCard)),
  ];
}

const presets = {
  "Ninguno": () => [],
  "Recomendado": () => state.modules.filter((m) => m.recommended),
  "Completo": () => state.modules.filter((m) => !m.irreversible),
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
        m.recommended ? el("span.tag.rec", null, "Recomendado") : null,
        m.irreversible ? el("span.tag.warn", null, "Borra archivos") : null),
      el("small", null, m.desc)),
    el("input.switch", { type: "checkbox", value: m.label, checked: selected.has(m.label),
      onchange: (e) => {
        e.target.checked ? selected.add(m.label) : selected.delete(m.label);
        refresh();
      } }));

  const nodes = [
    head("Optimizar", "Elige qué cambiar. Lo que borra archivos no se puede deshacer."),
    el("div.toolbar", null, segmented),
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
    state.groups.map((group) => [
      el("h2.section", null, group),
      el("div.group.glass", null, state.modules.filter((m) => m.group === group).map(row)),
    ]),
    el("div.dock.glass", null, el("span.count", null, count, " seleccionados"), save, run),
  ];
  refresh();
  return nodes;
}

function viewGames() {
  const categories = ["Todos", "Nuevos", ...new Set(state.games.map((g) => g.category))];
  const grid = el("div.games");

  function refresh() {
    const text = query.trim().toLowerCase();
    const found = state.games.filter((g) =>
      (filter === "Todos" || (filter === "Nuevos" ? g.new : g.category === filter)) &&
      g.name.toLowerCase().includes(text));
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
const builders = { home: viewHome, optimize: viewOptimize, games: viewGames, backups: viewBackups };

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
}

window.addEventListener("pywebviewready", start);
