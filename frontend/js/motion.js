"use strict";
/* TasteFlow motion layer. Purely additive: it never touches menu.js state, IDs or the API.
   It only toggles classes / CSS variables that premium.css reads. */
(() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const finePointer = matchMedia("(hover: hover) and (pointer: fine)").matches;
  const $ = (selector) => document.querySelector(selector);

  const header = $(".site-header");
  const heroVisual = $(".hero-visual");
  const grid = $("#menu-grid");
  const cartCount = $("#cart-count");

  // Header shadow + very light hero parallax (one rAF-throttled scroll listener).
  const cssScrollAnim = !!(window.CSS && CSS.supports && CSS.supports("animation-timeline: scroll()"));
  let ticking = false, syncMode = false, scrollTimer = 0;
  const rootEl = document.documentElement;
  const applyScroll = () => {
    const y = window.scrollY;
    if (header) header.classList.toggle("is-scrolled", y > 12);
    if (heroVisual && !reduce && !cssScrollAnim && y < 900) {
      heroVisual.style.setProperty("--py", `${Math.round(y * -0.05)}px`);
    }
    // hover effects are paused while scrolling so cards passing under the cursor don't trigger restyles
    if (!rootEl.classList.contains("is-scrolling")) rootEl.classList.add("is-scrolling");
    clearTimeout(scrollTimer);
    scrollTimer = setTimeout(() => rootEl.classList.remove("is-scrolling"), 140);
  };
  function onScroll() {
    if (syncMode) return applyScroll();
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => { applyScroll(); ticking = false; });
  }
  addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  // Scroll reveal for three key blocks only.
  if (!reduce && "IntersectionObserver" in window) {
    const io = new IntersectionObserver(
      (entries) =>
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          entry.target.classList.add("in");
          io.unobserve(entry.target);
        }),
      { threshold: 0.15, rootMargin: "0px 0px -8% 0px" },
    );
    document
      .querySelectorAll(".section-heading, .story-section, .assistant-preview, .journey-head, .journey-step, .journey-stats, .finale p, .finale-actions")
      .forEach((el) => {
        el.classList.add("reveal");
        io.observe(el);
      });
  }

  // Stagger food cards only when the visible set of dishes changes
  // (menu.js re-renders the grid on every add-to-cart; that must not replay the animation).
  if (grid) {
    let signature = "";
    let timer;
    new MutationObserver(() => {
      const cards = [...grid.querySelectorAll(".food-card")];
      const next = cards.map((c) => c.querySelector("h3")?.textContent || "").join("|");
      if (!cards.length || next === signature) return;
      signature = next;
      if (reduce) return;
      cards.forEach((card, i) => card.style.setProperty("--i", Math.min(i, 10)));
      grid.classList.add("is-entering");
      clearTimeout(timer);
      timer = setTimeout(() => grid.classList.remove("is-entering"), 1400);
    }).observe(grid, { childList: true });

    // Subtle 3D tilt + spotlight (mouse devices only).
    if (finePointer && !reduce) {
      grid.addEventListener("pointermove", (event) => {
        const card = event.target.closest(".food-card");
        if (!card) return;
        const rect = card.getBoundingClientRect();
        const x = (event.clientX - rect.left) / rect.width;
        const y = (event.clientY - rect.top) / rect.height;
        card.style.setProperty("--ry", `${((x - 0.5) * 6).toFixed(2)}deg`);
        card.style.setProperty("--rx", `${((0.5 - y) * 5).toFixed(2)}deg`);
        card.style.setProperty("--mx", `${(x * 100).toFixed(1)}%`);
        card.style.setProperty("--my", `${(y * 100).toFixed(1)}%`);
      });
      grid.addEventListener("pointerout", (event) => {
        const card = event.target.closest(".food-card");
        if (card && !card.contains(event.relatedTarget)) {
          card.style.removeProperty("--rx");
          card.style.removeProperty("--ry");
        }
      });
    }
  }

  // Bounce the cart badge when the count changes.
  if (cartCount) {
    let last = cartCount.textContent;
    new MutationObserver(() => {
      if (cartCount.textContent === last) return;
      last = cartCount.textContent;
      cartCount.classList.remove("bump");
      void cartCount.offsetWidth;
      cartCount.classList.add("bump");
    }).observe(cartCount, { childList: true, characterData: true, subtree: true });
  }
  // Pause infinite ambient animations while their section is offscreen.
  if ("IntersectionObserver" in window) {
    const ambient = new IntersectionObserver((entries) =>
      entries.forEach((e) => e.target.classList.toggle("is-offscreen", !e.isIntersecting)),
    );
    document.querySelectorAll(".hero, .story-section, .assistant-preview, .marquee, .feast").forEach((el) => ambient.observe(el));

    // Scrollspy: highlight the nav link for the section in view.
    const links = [...document.querySelectorAll('.nav-link[href^="#"]')];
    const spy = new IntersectionObserver(
      (entries) =>
        entries.forEach((e) => {
          if (!e.isIntersecting) return;
          links.forEach((a) => a.classList.toggle("active", a.getAttribute("href") === "#" + e.target.id));
        }),
      { rootMargin: "-45% 0px -50% 0px" },
    );
    links.forEach((a) => {
      const target = document.getElementById(a.getAttribute("href").slice(1));
      if (target) spy.observe(target);
    });
    // sections without a nav link still clear the highlight when they are in view
    [$(".hero"), $("#journey"), $("#ai-assistant"), $("#finale")].forEach((el) => el && spy.observe(el));
  }
  /* ===== Advanced layer ===== */

  // 1. Headline: word-by-word mask reveal (gradient span stays one unit so its clip stays intact).
  const h1 = $(".hero h1");
  if (h1 && !reduce) {
    let n = 0;
    const wrap = (node) => {
      const w = document.createElement("b"); w.className = "w";
      const i = document.createElement("b"); i.className = "wi"; i.style.setProperty("--wi", n++);
      i.appendChild(node); w.appendChild(i); return w;
    };
    [...h1.childNodes].forEach((node) => {
      if (node.nodeType === 3) {
        const frag = document.createDocumentFragment();
        node.textContent.split(/(\s+)/).forEach((t) => {
          if (!t) return;
          frag.appendChild(/^\s+$/.test(t) ? document.createTextNode(" ") : wrap(document.createTextNode(t)));
        });
        node.replaceWith(frag);
      } else if (node.nodeName === "SPAN") {
        node.replaceWith(wrap(node.cloneNode(true)));
      }
    });
    h1.classList.add("is-split");
  }

  // 2. Hero: pointer depth (ingredients + photo) and drifting saffron dust on a capped-DPR canvas.
  const hero = $(".hero");
  if (hero && !reduce) {
    let hx = 0, hy = 0, pending = 0;
    if (finePointer) {
      hero.addEventListener("pointermove", (e) => {
        const r = hero.getBoundingClientRect();
        hx = ((e.clientX - r.left) / r.width) * 2 - 1;
        hy = ((e.clientY - r.top) / r.height) * 2 - 1;
        if (!pending) pending = requestAnimationFrame(() => {
          hero.style.setProperty("--mx2", hx.toFixed(3));
          hero.style.setProperty("--my2", hy.toFixed(3));
          pending = 0;
        });
      });
      hero.addEventListener("pointerleave", () => {
        hero.style.setProperty("--mx2", 0);
        hero.style.setProperty("--my2", 0);
      });
    }
    const dust = document.createElement("div");
    dust.className = "hero-dust"; dust.setAttribute("aria-hidden", "true");
    for (let n = 0; n < (innerWidth < 650 ? 12 : 22); n++) {
      const m = document.createElement("i");
      m.style.cssText = `left:${(Math.random() * 100).toFixed(1)}%;--s:${(Math.random() * 3 + 2).toFixed(1)}px;--dur:${(Math.random() * 9 + 9).toFixed(1)}s;--dl:-${(Math.random() * 16).toFixed(1)}s;--dx:${(Math.random() * 80 - 40).toFixed(0)}px`;
      if (Math.random() > 0.7) m.className = "w";
      dust.appendChild(m);
    }
    hero.prepend(dust);

  }

  // 3. Magnetic buttons + soft cursor glow (mouse devices only).
  if (finePointer && !reduce) {
    const magnet = (el) => {
      let x = 0, y = 0, tx = 0, ty = 0, raf = 0;
      const step = () => {
        x += (tx - x) * 0.18; y += (ty - y) * 0.18;
        el.style.translate = `${x.toFixed(2)}px ${y.toFixed(2)}px`;
        if (tx || ty || Math.abs(x) + Math.abs(y) > 0.05) raf = requestAnimationFrame(step);
        else { el.style.translate = ""; raf = 0; }
      };
      el.addEventListener("pointermove", (e) => {
        const r = el.getBoundingClientRect();
        tx = (e.clientX - r.left - r.width / 2) * 0.25;
        ty = (e.clientY - r.top - r.height / 2) * 0.35;
        if (!raf) raf = requestAnimationFrame(step);
      });
      el.addEventListener("pointerleave", () => { tx = ty = 0; if (!raf) raf = requestAnimationFrame(step); });
    };
    document.querySelectorAll(".hero .button, .assistant-actions .button, .cart-button, .voice-launcher").forEach(magnet);

    const glow = document.createElement("div");
    glow.className = "cursor-glow"; glow.setAttribute("aria-hidden", "true");
    document.body.appendChild(glow);
    let gx = innerWidth / 2, gy = innerHeight / 2, px = gx, py = gy;
    let glowRun = false;
    const glowLoop = () => {
      gx += (px - gx) * 0.14; gy += (py - gy) * 0.14;
      glow.style.transform = `translate3d(${(gx - 160).toFixed(1)}px,${(gy - 160).toFixed(1)}px,0)`;
      if (Math.abs(px - gx) + Math.abs(py - gy) > 0.5) requestAnimationFrame(glowLoop); else glowRun = false;
    };
    addEventListener("pointermove", (e) => {
      px = e.clientX; py = e.clientY; glow.classList.add("on");
      if (!glowRun) { glowRun = true; requestAnimationFrame(glowLoop); }
    }, { passive: true });
    document.documentElement.addEventListener("mouseleave", () => glow.classList.remove("on"));
  }

  // 4. Count-up numbers when they scroll into view.
  const counters = document.querySelectorAll("[data-count]");
  const countUp = (el) => {
    const to = Number(el.dataset.count), start = performance.now();
    const tick = (t) => {
      const p = Math.min((t - start) / 1500, 1);
      el.textContent = Math.round(to * (1 - Math.pow(1 - p, 4)));
      if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  };
  if (!reduce && "IntersectionObserver" in window) {
    const cio = new IntersectionObserver((entries) => entries.forEach((e) => {
      if (!e.isIntersecting) return;
      countUp(e.target); cio.unobserve(e.target);
    }), { threshold: 0.6 });
    counters.forEach((c) => { c.textContent = "0"; cio.observe(c); });
  }
  /* ===== Scroll-driven food story ===== */
  const esc = (v) => String(v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const money = (n) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(n);
  const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
  const scenes = []; // functions run on every (rAF-throttled) scroll

  // A) Pinned stage: one real dish per category; plates spin/swap with scroll progress.
  const feast = $("#feast");
  if (feast && !reduce) {
    const cats = ["Starters", "Main Course", "Bowls", "Drinks", "Desserts"];
    const palette = [[14, 46, 38], [92, 36, 22], [22, 74, 54], [78, 30, 56], [102, 66, 14]];

    const build = (menu) => {
      const picks = cats.map((c) => menu.find((m) => m.category === c && m.available && m.image)).filter(Boolean);
      if (picks.length < 2) return;
      const N = picks.length;
      feast.style.setProperty("--n", N);
      feast.innerHTML = `
        <div class="feast-stage">
          <div class="feast-bgs" aria-hidden="true">${picks.map((_, i) => `<i style="background:rgb(${palette[i % palette.length].join(",")})"></i>`).join("")}</div>
          <div class="feast-bgword" aria-hidden="true">${picks.map((p) => `<span>${esc(p.category)}</span>`).join("")}</div>
          <div class="feast-copy">${picks.map((p) => `
            <article class="feast-item">
              <span class="feast-cat">${esc(p.category)}</span>
              <h2>${esc(p.name)}</h2>
              <p>${esc(p.description || "")}</p>
              <div class="feast-row"><strong>${money(p.price)}</strong>
                <button class="button button-primary" type="button" data-feast-add="${p.id}">Add to cart</button></div>
            </article>`).join("")}</div>
          <div class="feast-plates"><i class="feast-ring" aria-hidden="true"></i>
            <div class="feast-orbit" aria-hidden="true">${["🌶️","🌿","🍅","🧄","🍋","🧅"].map((e, i) => `<span style="--a:${i * 60}deg"><b>${e}</b></span>`).join("")}</div>
            <div class="feast-steam" aria-hidden="true"><i></i><i></i><i></i></div>${picks.map((p) =>
            `<img class="feast-plate" src="${esc(p.image)}" alt="${esc(p.name)}" decoding="async">`).join("")}</div>
          <div class="feast-rail" aria-hidden="true"><i class="feast-fill"></i><b class="feast-count">01 / ${String(N).padStart(2, "0")}</b></div>
        </div>`;
      feast.hidden = false;

      const stage = feast.querySelector(".feast-stage");
      const plates = [...feast.querySelectorAll(".feast-plate")];
      plates.forEach((im) => { if (im.decode) im.decode().catch(() => {}); });
      const items = [...feast.querySelectorAll(".feast-item")];
      const word = feast.querySelector(".feast-bgword");
      const ring = feast.querySelector(".feast-ring");
      const fill = feast.querySelector(".feast-fill");
      const count = feast.querySelector(".feast-count");
      const orbit = feast.querySelector(".feast-orbit");
      let fTop = 0, fH = 1;
      const feastMeasure = () => { const b = feast.getBoundingClientRect(); fTop = b.top + window.scrollY; fH = b.height; };
      feastMeasure();
      addEventListener("resize", feastMeasure, { passive: true });
      if ("ResizeObserver" in window) new ResizeObserver(feastMeasure).observe(document.body);
      const feastGeo = () => { const t = fTop - window.scrollY; return { top: t, height: fH, bottom: t + fH }; };
      const plateBox = feast.querySelector(".feast-plates");
      const kids = items.map((el) => [...el.children]);
      if (finePointer) {
        stage.addEventListener("pointermove", (e) => {
          const r = stage.getBoundingClientRect();
          plateBox.style.setProperty("--ty", `${(((e.clientX - r.left) / r.width - 0.5) * 14).toFixed(2)}deg`);
          plateBox.style.setProperty("--tx", `${((0.5 - (e.clientY - r.top) / r.height) * 10).toFixed(2)}deg`);
        });
        stage.addEventListener("pointerleave", () => { plateBox.style.setProperty("--ty", "0deg"); plateBox.style.setProperty("--tx", "0deg"); });
      }

      feast.addEventListener("click", (e) => {
        const b = e.target.closest("[data-feast-add]");
        if (b) quickAdd(Number(b.dataset.feastAdd));
      });

      const feastScene = () => {
        const r = feastGeo();
        if (r.bottom < -200 || r.top > innerHeight + 200) return;
        const p = clamp(-r.top / Math.max(r.height - innerHeight, 1), 0, 1);
        const e = clamp(1 - r.top / innerHeight, 0, 1);
        stage.style.clipPath = e >= 1 ? "none" : `inset(${((1 - e) * 7).toFixed(2)}vh ${((1 - e) * 5).toFixed(2)}vw round ${((1 - e) * 56).toFixed(1)}px)`;
        const spin = p * 720;
        orbit.style.transform = `rotate(${spin.toFixed(1)}deg)`;
        orbit.style.setProperty("--r", `${spin.toFixed(1)}deg`);
        const raw = p * (N - 1), base = Math.floor(raw);
        const tt = clamp((raw - base - 0.3) / 0.4, 0, 1);
        const x = base + tt * tt * (3 - 2 * tt);
        plates.forEach((el, i) => {
          const d = i - x, a = Math.min(Math.abs(d), 1);
          if (a >= 1) { if (!el._h) { el.style.opacity = "0"; el._h = 1; } return; }
          el._h = 0;
          el.style.opacity = (1 - Math.min(Math.abs(d) * 1.9, 1)).toFixed(3);
          el.style.transform = `translate3d(${d * 55}%,${a * 12}%,0) rotate(${d * 40}deg) scale(${(1 - a * 0.4).toFixed(3)})`;
        });
        items.forEach((el, i) => {
          const d = i - x, a = Math.abs(d);
          if (a >= 0.45) { if (!el._h) { el.style.opacity = "0"; el.style.pointerEvents = "none"; el._h = 1; } return; }
          el._h = 0;
          el.style.opacity = (1 - Math.min(a * 2.6, 1)).toFixed(3);
          kids[i].forEach((c, k) => { c.style.transform = `translate3d(0,${(d * (20 + k * 30)).toFixed(1)}px,0)`; });
          el.style.pointerEvents = a < 0.3 ? "auto" : "none";
        });
        const i0 = Math.floor(x), f = x - i0;
        const c1 = palette[i0 % palette.length], c2 = palette[Math.min(i0 + 1, N - 1) % palette.length];
        stage.style.setProperty("--bg", c1.map((v, k) => Math.round(v + (c2[k] - v) * f)).join(" "));
        word.style.transform = `translate3d(${(-p * 58).toFixed(2)}%,-50%,0)`;
        ring.style.transform = `rotate(${(p * 540).toFixed(1)}deg)`;
        fill.style.transform = `scaleY(${p.toFixed(3)})`;
        count.textContent = `${String(Math.round(x) + 1).padStart(2, "0")} / ${String(N).padStart(2, "0")}`;
      };

      // ---- compositor-driven version: the browser scrubs these off the main thread ----
      const pad = (n) => String(n).padStart(2, "0");
      const bgs = [...feast.querySelectorAll(".feast-bgs i")];
      const ease = (p) => {
        const raw = p * (N - 1), base = Math.min(Math.floor(raw), N - 1);
        const t = clamp((raw - base - 0.3) / 0.4, 0, 1);
        return base + t * t * (3 - 2 * t);
      };
      const S = 24 * N;
      const samples = Array.from({ length: S + 1 }, (_, k) => ({ o: k / S, x: ease(k / S) }));
      let anims = [], lastIdx = -1;
      const buildWaapi = () => {
        if (!("ScrollTimeline" in window)) return false;
        anims.forEach((a) => a.cancel());
        anims = [];
        try {
          const tl = new ScrollTimeline({ source: document.scrollingElement, axis: "block" });
          const start = fTop, end = fTop + Math.max(fH - innerHeight, 1);
          const run = (el, frames, a, b) => {
            const an = el.animate(frames, { timeline: tl, fill: "both", easing: "linear" });
            an.rangeStart = `${Math.round(a)}px`; an.rangeEnd = `${Math.round(b)}px`;
            anims.push(an);
          };
          plates.forEach((el, i) => run(el, samples.map(({ o, x }) => {
            const d = i - x, a = Math.min(Math.abs(d), 1);
            return { offset: o, opacity: a >= 1 ? 0 : 1 - Math.min(Math.abs(d) * 1.9, 1),
              transform: `translate3d(${d * 55}%,${a * 12}%,0) rotate(${d * 40}deg) scale(${1 - a * 0.4})` };
          }), start, end));
          items.forEach((el, i) => {
            run(el, samples.map(({ o, x }) => ({ offset: o, opacity: Math.abs(i - x) >= 0.45 ? 0 : 1 - Math.min(Math.abs(i - x) * 2.6, 1) })), start, end);
            kids[i].forEach((c, k) => run(c, samples.map(({ o, x }) => ({ offset: o, transform: `translate3d(0,${(i - x) * (20 + k * 30)}px,0)` })), start, end));
          });
          bgs.forEach((el, i) => run(el, samples.map(({ o, x }) => ({ offset: o, opacity: Math.max(0, 1 - Math.abs(x - i)) })), start, end));
          run(orbit, [{ transform: "rotate(0deg)" }, { transform: "rotate(720deg)" }], start, end);
          orbit.querySelectorAll("span").forEach((sp) => {
            const a = parseFloat(sp.style.getPropertyValue("--a")) || 0;
            run(sp.firstElementChild, [{ transform: `rotate(${-a}deg)` }, { transform: `rotate(${-(a + 720)}deg)` }], start, end);
          });
          run(ring, [{ transform: "rotate(0deg)" }, { transform: "rotate(540deg)" }], start, end);
          run(word, [{ transform: "translate3d(0%,-50%,0)" }, { transform: "translate3d(-58%,-50%,0)" }], start, end);
          run(fill, [{ transform: "scaleY(0)" }, { transform: "scaleY(1)" }], start, end);
          run(stage, [{ clipPath: "inset(7vh 5vw round 56px)" }, { clipPath: "inset(0vh 0vw round 0px)" }], Math.max(start - innerHeight, 0), start);
          return true;
        } catch (err) {
          anims.forEach((a) => a.cancel());
          anims = [];
          return false;
        }
      };
      if (buildWaapi()) {
        feast.classList.add("waapi");
        scenes.push(() => { // tiny: only writes when the chapter changes
          const p = clamp((window.scrollY - fTop) / Math.max(fH - innerHeight, 1), 0, 1);
          const idx = Math.round(ease(p));
          if (idx === lastIdx) return;
          lastIdx = idx;
          count.textContent = `${pad(idx + 1)} / ${pad(N)}`;
          items.forEach((el, i) => { el.style.pointerEvents = i === idx ? "auto" : "none"; });
        });
        let rebuildTimer = 0;
        const rebuild = () => { clearTimeout(rebuildTimer); rebuildTimer = setTimeout(buildWaapi, 150); };
        addEventListener("resize", rebuild, { passive: true });
        if ("ResizeObserver" in window) new ResizeObserver(rebuild).observe(document.body);
      } else {
        scenes.push(feastScene);
      }
      requestAnimationFrame(sceneFrame);
    };

    // menu.js loads the menu asynchronously; wait for it, then build from real dishes.
    let tries = 0;
    const wait = setInterval(() => {
      let menu = null;
      menu = resolveMenu(tries);
      if (menu) { clearInterval(wait); build(menu); }
      else if (++tries > 40) clearInterval(wait);
    }, 400);
  }

  // B) Story paragraph lights up word by word as you read down the page.
  const storyP = $(".story-section p");
  if (storyP && !reduce) {
    storyP.innerHTML = storyP.textContent.trim().split(/\s+/).map((w) => `<span class="sw">${esc(w)}</span>`).join(" ");
    const words = [...storyP.children];
    let sTop = 0, sH = 1;
    const storyMeasure = () => { const b = storyP.getBoundingClientRect(); sTop = b.top + window.scrollY; sH = b.height; };
    storyMeasure();
    addEventListener("resize", storyMeasure, { passive: true });
    if ("ResizeObserver" in window) new ResizeObserver(storyMeasure).observe(document.body);
    let litNow = 0;
    const storyGeo = () => { const t = sTop - window.scrollY; return { top: t, bottom: t + sH }; };
    scenes.push(() => {
      const r = storyGeo();
      if (r.bottom < 0 || r.top > innerHeight) return;
      const p = clamp((innerHeight * 0.85 - r.top) / (innerHeight * 0.4), 0, 1);
      const lit = Math.round(p * words.length);
      if (lit !== litNow) {
        for (let i = Math.min(lit, litNow); i < Math.max(lit, litNow); i++) words[i].classList.toggle("lit", i < lit);
        litNow = lit;
      }
    });
  }

  let sceneTick = false;
  function sceneFrame() {
    sceneTick = false;
    scenes.forEach((fn) => fn());
  }
  addEventListener("scroll", () => { if (syncMode || sceneTick) return; sceneTick = true; requestAnimationFrame(sceneFrame); }, { passive: true });
  addEventListener("resize", () => requestAnimationFrame(sceneFrame), { passive: true });
  requestAnimationFrame(sceneFrame);
  /* ===== Cursor ring (grows over interactive things) ===== */
  if (finePointer && !reduce) {
    const ring = document.createElement("div");
    ring.className = "cursor-ring"; ring.setAttribute("aria-hidden", "true");
    document.body.appendChild(ring);
    let rx = -100, ry = -100, tx = -100, ty = -100;
    let ringRun = false;
    const follow = () => {
      rx += (tx - rx) * 0.22; ry += (ty - ry) * 0.22;
      ring.style.transform = `translate3d(${(rx - 19).toFixed(1)}px,${(ry - 19).toFixed(1)}px,0)`;
      if (Math.abs(tx - rx) + Math.abs(ty - ry) > 0.5) requestAnimationFrame(follow); else ringRun = false;
    };
    addEventListener("pointermove", (e) => {
      tx = e.clientX; ty = e.clientY; ring.classList.add("on");
      if (!ringRun) { ringRun = true; requestAnimationFrame(follow); }
    }, { passive: true });
    document.addEventListener("pointerover", (e) => {
      const t = e.target.closest("a, button, select, input, .food-card, .category-chip");
      ring.classList.toggle("big", !!t);
      ring.classList.toggle("card", !!(t && t.classList.contains("food-card")));
    });
    document.documentElement.addEventListener("mouseleave", () => ring.classList.remove("on"));
  }

  /* ===== Marquee skews with scroll speed (only while scrolling and visible) ===== */
  if (!reduce) {
    const marq = $(".marquee");
    const rows = [...document.querySelectorAll(".marquee-row")];
    let lastY = window.scrollY, skew = 0, skRaf = 0;
    const skewStep = () => {
      const y = window.scrollY, target = marq && marq.classList.contains("is-offscreen") ? 0 : clamp((y - lastY) * 0.18, -7, 7);
      lastY = y; skew += (target - skew) * 0.14;
      rows.forEach((r, i) => { r.style.transform = Math.abs(skew) > 0.02 ? `skewY(${(skew * (i ? -1 : 1)).toFixed(2)}deg)` : ""; });
      skRaf = Math.abs(skew) > 0.02 || Math.abs(target) > 0.02 ? requestAnimationFrame(skewStep) : 0;
    };
    addEventListener("scroll", () => { if (!skRaf) skRaf = requestAnimationFrame(skewStep); }, { passive: true });
  }

  /* ===== 2026 layer: smooth scroll, living page, pinned menu reel ===== */

  // 1) Inertial smooth scrolling (Lenis). Falls back to native scrolling if the CDN is blocked.
  let lenis = null;
  if (window.Lenis && !reduce) {
    lenis = new Lenis({ lerp: 0.1, smoothWheel: true });
    syncMode = true;
    lenis.on("scroll", () => { applyScroll(); sceneFrame(); });
    document.documentElement.classList.add("lenis-on");
    const cartList = $(".cart-items");
    if (cartList) cartList.setAttribute("data-lenis-prevent", "");
    new MutationObserver(() => (document.body.classList.contains("drawer-open") || document.body.classList.contains("modal-open") ? lenis.stop() : lenis.start()))
      .observe(document.body, { attributes: true, attributeFilter: ["class"] });
    const lenisRaf = (t) => { lenis.raf(t); requestAnimationFrame(lenisRaf); };
    requestAnimationFrame(lenisRaf);
    document.addEventListener("click", (e) => {
      const a = e.target.closest('a[href^="#"]');
      const id = a && a.getAttribute("href").slice(1);
      const target = id && document.getElementById(id);
      if (target && !target.hidden) { e.preventDefault(); lenis.scrollTo(target, { offset: -80, duration: 1.5 }); }
    });
  }

  // 2) The page itself changes colour as you move through it.
  const washes = [[".hero", "#f6f0e2"], ["#menu", "#e3eddb"], ["#story", "#f8e6c2"], ["#journey", "#f5dccd"], [".assistant-preview", "#e1ebe4"]];
  if ("IntersectionObserver" in window) {
    const wio = new IntersectionObserver(
      (es) => es.forEach((e) => e.isIntersecting && document.body.style.setProperty("--wash", e.target.dataset.wash)),
      { rootMargin: "-50% 0px -50% 0px" },
    );
    washes.forEach(([sel, color]) => { const el = $(sel); if (el) { el.dataset.wash = color; wio.observe(el); } });
  }

  // 3) Ambient colour blobs that drift with scroll (behind the cream gaps).
  if (!reduce) {
    const wrap = document.createElement("div");
    wrap.className = "bg-blobs"; wrap.setAttribute("aria-hidden", "true");
    wrap.innerHTML = "<i></i><i></i><i></i>";
    document.body.prepend(wrap);
  }

  // 4) Section dots: orientation + one-click jumps.
  const stops = [[".hero", "Welcome"], ["#menu", "Menu"], ["#story", "Story"], ["#journey", "How it works"], ["#ai-assistant", "Your host"]];
  if (innerWidth > 1100 && "IntersectionObserver" in window) {
    const nav = document.createElement("nav");
    nav.className = "dots"; nav.setAttribute("aria-label", "Page sections");
    const items = [];
    stops.forEach(([sel, label]) => {
      const el = $(sel); if (!el) return;
      if (!el.id) el.id = "top";
      const a = document.createElement("a");
      a.href = "#" + el.id; a.dataset.label = label; a.setAttribute("aria-label", label);
      nav.appendChild(a); items.push([a, el]);
    });
    document.body.appendChild(nav);
    const dio = new IntersectionObserver(
      (es) => es.forEach((e) => e.isIntersecting && items.forEach(([a, el]) => a.classList.toggle("on", el === e.target))),
      { rootMargin: "-50% 0px -50% 0px" },
    );
    items.forEach(([, el]) => dio.observe(el));
  }

  // 5) Header tucks away when reading down, returns when you scroll up.
  let hdrY = window.scrollY;
  scenes.push(() => {
    const y = window.scrollY, d = y - hdrY;
    if (Math.abs(d) < 6) return;
    hdrY = y;
    if (header) header.classList.toggle("is-hidden", d > 0 && y > 320 && !document.body.classList.contains("drawer-open"));
  });

  /* ===== Round 6: works without backend, flying dishes, kinetic headings ===== */

  // Preview dishes (used only if the real menu cannot load) so the scroll experience always shows.
  const plateSvg = (emoji, c1, c2) => "data:image/svg+xml;utf8," + encodeURIComponent(
    `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 400 400'><defs><radialGradient id='g' cx='.35' cy='.3'><stop offset='0' stop-color='${c1}'/><stop offset='1' stop-color='${c2}'/></radialGradient></defs><rect width='400' height='400' fill='url(#g)'/><circle cx='200' cy='200' r='150' fill='rgba(255,255,255,.14)'/><text x='200' y='250' font-size='150' text-anchor='middle'>${emoji}</text></svg>`);
  const previewNote = "Preview dish. Start the TasteFlow backend to see the real menu and order.";
  const demoDishes = [
    ["Starters", "Paneer Tikka", "🍢", 249, "#f2a93b", "#c4491f"],
    ["Starters", "Crispy Corn", "🌽", 199, "#f6c85f", "#d98a1c"],
    ["Main Course", "Butter Paneer", "🍛", 329, "#e8793b", "#8f2d12"],
    ["Main Course", "Dal Makhani", "🍲", 289, "#a9582a", "#4a1d0c"],
    ["Bowls", "Garden Power Bowl", "🥗", 279, "#6fbf8a", "#1f6b4a"],
    ["Drinks", "Mango Lassi", "🥭", 119, "#ffd36b", "#e58a1f"],
    ["Drinks", "Masala Chai", "☕", 79, "#c98f5a", "#6b3a1a"],
    ["Desserts", "Gulab Jamun", "🍮", 149, "#d9824a", "#7a2e12"],
  ].map(([category, name, emoji, price, c1, c2], i) => ({
    id: -(i + 1), category, name, price, available: true, demo: true,
    description: previewNote, image: plateSvg(emoji, c1, c2),
  }));
  function resolveMenu(tries) {
    try {
      if (typeof state !== "undefined" && state.menu && state.menu.length) return state.menu;
    } catch (_) {}
    const status = document.getElementById("results-count");
    if (tries > 40 || (status && /could not/i.test(status.textContent))) return demoDishes;
    return null;
  }
  function quickAdd(id) {
    if (id < 0) { if (typeof showToast === "function") showToast(previewNote); return; }
    if (typeof window.addToCart === "function") window.addToCart(id);
  }

  // Add-to-cart: the dish photo flies in an arc to the cart button.
  document.addEventListener("click", (e) => {
    const b = e.target.closest('[data-action="add"],[data-feast-add],[data-reel-add]');
    if (!b || b.disabled || reduce) return;
    const id = Number(b.dataset.id ?? b.dataset.feastAdd ?? b.dataset.reelAdd);
    if (id < 0) return;
    const card = b.closest(".food-card, .reel-card");
    let src = card ? card.querySelector("img") : null;
    if (!src && b.closest(".feast-item")) {
      src = [...document.querySelectorAll(".feast-plate")].sort((p, q) => Number(q.style.opacity) - Number(p.style.opacity))[0];
    }
    const cart = $("#open-cart");
    if (!src || !cart) return;
    const hiddenShift = header && header.classList.contains("is-hidden") ? header.offsetHeight : 0;
    if (header) header.classList.remove("is-hidden");
    const a = src.getBoundingClientRect(), c = cart.getBoundingClientRect();
    const x0 = a.left + a.width / 2 - 36, y0 = a.top + a.height / 2 - 36;
    const x1 = c.left + c.width / 2 - 36, y1 = c.top + c.height / 2 - 36 + hiddenShift;
    const fly = document.createElement("img");
    fly.className = "fly"; fly.alt = ""; fly.src = src.currentSrc || src.src;
    document.body.appendChild(fly);
    fly.animate([
      { transform: `translate(${x0}px,${y0}px) scale(1)`, opacity: 1 },
      { transform: `translate(${(x0 + x1) / 2}px,${Math.min(y0, y1) - 140}px) scale(0.8)`, opacity: 1, offset: 0.45 },
      { transform: `translate(${x1}px,${y1}px) scale(0.15)`, opacity: 0.3 },
    ], { duration: 900, easing: "cubic-bezier(.5,0,.3,1)" }).onfinish = () => fly.remove();
  }, true);

  // Kinetic headings: every section title rises word by word when it scrolls in.
  if (!reduce && "IntersectionObserver" in window) {
    const heads = document.querySelectorAll(".section-heading h2, .journey-head h2, .story-section h2, .assistant-copy h2, .finale h2");
    const kio = new IntersectionObserver((es) => es.forEach((e) => {
      if (e.isIntersecting) { e.target.classList.add("kin"); kio.unobserve(e.target); }
    }), { threshold: 0.4 });
    heads.forEach((h) => {
      let n = 0;
      const unit = (inner) => {
        const w = document.createElement("b"); w.className = "kw";
        const i = document.createElement("b"); i.className = "ki"; i.style.setProperty("--i", n++);
        i.appendChild(inner); w.appendChild(i); return w;
      };
      [...h.childNodes].forEach((node) => {
        const parts = (text, wrapper) => {
          const frag = document.createDocumentFragment();
          text.split(/(\s+)/).forEach((t) => {
            if (!t) return;
            if (/^\s+$/.test(t)) { frag.appendChild(document.createTextNode(" ")); return; }
            const inner = wrapper ? wrapper.cloneNode(false) : document.createDocumentFragment();
            inner.appendChild(document.createTextNode(t));
            frag.appendChild(unit(inner));
          });
          return frag;
        };
        if (node.nodeType === 3) node.replaceWith(parts(node.textContent, null));
        else if (node.nodeName === "SPAN") node.replaceWith(parts(node.textContent, node));
      });
      kio.observe(h);
    });
  }
  /* ===== Cinematic hero: the plate turns and grows as you scroll away ===== */
  const heroPlate = $(".hero-visual > img");
  const heroGhost = $(".hero-ghost");
  if (hero && heroPlate && !reduce && !cssScrollAnim) {
    let heroH = 1, heroDone = false;
    const heroMeasure = () => { heroH = Math.max(hero.offsetHeight, 1); };
    heroMeasure();
    addEventListener("resize", heroMeasure, { passive: true });
    scenes.push(() => {
      const hp = clamp(window.scrollY / heroH, 0, 1);
      if (hp >= 1 && heroDone) return;
      heroDone = hp >= 1;
      heroPlate.style.scale = (1 + hp * 0.4).toFixed(3);
      heroPlate.style.rotate = `${(hp * 28).toFixed(1)}deg`;
      if (heroGhost) heroGhost.style.setProperty("--gx", `${(-hp * 220).toFixed(0)}px`);
    });
  }
  /* ===== One advanced menu: morphing category pill + expandable dish view ===== */
  const chipBar = $("#category-list");
  if (chipBar && !reduce) {
    const ink = document.createElement("i");
    ink.className = "chip-ink"; ink.setAttribute("aria-hidden", "true");
    chipBar.prepend(ink);
    const section = chipBar.closest(".menu-section");
    if (section) section.classList.add("has-ink");
    const moveInk = () => {
      const a = chipBar.querySelector(".category-chip.active");
      if (!a) return;
      ink.style.width = a.offsetWidth + "px";
      ink.style.height = a.offsetHeight + "px";
      ink.style.transform = `translate3d(${a.offsetLeft}px,${a.offsetTop}px,0)`;
      ink.style.opacity = "1";
    };
    moveInk();
    new MutationObserver(moveInk).observe(chipBar, { attributes: true, subtree: true, attributeFilter: ["class"] });
    addEventListener("resize", moveInk, { passive: true });
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(moveInk);
  }

  if (grid) {
    const markCards = () => grid.querySelectorAll(".food-card:not([tabindex])").forEach((c) => {
      c.tabIndex = 0; c.setAttribute("aria-haspopup", "dialog");
      const im = c.querySelector(".food-image"); if (im) { im.decoding = "async"; im.loading = "lazy"; }
    });
    new MutationObserver(markCards).observe(grid, { childList: true });
    markCards();

    const modal = document.createElement("div");
    modal.className = "dish-modal"; modal.hidden = true;
    modal.innerHTML = `
      <div class="dish-modal-bg"></div>
      <div class="dish-modal-panel" role="dialog" aria-modal="true" aria-labelledby="dish-modal-title" data-lenis-prevent>
        <button class="dish-modal-close" type="button" aria-label="Close dish details">✕</button>
        <div class="dish-modal-img"><img alt=""></div>
        <div class="dish-modal-body">
          <span class="dm-meta"></span>
          <h3 id="dish-modal-title"></h3>
          <div class="dm-price"></div>
          <p class="dm-desc"></p>
          <div class="dm-tags"></div>
          <button class="button button-primary dm-add" type="button">Add to cart</button>
        </div>
      </div>`;
    document.body.appendChild(modal);
    const q = (sel) => modal.querySelector(sel);
    const imgBox = q(".dish-modal-img"), modalImg = imgBox.querySelector("img");
    const addBtn = q(".dm-add"), closeBtn = q(".dish-modal-close");
    let lastCard = null, closing = false;

    function openDish(card) {
      const src = card.querySelector(".food-image");
      const real = card.querySelector('[data-action="add"]');
      modalImg.src = src ? src.currentSrc || src.src : "";
      modalImg.alt = src ? src.alt : "";
      q(".dm-meta").textContent = (card.querySelector(".food-meta")?.textContent || "").replace(/\s+/g, " ").trim();
      q("#dish-modal-title").textContent = card.querySelector(".food-title-row h3")?.textContent || "";
      q(".dm-price").textContent = card.querySelector(".food-price")?.textContent || "";
      q(".dm-desc").textContent = (card.querySelector(".food-description")?.textContent || "").trim();
      q(".dm-tags").innerHTML = card.querySelector(".food-tags")?.innerHTML || "";
      addBtn.dataset.id = real ? real.dataset.id : "";
      addBtn.disabled = !real || real.disabled;
      addBtn.textContent = addBtn.disabled ? "Currently unavailable" : "Add to cart";
      lastCard = card;
      modal.hidden = false;
      document.body.classList.add("modal-open");
      requestAnimationFrame(() => {
        modal.classList.add("open");
        if (!reduce) {
          const to = imgBox.getBoundingClientRect();
          const fr = (src || card).getBoundingClientRect();
          imgBox.animate([
            { transform: `translate(${fr.left - to.left}px,${fr.top - to.top}px) scale(${fr.width / to.width},${fr.height / to.height})` },
            { transform: "none" },
          ], { duration: 700, easing: "cubic-bezier(.22,1,.36,1)" });
        }
        closeBtn.focus({ preventScroll: true });
      });
    }
    function closeDish() {
      if (modal.hidden || closing) return;
      closing = true;
      modal.classList.remove("open");
      setTimeout(() => {
        modal.hidden = true; closing = false;
        document.body.classList.remove("modal-open");
        if (lastCard && document.contains(lastCard)) lastCard.focus({ preventScroll: true });
      }, 320);
    }

    grid.addEventListener("click", (e) => {
      const card = e.target.closest(".food-card");
      if (card && !e.target.closest("button, a")) openDish(card);
    });
    grid.addEventListener("keydown", (e) => {
      if ((e.key === "Enter" || e.key === " ") && e.target.classList && e.target.classList.contains("food-card")) {
        e.preventDefault(); openDish(e.target);
      }
    });
    closeBtn.addEventListener("click", closeDish);
    q(".dish-modal-bg").addEventListener("click", closeDish);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDish(); });
    addBtn.addEventListener("click", () => {
      const real = grid.querySelector(`[data-action="add"][data-id="${addBtn.dataset.id}"]`);
      if (!real || real.disabled) return;
      real.click(); // uses your existing cart logic
      addBtn.textContent = "Added ✓";
      setTimeout(() => { addBtn.textContent = "Add one more"; }, 1400);
    });
  }
  /* ===== Assistant prompt typewriter (decorative: shows what you can ask) ===== */
  const adText = $(".ad-text");
  if (adText) {
    const seg = (t) => (window.Intl && Intl.Segmenter ? [...new Intl.Segmenter(undefined, { granularity: "grapheme" }).segment(t)].map((x) => x.segment) : Array.from(t));
    const prompts = ["vegetarian under ₹300, not too spicy", "something light and sweet for dessert", "कुछ चटपटा और हल्का चाहिए"].map(seg);
    if (reduce) adText.textContent = prompts[0].join("");
    else {
      const panel = $(".assistant-preview");
      let pi = 0, ci = 0, erasing = false;
      const tick = () => {
        if (panel && panel.classList.contains("is-offscreen")) return void setTimeout(tick, 700);
        const p = prompts[pi];
        if (!erasing) {
          adText.textContent = p.slice(0, ++ci).join("");
          if (ci >= p.length) { erasing = true; return void setTimeout(tick, 1800); }
          setTimeout(tick, 55 + Math.random() * 50);
        } else {
          adText.textContent = p.slice(0, --ci).join("");
          if (ci <= 0) { erasing = false; pi = (pi + 1) % prompts.length; return void setTimeout(tick, 400); }
          setTimeout(tick, 22);
        }
      };
      tick();
    }
  }
})();