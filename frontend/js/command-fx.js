"use strict";
/* command-fx.js — cinematic data-viz layer for command.html.
   Observes the DOM and SVG that command.js renders and enhances it. command.js is never edited. */
(() => {
  const $ = (id) => document.getElementById(id);
  const NS = "http://www.w3.org/2000/svg";
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fine = matchMedia("(hover:hover) and (pointer:fine)").matches;
  const root = document.documentElement;
  const make = (t, c, h) => { const n = document.createElement(t); if (c) n.className = c; if (h !== undefined) n.innerHTML = h; return n; };
  const svgEl = (t, a = {}) => { const n = document.createElementNS(NS, t); for (const k in a) n.setAttribute(k, a[k]); return n; };
  const watch = (n, fn, o) => { if (!n) return null; const m = new MutationObserver(fn); m.observe(n, o || { childList: true }); return m; };
  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
  const inr = (n) => "₹" + Math.round(n).toLocaleString("en-IN");
  const hash = (s) => { let h = 5381; for (let i = 0; i < s.length; i++) h = ((h << 5) + h + s.charCodeAt(i)) | 0; return h; };
  const raf2 = (f) => requestAnimationFrame(() => requestAnimationFrame(f));
  root.classList.add("fx");

  /* ================= ambient: dust, cursor light, scroll progress, header ================= */
  if (!reduce) {
    const cv = make("canvas", "fx-motes"); cv.setAttribute("aria-hidden", "true"); document.body.prepend(cv);
    const g = cv.getContext("2d"); let W = 0, H = 0; const size = () => { W = cv.width = innerWidth; H = cv.height = innerHeight; }; size(); addEventListener("resize", size);
    const ps = Array.from({ length: fine ? 38 : 14 }, () => ({ x: Math.random() * W, y: Math.random() * H, r: .6 + Math.random() * 1.7, v: .06 + Math.random() * .24, a: .1 + Math.random() * .32, p: Math.random() * 6.28 }));
    (function dust() { requestAnimationFrame(dust); if (document.hidden) return; g.clearRect(0, 0, W, H);
      ps.forEach((p) => { p.y -= p.v; p.p += .01; p.x += Math.sin(p.p) * .2; if (p.y < -5) { p.y = H + 5; p.x = Math.random() * W; } g.beginPath(); g.fillStyle = `rgba(255,178,120,${p.a})`; g.arc(p.x, p.y, p.r, 0, 6.28); g.fill(); }); })();
  }
  const light = make("div", "fx-light"); light.setAttribute("aria-hidden", "true"); document.body.prepend(light);
  const prog = make("div", "fx-progress"); prog.setAttribute("aria-hidden", "true"); document.body.append(prog);
  const bar = document.querySelector(".bar"); let st = false;
  const onScroll = () => { if (st) return; st = true; requestAnimationFrame(() => { const m = root.scrollHeight - innerHeight; prog.style.transform = `scaleX(${m > 0 ? clamp(scrollY / m) : 0})`; bar && bar.classList.toggle("scrolled", scrollY > 10); st = false; }); };
  addEventListener("scroll", onScroll, { passive: true }); onScroll();

  /* rolling clock digits */
  const clock = $("clock");
  if (clock) {
    const box = make("span", "fx-clock"); box.setAttribute("aria-hidden", "true"); clock.after(box); clock.classList.add("fx-sr"); let cur = [];
    const roll = () => {
      const ch = [...clock.textContent];
      if (ch.length !== cur.length) { box.replaceChildren(); cur = ch.slice(); ch.forEach((c) => { const s = make("span", "fx-slot"), z = make("span", "sz"); z.textContent = c; const f = make("span", "fx-ch"); f.textContent = c; s.append(z, f); box.append(s); }); return; }
      ch.forEach((c, i) => { if (c === cur[i]) return; cur[i] = c; const slot = box.children[i], old = slot.querySelector(".fx-ch"), nw = make("span", "fx-ch"); nw.textContent = c; slot.querySelector(".sz").textContent = c; slot.append(nw);
        if (reduce) { old.remove(); return; } const o = { duration: 450, easing: "cubic-bezier(.2,.8,.2,1)", fill: "forwards" };
        old.animate([{ transform: "translateY(0)", opacity: 1 }, { transform: "translateY(-100%)", opacity: 0 }], o).onfinish = () => old.remove(); nw.animate([{ transform: "translateY(100%)", opacity: 0 }, { transform: "translateY(0)", opacity: 1 }], o); });
    };
    watch(clock, roll, { childList: true, characterData: true, subtree: true }); roll();
  }

  /* ================= hero: greeting, live summary, heartbeat line ================= */
  const hr = new Date().getHours();
  const hero = make("section", "fx-hero", `<div><p class="fx-kick">Good ${hr < 12 ? "morning" : hr < 17 ? "afternoon" : "evening"}, owner</p><h1 class="fx-title" aria-label="Command Center"></h1><p class="fx-sum" id="fx-sum">Loading today’s numbers…</p></div><svg class="fx-ecg" viewBox="0 0 400 60" preserveAspectRatio="none" aria-hidden="true"><path class="b"/><path class="p"/></svg>`);
  bar.after(hero);
  ["Command", "Center"].forEach((w, i) => { const m = make("span", "fx-wm"), s = make("span", "fx-w" + (i ? " hl" : "")); s.textContent = w; s.style.setProperty("--i", i); m.append(s); hero.querySelector(".fx-title").append(m, " "); });
  { const seg = (o) => `H${o + 40} L${o + 48},26 L${o + 56},30 H${o + 80} L${o + 88},8 L${o + 98},52 L${o + 108},18 L${o + 114},30 H${o + 200}`, d = "M0,30 " + seg(0) + " " + seg(200); hero.querySelectorAll("path").forEach((p) => p.setAttribute("d", d)); }
  const kv = (n) => { const k = $("k" + n); return k ? +(k.querySelector(".v").dataset.v || 0) : 0; };
  const level = () => { const k = $("k3"); const m = k && k.querySelector(".d").textContent.match(/^(light|moderate|busy)/i); return m ? m[1].toLowerCase() : ""; };
  const updateSum = () => { $("fx-sum").textContent = `${inr(kv(0))} today · ${kv(1)} order${kv(1) === 1 ? "" : "s"} · kitchen ${level() || "calm"}`; hero.style.setProperty("--ecg", { light: "3.4s", moderate: "2.2s", busy: "1.2s" }[level()] || "3s"); };

  /* ================= tooltip (replaces native <title> tips) ================= */
  const tip = make("div", "fx-tip"); tip.setAttribute("aria-hidden", "true"); document.body.append(tip);
  const showTip = (txt, e) => { tip.textContent = txt; tip.classList.add("on"); const w = tip.offsetWidth; let x = e.clientX + 16; if (x + w > innerWidth - 8) x = e.clientX - w - 16; tip.style.transform = `translate(${x}px,${e.clientY + 18}px)`; };
  const bindTip = (box) => { box.addEventListener("pointermove", (e) => { const t = e.target.closest && e.target.closest("[data-tip]"); if (!t) { tip.classList.remove("on"); return; } showTip(t.dataset.tip.replace(/ · /g, "\n"), e); }); box.addEventListener("pointerleave", () => tip.classList.remove("on")); };
  ["series", "forecast", "menu-eng", "heat"].forEach((id) => bindTip($(id)));
  const convertTitles = (box) => { box.querySelectorAll("svg title").forEach((t) => { t.parentNode.dataset.tip = t.textContent; t.remove(); }); box.querySelectorAll("[title]").forEach((n) => { n.dataset.tip = n.getAttribute("title"); n.removeAttribute("title"); }); };

  /* ================= chart helpers ================= */
  let gid = 0;
  const grad = (svg, c1, c2, o1 = 1, o2 = 1, horiz = false) => {
    const id = "fxg" + ++gid, d = svg.querySelector("defs") || svg.insertBefore(svgEl("defs"), svg.firstChild), g = svgEl("linearGradient", { id, x1: 0, y1: 0, x2: horiz ? 1 : 0, y2: horiz ? 0 : 1 });
    g.append(svgEl("stop", { offset: "0", "stop-color": c1, "stop-opacity": o1 }), svgEl("stop", { offset: "1", "stop-color": c2, "stop-opacity": o2 })); d.append(g); return `url(#${id})`;
  };
  const smooth = (pts) => { let d = `M${pts[0][0]},${pts[0][1]}`; for (let i = 0; i < pts.length - 1; i++) { const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
    d += ` C${p1[0] + (p2[0] - p0[0]) / 6},${p1[1] + (p2[1] - p0[1]) / 6} ${p2[0] - (p3[0] - p1[0]) / 6},${p2[1] - (p3[1] - p1[1]) / 6} ${p2[0]},${p2[1]}`; } return d; };
  const sigs = {};
  const fresh = (id, box) => { const h = hash(box.innerHTML), ch = sigs[id] !== h; sigs[id] = h; if (ch) { box.classList.add("fx-first"); clearTimeout(box._t); box._t = setTimeout(() => box.classList.remove("fx-first"), 2800); } return ch; };
  const GR = { "#3ecf8e": ["#5ee6a8", "#17855d"], "#f08a4b": ["#ffb078", "#d9561a"], "#5aa9ff": ["#8cc4ff", "#2b6fd0"] };
  const bars = (svg) => { const rs = [...svg.querySelectorAll("rect")]; rs.forEach((r, i) => { const c = r.getAttribute("fill"), g = GR[c]; if (g) r.setAttribute("fill", grad(svg, g[0], g[1])); r.setAttribute("rx", 5); r.classList.add("fx-bar"); if (c === "#f08a4b") r.classList.add("hot"); r.style.setProperty("--i", i); }); return rs; };
  const curve = (svg, rs, color, withAvg) => {
    const vb = svg.viewBox.baseVal, g = svgEl("g", { "pointer-events": "none" });
    const pts = rs.map((r) => [+r.getAttribute("x") + +r.getAttribute("width") / 2, +r.getAttribute("y")]), base = +rs[0].getAttribute("y") + +rs[0].getAttribute("height"), d = smooth(pts);
    g.append(svgEl("path", { d: `${d} L${pts[pts.length - 1][0]},${base} L${pts[0][0]},${base}Z`, fill: grad(svg, color, color, .3, 0), class: "fx-area" }));
    g.append(svgEl("path", { d, fill: "none", stroke: color, color, "stroke-width": 2.4, "stroke-linecap": "round", "stroke-linejoin": "round", pathLength: 1, class: "fx-line" }));
    pts.forEach((p, i) => { const c = svgEl("circle", { cx: p[0], cy: p[1], r: 3, fill: "#0d1a16", stroke: color, "stroke-width": 1.7, class: "fx-dot" }); c.style.setProperty("--i", i); g.append(c); });
    if (withAvg) {
      const hs = rs.map((r) => +r.getAttribute("height")), vals = rs.map((r) => { const m = /₹([\d,]+)/.exec(r.dataset.tip || ""); return m ? +m[1].replace(/,/g, "") : 0; }), mxv = Math.max(...vals, 1), mxh = Math.max(...hs), av = vals.reduce((a, b) => a + b, 0) / vals.length, y = base - av / mxv * mxh;
      const l = svgEl("line", { x1: pts[0][0] - 10, x2: pts[pts.length - 1][0] + 10, y1: y, y2: y, stroke: "#ffc857", "stroke-dasharray": "4 4", "stroke-opacity": .85, class: "fx-avg" }), t = svgEl("text", { x: vb.width - 4, y: y - 5, "text-anchor": "end", fill: "#ffc857", "font-size": 9, class: "fx-avgt" }); t.textContent = "avg " + inr(av); g.append(l, t);
    }
    svg.append(g); g.append(svgEl("rect", { x: -70, y: 0, width: 70, height: vb.height, fill: grad(svg, color, color, 0, .35, true), class: "fx-scan" }));
  };

  /* ================= revenue (series) + KPI sparklines ================= */
  const sparkFrom = (rs, changed) => {
    const vals = rs.map((r) => { const m = /₹([\d,]+) from (\d+) orders/.exec(r.dataset.tip || ""); return m ? [+m[1].replace(/,/g, ""), +m[2]] : [0, 0]; });
    [0, 1].forEach((idx) => { const host = $("k" + idx); if (!host || vals.length < 2) return; let sp = host.querySelector(".fx-spark"); if (!sp) { sp = svgEl("svg", { viewBox: "0 0 100 36", class: "fx-spark", preserveAspectRatio: "none" }); host.append(sp); }
      const v = vals.map((x) => x[idx]), mx = Math.max(...v, 1), mn = Math.min(...v), pts = v.map((y, i) => [i / (v.length - 1) * 100, 32 - (y - mn) / (mx - mn || 1) * 28]), d = smooth(pts), c = idx ? "#5aa9ff" : "#6fd49a";
      sp.replaceChildren(); sp.append(svgEl("path", { d: `${d} L100,36 L0,36Z`, fill: grad(sp, c, c, .3, 0) }), svgEl("path", { d, fill: "none", stroke: c, "stroke-width": 1.8, "stroke-linecap": "round", pathLength: 1, class: "fx-sparkline" })); sp.classList.toggle("fx-draw", changed); });
  };
  const series = $("series");
  watch(series, () => { const svg = series.querySelector("svg"); if (!svg) return; const ch = fresh("series", series); convertTitles(series); const rs = bars(svg); if (!rs.length) return; curve(svg, rs, "#f1ead9", true); sparkFrom(rs, ch); });

  /* ================= forecast ================= */
  const fc = $("forecast");
  watch(fc, () => { const svg = fc.querySelector("svg"); if (!svg) return; fresh("fc", fc); convertTitles(fc); const rs = bars(svg); if (rs.length) curve(svg, rs, "#9cc8ff", false); });

  /* ================= menu engineering: quadrant tint, glowing points, pings ================= */
  const me = $("menu-eng");
  watch(me, () => {
    const svg = me.querySelector("svg"); if (!svg) return; fresh("me", me); convertTitles(me);
    const L = [...svg.querySelectorAll("line")];
    if (L.length >= 2) { const vx = +L[0].getAttribute("x1"), top = +L[0].getAttribute("y1"), bot = +L[0].getAttribute("y2"), hy = +L[1].getAttribute("y1"), left = +L[1].getAttribute("x1"), right = +L[1].getAttribute("x2");
      const q = (x, y, w, h, c) => svgEl("rect", { x, y, width: Math.max(0, w), height: Math.max(0, h), fill: c, opacity: .08, rx: 10, class: "fx-quad" }), g = svgEl("g", { "pointer-events": "none" });
      g.append(q(left, top, vx - left, hy - top, "#ffc857"), q(vx, top, right - vx, hy - top, "#3ecf8e"), q(left, hy, vx - left, bot - hy, "#ff6b6b"), q(vx, hy, right - vx, bot - hy, "#5aa9ff")); svg.insertBefore(g, svg.firstChild); }
    [...svg.querySelectorAll("circle")].forEach((c, i) => { const col = c.getAttribute("fill"); c.classList.add("fx-pt"); c.style.setProperty("--i", i); c.style.filter = `drop-shadow(0 0 6px ${col})`; c.setAttribute("r", 8);
      if (col === "#3ecf8e") svg.append(svgEl("circle", { cx: c.getAttribute("cx"), cy: c.getAttribute("cy"), r: 8, fill: "none", stroke: col, "stroke-width": 1.5, class: "fx-ping", "pointer-events": "none" })); });
  });

  /* ================= heatmap: diagonal wave + row/column crosshair ================= */
  const heat = $("heat"); let hl = [];
  watch(heat, () => { const kids = [...heat.children]; if (kids.length < 25) return; fresh("heat", heat); convertTitles(heat); let idx = 25;
    for (let r = 0; r < 7; r++) { idx++; for (let c = 0; c < 24; c++) { const cell = kids[idx++]; if (!cell) break; cell.classList.add("hc"); cell.dataset.r = r; cell.dataset.c = c; cell.style.setProperty("--w", (r + c) * 16 + "ms"); } } });
  const clearHl = () => { hl.forEach((n) => n.classList.remove("hl", "hl0")); hl = []; };
  heat.addEventListener("pointerover", (e) => { const c = e.target.closest && e.target.closest(".hc"); clearHl(); if (!c) return; heat.querySelectorAll(".hc").forEach((n) => { if (n.dataset.r === c.dataset.r || n.dataset.c === c.dataset.c) { n.classList.add("hl"); hl.push(n); } }); c.classList.add("hl0"); hl.push(c); });
  heat.addEventListener("pointerleave", clearHl);

  /* ================= combos ================= */
  watch($("combos"), () => { if ($("combos").children.length) fresh("combos", $("combos")); });

  /* ================= rush simulator: presets, glowing sliders, sweep reveal, crosshair, count-up ================= */
  const sl = ["s-orders", "s-minutes", "s-stations"].map($);
  const setP = (i) => i.style.setProperty("--p", ((i.value - i.min) / (i.max - i.min)) * 100 + "%");
  sl.forEach((i) => { setP(i); i.addEventListener("input", () => setP(i)); });
  const pre = make("div", "fx-presets");
  [["🌙 Quiet hour", 10, 15, 3], ["🍛 Lunch rush", 40, 10, 3], ["🎉 Festival crowd", 100, 15, 4], ["🔥 Stress test", 150, 10, 2]].forEach(([l, o, m, s]) => { const b = make("button"); b.type = "button"; b.textContent = l;
    b.addEventListener("click", () => { [o, m, s].forEach((v, k) => { sl[k].value = v; setP(sl[k]); sl[k].dispatchEvent(new Event("input", { bubbles: true })); }); }); pre.append(b); });
  document.querySelector(".sliders").before(pre);
  const sim = $("sim-chart");
  watch(sim, () => {
    const svg = sim.querySelector("svg"); if (!svg) return; svg.classList.add("fx-sweep"); const polys = [...svg.querySelectorAll("polygon")]; if (polys.length !== 2) return;
    const parse = (p) => p.getAttribute("points").trim().split(/\s+/).map((s) => s.split(",").map(Number)), A = parse(polys[0]).slice(1, -1), B = parse(polys[1]).slice(1, -1), vb = svg.viewBox.baseVal;
    if (A.length < 2) return; const g = svgEl("g", { "pointer-events": "none" });
    [[A, "#ffb078"], [B, "#6fe0a8"]].forEach(([pts, c]) => g.append(svgEl("path", { d: smooth(pts), fill: "none", stroke: c, color: c, "stroke-width": 2.2, "stroke-linecap": "round", pathLength: 1, class: "fx-line2" })));
    const cross = svgEl("g", { class: "fx-cross", opacity: 0, "pointer-events": "none" }); cross.append(svgEl("line", { y1: 0, y2: vb.height - 20, stroke: "#f1ead9", "stroke-opacity": .5, "stroke-dasharray": "3 3" }), svgEl("circle", { r: 4.5, fill: "#ffb078", stroke: "#0d1a16", "stroke-width": 2 }), svgEl("circle", { r: 4.5, fill: "#6fe0a8", stroke: "#0d1a16", "stroke-width": 2 }));
    svg.append(g, cross); svg._fx = { xs: A.map((p) => p[0]), ya: A.map((p) => p[1]), yb: B.map((p) => p[1]), cross, vw: vb.width };
  });
  sim.addEventListener("pointermove", (e) => { const svg = sim.querySelector("svg"), f = svg && svg._fx; if (!f) return; const r = svg.getBoundingClientRect(), x = (e.clientX - r.left) / r.width * f.vw; let b = 0; f.xs.forEach((v, i) => { if (Math.abs(v - x) < Math.abs(f.xs[b] - x)) b = i; });
    const [ln, ca, cb] = f.cross.children; ln.setAttribute("x1", f.xs[b]); ln.setAttribute("x2", f.xs[b]); ca.setAttribute("cx", f.xs[b]); ca.setAttribute("cy", f.ya[b]); cb.setAttribute("cx", f.xs[b]); cb.setAttribute("cy", f.yb[b]); f.cross.setAttribute("opacity", 1); showTip(`Minute ${b}`, e); });
  sim.addEventListener("pointerleave", () => { const svg = sim.querySelector("svg"); svg && svg._fx && svg._fx.cross.setAttribute("opacity", 0); tip.classList.remove("on"); });
  watch($("sim-stats"), () => { if (reduce) return; $("sim-stats").querySelectorAll("b").forEach((b) => { const m = /^(-?[\d.]+)(.*)$/.exec(b.textContent); if (!m) return; const n = parseFloat(m[1]), dec = (m[1].split(".")[1] || "").length, suf = m[2], t0 = performance.now();
    (function s(t) { const k = clamp((t - t0) / 800), e = 1 - Math.pow(1 - k, 4); b.textContent = (n * e).toFixed(dec) + suf; if (k < 1) requestAnimationFrame(s); })(t0); }); });
  watch($("sim-verdict"), () => { const v = $("sim-verdict"); v.classList.remove("fx-flash"); void v.offsetWidth; v.classList.add("fx-flash"); }, { childList: true, characterData: true, subtree: true });

  /* ================= floor plan, alerts, activity: animate only what changed ================= */
  let prevF = null;
  watch($("floor"), () => { const t = [...$("floor").children]; if (!t.length) return; const keys = t.map((n) => n.className + "|" + n.textContent);
    t.forEach((n, i) => { n.style.setProperty("--i", i); if (!prevF) n.classList.add("fx-pop"); else if (prevF[i] !== keys[i]) n.classList.add("fx-flip"); }); prevF = keys; });
  const seen = new Set();
  const fresher = (box) => () => [...box.children].forEach((n, i) => { const k = n.textContent; n.style.setProperty("--i", i); if (!seen.has(k)) { seen.add(k); n.classList.add("fx-new"); } });
  watch($("alerts"), fresher($("alerts"))); watch($("activity"), fresher($("activity")));

  /* ================= KPI cards: stars, kitchen meter, tick flash ================= */
  const done = new WeakSet();
  watch($("kpis"), () => [...$("kpis").children].forEach((k, i) => {
    if (done.has(k)) return; done.add(k); k.style.setProperty("--i", i); const v = k.querySelector(".v"), d = k.querySelector(".d");
    const stars = () => { let s = k.querySelector(".fx-stars"); if (!s) { s = make("div", "fx-stars", "<span>★★★★★</span><i>★★★★★</i>"); k.append(s); } s.querySelector("i").style.width = clamp((+v.dataset.v || 0) / 5) * 100 + "%"; };
    const meter = () => { const n = { light: 1, moderate: 2, busy: 3 }[(d.textContent.match(/^(light|moderate|busy)/i) || [""])[0].toLowerCase()] || 0; let m = k.querySelector(".fx-meter"); if (!m) { m = make("div", "fx-meter", "<i></i><i></i><i></i>"); k.append(m); } m.className = "fx-meter m" + n; [...m.children].forEach((x, j) => x.classList.toggle("on", j < n)); updateSum(); };
    new MutationObserver(() => { k.classList.remove("fx-tick"); void k.offsetWidth; k.classList.add("fx-tick"); updateSum(); if (i === 4) stars(); }).observe(v, { attributes: true, attributeFilter: ["data-v"] });
    if (i === 4) stars(); if (i === 3) { new MutationObserver(meter).observe(d, { childList: true, characterData: true, subtree: true }); meter(); }
  }));

  /* ================= owner assistant: typing bubble, word-by-word replies ================= */
  const chat = $("chat"); let typing = null;
  const hideTyping = () => { if (typing) typing.remove(); typing = null; };
  const reveal = (n) => { if (n.dataset.fx || reduce) return; n.dataset.fx = "1"; const t = n.firstChild; if (!t || t.nodeType !== 3 || t.textContent.length > 420) return; const f = document.createDocumentFragment();
    t.textContent.split(/(\s+)/).forEach((w, i) => { if (!w.trim()) { f.append(w); return; } const s = make("span", "fx-t"); s.textContent = w; s.style.setProperty("--i", Math.min(i / 2, 45)); f.append(s); }); n.replaceChild(f, t); };
  [...chat.querySelectorAll(".m.b")].forEach(reveal);
  watch(chat, (ms) => ms.forEach((m) => m.addedNodes.forEach((n) => { if (!n.classList || n === typing) return;
    if (n.classList.contains("u")) { typing = make("div", "m b fx-typing", "<i></i><i></i><i></i>"); chat.append(typing); chat.scrollTop = chat.scrollHeight; }
    else if (n.classList.contains("m") && n.classList.contains("b")) { hideTyping(); reveal(n); } })));

  /* ================= morning brief ================= */
  const brief = $("brief");
  watch(brief, () => { if (brief.hidden) return; [...$("brief-lines").children].forEach((p, i) => p.style.setProperty("--i", i)); brief.classList.remove("fx-open"); void brief.offsetWidth; brief.classList.add("fx-open"); }, { attributes: true, attributeFilter: ["hidden"] });

  /* ================= scroll reveal, section rail ================= */
  const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } }), { threshold: .08 });
  document.querySelectorAll(".grid>.card,.kpis").forEach((n, i) => { n.classList.add("fx-reveal"); n.style.setProperty("--d", (i % 3) * .08 + "s"); io.observe(n); });
  const SEC = [["Overview", $("kpis")]]; document.querySelectorAll(".grid>.card").forEach((c) => { const h = c.querySelector("h2").textContent; [["Revenue", "Revenue"], ["Floor", "Floor plan"], ["Forecast", "Next 24"], ["Menu", "Menu engineering"], ["Simulator", "Rush"], ["Assistant", "Assistant"]].forEach(([l, k]) => { if (h.includes(k)) SEC.push([l, c]); }); });
  const rail = make("nav", "fx-rail"); rail.setAttribute("aria-label", "Sections");
  SEC.forEach(([l, n]) => { const a = make("a"); a.href = "#"; a.dataset.t = l; a.setAttribute("aria-label", l); a.addEventListener("click", (e) => { e.preventDefault(); n.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" }); }); rail.append(a); n._rail = a; });
  document.body.append(rail);
  const spy = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { rail.querySelectorAll("a").forEach((a) => a.classList.remove("on")); e.target._rail.classList.add("on"); } }), { rootMargin: "-40% 0px -50% 0px" }); SEC.forEach(([, n]) => spy.observe(n));

  /* ================= pointer: card spotlight + cursor light ================= */
  let px = 0, py = 0, tgt = null, raf = 0;
  const frame = () => { raf = 0; light.style.transform = `translate(${px}px,${py}px)`; light.classList.add("on"); const c = tgt && tgt.closest ? tgt.closest(".card") : null; if (c) { const r = c.getBoundingClientRect(); c.style.setProperty("--px", px - r.left + "px"); c.style.setProperty("--py", py - r.top + "px"); } };
  if (fine && !reduce) addEventListener("pointermove", (e) => { px = e.clientX; py = e.clientY; tgt = e.target; if (!raf) raf = requestAnimationFrame(frame); }, { passive: true });

  /* ================= command palette (Ctrl/⌘ + K) ================= */
  const pal = make("div", "fx-pal", '<div class="fx-pal-box"><input placeholder="Jump to a section, ask a question, run a simulation…" aria-label="Command palette"><ul></ul><p>↑↓ move · Enter run · Esc close</p></div>'); pal.hidden = true; document.body.append(pal);
  const inp = pal.querySelector("input"), ul = pal.querySelector("ul"); let items = [], list = [], sel = 0;
  const close = () => { pal.hidden = true; }, run = (it) => { close(); it.run(); };
  const render = () => { const q = inp.value.toLowerCase(); list = items.filter((i) => i.label.toLowerCase().includes(q)); sel = clamp(sel, 0, Math.max(0, list.length - 1)); ul.replaceChildren();
    list.forEach((it, i) => { const li = make("li", i === sel ? "on" : ""), ic = make("i"), sp = make("span"); ic.textContent = it.icon; sp.textContent = it.label; li.append(ic, sp); li.addEventListener("click", () => run(it)); ul.append(li); }); };
  const open = () => {
    items = SEC.map(([l, n]) => ({ icon: "↳", label: "Go to " + l, run: () => n.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" }) }))
      .concat([...$("chips").children].map((b) => ({ icon: "💬", label: b.textContent, run: () => { SEC[SEC.length - 1][1].scrollIntoView({ block: "center" }); b.click(); } })))
      .concat([...pre.children].map((b) => ({ icon: "⚡", label: "Simulate: " + b.textContent.replace(/^\S+\s/, ""), run: () => { SEC.find(([l]) => l === "Simulator")[1].scrollIntoView({ block: "center" }); b.click(); } })))
      .concat([{ icon: "☀", label: "Morning brief", run: () => $("brief-btn").click() }, { icon: "🔊", label: "Toggle spoken answers", run: () => $("speak").click() }])
      .concat([...document.querySelectorAll(".bar nav a")].map((a) => ({ icon: "→", label: "Open " + a.textContent, run: () => { location.href = a.href; } })));
    pal.hidden = false; inp.value = ""; sel = 0; render(); inp.focus();
  };
  inp.addEventListener("input", () => { sel = 0; render(); });
  inp.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); else if (e.key === "ArrowDown") { sel++; render(); e.preventDefault(); } else if (e.key === "ArrowUp") { sel--; render(); e.preventDefault(); } else if (e.key === "Enter" && list[sel]) run(list[sel]); });
  pal.addEventListener("click", (e) => { if (e.target === pal) close(); });
  addEventListener("keydown", (e) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); pal.hidden ? open() : close(); } });
  const kb = make("button", "fx-kbtn", "Ctrl K"); kb.type = "button"; kb.addEventListener("click", open); const nav = document.querySelector(".bar nav"); nav && nav.after(kb);
})();