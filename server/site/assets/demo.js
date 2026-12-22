// A small imitation of the Valcon desktop. All answers are scripted.
"use strict";
(() => {
  const themes = window.VALCON_THEMES;
  const order = ["dark", "light", "arctic", "forest", "violet", "crimson"];
  const desk = document.getElementById("desktop");
  const small = () => desk.clientWidth < 700;

  function el(tag, attributes = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attributes))
      name.startsWith("on") ? node.addEventListener(name.slice(2), value) : node.setAttribute(name, value);
    node.append(...children);
    return node;
  }
  const icon = path => {
    const span = document.createElement("span");
    span.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${path}</svg>`;
    return span.firstChild;
  };

  // Top bar
  const clock = el("span");
  const tick = () => clock.textContent = new Date().toLocaleString("en-US", { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).replace(/,([^,]*)$/, " $1");
  tick(); setInterval(tick, 15000);
  desk.append(el("div", { class: "d-bar" }, el("span", {}, el("i", { class: "d-logo" }), "Valcon OS"), clock, el("span", {}, "Browser demo")));

  // Windows
  const windows = {};
  let top = 10, tiling = false;
  const dock = el("div", { class: "dock", role: "toolbar", "aria-label": "Dock" });

  function raise(w) { w.node.style.zIndex = ++top; }
  function sync() {
    for (const w of Object.values(windows)) {
      w.button.classList.toggle("open", !w.node.hidden);
      w.button.setAttribute("aria-pressed", String(!w.node.hidden));
    }
    if (tiling) tile();
  }
  function show(id, focus = true) {
    const w = windows[id];
    w.node.hidden = false; raise(w); sync();
    if (focus) (w.node.querySelector("input") || w.node.querySelector("button")).focus({ preventScroll: true });
  }
  function hide(id) { windows[id].node.hidden = true; sync(); windows[id].button.focus({ preventScroll: true }); }
  function put(w, x, y, width, height) {
    Object.assign(w.node.style, { left: `${x}px`, top: `${y}px`, width: `${width}px`, height: `${height}px` });
  }
  function arrange() {
    const W = desk.clientWidth, H = desk.clientHeight;
    if (small()) {
      for (const [i, w] of Object.values(windows).entries()) put(w, 10 + i * 4, 44 + i * 12, W - 28, H - 170);
      return;
    }
    put(windows.terminal, W * .05, H * .3, Math.min(W * .5, 640), Math.min(H * .48, 350));
    put(windows.customize, W * .6, H * .12, Math.min(W * .34, 420), Math.min(H * .66, 440));
    put(windows.assistant, W * .52, H * .34, Math.min(W * .4, 440), Math.min(H * .46, 330));
  }
  function tile() {
    const open = Object.values(windows).filter(w => !w.node.hidden);
    const W = desk.clientWidth - 20, H = desk.clientHeight - 32 - 96, gap = 10;
    open.forEach((w, i) => {
      if (small()) return put(w, 10, 42 + i * H / open.length, W, H / open.length - gap);
      if (open.length === 1) return put(w, 10, 42, W, H);
      if (i === 0) return put(w, 10, 42, W / 2 - gap / 2, H);
      const rows = open.length - 1, height = (H - gap * (rows - 1)) / rows;
      put(w, 10 + W / 2 + gap / 2, 42 + (i - 1) * (height + gap), W / 2 - gap / 2, height);
    });
  }
  function setTiling(on) {
    tiling = on; tileButton.setAttribute("aria-pressed", String(on)); tileButton.textContent = on ? "On" : "Off";
    on ? tile() : arrange();
  }

  function add(id, title, picture, body) {
    const bar = el("div", { class: "win-title" }, el("span", {}, title),
      el("button", { type: "button", "aria-label": `Close ${title}`, onclick: () => hide(id) }, "×"));
    const node = el("section", { class: "win", "aria-label": title }, bar, body);
    node.addEventListener("pointerdown", () => raise(w));
    bar.addEventListener("pointerdown", event => {
      if (event.target.closest("button") || tiling) return;
      const x = event.clientX - node.offsetLeft, y = event.clientY - node.offsetTop;
      const move = e => {
        node.style.left = `${Math.min(desk.clientWidth - 80, Math.max(80 - node.offsetWidth, e.clientX - x))}px`;
        node.style.top = `${Math.min(desk.clientHeight - 60, Math.max(32, e.clientY - y))}px`;
      };
      const stop = () => { bar.removeEventListener("pointermove", move); };
      bar.setPointerCapture(event.pointerId);
      bar.addEventListener("pointermove", move);
      bar.addEventListener("pointerup", stop, { once: true });
      bar.addEventListener("pointercancel", stop, { once: true });
    });
    const button = el("button", { type: "button", "aria-label": title, title, onclick: () => {
      node.hidden || +node.style.zIndex < top ? show(id) : hide(id);
    } }, picture);
    const w = windows[id] = { node, button };
    dock.append(button); desk.append(node);
  }

  // Themes
  function setTheme(id) {
    const t = themes[id];
    desk.dataset.theme = id;
    const names = { window: "window", view: "view", button: "button", text: "text", muted: "muted", accent: "accent", on_accent: "on" };
    for (const [key, name] of Object.entries(names)) desk.style.setProperty(`--d-${name}`, t[key]);
    desk.style.backgroundImage = `url(/assets/wallpaper-${id}.webp)`;
    for (const b of swatches.children) b.setAttribute("aria-pressed", String(b.dataset.id === id));
  }
  const swatches = el("div", { class: "swatches" });
  for (const id of order)
    swatches.append(el("button", { type: "button", "data-id": id, onclick: () => setTheme(id) },
      el("img", { src: `/assets/wallpaper-${id}.webp`, alt: "", loading: "lazy", width: 160, height: 90 }), themes[id].name));
  const tileButton = el("button", { type: "button", class: "toggle", "aria-pressed": "false", onclick: () => setTiling(!tiling) }, "Off");

  // Terminal
  const log = el("div", { "aria-live": "polite" });
  const input = el("input", { type: "text", "aria-label": "Type a command", autocomplete: "off", autocapitalize: "none", spellcheck: "false" });
  const form = el("form", {}, el("span", { class: "prompt" }, "valcon@valcon:~$"), input);
  const terminal = el("div", { class: "win-body term" },
    el("div", { class: "greeting" }, el("i", { class: "d-logo" }), el("pre", {}, "Valcon OS 0.1.0-alpha\nDeveloped by CAZO NET\nDebian 13.8   x86_64")),
    log, form);
  terminal.addEventListener("click", () => { if (!String(getSelection())) input.focus({ preventScroll: true }); });
  const print = text => log.append(el("pre", {}, text));
  const commands = {
    help: () => "Try one of these:\n  valcon-info                      the system’s identity\n  valcon-desktop theme forest      dark, light, arctic, forest, violet, crimson\n  valcon-desktop tiling on         arrange the windows\n  systemctl --failed               services with a problem\n  clear",
    "valcon-info": () => "Valcon OS 0.1.0-alpha\nDeveloped by CAZO NET\nArchitecture: x86_64\nBase: Debian 13.8\nKernel: 6.12.122+deb13-amd64",
    "systemctl --failed": () => "0 loaded units listed.",
    whoami: () => "valcon",
    ls: () => "Desktop  Documents  Downloads  Pictures",
    pwd: () => "/home/valcon",
    clear: () => { log.textContent = ""; },
  };
  const history = [];
  let at = 0;
  function run(line) {
    const command = line.trim().replace(/\s+/g, " ");
    log.append(el("pre", {}, el("span", { class: "prompt" }, "valcon@valcon:~$ "), line));
    if (!command) return;
    history.push(line); at = history.length;
    let match;
    if (Object.hasOwn(commands, command)) { const out = commands[command](); if (out) print(out); }
    else if ((match = command.match(/^valcon-desktop theme( \w+)?$/))) {
      const id = (match[1] || "").trim();
      if (id === "next") setTheme(order[(order.indexOf(desk.dataset.theme) + 1) % order.length]);
      else if (order.includes(id)) setTheme(id);
      else print(`Themes: ${order.join(", ")}`);
    }
    else if ((match = command.match(/^valcon-desktop tiling (on|off|toggle)$/))) setTiling(match[1] === "toggle" ? !tiling : match[1] === "on");
    else print(`This demo doesn’t know “${command}”. Type help for the ones it does.`);
  }
  form.addEventListener("submit", event => {
    event.preventDefault(); run(input.value); input.value = ""; terminal.scrollTop = terminal.scrollHeight;
  });
  input.addEventListener("keydown", event => {
    if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
    event.preventDefault();
    at = Math.min(history.length, Math.max(0, at + (event.key === "ArrowUp" ? -1 : 1)));
    input.value = history[at] || "";
  });
  print("Type help to see what this demo can do.");

  add("terminal", "Terminal", icon('<rect x="2.5" y="4" width="19" height="16" rx="2"/><path d="M6.5 9l3 3-3 3M12.5 15.5h5"/>'), terminal);
  add("customize", "Customize", icon('<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>'),
    el("div", { class: "win-body" }, el("strong", {}, "Theme"), swatches,
      el("div", { class: "row" }, el("span", {}, "Arrange windows side by side"), tileButton)));
  const falcon = el("i", { class: "d-logo" });
  add("assistant", "Valcon AI (in testing)", falcon, el("div", { class: "win-body" },
    el("p", { class: "bubble me" }, "Any failed services?"),
    el("p", { class: "bubble" }, "No failed services. All loaded units passed this check.", el("code", {}, "systemctl --failed")),
    el("p", { class: "win-foot" }, "An example conversation. The real assistant runs on your own computer and asks before it runs a command. It is not in the image yet.")));
  desk.append(dock);

  setTheme("dark"); arrange();
  windows.assistant.node.hidden = true;
  if (small()) windows.customize.node.hidden = true;
  sync();
  let width = desk.clientWidth;
  addEventListener("resize", () => { if (desk.clientWidth !== width) { width = desk.clientWidth; tiling ? tile() : arrange(); } });
})();
