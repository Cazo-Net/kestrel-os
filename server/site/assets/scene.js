// The opening flight, and the night sky that shows a company's hosts as stars.
"use strict";
(() => {
  const root = document.documentElement;
  root.classList.add("js");
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
  const ease = x => { x = clamp(x); return x * x * (3 - 2 * x); };
  const mix = (a, b, t) => a + (b - a) * t;

  // The same sky for every visitor
  let seed = 41;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;

  const flight = document.querySelector(".flight");
  const scene = document.getElementById("scene");
  const starsCanvas = document.getElementById("stars");
  const sky = document.querySelector(".sky");
  const map = document.getElementById("map");

  function fit(canvas) {
    const scale = Math.min(devicePixelRatio || 1, 2);
    const w = canvas.clientWidth, h = canvas.clientHeight;
    canvas.width = w * scale; canvas.height = h * scale;
    const context = canvas.getContext("2d");
    context.setTransform(scale, 0, 0, scale, 0, 0);
    return [context, w, h];
  }

  const dust = Array.from({ length: 190 }, () => [random(), random(), .4 + random() * 1.1, .2 + random() * .6]);
  function drawDust(context, w, h, strength = 1) {
    context.fillStyle = "#FFF0D9";
    for (const [x, y, r, a] of dust) {
      context.globalAlpha = a * strength;
      context.beginPath(); context.arc(x * w, y * h, r, 0, 7); context.fill();
    }
    context.globalAlpha = 1;
  }

  // Hosts. Names are for the reserved domain example.com.
  const names = ["www", "mail", "vpn", "staging", "api", "old-shop", "files", "dev", "login", "test", "blog", "intranet"];
  const hosts = names.map((name, i) => {
    const turn = i / names.length * Math.PI * 2 + (random() - .5) * .3;
    return { name, parent: -1, turn, far: .5 + random() * .16, weak: [3, 5, 9].includes(i) };
  });
  names.forEach((_, i) => {
    for (let k = 0; k < 4; k++)
      hosts.push({ parent: i, turn: hosts[i].turn + (k - 1.5) * .125 + (random() - .5) * .05, far: hosts[i].far + .17 + random() * .27, weak: random() < .07 });
  });
  const proven = 5;                      // old-shop

  let view = [];
  function layout() {
    view = fit(map);
    const [, w, h] = view;
    const wide = w > 760;
    const cx = wide ? w * .67 : w * .5, cy = wide ? h * .53 : h * .34;
    const size = wide ? Math.min(w * .33, h * .47) : Math.min(w * .5, h * .28);
    Object.assign(layout, { cx, cy, size, wide });
    for (const host of hosts) {
      host.x = cx + Math.cos(host.turn) * host.far * size;
      host.y = cy + Math.sin(host.turn) * host.far * size;
    }
  }

  function draw(step) {
    const [g, w, h] = view, { cx, cy, size, wide } = layout;
    g.clearRect(0, 0, w, h);
    const found = clamp(step - .35, 0, 1), scan = clamp(step - 1.4, 0, 1);
    const prove = ease((step - 2.45) * 1.6), report = ease((step - 3.35) * 1.8);
    drawDust(g, w, h, 1 - report * .6);

    // The page that the findings end up on
    const pw = size * 1.3, ph = size * 1.72, px = cx - pw / 2, py = cy - ph / 2;
    if (report > 0) {
      g.globalAlpha = report;
      g.fillStyle = "#FFF0D9";
      g.beginPath();
      g.moveTo(px + 18, py); g.lineTo(px + pw, py); g.lineTo(px + pw, py + ph - 18);
      g.lineTo(px + pw - 18, py + ph); g.lineTo(px, py + ph); g.lineTo(px, py + 18); g.fill();
      g.fillStyle = "#0C1220"; g.font = `700 ${Math.max(14, size * .085)}px "Inter Display", sans-serif`;
      g.fillText("Findings for example.com", px + pw * .09, py + ph * .12);
      g.globalAlpha = 1;
    }

    const place = (host, i) => {
      if (!report) return [host.x, host.y];
      const row = i % 10, column = Math.floor(i / 10);
      return [mix(host.x, px + pw * (.1 + column * .145), report), mix(host.y, py + ph * (.22 + row * .076), report)];
    };

    g.lineWidth = 1;
    hosts.forEach((host, i) => {
      const [x, y] = place(host, i);
      const start = host.parent < 0 ? i / names.length * .45 : .45 + (i - names.length) / hosts.length * .5;
      const reach = ease((found - start) / .16);
      if (reach <= 0) return;
      const from = host.parent < 0 ? [cx, cy] : [hosts[host.parent].x, hosts[host.parent].y];
      const passed = scan * 1.12 > host.far;
      const chosen = i === proven;
      const fade = chosen ? 1 : 1 - prove * .72;
      if (report < 1) {
        g.globalAlpha = (chosen && prove ? mix(.35, 1, prove) : .32 * fade) * (1 - report);
        g.strokeStyle = chosen && prove ? "#F7931E" : "#A7B1C2";
        g.lineWidth = chosen ? 1 + prove * 1.5 : 1;
        g.beginPath(); g.moveTo(...from); g.lineTo(mix(from[0], x, reach), mix(from[1], y, reach)); g.stroke();
      }
      const weak = host.weak && passed;
      const r = (host.parent < 0 ? 4 : 2.3) * (weak ? 1.5 : 1) * reach;
      g.globalAlpha = mix(fade, 1, report);
      g.fillStyle = report > .5 ? (host.weak ? "#D3541B" : "#7C8597") : weak ? "#F7931E" : passed ? "#7AB0F0" : "#FFF0D9";
      g.beginPath(); g.arc(x, y, r, 0, 7); g.fill();
      if (report > .5 && i < 60) {
        g.globalAlpha = (report - .5) * (host.weak ? 1.5 : .5);
        g.fillRect(x + 9, y - 1.5, pw * .07, 3);
      }
      if (host.name && report < .4 && (wide || host.weak || i % 3 === 0)) {
        g.globalAlpha = reach * fade * (1 - report * 2.5);
        g.fillStyle = weak ? "#FFB52E" : "#CDD4E0";
        g.font = `${wide ? 14 : 12}px "JetBrains Mono", monospace`;
        g.fillText(host.name, x + 10, y + 5);
      }
    });

    if (scan > 0 && scan < 1) {
      g.globalAlpha = .75 * (1 - scan); g.strokeStyle = "#7AB0F0"; g.lineWidth = 2;
      g.beginPath(); g.arc(cx, cy, scan * 1.12 * size, 0, 7); g.stroke();
    }
    if (prove > 0 && report < 1) {
      const { x, y } = hosts[proven], r = mix(60, 19, prove);
      g.globalAlpha = prove * (1 - report); g.strokeStyle = "#F7931E"; g.lineWidth = 2;
      for (let k = 0; k < 4; k++) { g.beginPath(); g.arc(x, y, r, k * Math.PI / 2 + .3, k * Math.PI / 2 + 1.27); g.stroke(); }
    }
    if (report < 1) {
      g.globalAlpha = 1 - report; g.fillStyle = "#FFB52E";
      g.beginPath(); g.arc(cx, cy, 7, 0, 7); g.fill();
      g.font = `${wide ? 15 : 13}px "JetBrains Mono", monospace`;
      g.textAlign = "center"; g.fillText("example.com", cx, cy - 16); g.textAlign = "left";
    }
    g.globalAlpha = 1;
  }

  const articles = [...document.querySelectorAll(".steps article")];
  function frame() {
    waiting = false;
    const vh = innerHeight;
    if (!calm.matches) {
      const p = clamp(scrollY / (flight.offsetHeight - vh));
      if (p < 1 || frame.last !== 1) {
        scene.style.setProperty("--p", p.toFixed(4));
        scene.style.setProperty("--night", ease((p - .15) / .7).toFixed(3));
      }
      frame.last = p;
    }
    const box = sky.getBoundingClientRect();
    if (box.top < vh && box.bottom > 0) {
      const middle = articles.map(a => { const b = a.getBoundingClientRect(); return b.top + b.height / 2; });
      let step = (vh / 2 - middle[0]) / (middle[1] - middle[0]);
      step = clamp(step, 0, 4);
      draw(calm.matches ? Math.min(4, Math.round(step) + .35 * (step > .5)) : step);
    }
  }
  let waiting = false;
  const ask = () => { if (!waiting) { waiting = true; requestAnimationFrame(frame); } };
  function resize() {
    const [g, w, h] = fit(starsCanvas); drawDust(g, w, h);
    layout(); ask();
  }
  addEventListener("scroll", ask, { passive: true });
  addEventListener("resize", resize);
  calm.addEventListener("change", () => { scene.removeAttribute("style"); ask(); });
  document.fonts.ready.then(ask);
  resize();
})();
