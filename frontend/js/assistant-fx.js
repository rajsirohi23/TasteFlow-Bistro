"use strict";
/* assistant-fx.js — motion layer for assistant.html. Observes the DOM console.js renders; never edits its logic. */
(() => {
  const $ = (id) => document.getElementById(id);
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fine = matchMedia("(hover:hover) and (pointer:fine)").matches;
  const root = document.documentElement;
  const make = (t, c, h) => { const n = document.createElement(t); if (c) n.className = c; if (h !== undefined) n.innerHTML = h; return n; };
  const watch = (n, fn, o) => { if (n) new MutationObserver(fn).observe(n, o || { childList: true, characterData: true, subtree: true }); };
  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
  const msgs = $("messages"), send = $("send-btn");
  root.classList.add("fx");
  if (!msgs) return;

  /* ----- AI avatar in the header + page tint follow "thinking" ----- */
  const head = document.querySelector(".chat .panel-head");
  const avatar = make("div", "fx-avatar"); avatar.setAttribute("aria-hidden", "true");
  if (head && head.firstElementChild) {
    const d = head.firstElementChild, w = make("div", "fx-ttl"); while (d.firstChild) w.append(d.firstChild);
    d.className = "fx-head-l"; d.append(avatar, w);
  }
  let typing = null;
  const showTyping = () => { if (typing) return; typing = make("div", "msg bot fx-typing", "<i></i><i></i><i></i>"); msgs.append(typing); msgs.scrollTop = msgs.scrollHeight; };
  const hideTyping = () => { if (typing) typing.remove(); typing = null; };
  const sync = () => { const s = send.disabled ? "thinking" : "idle"; root.dataset.vstate = s; avatar.dataset.s = s; s === "thinking" ? showTyping() : hideTyping(); };
  watch(send, sync, { attributes: true, attributeFilter: ["disabled"] }); sync();

  /* ----- background dust ----- */
  if (!reduce) {
    const mv = make("canvas", "fx-motes"); mv.setAttribute("aria-hidden", "true"); document.body.prepend(mv);
    const m = mv.getContext("2d"); let W = 0, H = 0; const size = () => { W = mv.width = innerWidth; H = mv.height = innerHeight; }; size(); addEventListener("resize", size);
    const ps = Array.from({ length: fine ? 30 : 12 }, () => ({ x: Math.random() * W, y: Math.random() * H, r: .6 + Math.random() * 1.6, v: .06 + Math.random() * .22, a: .1 + Math.random() * .3, p: Math.random() * 6.28 }));
    (function dust() { requestAnimationFrame(dust); if (document.hidden) return; m.clearRect(0, 0, W, H);
      ps.forEach((p) => { p.y -= p.v; p.p += .01; p.x += Math.sin(p.p) * .2; if (p.y < -5) { p.y = H + 5; p.x = Math.random() * W; } m.beginPath(); m.fillStyle = `rgba(255,170,120,${p.a})`; m.arc(p.x, p.y, p.r, 0, 6.28); m.fill(); }); })();
  }

  /* ----- bot replies appear word by word; dish cards get a stagger index ----- */
  function reveal(n) {
    if (n.dataset.fx || !n.classList.contains("bot") || n.classList.contains("live") || n.classList.contains("fx-typing")) return;
    n.dataset.fx = "1";
    n.querySelectorAll(".dish").forEach((d, i) => d.style.setProperty("--n", i));
    const t = n.firstChild; if (reduce || !t || t.nodeType !== 3 || t.textContent.length > 420) return;
    const frag = document.createDocumentFragment();
    t.textContent.split(/(\s+)/).forEach((w, i) => { if (!w.trim()) { frag.append(w); return; } const s = make("span", "fx-t"); s.textContent = w; s.style.setProperty("--i", Math.min(i / 2, 45)); frag.append(s); });
    n.replaceChild(frag, t);
  }
  [...msgs.children].forEach(reveal);

  /* ----- confetti ----- */
  function confetti(n = 110) {
    if (reduce) return;
    const c = make("canvas", "fx-confetti"); c.width = innerWidth; c.height = innerHeight; c.setAttribute("aria-hidden", "true"); document.body.append(c);
    const g = c.getContext("2d"), cols = ["#f1ead9", "#ff8a4c", "#ffc23d", "#6fd49a"];
    const ps = Array.from({ length: n }, () => ({ x: c.width / 2 + (Math.random() - .5) * 140, y: c.height * .5, vx: (Math.random() - .5) * 17, vy: -8 - Math.random() * 12, w: 4 + Math.random() * 6, h: 8 + Math.random() * 8, r: Math.random() * 6, vr: (Math.random() - .5) * .4, c: cols[(Math.random() * 4) | 0] }));
    const t0 = performance.now();
    (function loop(t) { g.clearRect(0, 0, c.width, c.height);
      ps.forEach((p) => { p.vy += .36; p.vx *= .99; p.x += p.vx; p.y += p.vy; p.r += p.vr; g.save(); g.translate(p.x, p.y); g.rotate(p.r); g.fillStyle = p.c; g.globalAlpha = clamp(1 - (t - t0) / 3200); g.fillRect(-p.w / 2, -p.h / 2, p.w, p.h); g.restore(); });
      if (t - t0 < 3200) requestAnimationFrame(loop); else c.remove(); })(t0);
  }
  watch(msgs, (muts) => muts.forEach((m) => m.addedNodes.forEach((n) => {
    if (n === typing || !n.classList) return;
    if (n.classList.contains("bot")) { hideTyping(); reveal(n); if (n.classList.contains("live")) confetti(80); else if (/ready for pickup/i.test(n.textContent)) confetti(); }
  })), { childList: true });

  /* ----- cart pill in the top bar + fly-to-cart ----- */
  const pill = make("a", "fx-cart", "<i>🛒</i><b></b><span></span>"); pill.href = "#cart"; pill.hidden = true;
  const nav = document.querySelector(".topbar nav"); nav && nav.after(pill);
  let lastN = 0;
  const updCart = () => {
    const lines = [...$("cart").querySelectorAll(".cart-line")];
    if (!lines.length) { pill.hidden = true; lastN = 0; return; }
    let n = 0; lines.forEach((l) => { const m = /^(\d+)\s×/.exec(l.firstChild ? l.firstChild.textContent : ""); n += m ? +m[1] : 1; });
    const tot = $("cart").querySelector(".cart-total");
    pill.hidden = false; pill.querySelector("b").textContent = n + (n > 1 ? " items" : " item"); pill.querySelector("span").textContent = tot && tot.lastChild ? tot.lastChild.textContent : "";
    if (n !== lastN && !reduce) { pill.classList.remove("fx-bump"); void pill.offsetWidth; pill.classList.add("fx-bump"); }
    lastN = n;
  };
  watch($("cart"), updCart); updCart();
  pill.addEventListener("click", (e) => { e.preventDefault(); $("cart").scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" }); });
  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest(".dish button"); if (!b || reduce) return;
    const a = b.getBoundingClientRect(), t = (pill.hidden ? $("cart") : pill).getBoundingClientRect();
    const d = make("div", "fx-fly"); d.style.left = a.left + a.width / 2 + "px"; d.style.top = a.top + a.height / 2 + "px"; document.body.append(d);
    const dx = t.left + t.width / 2 - (a.left + a.width / 2), dy = t.top + t.height / 2 - (a.top + a.height / 2);
    d.animate([{ transform: "translate(0,0) scale(1)", opacity: 1 }, { transform: `translate(${dx * .5}px,${dy - 90}px) scale(1.2)`, opacity: 1, offset: .45 }, { transform: `translate(${dx}px,${dy}px) scale(.3)`, opacity: .2 }], { duration: 800, easing: "cubic-bezier(.5,0,.3,1)" }).onfinish = () => d.remove();
  }, true);

  /* ----- pointer: panel/dish spotlight, dish tilt, magnetic send button ----- */
  let px = 0, py = 0, tgt = null, raf = 0, tilted = null, mag = null;
  const frame = () => {
    raf = 0;
    const panel = tgt && tgt.closest ? tgt.closest(".panel") : null;
    if (panel) { const r = panel.getBoundingClientRect(); panel.style.setProperty("--px", px - r.left + "px"); panel.style.setProperty("--py", py - r.top + "px"); }
    const dish = tgt && tgt.closest ? tgt.closest(".dish") : null;
    if (tilted && tilted !== dish) { tilted.style.setProperty("--rx", "0deg"); tilted.style.setProperty("--ry", "0deg"); tilted = null; }
    if (dish) { const r = dish.getBoundingClientRect(); dish.style.setProperty("--px", px - r.left + "px"); dish.style.setProperty("--py", py - r.top + "px");
      if (!reduce) { dish.style.setProperty("--ry", ((px - r.left) / r.width - .5) * 6 + "deg"); dish.style.setProperty("--rx", -((py - r.top) / r.height - .5) * 5 + "deg"); } tilted = dish; }
    const m = tgt && tgt.closest ? tgt.closest("#send-btn,.ghost,.fx-cart") : null;
    if (mag && mag !== m) { mag.style.transform = ""; mag = null; }
    if (m && !m.disabled && !reduce) { const r = m.getBoundingClientRect(); m.style.transform = `translate(${(px - r.left - r.width / 2) * .22}px,${(py - r.top - r.height / 2) * .3}px)`; mag = m; }
  };
  if (fine) addEventListener("pointermove", (e) => { px = e.clientX; py = e.clientY; tgt = e.target; if (!raf) raf = requestAnimationFrame(frame); }, { passive: true });

  /* ----- chips + quick replies stagger, "/" focuses the input ----- */
  const stagger = () => [...$("chips").children].forEach((b, i) => b.style.setProperty("--i", i)); stagger(); watch($("chips"), stagger, { childList: true });
  addEventListener("keydown", (e) => { if (e.key !== "/" || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return; e.preventDefault(); $("chat-input").focus(); });
})();

/* ===== v2 advanced layer: neural canvas, agent trail, dish meta, kitchen gauge, count-up, command palette ===== */
(() => {
  const $ = (id) => document.getElementById(id);
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fine = matchMedia("(hover:hover) and (pointer:fine)").matches;
  const make = (t, c, h) => { const n = document.createElement(t); if (c) n.className = c; if (h !== undefined) n.innerHTML = h; return n; };
  const watch = (n, fn, o) => { if (n) new MutationObserver(fn).observe(n, o || { childList: true, characterData: true, subtree: true }); };
  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
  const msgs = $("messages"), chat = document.querySelector(".chat"), send = $("send-btn");
  if (!msgs || !chat) return;

  /* 1 — neural constellation behind the chat: wakes up and sends light pulses while the AI thinks */
  if (!reduce) {
    const cv = make("canvas", "fx-net"); cv.setAttribute("aria-hidden", "true"); chat.prepend(cv);
    const g = cv.getContext("2d"); let W = 0, H = 0, mx = -1e3, my = -1e3, thinking = false;
    const fit = () => { W = cv.width = chat.clientWidth; H = cv.height = chat.clientHeight; }; new ResizeObserver(fit).observe(chat); fit();
    const N = fine ? 46 : 22, ns = Array.from({ length: N }, () => ({ x: Math.random() * W, y: Math.random() * H, vx: (Math.random() - .5) * .25, vy: (Math.random() - .5) * .25 })), pulses = [];
    chat.addEventListener("pointermove", (e) => { const r = chat.getBoundingClientRect(); mx = e.clientX - r.left; my = e.clientY - r.top; }, { passive: true });
    chat.addEventListener("pointerleave", () => { mx = my = -1e3; });
    watch(send, () => { thinking = send.disabled; }, { attributes: true, attributeFilter: ["disabled"] });
    (function loop() {
      requestAnimationFrame(loop); if (document.hidden || !W) return; g.clearRect(0, 0, W, H);
      ns.forEach((n) => { n.x += n.vx; n.y += n.vy; if (n.x < 0 || n.x > W) n.vx *= -1; if (n.y < 0 || n.y > H) n.vy *= -1; const dx = mx - n.x, dy = my - n.y, d = Math.hypot(dx, dy); if (d < 140 && d > 1) { n.x += dx / d * .35; n.y += dy / d * .35; } });
      const L = 125, col = thinking ? "90,169,255" : "255,138,76";
      for (let i = 0; i < N; i++) {
        const a = ns[i];
        for (let j = i + 1; j < N; j++) { const b = ns[j], d = Math.hypot(a.x - b.x, a.y - b.y);
          if (d < L) { g.strokeStyle = `rgba(${col},${(1 - d / L) * (thinking ? .38 : .16)})`; g.lineWidth = 1; g.beginPath(); g.moveTo(a.x, a.y); g.lineTo(b.x, b.y); g.stroke(); if (thinking && Math.random() < .005 && pulses.length < 36) pulses.push({ a, b, k: 0 }); } }
        g.fillStyle = `rgba(${col},.55)`; g.beginPath(); g.arc(a.x, a.y, 1.8, 0, 6.28); g.fill();
      }
      for (let i = pulses.length - 1; i >= 0; i--) { const p = pulses[i]; p.k += .03; if (p.k >= 1) { pulses.splice(i, 1); continue; }
        g.fillStyle = "rgba(255,255,255,.9)"; g.shadowColor = `rgb(${col})`; g.shadowBlur = 12; g.beginPath(); g.arc(p.a.x + (p.b.x - p.a.x) * p.k, p.a.y + (p.b.y - p.a.y) * p.k, 2.6, 0, 6.28); g.fill(); g.shadowBlur = 0; }
    })();
  }

  /* 2 — "agent trail" under each reply, read from the real execution trace console.js records */
  const NAMES = { supervisor: "Supervisor", menu: "Menu", order: "Order", kitchen: "Kitchen", intelligence: "Insights", tracking: "Tracking", feedback: "Feedback", inventory: "Inventory" };
  let tt = 0;
  watch($("trace"), () => { clearTimeout(tt); tt = setTimeout(() => {
    const steps = [...$("trace").querySelectorAll(".step .badge")]; if (!steps.length) return;
    const ids = [...new Set(steps.map((b) => b.textContent.trim()))];
    const bots = [...msgs.querySelectorAll(".msg.bot:not(.live):not(.fx-typing)")], last = bots[bots.length - 1];
    if (!last || last.querySelector(".fx-trail")) return;
    const tr = make("div", "fx-trail"), m = /(\d+) steps · (\d+) ms/.exec($("run-summary").textContent);
    ids.forEach((a, i) => { const s = make("span", "badge b-" + a); s.textContent = NAMES[a] || a; s.style.setProperty("--i", i); tr.append(s); });
    if (m) tr.append(make("em", "", `⚡ ${m[1]} steps · ${m[2]} ms`));
    last.append(tr); msgs.scrollTop = msgs.scrollHeight;
  }, 450); }, { childList: true });

  /* 3 — dish metadata becomes tag chips + a spice meter; "Add to cart" confirms itself */
  const LV = { none: 0, mild: 1, low: 1, medium: 2, hot: 3, high: 3, extra: 3 };
  const enhance = (root) => root.querySelectorAll && root.querySelectorAll(".dish:not([data-fm])").forEach((d) => {
    d.dataset.fm = "1"; const meta = d.querySelector(".dish-meta"); if (!meta) return;
    const box = make("div", "fx-meta");
    meta.textContent.split(" · ").forEach((p) => {
      const m = /(none|mild|low|medium|hot|high|extra)\s*spice/i.exec(p);
      if (m) { const s = make("span", "fx-spice"); s.title = p; for (let i = 0; i < 3; i++) { const f = make("i", i < LV[m[1].toLowerCase()] ? "on" : ""); f.textContent = "🌶"; f.style.setProperty("--k", i); s.append(f); } box.append(s); }
      else { const c = make("span", "fx-tag"); c.textContent = p; box.append(c); }
    });
    meta.hidden = true; meta.after(box);
  });
  enhance(msgs); watch(msgs, (ms) => ms.forEach((m) => m.addedNodes.forEach(enhance)), { childList: true });
  document.addEventListener("click", (e) => { const b = e.target.closest && e.target.closest(".dish button"); if (!b || b.dataset.fa) return; b.dataset.fa = "1"; const old = b.textContent; b.textContent = "Added ✓"; b.classList.add("fx-added"); setTimeout(() => { b.textContent = old; b.classList.remove("fx-added"); delete b.dataset.fa; }, 1700); }, true);

  /* 4 — cart total counts up */
  const cartEl = $("cart"); let lastCT = null, counting = false;
  watch(cartEl, () => {
    if (counting) return; const sp = cartEl.querySelector(".cart-total span:last-child");
    if (!sp) { lastCT = null; return; }
    const n = parseInt(sp.textContent.replace(/[^\d]/g, ""), 10); if (isNaN(n) || n === lastCT) return;
    const from = lastCT || 0; lastCT = n; if (reduce) return; counting = true; const t0 = performance.now();
    const step = (t) => { const k = clamp((t - t0) / 800), e = 1 - Math.pow(1 - k, 4); sp.textContent = "₹" + Math.round(from + (n - from) * e).toLocaleString("en-IN"); if (k < 1) requestAnimationFrame(step); else counting = false; };
    requestAnimationFrame(step);
  });

  /* 5 — kitchen busyness as an animated gauge (reads the level console.js renders) */
  const kit = $("kitchen");
  if (kit) {
    const gauge = make("div", "fx-gauge", '<svg viewBox="0 0 200 120" aria-hidden="true"><path class="s1" d="M20 100 A80 80 0 0 1 60 30.7"/><path class="s2" d="M60 30.7 A80 80 0 0 1 140 30.7"/><path class="s3" d="M140 30.7 A80 80 0 0 1 180 100"/><line class="fx-needle" x1="100" y1="100" x2="100" y2="38"/><circle cx="100" cy="100" r="6" fill="#f1ead9"/><text x="100" y="118"></text></svg>');
    gauge.hidden = true; kit.before(gauge);
    const upd = () => { const lv = kit.querySelector(".level"); if (!lv) { gauge.hidden = true; return; }
      const l = ["light", "moderate", "busy"].find((x) => lv.classList.contains(x)); if (!l) return;
      gauge.hidden = false; gauge.dataset.l = l; gauge.style.setProperty("--ang", { light: "-60deg", moderate: "0deg", busy: "60deg" }[l]);
      const w = /~(\d+)\s*min/.exec(kit.textContent); gauge.querySelector("text").textContent = w ? `~${w[1]} min wait` : ""; };
    watch(kit, upd, { childList: true }); upd();
  }

  /* 6 — command palette (Ctrl/⌘ + K) */
  const pal = make("div", "fx-pal", '<div class="fx-pal-box"><input placeholder="Search ideas, or type anything and press Enter to ask…" aria-label="Command palette"><ul></ul><p>↑↓ move · Enter run · Esc close</p></div>'); pal.hidden = true; document.body.append(pal);
  const inp = pal.querySelector("input"), ul = pal.querySelector("ul"); let items = [], list = [], sel = 0;
  const close = () => { pal.hidden = true; };
  const run = (it) => { close(); it.run(); };
  const render = () => {
    const q = inp.value.toLowerCase(); list = items.filter((i) => i.label.toLowerCase().includes(q)); sel = clamp(sel, 0, Math.max(0, list.length - 1)); ul.replaceChildren();
    list.forEach((it, i) => { const li = make("li", i === sel ? "on" : ""); const ic = make("i"); ic.textContent = it.icon; const sp = make("span"); sp.textContent = it.label; li.append(ic, sp); li.addEventListener("click", () => run(it)); ul.append(li); });
  };
  const open = () => {
    items = [...$("chips").children].map((b) => ({ icon: "✦", label: b.title || b.textContent, run: () => b.click() }))
      .concat([{ icon: "↺", label: "Start a new conversation", run: () => $("reset-btn").click() }, { icon: "🎤", label: "Switch to voice ordering", run: () => { location.href = "voice.html"; } }, { icon: "📦", label: "Track an order", run: () => { location.href = "track.html"; } }]);
    pal.hidden = false; inp.value = ""; sel = 0; render(); inp.focus();
  };
  inp.addEventListener("input", () => { sel = 0; render(); });
  inp.addEventListener("keydown", (e) => {
    if (e.key === "Escape") close(); else if (e.key === "ArrowDown") { sel++; render(); e.preventDefault(); } else if (e.key === "ArrowUp") { sel--; render(); e.preventDefault(); }
    else if (e.key === "Enter") { if (list[sel]) run(list[sel]); else if (inp.value.trim()) { close(); $("chat-input").value = inp.value.trim(); $("chat-form").requestSubmit(); } }
  });
  pal.addEventListener("click", (e) => { if (e.target === pal) close(); });
  addEventListener("keydown", (e) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); pal.hidden ? open() : close(); } });
  const kb = make("button", "fx-kbtn", "Ctrl K"); kb.type = "button"; kb.addEventListener("click", open); const nav = document.querySelector(".topbar nav"); nav && nav.after(kb);
})();