"use strict";
/* login-fx.js — "kitchen pass" login experience. Wraps the existing page (login.js untouched):
   all original IDs, the form submit and the role/PIN logic keep working. */
(() => {
  const $ = (id) => document.getElementById(id);
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fine = matchMedia("(hover:hover) and (pointer:fine)").matches;
  const root = document.documentElement;
  const make = (t, c, h) => { const n = document.createElement(t); if (c) n.className = c; if (h !== undefined) n.innerHTML = h; return n; };
  const watch = (n, fn, o) => { if (n) new MutationObserver(fn).observe(n, o || { childList: true, characterData: true, subtree: true }); };
  const raf2 = (f) => requestAnimationFrame(() => requestAnimationFrame(f));
  const card = document.querySelector(".card"), pin = $("pin"), go = $("go"), roles = document.querySelector(".roles");
  root.classList.add("fx");
  if (!card || !pin) return;

  /* ===== warp-speed ember tunnel (reacts to typing, errors and success) ===== */
  let pulse = 0, shock = 0, ok = false, mx = 0, my = 0;
  if (!reduce) {
    const cv = make("canvas", "fx-warp"); cv.setAttribute("aria-hidden", "true"); document.body.prepend(cv);
    const g = cv.getContext("2d"); let W = 0, H = 0; const size = () => { W = cv.width = innerWidth; H = cv.height = innerHeight; }; size(); addEventListener("resize", size);
    const N = fine ? 240 : 110, cols = ["255,138,76", "255,178,110", "241,234,217", "255,194,61"];
    const stars = Array.from({ length: N }, () => ({ x: (Math.random() - .5) * 2, y: (Math.random() - .5) * 2, z: Math.random(), c: cols[(Math.random() * 4) | 0] }));
    let speed = .004;
    (function loop() {
      requestAnimationFrame(loop); if (document.hidden) return;
      speed += ((ok ? .11 : .0045) + pulse - speed) * .08; pulse *= .92; shock *= .9;
      g.clearRect(0, 0, W, H);
      const cx = W / 2 + mx * 46 + (Math.random() - .5) * shock * 16, cy = H / 2 + my * 30 + (Math.random() - .5) * shock * 16, k = Math.min(W, H) * .5;
      for (const s of stars) {
        s.z -= speed; if (s.z <= .02) { s.z = 1; s.x = (Math.random() - .5) * 2; s.y = (Math.random() - .5) * 2; continue; }
        const z0 = Math.min(1, s.z + speed * (ok ? 4 : 7) + .003), x1 = cx + s.x / s.z * k, y1 = cy + s.y / s.z * k, x0 = cx + s.x / z0 * k, y0 = cy + s.y / z0 * k;
        if (x1 < -50 || x1 > W + 50 || y1 < -50 || y1 > H + 50) { s.z = 1; continue; }
        g.strokeStyle = `rgba(${shock > .15 ? "255,110,100" : s.c},${Math.min(1, (1 - s.z) * 1.1)})`; g.lineWidth = (1 - s.z) * 2.4 + .3; g.lineCap = "round";
        g.beginPath(); g.moveTo(x0, y0); g.lineTo(x1, y1); g.stroke();
      }
    })();
  }
  const grain = make("div", "fx-grain"); grain.setAttribute("aria-hidden", "true"); document.body.append(grain);
  const light = make("div", "fx-light"); light.setAttribute("aria-hidden", "true"); document.body.prepend(light);

  /* ===== story panel (left) ===== */
  const hero = make("section", "fx-hero", '<p class="fx-kick">TasteFlow · Staff access</p><h2 class="fx-big"></h2><p class="fx-lead">Sign in to open the Command Center and the Kitchen board.</p><div class="fx-chips"><span>Command Center</span><span>Menu</span><span>Analytics</span><span>Kitchen board</span></div><p class="fx-sec">🔒 Your session ends when you close this tab.</p>');
  document.querySelector(".brand").after(hero);
  const big = hero.querySelector(".fx-big");
  "Behind every great dish, a great crew.".split(" ").forEach((w, i) => { const m = make("span", "fx-wm"), s = make("span", "fx-w" + (w === "great" ? " hl" : "")); s.textContent = w; s.style.setProperty("--i", i); m.append(s); big.append(m, " "); });
  big.setAttribute("aria-label", "Behind every great dish, a great crew.");
  hero.querySelectorAll(".fx-chips span").forEach((c, i) => c.style.setProperty("--i", i));

  /* ===== animated padlock ===== */
  card.prepend(make("div", "fx-lock", '<svg viewBox="0 0 64 64" aria-hidden="true"><defs><linearGradient id="fxg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ffb078"/><stop offset="1" stop-color="#e8651f"/></linearGradient></defs><path class="sh" d="M22 28v-8a10 10 0 0 1 20 0v8"/><rect class="bd" x="14" y="28" width="36" height="26" rx="7"/><circle class="kh" cx="32" cy="40" r="3.5"/><path class="kl" d="M32 43v5"/></svg>'));

  /* ===== role cards: icons + sliding highlight ===== */
  if (roles) {
    [...roles.querySelectorAll("label")].forEach((l, i) => { const ic = make("i", "fx-ri"); ic.textContent = ["👑", "🍳"][i] || "•"; ic.setAttribute("aria-hidden", "true"); l.querySelector("input").after(ic); });
    const slide = make("div", "fx-slide"); slide.setAttribute("aria-hidden", "true"); roles.prepend(slide);
    const place = () => { const a = roles.querySelector("input:checked"); if (!a) return; const l = a.closest("label"); slide.style.height = l.offsetHeight + "px"; slide.style.transform = `translateY(${l.offsetTop}px)`; };
    roles.addEventListener("change", () => { place(); pin.focus({ preventScroll: true }); }); addEventListener("resize", place); place(); setTimeout(place, 400); document.fonts && document.fonts.ready.then(place);
  }

  /* ===== PIN field: animated dots, reveal, caps-lock hint, on-screen keypad ===== */
  const box = make("div", "fx-pinbox"); pin.before(box); box.append(pin);
  const dots = make("div", "fx-dots"); dots.setAttribute("aria-hidden", "true"); box.append(dots);
  const eye = make("button", "fx-eye", "👁"); eye.type = "button"; eye.setAttribute("aria-label", "Show PIN"); eye.setAttribute("aria-pressed", "false"); box.append(eye);
  let prevLen = 0;
  const render = () => {
    const v = pin.value, n = Math.max(6, v.length); while (dots.children.length < n) dots.append(make("i", "fx-d")); while (dots.children.length > n) dots.lastChild.remove();
    [...dots.children].forEach((d, i) => { const on = i < v.length; d.classList.toggle("on", on); d.textContent = on && box.classList.contains("reveal") ? v[i] : "";
      if (on && i === v.length - 1 && v.length > prevLen) { d.classList.remove("pop"); void d.offsetWidth; d.classList.add("pop"); } });
    if (v.length > prevLen) pulse += .022; prevLen = v.length; box.classList.remove("bad");
  };
  pin.addEventListener("input", render); render();
  eye.addEventListener("click", () => { const on = box.classList.toggle("reveal"); eye.setAttribute("aria-pressed", on); eye.setAttribute("aria-label", on ? "Hide PIN" : "Show PIN"); render(); pin.focus({ preventScroll: true }); });
  const caps = make("p", "fx-caps", "⇪ Caps Lock is on"); caps.hidden = true; box.after(caps);
  const capCheck = (e) => { caps.hidden = !(e.getModifierState && e.getModifierState("CapsLock")); };
  pin.addEventListener("keydown", capCheck); pin.addEventListener("keyup", capCheck);
  const kt = make("button", "fx-kp-t", "⌨ On-screen keypad"); kt.type = "button"; kt.setAttribute("aria-expanded", "false");
  const kp = make("div", "fx-kp", '<div><div class="fx-keys"></div></div>'); caps.after(kt, kp);
  const keys = kp.querySelector(".fx-keys");
  ["1", "2", "3", "4", "5", "6", "7", "8", "9", "✕", "0", "⌫"].forEach((k) => { const b = make("button", "", k); b.type = "button"; b.dataset.k = k; b.setAttribute("aria-label", k === "✕" ? "Clear" : k === "⌫" ? "Backspace" : k); keys.append(b); });
  keys.addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; const k = b.dataset.k;
    pin.value = k === "✕" ? "" : k === "⌫" ? pin.value.slice(0, -1) : pin.value + k; pin.dispatchEvent(new Event("input", { bubbles: true })); navigator.vibrate && navigator.vibrate(8); });
  kt.addEventListener("click", () => { const o = kp.classList.toggle("open"); kt.setAttribute("aria-expanded", o); kt.textContent = o ? "⌨ Hide keypad" : "⌨ On-screen keypad"; });
  addEventListener("keydown", (e) => { if (/^\d$/.test(e.key) && !e.ctrlKey && !e.metaKey && !/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) pin.focus({ preventScroll: true }); });

  /* ===== failure: lock shakes, dots flash red, tunnel shudders ===== */
  watch($("err"), () => {
    if (!$("err").textContent) return; box.classList.add("bad"); shock = 1; pulse = .03;
    if (!reduce) { card.animate([{ translate: "0" }, { translate: "-14px" }, { translate: "12px" }, { translate: "-8px" }, { translate: "5px" }, { translate: "0" }], { duration: 550, easing: "ease-out" }); const lk = card.querySelector(".fx-lock"); lk && lk.animate([{ transform: "rotate(0)" }, { transform: "rotate(-14deg)" }, { transform: "rotate(12deg)" }, { transform: "rotate(-7deg)" }, { transform: "none" }], { duration: 600 }); }
  });
  watch(go, () => card.classList.toggle("fx-load", go.disabled), { attributes: true, attributeFilter: ["disabled"] });

  /* ===== success: api.js calls window.__tfRedirect(url) — we play the unlock, then navigate ===== */
  let leaving = false;
  window.__tfRedirect = (u) => {
    if (leaving) return; leaving = true;
    if (reduce) { location.replace(u); return; }
    root.classList.add("fx-ok"); ok = true; document.body.append(make("div", "fx-flash"));
    setTimeout(() => { const c = make("div", "fx-curtain down"); document.body.append(c); raf2(() => c.classList.add("in")); }, 750);
    setTimeout(() => location.replace(u), 1400);
  };

  /* ===== curtain in / out for ordinary links ===== */
  if (!reduce) {
    const cu = make("div", "fx-curtain"); cu.setAttribute("aria-hidden", "true"); document.body.append(cu); raf2(() => cu.classList.add("up")); setTimeout(() => cu.remove(), 1300);
    document.addEventListener("click", (e) => {
      const a = e.target.closest && e.target.closest("a[href]"); if (!a || a.target || e.metaKey || e.ctrlKey || e.shiftKey || e.button || a.getAttribute("href") === "#" || a.getAttribute("href").startsWith("#")) return;
      const u = new URL(a.href, location.href); if (u.origin !== location.origin) return;
      e.preventDefault(); const c = make("div", "fx-curtain down"); document.body.append(c); raf2(() => c.classList.add("in")); setTimeout(() => { location.href = a.href; }, 520);
    });
  }

  /* ===== pointer: card tilt + glare, cursor light, tunnel parallax; ripples ===== */
  if (fine && !reduce) addEventListener("pointermove", (e) => {
    light.style.transform = `translate(${e.clientX}px,${e.clientY}px)`; light.classList.add("on");
    mx = e.clientX / innerWidth - .5; my = e.clientY / innerHeight - .5;
    const r = card.getBoundingClientRect(), dx = (e.clientX - (r.left + r.width / 2)) / innerWidth, dy = (e.clientY - (r.top + r.height / 2)) / innerHeight;
    card.style.setProperty("--ry", dx * 12 + "deg"); card.style.setProperty("--rx", -dy * 12 + "deg"); card.style.setProperty("--gx", e.clientX - r.left + "px"); card.style.setProperty("--gy", e.clientY - r.top + "px");
  }, { passive: true });
  document.addEventListener("pointerdown", (e) => {
    const b = e.target.closest && e.target.closest(".btn,.fx-keys button"); if (!b || reduce) return;
    const r = b.getBoundingClientRect(), s = Math.max(r.width, r.height) * 2, sp = make("span", "fx-rip"); sp.style.cssText = `width:${s}px;height:${s}px;left:${e.clientX - r.left - s / 2}px;top:${e.clientY - r.top - s / 2}px`; b.append(sp); setTimeout(() => sp.remove(), 720);
  });

  /* focus the PIN once the intro has played (unless already signed in) */
  setTimeout(() => { if ($("signed").hidden) pin.focus({ preventScroll: true }); }, reduce ? 100 : 1500);
})();