"use strict";
/* track-fx.js v3 — light motion layer. Observes the DOM track.js renders; never edits its logic. */
(() => {
  const $ = (id) => document.getElementById(id);
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fine = matchMedia("(hover:hover) and (pointer:fine)").matches;
  const root = document.documentElement;
  const make = (t, c, h) => {
    const n = document.createElement(t);
    if (c) n.className = c;
    if (h !== undefined) n.innerHTML = h;
    return n;
  };
  const watch = (n, fn, o) => {
    if (!n) return;
    const m = new MutationObserver(fn);
    m.observe(n, o || { childList: true, characterData: true, subtree: true });
    return m;
  };
  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
  root.classList.add("fx");

  /* ----- soft dust motes (background only) ----- */
  if (!reduce) {
    const cv = make("canvas", "fx-motes");
    cv.setAttribute("aria-hidden", "true");
    document.body.prepend(cv);
    const g = cv.getContext("2d");
    let W = 0,
      H = 0;
    const size = () => {
      W = cv.width = innerWidth;
      H = cv.height = innerHeight;
    };
    size();
    addEventListener("resize", size);
    const ms = Array.from({ length: fine ? 34 : 14 }, () => ({
      x: Math.random() * W,
      y: Math.random() * H,
      r: 0.6 + Math.random() * 1.6,
      v: 0.06 + Math.random() * 0.24,
      a: 0.12 + Math.random() * 0.32,
      p: Math.random() * 6.28,
    }));
    (function draw() {
      if (!document.hidden) {
        g.clearRect(0, 0, W, H);
        ms.forEach((m) => {
          m.y -= m.v;
          m.p += 0.01;
          m.x += Math.sin(m.p) * 0.2;
          if (m.y < -5) {
            m.y = H + 5;
            m.x = Math.random() * W;
          }
          g.beginPath();
          g.fillStyle = `rgba(255,170,120,${m.a})`;
          g.arc(m.x, m.y, m.r, 0, 6.28);
          g.fill();
        });
      }
      requestAnimationFrame(draw);
    })();
  }

  /* ----- pointer: card spotlight + magnetic buttons ----- */
  const MAG = ".finder button,#rate-btn,.danger";
  let px = 0,
    py = 0,
    tgt = null,
    raf = 0,
    mag = null;
  const frame = () => {
    raf = 0;
    const p = tgt && tgt.closest ? tgt.closest(".panel") : null;
    if (p) {
      const r = p.getBoundingClientRect();
      p.style.setProperty("--px", px - r.left + "px");
      p.style.setProperty("--py", py - r.top + "px");
    }
    const m = tgt && tgt.closest ? tgt.closest(MAG) : null;
    if (mag && mag !== m) {
      mag.style.transform = "";
      mag = null;
    }
    if (m && !m.disabled && !reduce) {
      const r = m.getBoundingClientRect();
      m.style.transform = `translate(${(px - r.left - r.width / 2) * 0.25}px,${(py - r.top - r.height / 2) * 0.3}px)`;
      mag = m;
    }
  };
  if (fine)
    addEventListener(
      "pointermove",
      (e) => {
        px = e.clientX;
        py = e.clientY;
        tgt = e.target;
        if (!raf) raf = requestAnimationFrame(frame);
      },
      { passive: true },
    );

  /* ----- rolling clock digits ----- */
  const clock = $("clock");
  if (clock) {
    const box = make("div", "fx-clock");
    box.setAttribute("aria-hidden", "true");
    clock.after(box);
    root.classList.add("fx-roll");
    let cur = null;
    const roll = () => {
      const t = clock.textContent,
        fs = getComputedStyle(clock).fontSize;
      box.style.fontSize = fs;
      if (!/^\+?\d+:\d\d$/.test(t)) {
        cur = null;
        box.textContent = t;
        return;
      }
      if (!cur || cur.length !== t.length) {
        box.replaceChildren();
        cur = [...t];
        cur.forEach((ch) => {
          const s = make("span", "fx-slot " + (/[\d+]/.test(ch) ? "d" : "c"));
          s.append(make("span", "fx-ch", ch));
          box.append(s);
        });
        return;
      }
      [...t].forEach((ch, i) => {
        if (ch === cur[i]) return;
        cur[i] = ch;
        const slot = box.children[i],
          old = slot.firstChild,
          nw = make("span", "fx-ch", ch);
        slot.append(nw);
        if (reduce) {
          old.remove();
          return;
        }
        const o = {
          duration: 500,
          easing: "cubic-bezier(.2,.8,.2,1)",
          fill: "forwards",
        };
        old.animate(
          [
            { transform: "translateY(0)", opacity: 1 },
            { transform: "translateY(-100%)", opacity: 0 },
          ],
          o,
        ).onfinish = () => old.remove();
        nw.animate(
          [
            { transform: "translateY(100%)", opacity: 0 },
            { transform: "translateY(0)", opacity: 1 },
          ],
          o,
        );
      });
    };
    watch(clock, roll);
    roll();
  }

  /* ----- headline word rise + message fade when text changes ----- */
  const head = $("headline");
  let lastHead = "";
  watch(head, () => {
    const t = head.textContent;
    if (t === lastHead || head.querySelector(".fx-w") || t === "Loading…")
      return;
    lastHead = t;
    if (reduce) return;
    head.replaceChildren();
    t.split(" ").forEach((w, i) => {
      const m = make("span", "fx-wm"),
        s = make("span", "fx-w");
      s.textContent = w;
      s.style.setProperty("--i", i);
      m.append(s);
      head.append(m, " ");
    });
  });
  const msg = $("message");
  let lastMsg = "";
  watch(msg, () => {
    const t = msg.textContent;
    if (t === lastMsg) return;
    lastMsg = t;
    if (reduce) return;
    msg.classList.remove("fx-flash");
    void msg.offsetWidth;
    msg.classList.add("fx-flash");
  });

  /* ----- steps / items / total ----- */
  let stepsSeen = false,
    prevDone = null;
  watch(
    $("steps"),
    () => {
      const lis = [...$("steps").children];
      if (!lis.length) return;
      const done = lis.filter((l) => l.classList.contains("done")).length;
      if (!stepsSeen) {
        stepsSeen = true;
        lis.forEach((l, i) => {
          l.style.setProperty("--i", i);
          l.classList.add("fx-in");
        });
      } else if (prevDone !== null && done > prevDone && lis[done - 1])
        lis[done - 1].classList.add("fx-just");
      prevDone = done;
    },
    { childList: true },
  );
  let itemsSeen = false;
  watch(
    $("items"),
    () => {
      const lis = [...$("items").children];
      if (!lis.length || itemsSeen) return;
      itemsSeen = true;
      lis.forEach((l, i) => {
        l.style.setProperty("--i", i);
        l.classList.add("fx-in");
      });
    },
    { childList: true },
  );
  const tot = $("total");
  let lastTotal = null,
    counting = false;
  watch(tot, () => {
    if (counting) return;
    const n = parseInt(tot.textContent.replace(/[^\d]/g, ""), 10);
    if (isNaN(n) || n === lastTotal) return;
    const from = lastTotal || 0;
    lastTotal = n;
    if (reduce) return;
    counting = true;
    const t0 = performance.now();
    const step = (t) => {
      const k = clamp((t - t0) / 1000),
        e = 1 - Math.pow(1 - k, 4);
      tot.textContent =
        "₹" + Math.round(from + (n - from) * e).toLocaleString("en-IN");
      if (k < 1) requestAnimationFrame(step);
      else counting = false;
    };
    requestAnimationFrame(step);
  });

  /* ----- confetti when order becomes ready / feedback sent ----- */
  function confetti(n = 130) {
    if (reduce) return;
    const c = make("canvas", "fx-confetti");
    c.width = innerWidth;
    c.height = innerHeight;
    c.setAttribute("aria-hidden", "true");
    document.body.append(c);
    const g = c.getContext("2d"),
      cols = ["#f1ead9", "#ff8a4c", "#ffc23d", "#6fd49a"];
    const ps = Array.from({ length: n }, () => ({
      x: c.width / 2 + (Math.random() - 0.5) * 140,
      y: c.height * 0.45,
      vx: (Math.random() - 0.5) * 17,
      vy: -8 - Math.random() * 12,
      w: 4 + Math.random() * 6,
      h: 8 + Math.random() * 8,
      r: Math.random() * 6,
      vr: (Math.random() - 0.5) * 0.4,
      c: cols[(Math.random() * 4) | 0],
    }));
    const t0 = performance.now();
    (function loop(t) {
      g.clearRect(0, 0, c.width, c.height);
      ps.forEach((p) => {
        p.vy += 0.36;
        p.vx *= 0.99;
        p.x += p.vx;
        p.y += p.vy;
        p.r += p.vr;
        g.save();
        g.translate(p.x, p.y);
        g.rotate(p.r);
        g.fillStyle = p.c;
        g.globalAlpha = clamp(1 - (t - t0) / 3200);
        g.fillRect(-p.w / 2, -p.h / 2, p.w, p.h);
        g.restore();
      });
      if (t - t0 < 3200) requestAnimationFrame(loop);
      else c.remove();
    })(t0);
  }
  const hero = $("hero");
  let prevState = null;
  watch(
    hero,
    () => {
      const s = hero.dataset.state;
      if (s === "ready" && prevState !== "ready") confetti();
      prevState = s;
    },
    { attributes: true, attributeFilter: ["data-state"] },
  );

  /* ----- finder shake, star burst ----- */
  watch($("finder-error"), () => {
    if ($("finder-error").textContent) {
      const f = $("finder");
      f.classList.remove("fx-shake");
      void f.offsetWidth;
      f.classList.add("fx-shake");
    }
  });
  $("stars").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b || reduce) return;
    const all = [...$("stars").children],
      idx = all.indexOf(b);
    all.forEach((s, i) => {
      s.classList.remove("fx-pop");
      void s.offsetWidth;
      if (i <= idx) {
        s.style.setProperty("--sd", i * 0.05 + "s");
        s.classList.add("fx-pop");
      }
    });
    for (let i = 0; i < 8; i++) {
      const a = (Math.PI * 2 * i) / 8,
        d = 22 + Math.random() * 12,
        sp = make("i", "fx-spark");
      sp.style.setProperty("--sx", Math.cos(a) * d + "px");
      sp.style.setProperty("--sy", Math.sin(a) * d + "px");
      b.append(sp);
      setTimeout(() => sp.remove(), 800);
    }
  });
  let rated = false;
  $("rate-btn").addEventListener("click", () => {
    rated = true;
  });
  watch($("rate-msg"), () => {
    if (
      rated &&
      $("rate-msg").textContent &&
      !$("rate-msg").classList.contains("err")
    ) {
      rated = false;
      confetti(60);
    }
  });
})();

/* ===== v4 advanced layer: tilt, progress head, embers, ETA, status pill, ripples ===== */
(() => {
  const $ = (id) => document.getElementById(id);
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fine = matchMedia("(hover:hover) and (pointer:fine)").matches;
  const make = (t, c, h) => {
    const n = document.createElement(t);
    if (c) n.className = c;
    if (h !== undefined) n.innerHTML = h;
    return n;
  };
  const watch = (n, fn, o) => {
    if (!n) return;
    new MutationObserver(fn).observe(
      n,
      o || { childList: true, characterData: true, subtree: true },
    );
  };
  const hero = $("hero"),
    fg = $("ring-fg"),
    wrap = document.querySelector(".ring-wrap"),
    clock = $("clock"),
    head = $("headline"),
    C = 339.292;
  if (!hero) return;

  /* subtle 3D tilt */
  if (fine && !reduce) {
    hero.addEventListener("pointermove", (e) => {
      if (innerWidth < 900) return;
      const r = hero.getBoundingClientRect();
      hero.style.setProperty(
        "--ry",
        ((e.clientX - r.left) / r.width - 0.5) * 5 + "deg",
      );
      hero.style.setProperty(
        "--rx",
        -((e.clientY - r.top) / r.height - 0.5) * 4 + "deg",
      );
    });
    hero.addEventListener("pointerleave", () => {
      hero.style.setProperty("--rx", "0deg");
      hero.style.setProperty("--ry", "0deg");
    });
  }

  /* glowing head riding the progress arc */
  if (wrap && fg) {
    const h = make("div", "fx-head");
    h.setAttribute("aria-hidden", "true");
    wrap.append(h);
    const sync = () => {
      const off = parseFloat(fg.style.strokeDashoffset);
      if (isNaN(off)) return;
      h.style.setProperty("--a", (1 - off / C) * 360 + "deg");
      h.style.opacity = off >= C - 0.5 ? 0 : 1;
    };
    watch(fg, sync, { attributes: true, attributeFilter: ["style"] });
    sync();
  }

  /* embers rising behind the hero (colour + speed follow the order state) */
  if (!reduce) {
    const cv = make("canvas", "fx-embers");
    cv.setAttribute("aria-hidden", "true");
    hero.prepend(cv);
    const g = cv.getContext("2d");
    let W = 0,
      H = 0;
    const fit = () => {
      W = cv.width = hero.clientWidth;
      H = cv.height = hero.clientHeight;
    };
    new ResizeObserver(fit).observe(hero);
    fit();
    const reset = (p, init) => {
      p.x = Math.random() * W;
      p.y = init ? Math.random() * H : H + 10;
      p.r = 1 + Math.random() * 2.6;
      p.v = 0.25 + Math.random() * 0.7;
      p.s = Math.random() * 6.28;
      p.a = 0.3 + Math.random() * 0.5;
      return p;
    };
    const ps = Array.from({ length: fine ? 28 : 12 }, () => reset({}, true));
    (function loop() {
      requestAnimationFrame(loop);
      if (document.hidden || !hero.offsetParent) return;
      const s = hero.dataset.state;
      g.clearRect(0, 0, W, H);
      if (s === "cancelled") return;
      const col =
          s === "ready"
            ? "111,212,154"
            : s === "delayed"
              ? "255,179,71"
              : "255,138,76",
        sp = s === "ready" ? 0.35 : 1;
      ps.forEach((p) => {
        p.y -= p.v * sp;
        p.s += 0.02;
        p.x += Math.sin(p.s) * 0.4;
        if (p.y < -10) reset(p);
        const gr = g.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.r * 4);
        gr.addColorStop(0, `rgba(${col},${p.a * (p.y / H) + 0.05})`);
        gr.addColorStop(1, `rgba(${col},0)`);
        g.fillStyle = gr;
        g.beginPath();
        g.arc(p.x, p.y, p.r * 4, 0, 6.28);
        g.fill();
      });
    })();
  }

  /* "Expected around 7:42 PM" computed from the live countdown */
  const eta = make("p", "fx-eta");
  eta.hidden = true;
  $("message").after(eta);
  let lastEta = "";
  const updEta = () => {
    const m = /^(\d+):(\d\d)$/.exec(clock.textContent);
    if (!m) {
      eta.hidden = true;
      lastEta = "";
      return;
    }
    const t = new Date(
      Date.now() + (+m[1] * 60 + +m[2]) * 1000,
    ).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    if (t === lastEta && !eta.hidden) return;
    lastEta = t;
    eta.hidden = false;
    eta.innerHTML = "<span>Expected around</span> <b></b>";
    eta.querySelector("b").textContent = t;
  };
  watch(clock, updEta);
  updEta();

  /* topbar status pill so the status is visible everywhere */
  const pill = make("div", "fx-pill", "<i></i><span></span>");
  document.querySelector(".brand").after(pill);
  const updPill = () => {
    const t = head.textContent,
      c = $("code-label").textContent;
    hero.classList.toggle("fx-loading", t === "Loading…");
    if (!c || t === "Loading…") {
      pill.style.display = "none";
      return;
    }
    pill.style.display = "inline-flex";
    pill.querySelector("span").textContent = "#" + c + " · " + t;
  };
  watch(head, updPill);
  watch($("code-label"), updPill);
  updPill();

  /* ripples + pill colour when the state changes */
  let prev = null;
  watch(
    hero,
    () => {
      const s = hero.dataset.state;
      pill.dataset.state = s;
      if (s === "ready" && prev !== "ready" && wrap && !reduce)
        [0, 0.35, 0.7].forEach((d) => {
          const r = make("span", "fx-ripple");
          r.style.setProperty("--rd", d + "s");
          wrap.append(r);
          setTimeout(() => r.remove(), 3000);
        });
      prev = s;
    },
    { attributes: true, attributeFilter: ["data-state"] },
  );
})();
