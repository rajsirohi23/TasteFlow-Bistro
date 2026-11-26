"use strict";
/* TasteFlow owner dashboard: motion + visualisation layer.
   Purely additive. owner.js is untouched and still does all fetching and rendering.
   This file (1) passively copies the owner API responses it already requests,
   (2) animates what owner.js renders, and (3) draws richer charts from the same data.
   Load it BEFORE owner.js (it wraps fetch). Text is inserted with textContent only. */
(() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const finePointer = matchMedia("(hover: hover) and (pointer: fine)").matches;
  const $ = (id) => document.getElementById(id);
  const NS = "http://www.w3.org/2000/svg";
  const store = {};

  /* ---------- passive data capture (responses are cloned, owner.js is unaffected) ---------- */
  const realFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const res = await realFetch(input, init);
    try {
      const url = typeof input === "string" ? input : input.url;
      const m = /\/api\/owner\/([a-z-]+)/.exec(url);
      if (m && res.ok) {
        res.clone().json().then((d) => {
          store[m[1]] = d;
          document.dispatchEvent(new CustomEvent("tf:owner", { detail: m[1] }));
        }).catch(() => {});
      }
    } catch (_) { /* never interfere with the real request */ }
    return res;
  };

  const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });
  const money0 = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
  const num = new Intl.NumberFormat("en-IN");
  const compact = new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 });
  const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
  const svg = (tag, attrs = {}, parent) => {
    const n = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v));
    if (parent) parent.appendChild(n);
    return n;
  };
  const el = (tag, cls, text, parent) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    if (parent) parent.appendChild(n);
    return n;
  };
  const STATUS_COLOR = { pending: "#f2a93b", preparing: "#6db7ff", ready: "#58d6a0", completed: "#f6f0e2", cancelled: "#ff6b5b" };

  /* ---------- smooth line through points (Catmull-Rom to Bezier) ---------- */
  function smooth(pts) {
    if (pts.length < 2) return "";
    let d = `M${pts[0][0]},${pts[0][1]}`;
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
      d += `C${p1[0] + (p2[0] - p0[0]) / 6},${p1[1] + (p2[1] - p0[1]) / 6} ${p2[0] - (p3[0] - p1[0]) / 6},${p2[1] - (p3[1] - p1[1]) / 6} ${p2[0]},${p2[1]}`;
    }
    return d;
  }

  /* ---------- 1. count-up numbers when owner.js writes them ---------- */
  function initCounters() {
    ["total-revenue", "total-orders", "average-order-value", "sales-days", "status-pending", "status-preparing", "status-ready", "status-completed"].forEach((id) => {
      const n = $(id);
      if (!n) return;
      let last = n.textContent, busy = false;
      new MutationObserver(() => {
        if (busy) return;
        const t = n.textContent;
        if (t === last) return;
        last = t;
        const empty = t.trim() === "—";
        n.classList.toggle("is-empty", empty);
        const target = parseFloat(t.replace(/[^0-9.\-]/g, ""));
        if (empty || !isFinite(target) || reduce) return;
        const isMoney = t.includes("₹");
        busy = true;
        const t0 = performance.now(), dur = 1500;
        const step = (now) => {
          const p = clamp((now - t0) / dur, 0, 1), e = 1 - Math.pow(1 - p, 4), v = target * e;
          n.textContent = p < 1 ? (isMoney ? money.format(v) : num.format(Math.round(v))) : t;
          if (p < 1) requestAnimationFrame(step);
          else setTimeout(() => { busy = false; last = t; }, 0);
        };
        requestAnimationFrame(step);
      }).observe(n, { childList: true, characterData: true, subtree: true });
    });
  }

  /* ---------- 2. bars grow in, staggered, whenever owner.js re-renders them ---------- */
  function initBars() {
    ["top-revenue-dishes", "revenue-status-chart", "busy-periods-list"].forEach((id) => {
      const box = $(id);
      if (!box) return;
      new MutationObserver(() => {
        box.querySelectorAll(".owner-bar-row").forEach((row, i) => {
          row.style.setProperty("--i", i);
          const fill = row.querySelector(".owner-bar-fill");
          if (!fill || fill.dataset.w || reduce) return;
          const w = fill.style.width;
          fill.dataset.w = w;
          fill.style.width = "0%";
          fill.style.transitionDelay = `${i * 90}ms`;
          requestAnimationFrame(() => requestAnimationFrame(() => { fill.style.width = w; }));
        });
      }).observe(box, { childList: true });
    });
  }

  /* ---------- 3. hero revenue sparkline ---------- */
  function renderSpark() {
    const data = store["daily-sales"], card = $("total-revenue") && $("total-revenue").closest(".owner-card");
    if (!data || !card) return;
    card.querySelectorAll(".pro-spark").forEach((n) => n.remove());
    const days = data.daily_sales || [];
    if (days.length < 2) return;
    const W = 600, H = 120, vals = days.map((d) => Number(d.revenue) || 0), max = Math.max(...vals, 1);
    const pts = vals.map((v, i) => [(i / (vals.length - 1)) * W, H - 10 - (v / max) * (H - 24)]);
    const s = svg("svg", { class: "pro-spark", viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", "aria-hidden": "true" });
    const defs = svg("defs", {}, s), g = svg("linearGradient", { id: "spk", x1: 0, y1: 0, x2: 0, y2: 1 }, defs);
    svg("stop", { offset: "0", "stop-color": "#f2a93b", "stop-opacity": ".5" }, g);
    svg("stop", { offset: "1", "stop-color": "#f2a93b", "stop-opacity": "0" }, g);
    const line = smooth(pts);
    svg("path", { class: "spk-area", d: `${line}L${W},${H}L0,${H}Z`, fill: "url(#spk)" }, s);
    svg("path", { class: "spk-line", d: line, pathLength: 1, fill: "none", stroke: "#f2a93b", "stroke-width": 3, "stroke-linecap": "round", "vector-effect": "non-scaling-stroke" }, s);
    card.appendChild(s);
  }

  /* ---------- 4. interactive daily revenue chart (area / bars) ---------- */
  let chartMode = "area";
  function renderDaily() {
    const data = store["daily-sales"], host = document.querySelector(".chart-container");
    if (!data || !host) return;
    const days = data.daily_sales || [];
    let wrap = host.querySelector(".pro-chart");
    if (wrap) wrap.remove();
    host.classList.remove("pro");
    if (!days.length) return;
    wrap = el("div", "pro-chart", undefined, host);
    host.classList.add("pro");

    const W = Math.max(host.clientWidth, 300), H = Math.max(host.clientHeight, 240);
    const pad = { t: 22, r: 20, b: 40, l: 62 }, cw = W - pad.l - pad.r, ch = H - pad.t - pad.b;
    const vals = days.map((d) => Math.max(0, Number(d.revenue) || 0)), max = Math.max(...vals, 1) * 1.14;
    const X = (i) => pad.l + (days.length === 1 ? cw / 2 : (i / (days.length - 1)) * cw);
    const Y = (v) => pad.t + ch - (v / max) * ch;
    const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", "aria-label": "Daily revenue chart" }, wrap);
    const defs = svg("defs", {}, s);
    const ag = svg("linearGradient", { id: "dca", x1: 0, y1: 0, x2: 0, y2: 1 }, defs);
    svg("stop", { offset: "0", "stop-color": "#f2a93b", "stop-opacity": ".55" }, ag);
    svg("stop", { offset: "1", "stop-color": "#f2a93b", "stop-opacity": "0" }, ag);
    const bg = svg("linearGradient", { id: "dcb", x1: 0, y1: 0, x2: 0, y2: 1 }, defs);
    svg("stop", { offset: "0", "stop-color": "#ffd07a" }, bg);
    svg("stop", { offset: "1", "stop-color": "#e5622b" }, bg);

    for (let i = 0; i <= 4; i++) {
      const v = (max * i) / 4, y = Y(v);
      svg("line", { class: "grid", x1: pad.l, x2: W - pad.r, y1: y, y2: y }, s);
      svg("text", { class: "axis", x: pad.l - 10, y: y + 4, "text-anchor": "end" }, s).textContent = compact.format(v);
    }
    const every = Math.ceil(days.length / Math.max(3, Math.min(8, Math.floor(cw / 64))));
    days.forEach((d, i) => {
      if (i % every === 0) svg("text", { class: "axis", x: X(i), y: H - 12, "text-anchor": "middle" }, s).textContent = String(d.date).slice(5);
    });

    const marks = [];
    if (chartMode === "area" && days.length > 1) {
      const pts = vals.map((v, i) => [X(i), Y(v)]), line = smooth(pts);
      svg("path", { class: "area", d: `${line}L${X(days.length - 1)},${pad.t + ch}L${X(0)},${pad.t + ch}Z`, fill: "url(#dca)" }, s);
      svg("path", { class: "line", d: line, pathLength: 1, fill: "none", stroke: "#f2a93b", "stroke-width": 3, "stroke-linecap": "round" }, s);
      pts.forEach(([x, y], i) => { if (days.length <= 31) marks.push(svg("circle", { class: "dot", cx: x, cy: y, r: 4, style: `--i:${i}` }, s)); });
    } else {
      const bw = Math.min((cw / days.length) * 0.62, 44);
      vals.forEach((v, i) => {
        const h = Math.max(2, (v / max) * ch);
        marks.push(svg("rect", { class: "bar", x: X(i) - bw / 2, y: pad.t + ch - h, width: bw, height: h, rx: Math.min(8, bw / 2), fill: "url(#dcb)", style: `--i:${i}` }, s));
      });
    }

    // hover: crosshair + tooltip
    const cross = svg("line", { class: "cross", y1: pad.t, y2: pad.t + ch, x1: 0, x2: 0 }, s);
    const tip = el("div", "pro-tip", undefined, wrap);
    const tipDate = el("span", "", "", tip), tipVal = el("b", "", "", tip);
    const hit = svg("rect", { x: pad.l, y: pad.t, width: cw, height: ch, fill: "transparent" }, s);
    let active = -1;
    const show = (i) => {
      if (i === active) return;
      active = i;
      cross.style.opacity = 1;
      cross.setAttribute("x1", X(i)); cross.setAttribute("x2", X(i));
      tipDate.textContent = days[i].date;
      tipVal.textContent = money.format(vals[i]);
      tip.style.opacity = 1;
      const tx = clamp(X(i), 70, W - 70);
      tip.style.transform = `translate(${tx}px,${Math.max(Y(vals[i]) - 12, 40)}px) translate(-50%,-100%)`;
      marks.forEach((m, k) => m.classList.toggle("on", k === i));
    };
    hit.addEventListener("pointermove", (e) => {
      const r = s.getBoundingClientRect(), x = ((e.clientX - r.left) / r.width) * W;
      show(clamp(Math.round(days.length === 1 ? 0 : ((x - pad.l) / cw) * (days.length - 1)), 0, days.length - 1));
    });
    hit.addEventListener("pointerleave", () => { active = -1; cross.style.opacity = 0; tip.style.opacity = 0; marks.forEach((m) => m.classList.remove("on")); });
  }

  function renderInsights() {
    const data = store["daily-sales"], panel = $("daily-sales-chart") && $("daily-sales-chart").closest(".owner-panel");
    if (!data || !panel) return;
    let bar = panel.querySelector(".pro-insights");
    if (bar) bar.remove();
    const days = data.daily_sales || [];
    if (!days.length) return;
    bar = el("div", "pro-insights");
    panel.insertBefore(bar, panel.querySelector(".chart-container"));
    const vals = days.map((d) => Number(d.revenue) || 0), total = vals.reduce((a, b) => a + b, 0);
    const bi = vals.indexOf(Math.max(...vals));
    const chip = (label, value, tone) => { const c = el("div", "ins" + (tone ? " " + tone : ""), undefined, bar); el("span", "", label, c); el("b", "", value, c); };
    chip("Best day", `${days[bi].date.slice(5)} · ${money0.format(vals[bi])}`);
    chip("Average per day", money0.format(total / days.length));
    if (days.length >= 4) {
      const half = Math.floor(days.length / 2), a = vals.slice(0, half).reduce((x, y) => x + y, 0) / half, b = vals.slice(half).reduce((x, y) => x + y, 0) / (days.length - half);
      const pct = a > 0 ? ((b - a) / a) * 100 : 0;
      chip("Recent trend", `${pct >= 0 ? "▲" : "▼"} ${Math.abs(pct).toFixed(1)}%`, pct >= 0 ? "up" : "down");
    }
    const modes = el("div", "pro-toggle", undefined, bar);
    [["area", "Area"], ["bars", "Bars"]].forEach(([m, label]) => {
      const b = el("button", m === chartMode ? "on" : "", label, modes);
      b.type = "button";
      b.addEventListener("click", () => { chartMode = m; modes.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); renderDaily(); });
    });
  }

  /* ---------- 5. order-status rings ---------- */
  function renderRings() {
    const d = store["order-status"];
    if (!d) return;
    const pct = d.status_percentages || {};
    ["pending", "preparing", "ready", "completed"].forEach((name, k) => {
      const n = $("status-" + name), card = n && n.closest(".owner-card");
      if (!card) return;
      card.dataset.st = name;
      card.querySelectorAll(".pro-ring").forEach((r) => r.remove());
      const p = clamp(Number(pct[name]) || 0, 0, 100);
      const s = svg("svg", { class: "pro-ring", viewBox: "0 0 100 100", "aria-hidden": "true" });
      svg("circle", { cx: 50, cy: 50, r: 42, fill: "none", stroke: "rgba(255,255,255,.1)", "stroke-width": 9 }, s);
      const arc = svg("circle", { class: "arc", cx: 50, cy: 50, r: 42, fill: "none", stroke: STATUS_COLOR[name], "stroke-width": 9, "stroke-linecap": "round", pathLength: 100, "stroke-dasharray": "100", "stroke-dashoffset": reduce ? 100 - p : 100, transform: "rotate(-90 50 50)" }, s);
      svg("text", { x: 50, y: 56, "text-anchor": "middle", class: "ring-t" }, s).textContent = `${Math.round(p)}%`;
      card.appendChild(s);
      if (!reduce) requestAnimationFrame(() => requestAnimationFrame(() => { arc.style.transition = `stroke-dashoffset 1.4s cubic-bezier(.22,1,.36,1) ${k * 120}ms`; arc.setAttribute("stroke-dashoffset", 100 - p); }));
    });
  }

  /* ---------- 6. revenue split bar ---------- */
  function renderSplit() {
    const d = store["revenue-by-status"], list = $("revenue-status-chart");
    if (!d || !list) return;
    const panel = list.closest(".owner-panel");
    panel.querySelectorAll(".pro-split-wrap").forEach((n) => n.remove());
    const entries = Object.entries(d.status_breakdown || {}).map(([k, v]) => [k, Number(v.revenue) || 0]).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]);
    const total = entries.reduce((a, [, v]) => a + v, 0);
    if (!total) return;
    const wrap = el("div", "pro-split-wrap");
    panel.insertBefore(wrap, list);
    const bar = el("div", "pro-split", undefined, wrap);
    entries.forEach(([k, v], i) => {
      const seg = el("span", "", undefined, bar);
      seg.style.flexGrow = v; seg.style.background = STATUS_COLOR[k] || "#9fb5aa"; seg.style.setProperty("--i", i);
      seg.title = `${k}: ${money0.format(v)}`;
    });
    const legend = el("div", "pro-legend", undefined, wrap);
    entries.forEach(([k, v]) => {
      const it = el("span", "", undefined, legend);
      const dot = el("i", "", undefined, it); dot.style.background = STATUS_COLOR[k] || "#9fb5aa";
      it.append(`${k.charAt(0).toUpperCase() + k.slice(1)} · ${((v / total) * 100).toFixed(1)}%`);
    });
  }

  /* ---------- 7. radial 24-hour busy clock ---------- */
  function renderClock() {
    const d = store["busy-periods"], list = $("busy-periods-list");
    if (!d || !list) return;
    const panel = list.closest(".owner-panel");
    panel.querySelectorAll(".pro-clockwrap").forEach((n) => n.remove());
    const periods = d.busy_periods || [];
    if (!periods.length) return;
    const counts = Array(24).fill(0);
    periods.forEach((p) => { const h = Number(p.hour); if (h >= 0 && h < 24) counts[h] = Number(p.order_count) || 0; });
    const max = Math.max(...counts, 1), peak = counts.indexOf(max);
    const wrap = el("div", "pro-clockwrap");
    panel.insertBefore(wrap, list);
    const S = 460, c = S / 2, r0 = 80, r1 = 182;
    const s = svg("svg", { class: "pro-clock", viewBox: `0 0 ${S} ${S}`, role: "img", "aria-label": `Orders by hour. Busiest hour is ${hourLabel(peak)}.` }, wrap);
    [r0 - 10, r1 + 10].forEach((r) => svg("circle", { cx: c, cy: c, r, fill: "none", stroke: "rgba(255,255,255,.08)" }, s));
    counts.forEach((v, h) => {
      const a = (h / 24) * Math.PI * 2 - Math.PI / 2, len = v ? Math.max(8, (v / max) * (r1 - r0)) : 4;
      const x1 = c + Math.cos(a) * r0, y1 = c + Math.sin(a) * r0, x2 = c + Math.cos(a) * (r0 + len), y2 = c + Math.sin(a) * (r0 + len);
      const t = v / max;
      svg("line", { class: "spoke" + (h === peak ? " peak" : ""), x1, y1, x2, y2, "stroke-width": 11, "stroke-linecap": "round", stroke: v ? (h === peak ? "#f2a93b" : `rgba(242,169,59,${(0.25 + 0.6 * t).toFixed(2)})`) : "rgba(255,255,255,.1)", style: `--len:${len.toFixed(1)};--i:${h}`, "stroke-dasharray": len.toFixed(1), "stroke-dashoffset": 0 }, s);
    });
    [[0, "12 AM"], [6, "6 AM"], [12, "12 PM"], [18, "6 PM"]].forEach(([h, label]) => {
      const a = (h / 24) * Math.PI * 2 - Math.PI / 2;
      svg("text", { class: "axis", x: c + Math.cos(a) * (r1 + 30), y: c + Math.sin(a) * (r1 + 30) + 4, "text-anchor": "middle" }, s).textContent = label;
    });
    svg("text", { class: "clk-k", x: c, y: c - 12, "text-anchor": "middle" }, s).textContent = "PEAK HOUR";
    svg("text", { class: "clk-v", x: c, y: c + 20, "text-anchor": "middle" }, s).textContent = hourLabel(peak);
    svg("text", { class: "clk-s", x: c, y: c + 42, "text-anchor": "middle" }, s).textContent = `${num.format(max)} orders`;
  }
  const hourLabel = (h) => `${h % 12 || 12} ${h < 12 ? "AM" : "PM"}`;

  /* ---------- clear our visuals if owner.js reports an error ---------- */
  function watchErrors() {
    const msg = $("dashboard-message");
    if (!msg) return;
    new MutationObserver(() => {
      if (!msg.classList.contains("owner-error")) return;
      document.querySelectorAll(".pro-chart,.pro-spark,.pro-ring,.pro-split-wrap,.pro-clockwrap,.pro-insights").forEach((n) => n.remove());
      const host = document.querySelector(".chart-container");
      if (host) host.classList.remove("pro");
    }).observe(msg, { attributes: true, attributeFilter: ["class"] });
  }

  /* ---------- quick date ranges (drives the existing form) ---------- */
  function initPresets() {
    const form = $("sales-filter"), start = $("start-date"), end = $("end-date");
    if (!form || !start || !end) return;
    const box = el("div", "pro-presets");
    box.setAttribute("role", "group"); box.setAttribute("aria-label", "Quick date ranges");
    form.insertBefore(box, form.firstChild);
    const iso = (d) => d.toLocaleDateString("en-CA");
    const sync = () => {
      const today = iso(new Date());
      box.querySelectorAll("button").forEach((b) => {
        const days = Number(b.dataset.days);
        let on = false;
        if (days === 0) on = !start.value && !end.value;
        else if (end.value === today) { const s = new Date(); s.setDate(s.getDate() - (days - 1)); on = start.value === iso(s); }
        b.classList.toggle("on", on);
      });
    };
    [["Last 7 days", 7], ["Last 30 days", 30], ["Last 90 days", 90], ["All time", 0]].forEach(([label, days]) => {
      const b = el("button", "", label, box);
      b.type = "button"; b.dataset.days = days;
      b.addEventListener("click", () => {
        if (days === 0) { start.value = ""; end.value = ""; }
        else { const e = new Date(), s = new Date(); s.setDate(e.getDate() - (days - 1)); start.value = iso(s); end.value = iso(e); }
        sync();
        if (form.requestSubmit) form.requestSubmit(); else form.dispatchEvent(new Event("submit", { cancelable: true }));
      });
    });
    [start, end].forEach((i) => i.addEventListener("change", sync));
    $("clear-filters") && $("clear-filters").addEventListener("click", () => setTimeout(sync, 0));
    sync();
  }

  /* ---------- page feel: kinetic headings, reveals, spotlight ---------- */
  function initFeel() {
    if (!reduce && "IntersectionObserver" in window) {
      const heads = document.querySelectorAll(".owner-header h1, .owner-section > h2");
      const kio = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("kin"); kio.unobserve(e.target); } }), { threshold: 0.4 });
      heads.forEach((h) => {
        let n = 0;
        const words = h.textContent.trim().split(/\s+/);
        h.textContent = "";
        words.forEach((w, i) => {
          const k = el("b", "kw", undefined, h), inner = el("b", "ki", w, k);
          inner.style.setProperty("--i", n++);
          if (i < words.length - 1) h.append(" ");
        });
        kio.observe(h);
      });
      const rio = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("in"); rio.unobserve(e.target); } }), { threshold: 0.08, rootMargin: "0px 0px -6% 0px" });
      document.querySelectorAll(".owner-section, .owner-filters").forEach((s) => { s.classList.add("pro-reveal"); rio.observe(s); });
    }
    if (finePointer && !reduce) {
      let raf = 0, last = null;
      document.addEventListener("pointermove", (e) => {
        last = e;
        if (raf) return;
        raf = requestAnimationFrame(() => {
          raf = 0;
          const c = last.target.closest && last.target.closest(".owner-card, .owner-panel");
          if (!c) return;
          const r = c.getBoundingClientRect();
          c.style.setProperty("--mx", `${last.clientX - r.left}px`);
          c.style.setProperty("--my", `${last.clientY - r.top}px`);
        });
      }, { passive: true });
    }
    // start the entrance only once the staff-session guard has revealed the page
    const go = () => { if (document.documentElement.style.visibility === "hidden") return requestAnimationFrame(go); document.body.classList.add("go"); };
    go();
  }

  /* ---------- wiring ---------- */
  const redraw = (key) => {
    if (key === "daily-sales") { renderSpark(); renderInsights(); renderDaily(); }
    else if (key === "order-status") renderRings();
    else if (key === "revenue-by-status") renderSplit();
    else if (key === "busy-periods") renderClock();
  };
  document.addEventListener("tf:owner", (e) => redraw(e.detail));

  // owner.js re-fetches everything on window resize just to redraw its canvas.
  // While our chart is active we redraw it ourselves and skip that wasteful reload.
  let resizeTimer = 0;
  window.addEventListener("resize", (e) => {
    const host = document.querySelector(".chart-container");
    if (!host || !host.classList.contains("pro")) return;
    e.stopImmediatePropagation();
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(renderDaily, 150);
  });

  const init = () => {
    initCounters(); initBars(); initPresets(); initFeel(); watchErrors();
    Object.keys(store).forEach(redraw); // data that arrived before the DOM was ready
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();