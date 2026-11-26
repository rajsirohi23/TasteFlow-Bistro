"use strict";
/* Kitchen board motion layer. Purely additive: it observes the DOM that board.js renders.
   It never touches orders, timers, polling or API calls. */
(() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const $ = (id) => document.getElementById(id);
  const cols = ["pending", "preparing", "ready"].map((s) => $("col-" + s)).filter(Boolean);
  const seen = new Map();
  let firstPaint = true;

  // board.js rebuilds every ticket on each 5 s refresh. Animate only what really changed:
  // new orders rise in, tickets that changed column glide to their new place (FLIP).
  function snapshot() {
    const sx = window.scrollX, sy = window.scrollY, alive = new Set();
    let stagger = 0;
    document.querySelectorAll(".ticket").forEach((t) => {
      const id = t.dataset.id, r = t.getBoundingClientRect();
      const x = r.left + sx, y = r.top + sy, col = t.parentElement.id, prev = seen.get(id);
      alive.add(id);
      if (!reduce) {
        if (!prev) {
          t.style.setProperty("--i", firstPaint ? stagger++ : 0);
          t.classList.add("is-new");
          if (!firstPaint && col === "col-pending") t.classList.add("fresh");
        } else {
          const moved = prev.col !== col;
          if (moved || Math.abs(prev.y - y) > 4 || Math.abs(prev.x - x) > 4) {
            t.animate(
              [{ transform: `translate(${prev.x - x}px,${prev.y - y}px)${moved ? " scale(0.97)" : ""}` }, { transform: "none" }],
              { duration: moved ? 700 : 450, easing: "cubic-bezier(.22,1,.36,1)" },
            );
            if (moved) t.classList.add("arrived");
          }
        }
      }
      seen.set(id, { x, y, col });
    });
    seen.forEach((_, id) => { if (!alive.has(id)) seen.delete(id); });
    firstPaint = false;
  }
  if (cols.length) {
    const mo = new MutationObserver(snapshot);
    cols.forEach((c) => mo.observe(c, { childList: true }));
  }

  // numbers pop when they change; the meter pulses while anything is late
  ["m-active", "m-late", "m-wait", "m-level", "c-pending", "c-preparing", "c-ready"].forEach((id) => {
    const n = $(id);
    if (!n) return;
    let last = n.textContent;
    new MutationObserver(() => {
      if (n.textContent === last) return;
      last = n.textContent;
      if (!reduce) { n.classList.remove("bump"); void n.offsetWidth; n.classList.add("bump"); }
      if (id === "m-late" && $("meter")) $("meter").classList.toggle("has-late", Number(n.textContent) > 0);
    }).observe(n, { childList: true, characterData: true, subtree: true });
  });

  // tactile feedback the instant a button is tapped
  document.addEventListener("click", (e) => {
    const b = e.target.closest(".advance");
    const t = b && b.closest(".ticket");
    if (!t || reduce) return;
    t.classList.add("acting");
    setTimeout(() => t.classList.remove("acting"), 700);
  }, true);

  // wall clock for the line
  const clock = $("clock");
  if (clock) {
    const draw = () => { clock.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); };
    draw();
    setInterval(draw, 15000);
  }
})();