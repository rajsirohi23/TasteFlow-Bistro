"use strict";
/* TasteFlow motion library (no dependencies).
   - reveal on scroll with a stagger (IntersectionObserver; content is never left hidden)
   - animated counters, magnetic buttons, pointer spotlight on cards
   - DPR-aware particle field that only runs while visible
   - soft page transitions
   Everything respects prefers-reduced-motion and pauses when the tab is hidden. */
(() => {
  const root = document.documentElement;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fine = matchMedia("(hover: hover) and (pointer: fine)").matches;
  const hasIO = "IntersectionObserver" in window;
  if (hasIO && !reduce) root.classList.add("fx-js");

  // ------------------------------------------------------------ reveal on scroll
  const AUTO = ".panel,.card,.kpi,.score,.fail,.col,.lane,[data-reveal]";
  let io = null;
  function reveal(el) {
    el.classList.add("in");
    setTimeout(() => {
      el.removeAttribute("data-reveal");
      el.classList.remove("in");
      el.style.removeProperty("--fx-d");
    }, 1100); // hand the element's own hover transitions back
  }
  function prime(scope) {
    scope = scope || document;
    if (!hasIO || reduce) return;
    if (!io)
      io = new IntersectionObserver(
        (entries) =>
          entries.forEach((e) => {
            if (e.isIntersecting) {
              io.unobserve(e.target);
              reveal(e.target);
            }
          }),
        { threshold: 0.08, rootMargin: "0px 0px -6% 0px" },
      );
    scope.querySelectorAll(AUTO).forEach((el) => {
      if (
        el.closest("[data-no-reveal]") ||
        el.classList.contains("in") ||
        el.dataset.fxSeen
      )
        return;
      el.dataset.fxSeen = "1";
      if (!el.hasAttribute("data-reveal")) el.setAttribute("data-reveal", "");
      const i = el.parentNode
        ? Array.prototype.indexOf.call(el.parentNode.children, el)
        : 0;
      el.style.setProperty("--fx-d", Math.min(i, 8) * 70 + "ms");
      io.observe(el);
    });
  }
  function revealAllNow() {
    document
      .querySelectorAll("[data-reveal]")
      .forEach((el) => el.classList.add("in"));
  }

  // ------------------------------------------------------------ counters
  function countUp(el, to, opts) {
    opts = opts || {};
    const dec = opts.decimals || 0,
      pre = opts.prefix || "",
      suf = opts.suffix || "",
      from = Number(el.dataset.v || 0);
    const fmt = (v) =>
      pre +
      (dec ? v.toFixed(dec) : Math.round(v).toLocaleString("en-IN")) +
      suf;
    el.dataset.v = to;
    if (reduce || from === to) {
      el.textContent = fmt(to);
      return;
    }
    const t0 = performance.now(),
      dur = opts.duration || 900;
    (function step(t) {
      const k = Math.min(1, (t - t0) / dur);
      el.textContent = fmt(from + (to - from) * (1 - Math.pow(1 - k, 3)));
      if (k < 1) requestAnimationFrame(step);
    })(t0);
  }
  function primeCounters() {
    const els = document.querySelectorAll("[data-count]");
    if (!els.length) return;
    const go = (el) =>
      countUp(el, Number(el.dataset.count), {
        decimals: Number(el.dataset.decimals || 0),
        prefix: el.dataset.prefix,
        suffix: el.dataset.suffix,
      });
    if (!hasIO) {
      els.forEach(go);
      return;
    }
    const o = new IntersectionObserver(
      (es) =>
        es.forEach((e) => {
          if (e.isIntersecting) {
            o.unobserve(e.target);
            go(e.target);
          }
        }),
      { threshold: 0.4 },
    );
    els.forEach((el) => o.observe(el));
  }

  // ------------------------------------------------------------ magnetic buttons + pointer spotlight (fine pointers only)
  function pointerFx() {
    if (!fine || reduce) return;
    let raf = 0,
      last = null;
    document.addEventListener(
      "pointermove",
      (e) => {
        last = e;
        if (raf) return;
        raf = requestAnimationFrame(() => {
          raf = 0;
          const spot = last.target.closest && last.target.closest(".fx-spot");
          if (spot) {
            const r = spot.getBoundingClientRect();
            spot.style.setProperty("--mx", last.clientX - r.left + "px");
            spot.style.setProperty("--my", last.clientY - r.top + "px");
          }
          document.querySelectorAll(".fx-magnetic.fx-near").forEach((m) => {
            if (!m.contains(last.target)) {
              m.classList.remove("fx-near");
              m.style.transform = "";
            }
          });
          const mag =
            last.target.closest && last.target.closest(".fx-magnetic");
          if (mag) {
            const r = mag.getBoundingClientRect();
            mag.classList.add("fx-near");
            mag.style.transform = `translate(${((last.clientX - r.left) / r.width - 0.5) * 10}px,${((last.clientY - r.top) / r.height - 0.5) * 8}px)`;
          }
        });
      },
      { passive: true },
    );
  }

  // ------------------------------------------------------------ particles: DPR-aware (sharp on 4K), runs only while visible
  function mountParticles(canvas, opts) {
    opts = opts || {};
    const ctx = canvas.getContext && canvas.getContext("2d");
    if (!ctx) return { destroy() {} };
    let w = 0,
      h = 0,
      parts = [],
      raf = 0,
      visible = true,
      destroyed = false;
    const color = opts.color || "52,211,153";
    function size() {
      const dpr = Math.min(window.devicePixelRatio || 1, 3),
        r = canvas.getBoundingClientRect();
      w = r.width;
      h = r.height;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const n = Math.max(
        14,
        Math.min(opts.max || 70, Math.round((w * h) / (opts.density || 20000))),
      );
      parts = Array.from({ length: n }, () => ({
        x: Math.random() * w,
        y: Math.random() * h,
        vx: (Math.random() - 0.5) * 0.22,
        vy: (Math.random() - 0.5) * 0.18 - 0.03,
        r: Math.random() * 1.5 + 0.5,
        a: Math.random() * 0.5 + 0.2,
      }));
    }
    function draw(move) {
      ctx.clearRect(0, 0, w, h);
      for (let i = 0; i < parts.length; i++) {
        const p = parts[i];
        if (move) {
          p.x += p.vx;
          p.y += p.vy;
          if (p.x < -5) p.x = w + 5;
          if (p.x > w + 5) p.x = -5;
          if (p.y < -5) p.y = h + 5;
          if (p.y > h + 5) p.y = -5;
        }
        ctx.fillStyle = `rgba(${color},${p.a})`;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, 6.2832);
        ctx.fill();
        for (let j = i + 1; j < parts.length; j++) {
          const q = parts[j],
            dx = p.x - q.x,
            dy = p.y - q.y,
            d = dx * dx + dy * dy;
          if (d < 7000) {
            ctx.strokeStyle = `rgba(${color},${(1 - d / 7000) * 0.12})`;
            ctx.lineWidth = 0.6;
            ctx.beginPath();
            ctx.moveTo(p.x, p.y);
            ctx.lineTo(q.x, q.y);
            ctx.stroke();
          }
        }
      }
    }
    function loop() {
      raf = 0;
      if (destroyed || !visible || document.hidden) return;
      draw(true);
      raf = requestAnimationFrame(loop);
    }
    function kick() {
      if (!raf && visible && !document.hidden && !reduce && !destroyed)
        raf = requestAnimationFrame(loop);
    }
    size();
    draw(false);
    const ro =
      "ResizeObserver" in window
        ? new ResizeObserver(() => {
            size();
            draw(false);
          })
        : null;
    if (ro) ro.observe(canvas);
    const vo = hasIO
      ? new IntersectionObserver((es) => {
          visible = es[0].isIntersecting;
          kick();
        })
      : null;
    if (vo) vo.observe(canvas);
    const onVis = () => kick();
    document.addEventListener("visibilitychange", onVis);
    kick();
    return {
      destroy() {
        destroyed = true;
        if (raf) cancelAnimationFrame(raf);
        if (ro) ro.disconnect();
        if (vo) vo.disconnect();
        document.removeEventListener("visibilitychange", onVis);
      },
    };
  }

  // ------------------------------------------------------------ soft page transitions
  function pageTransitions() {
    document.body.classList.add("fx-page-in");
    window.addEventListener("pageshow", (e) => {
      if (e.persisted) root.classList.remove("fx-leaving");
    });
    if (reduce) return;
    document.addEventListener("click", (e) => {
      const a = e.target.closest && e.target.closest("a[href]");
      if (
        !a ||
        e.defaultPrevented ||
        e.metaKey ||
        e.ctrlKey ||
        e.shiftKey ||
        e.altKey ||
        e.button !== 0 ||
        a.target ||
        a.hasAttribute("download")
      )
        return;
      const u = new URL(a.href, location.href);
      if (
        u.origin !== location.origin ||
        !/\.html$/.test(u.pathname) ||
        (u.pathname === location.pathname && u.hash)
      )
        return;
      e.preventDefault();
      root.classList.add("fx-leaving");
      setTimeout(() => {
        location.href = a.href;
      }, 170);
    });
  }

  // ------------------------------------------------------------ boot
  document.addEventListener("visibilitychange", () =>
    document.body.classList.toggle("fx-paused", document.hidden),
  );
  function boot() {
    prime();
    primeCounters();
    pointerFx();
    pageTransitions();
    document
      .querySelectorAll("canvas.fx-particles[data-auto]")
      .forEach((c) => mountParticles(c, { max: Number(c.dataset.max || 60) }));
    setTimeout(() => prime(), 700); // second pass for panels rendered after load
    setTimeout(revealAllNow, 3500); // safety: nothing may stay hidden
  }
  if (document.readyState === "loading")
    document.addEventListener("DOMContentLoaded", boot);
  else boot();
  window.TFX = { prime, countUp, mountParticles, reduce };
})();
