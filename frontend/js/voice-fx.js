"use strict";
/* voice-fx.js — motion layer for voice.html. Observes the DOM voice-studio.js renders; never edits its logic. */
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
    if (n)
      new MutationObserver(fn).observe(
        n,
        o || { childList: true, characterData: true, subtree: true },
      );
  };
  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
  const orb = $("orb"),
    wrapEl = document.querySelector(".orb-wrap");
  root.classList.add("fx");
  if (!orb || !wrapEl) return;

  /* ----- orb state drives the whole page colour ----- */
  let typing = null;
  const showTyping = () => {
    if (typing) return;
    typing = make("div", "msg bot fx-typing", "<i></i><i></i><i></i>");
    $("log").append(typing);
    $("log").scrollTop = $("log").scrollHeight;
  };
  const hideTyping = () => {
    if (typing) typing.remove();
    typing = null;
  };
  const sync = () => {
    const s = orb.dataset.state;
    root.dataset.vstate = s;
    wrapEl.dataset.s = s;
    s === "thinking" ? showTyping() : hideTyping();
  };
  watch(orb, sync, { attributes: true, attributeFilter: ["data-state"] });
  sync();

  /* ----- ripple rings + click burst ----- */
  for (let i = 0; i < 3; i++) wrapEl.append(make("span", "fx-ring"));
  orb.addEventListener("click", () => {
    if (reduce) return;
    const b = make("span", "fx-burst");
    wrapEl.append(b);
    setTimeout(() => b.remove(), 900);
  });

  /* ----- living blob around the orb (reacts to state, independent of the mic) ----- */
  if (!reduce) {
    const cv = make("canvas", "fx-blob");
    cv.setAttribute("aria-hidden", "true");
    wrapEl.prepend(cv);
    const g = cv.getContext("2d"),
      dpr = Math.min(devicePixelRatio || 1, 2);
    let S = 0;
    const fit = () => {
      S = wrapEl.clientWidth;
      cv.width = cv.height = S * dpr;
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    new ResizeObserver(fit).observe(wrapEl);
    fit();
    const COL = {
      idle: [62, 207, 142],
      listening: [240, 138, 75],
      thinking: [90, 169, 255],
      speaking: [167, 139, 250],
    };
    const AMP = {
      idle: 0.012,
      listening: 0.03,
      thinking: 0.016,
      speaking: 0.042,
    };
    const col = [...COL.idle];
    let amp = 0.012,
      t = 0;
    const noise = (a, tt) =>
      Math.sin(a * 3 + tt * 1.2) * 0.5 +
      Math.sin(a * 5 - tt * 1.7 + 1.3) * 0.3 +
      Math.sin(a * 8 + tt * 0.9 + 2.1) * 0.2;
    (function loop() {
      requestAnimationFrame(loop);
      if (document.hidden) return;
      const st = orb.dataset.state || "idle",
        tc = COL[st] || COL.idle;
      for (let i = 0; i < 3; i++) col[i] += (tc[i] - col[i]) * 0.06;
      amp += ((AMP[st] || 0.012) - amp) * 0.06;
      t += st === "thinking" ? 0.035 : 0.016;
      const pulse =
        st === "speaking"
          ? 0.5 + 0.5 * Math.sin(t * 6)
          : st === "listening"
            ? 0.5 + 0.5 * Math.sin(t * 3)
            : 0.5;
      g.clearRect(0, 0, S, S);
      const c = S / 2,
        R = S * 0.268,
        rgb = col.map(Math.round).join(",");
      g.shadowColor = `rgb(${rgb})`;
      g.shadowBlur = 16;
      for (let L = 0; L < 3; L++) {
        g.beginPath();
        for (let i = 0; i <= 96; i++) {
          const a = (i / 96) * 6.2832,
            r =
              R +
              S *
                amp *
                noise(a * (1 + L * 0.15), t + L * 1.7) *
                (1 + 0.6 * pulse) *
                2.2 +
              L * 2;
          const x = c + Math.cos(a) * r,
            y = c + Math.sin(a) * r;
          i ? g.lineTo(x, y) : g.moveTo(x, y);
        }
        g.closePath();
        g.strokeStyle = `rgba(${rgb},${0.6 - L * 0.18})`;
        g.lineWidth = 1.6;
        g.stroke();
      }
      if (st === "thinking")
        for (let k = 0; k < 3; k++) {
          const a = t * 3 + k * 2.094;
          g.beginPath();
          g.fillStyle = `rgb(${rgb})`;
          g.arc(
            c + Math.cos(a) * (R + S * 0.05),
            c + Math.sin(a) * (R + S * 0.05),
            3.5,
            0,
            6.2832,
          );
          g.fill();
        }
    })();

    /* soft dust in the background */
    const mv = make("canvas", "fx-motes");
    mv.setAttribute("aria-hidden", "true");
    document.body.prepend(mv);
    const m = mv.getContext("2d");
    let W = 0,
      H = 0;
    const size = () => {
      W = mv.width = innerWidth;
      H = mv.height = innerHeight;
    };
    size();
    addEventListener("resize", size);
    const ps = Array.from({ length: fine ? 30 : 12 }, () => ({
      x: Math.random() * W,
      y: Math.random() * H,
      r: 0.6 + Math.random() * 1.6,
      v: 0.06 + Math.random() * 0.22,
      a: 0.1 + Math.random() * 0.3,
      p: Math.random() * 6.28,
    }));
    (function dust() {
      requestAnimationFrame(dust);
      if (document.hidden) return;
      m.clearRect(0, 0, W, H);
      ps.forEach((p) => {
        p.y -= p.v;
        p.p += 0.01;
        p.x += Math.sin(p.p) * 0.2;
        if (p.y < -5) {
          p.y = H + 5;
          p.x = Math.random() * W;
        }
        m.beginPath();
        m.fillStyle = `rgba(${col.map(Math.round).join(",")},${p.a})`;
        m.arc(p.x, p.y, p.r, 0, 6.28);
        m.fill();
      });
    })();
  }

  /* ----- magnetic orb (uses `translate`, so it never fights the breathing animation) ----- */
  if (fine && !reduce) {
    addEventListener(
      "pointermove",
      (e) => {
        const r = wrapEl.getBoundingClientRect(),
          dx = e.clientX - (r.left + r.width / 2),
          dy = e.clientY - (r.top + r.height / 2),
          d = Math.hypot(dx, dy);
        orb.style.translate =
          d < r.width * 0.6 ? `${dx * 0.06}px ${dy * 0.06}px` : "";
      },
      { passive: true },
    );
  }

  /* ----- status text: soft transition whenever it changes ----- */
  const status = $("status");
  let lastStatus = status.textContent;
  watch(status, () => {
    const t = status.textContent;
    if (t === lastStatus) return;
    lastStatus = t;
    if (reduce) return;
    status.classList.remove("fx-flash");
    void status.offsetWidth;
    status.classList.add("fx-flash");
  });

  /* ----- chips stagger, keyboard hint + Space to talk ----- */
  const stagger = () =>
    [...$("try").children].forEach((b, i) => b.style.setProperty("--i", i));
  stagger();
  watch($("try"), stagger, { childList: true });
  if (fine)
    $("interim").after(make("p", "fx-hint", "Press <kbd>Space</kbd> to talk"));
  addEventListener("keydown", (e) => {
    if (e.code !== "Space" || e.repeat) return;
    const t = e.target;
    if (
      /^(INPUT|TEXTAREA|SELECT|BUTTON|A)$/.test(t.tagName) ||
      t.isContentEditable
    )
      return;
    e.preventDefault();
    orb.click();
  });

  /* ----- log: remove typing bubble when the reply lands; celebrate "order ready" ----- */
  function confetti(n = 120) {
    if (reduce) return;
    const c = make("canvas", "fx-confetti");
    c.width = innerWidth;
    c.height = innerHeight;
    c.setAttribute("aria-hidden", "true");
    document.body.append(c);
    const g = c.getContext("2d"),
      cols = ["#eaf3ee", "#f08a4b", "#ffc23d", "#3ecf8e", "#a78bfa"];
    const ps = Array.from({ length: n }, () => ({
      x: c.width / 2 + (Math.random() - 0.5) * 140,
      y: c.height * 0.45,
      vx: (Math.random() - 0.5) * 17,
      vy: -8 - Math.random() * 12,
      w: 4 + Math.random() * 6,
      h: 8 + Math.random() * 8,
      r: Math.random() * 6,
      vr: (Math.random() - 0.5) * 0.4,
      c: cols[(Math.random() * 5) | 0],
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
  watch(
    $("log"),
    (muts) =>
      muts.forEach((m) =>
        m.addedNodes.forEach((n) => {
          if (n === typing || !n.classList) return;
          if (n.classList.contains("bot")) {
            hideTyping();
            if (/ready for pickup/i.test(n.textContent)) confetti();
          }
        }),
      ),
    { childList: true },
  );
})();

/* ===== v2 advanced layer: audio-reactive particle globe, VU meter, equalizer, karaoke caption, cart pill, command palette ===== */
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
    if (n)
      new MutationObserver(fn).observe(
        n,
        o || { childList: true, characterData: true, subtree: true },
      );
  };
  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
  const orb = $("orb"),
    wrapEl = document.querySelector(".orb-wrap");
  if (!orb || !wrapEl) return;

  /* 1 — particle globe + VU meter. Listening uses the real microphone level; speaking uses a speech-like envelope. */
  const vu = make("div", "fx-vu");
  vu.setAttribute("aria-hidden", "true");
  for (let i = 0; i < 28; i++) vu.append(make("i"));
  $("interim").after(vu);
  const segs = [...vu.children];
  let litNow = -1;
  let an = null,
    buf = null;
  orb.addEventListener("click", async () => {
    if (an || !navigator.mediaDevices) return;
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true });
      const ac = new (window.AudioContext || window.webkitAudioContext)();
      an = ac.createAnalyser();
      an.fftSize = 256;
      ac.createMediaStreamSource(s).connect(an);
      buf = new Uint8Array(an.fftSize);
    } catch {
      /* simulated level is used */
    }
  });
  const rms = () => {
    if (!an) return -1;
    an.getByteTimeDomainData(buf);
    let s = 0;
    for (const v of buf) {
      const d = (v - 128) / 128;
      s += d * d;
    }
    return Math.sqrt(s / buf.length);
  };
  let lvl = 0;
  if (!reduce) {
    const cv = make("canvas", "fx-sphere");
    cv.setAttribute("aria-hidden", "true");
    wrapEl.prepend(cv);
    const g = cv.getContext("2d"),
      dpr = Math.min(devicePixelRatio || 1, 2);
    let S = 0;
    const fit = () => {
      S = wrapEl.clientWidth;
      cv.width = cv.height = S * dpr;
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    new ResizeObserver(fit).observe(wrapEl);
    fit();
    const P = fine ? 280 : 150,
      pts = Array.from({ length: P }, (_, i) => {
        const y = 1 - (2 * (i + 0.5)) / P,
          r = Math.sqrt(1 - y * y),
          th = i * 2.39996;
        return {
          x: Math.cos(th) * r,
          y,
          z: Math.sin(th) * r,
          ph: Math.random() * 6.28,
        };
      });
    const COL = {
        idle: [62, 207, 142],
        listening: [240, 138, 75],
        thinking: [90, 169, 255],
        speaking: [167, 139, 250],
      },
      col = [...COL.idle];
    let t = 0;
    (function loop() {
      requestAnimationFrame(loop);
      if (document.hidden || !S) return;
      const st = orb.dataset.state || "idle",
        tc = COL[st] || COL.idle;
      for (let i = 0; i < 3; i++) col[i] += (tc[i] - col[i]) * 0.06;
      t += 0.016;
      const real = rms();
      const target =
        st === "listening"
          ? real >= 0
            ? clamp(real * 5)
            : 0.15 + 0.1 * Math.sin(t * 3)
          : st === "speaking"
            ? 0.3 + 0.35 * Math.abs(Math.sin(t * 7) * Math.sin(t * 2.3 + 1))
            : st === "thinking"
              ? 0.18
              : 0.05;
      lvl += (target - lvl) * 0.22;
      const n = Math.round(lvl * 28);
      if (n !== litNow) {
        segs.forEach((s, i) => s.classList.toggle("on", i < n));
        litNow = n;
      }
      g.clearRect(0, 0, S, S);
      const c = S / 2,
        ry = t * (st === "thinking" ? 1.3 : 0.35),
        rx = 0.45 + Math.sin(t * 0.3) * 0.15,
        cy = Math.cos(ry),
        sy = Math.sin(ry),
        cx = Math.cos(rx),
        sx = Math.sin(rx),
        rgb = col.map(Math.round).join(",");
      const out = pts
        .map((p) => {
          const x1 = p.x * cy + p.z * sy,
            z1 = -p.x * sy + p.z * cy,
            y2 = p.y * cx - z1 * sx,
            z2 = p.y * sx + z1 * cx,
            d = 1 + lvl * 0.5 * (0.5 + 0.5 * Math.sin(t * 5 + p.ph)),
            R = S * 0.315 * d,
            k = 1 / (1 - z2 * 0.3);
          return { x: c + x1 * R * k, y: c + y2 * R * k, z: z2, k };
        })
        .sort((a, b) => a.z - b.z);
      out.forEach((o) => {
        g.fillStyle = `rgba(${rgb},${0.12 + ((o.z + 1) / 2) * 0.8})`;
        g.beginPath();
        g.arc(o.x, o.y, (0.9 + (o.z + 1) * 1.1) * o.k, 0, 6.2832);
        g.fill();
      });
    })();
  }

  /* 2 — equalizer on the reply being spoken + haptics */
  let eq = null;
  watch(
    orb,
    () => {
      const s = orb.dataset.state;
      if (eq) {
        eq.remove();
        eq = null;
      }
      if (s === "speaking") {
        const bots = $("log").querySelectorAll(".msg.bot"),
          last = bots[bots.length - 1];
        if (last) {
          eq = make("span", "fx-eq", "<i></i><i></i><i></i><i></i>");
          last.append(eq);
        }
      }
      if ((s === "listening" || s === "speaking") && navigator.vibrate)
        navigator.vibrate(10);
    },
    { attributes: true, attributeFilter: ["data-state"] },
  );

  /* 3 — karaoke caption: the newest word glows */
  const interim = $("interim");
  let lastI = "";
  watch(interim, () => {
    const t = interim.textContent;
    if (t === lastI) return;
    lastI = t;
    if (!t) return;
    const w = t.split(/(\s+)/),
      idx = w.map((x) => x.trim()).lastIndexOf(w.filter((x) => x.trim()).pop());
    interim.replaceChildren();
    w.forEach((x, i) => {
      if (!x.trim()) {
        interim.append(x);
        return;
      }
      const s = make("span", i === idx ? "now" : "");
      s.textContent = x;
      interim.append(s);
    });
  });

  /* 4 — cart pill in the top bar */
  const pill = make("a", "fx-cart", "<i>🛒</i><b></b><span></span>");
  pill.href = "#cart";
  pill.hidden = true;
  const nav = document.querySelector("nav");
  nav && nav.after(pill);
  let lastN = 0;
  watch($("cart"), () => {
    const lines = [...$("cart").querySelectorAll(".line")];
    if (!lines.length) {
      pill.hidden = true;
      lastN = 0;
      return;
    }
    let n = 0,
      total = "";
    lines.forEach((l) => {
      const m = /^(\d+)\s×/.exec(l.firstChild ? l.firstChild.textContent : "");
      if (m) n += +m[1];
      else if (l.querySelector("b")) total = l.lastChild.textContent;
    });
    if (!n) {
      pill.hidden = true;
      return;
    }
    pill.hidden = false;
    pill.querySelector("b").textContent = n + (n > 1 ? " items" : " item");
    pill.querySelector("span").textContent = total;
    if (n !== lastN && !reduce) {
      pill.classList.remove("fx-bump");
      void pill.offsetWidth;
      pill.classList.add("fx-bump");
    }
    lastN = n;
  });
  pill.addEventListener("click", (e) => {
    e.preventDefault();
    $("cart").scrollIntoView({
      behavior: reduce ? "auto" : "smooth",
      block: "center",
    });
  });

  /* 5 — command palette (Ctrl/⌘ + K): phrases, switches and tools */
  const pal = make(
    "div",
    "fx-pal",
    '<div class="fx-pal-box"><input placeholder="Search a phrase, switch or tool…" aria-label="Command palette"><ul></ul><p>↑↓ move · Enter run · Esc close</p></div>',
  );
  pal.hidden = true;
  document.body.append(pal);
  const inp = pal.querySelector("input"),
    ul = pal.querySelector("ul");
  let items = [],
    list = [],
    sel = 0;
  const close = () => {
      pal.hidden = true;
    },
    run = (it) => {
      close();
      it.run();
    };
  const render = () => {
    const q = inp.value.toLowerCase();
    list = items.filter((i) => i.label.toLowerCase().includes(q));
    sel = clamp(sel, 0, Math.max(0, list.length - 1));
    ul.replaceChildren();
    list.forEach((it, i) => {
      const li = make("li", i === sel ? "on" : ""),
        ic = make("i"),
        sp = make("span");
      ic.textContent = it.icon;
      sp.textContent = it.label;
      li.append(ic, sp);
      li.addEventListener("click", () => run(it));
      ul.append(li);
    });
  };
  const open = () => {
    items = [...$("try").children]
      .map((b) => ({
        icon: "💬",
        label: b.title || b.textContent,
        run: () => b.click(),
      }))
      .concat(
        [
          ["hands", "🔁", "Toggle hands-free listening"],
          ["wake", "👋", "Toggle wake word “Hey TasteFlow”"],
          ["talk", "🔊", "Toggle spoken replies"],
          ["barge", "✋", "Toggle “say stop” interrupt"],
        ].map(([id, icon, label]) => ({
          icon,
          label,
          run: () => $(id).click(),
        })),
      )
      .concat([
        {
          icon: "🩺",
          label: "Check my mic & voice",
          run: () => $("diag-btn").click(),
        },
        { icon: "⏹", label: "Stop talking", run: () => $("stop-talk").click() },
        {
          icon: "🍽",
          label: "Open the menu",
          run: () => {
            location.href = "index.html";
          },
        },
        {
          icon: "💬",
          label: "Switch to the chat assistant",
          run: () => {
            location.href = "assistant.html";
          },
        },
      ]);
    pal.hidden = false;
    inp.value = "";
    sel = 0;
    render();
    inp.focus();
  };
  inp.addEventListener("input", () => {
    sel = 0;
    render();
  });
  inp.addEventListener("keydown", (e) => {
    if (e.key === "Escape") close();
    else if (e.key === "ArrowDown") {
      sel++;
      render();
      e.preventDefault();
    } else if (e.key === "ArrowUp") {
      sel--;
      render();
      e.preventDefault();
    } else if (e.key === "Enter" && list[sel]) run(list[sel]);
  });
  pal.addEventListener("click", (e) => {
    if (e.target === pal) close();
  });
  addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      pal.hidden ? open() : close();
    }
  });
  const kb = make("button", "fx-kbtn", "Ctrl K");
  kb.type = "button";
  kb.addEventListener("click", open);
  nav && nav.after(kb);
})();

/* ===== v3: page curtain, shockwave, icon swap, per-letter status, word-by-word replies, collapsible panels, ripples, 3D parallax ===== */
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
    if (n)
      new MutationObserver(fn).observe(
        n,
        o || { childList: true, characterData: true, subtree: true },
      );
  };
  const raf2 = (f) => requestAnimationFrame(() => requestAnimationFrame(f));
  const orb = $("orb"),
    wrapEl = document.querySelector(".orb-wrap");
  if (!orb || !wrapEl) return;

  /* A — page curtain: lifts on arrival, drops before leaving to another page */
  if (!reduce) {
    const cu = make("div", "fx-curtain");
    cu.setAttribute("aria-hidden", "true");
    document.body.append(cu);
    raf2(() => cu.classList.add("up"));
    setTimeout(() => cu.remove(), 1300);
    document.addEventListener("click", (e) => {
      const a = e.target.closest && e.target.closest("a[href]");
      if (
        !a ||
        a.target ||
        e.metaKey ||
        e.ctrlKey ||
        e.shiftKey ||
        e.button ||
        a.getAttribute("href").startsWith("#")
      )
        return;
      const u = new URL(a.href, location.href);
      if (u.origin !== location.origin || u.pathname === location.pathname)
        return;
      e.preventDefault();
      const c = make("div", "fx-curtain down");
      document.body.append(c);
      raf2(() => c.classList.add("in"));
      setTimeout(() => {
        location.href = a.href;
      }, 520);
    });
  }

  /* B — state change: shockwave from the orb + icon flips in */
  let prev = orb.dataset.state;
  const icon = $("orb-icon");
  watch(
    orb,
    () => {
      const s = orb.dataset.state;
      if (s === prev) return;
      prev = s;
      if (reduce) return;
      const r = orb.getBoundingClientRect(),
        w = make("div", "fx-wave");
      w.style.left = r.left + r.width / 2 + "px";
      w.style.top = r.top + r.height / 2 + "px";
      document.body.append(w);
      setTimeout(() => w.remove(), 1500);
      icon &&
        icon.animate(
          [
            { transform: "scale(.2) rotate(-120deg)", opacity: 0 },
            { transform: "scale(1.35) rotate(12deg)", opacity: 1, offset: 0.6 },
            { transform: "none", opacity: 1 },
          ],
          { duration: 650, easing: "cubic-bezier(.2,.8,.2,1)" },
        );
    },
    { attributes: true, attributeFilter: ["data-state"] },
  );

  /* C — status text appears letter by letter */
  const status = $("status");
  let lastS = status.textContent;
  watch(status, () => {
    const t = status.textContent;
    if (t === lastS) return;
    lastS = t;
    if (reduce) return;
    status.replaceChildren();
    [...t].forEach((ch, i) => {
      const s = make("span", "fx-c");
      s.textContent = ch;
      s.style.setProperty("--i", Math.min(i, 40));
      status.append(s);
    });
  });

  /* D — assistant replies in the log appear word by word */
  watch(
    $("log"),
    (ms) =>
      ms.forEach((m) =>
        m.addedNodes.forEach((n) => {
          if (
            !n.classList ||
            !n.classList.contains("bot") ||
            n.classList.contains("fx-typing") ||
            n.dataset.fx
          )
            return;
          n.dataset.fx = "1";
          const t = n.firstChild;
          if (reduce || !t || t.nodeType !== 3 || t.textContent.length > 380)
            return;
          const frag = document.createDocumentFragment();
          t.textContent.split(/(\s+)/).forEach((w, i) => {
            if (!w.trim()) {
              frag.append(w);
              return;
            }
            const s = make("span", "fx-t");
            s.textContent = w;
            s.style.setProperty("--i", Math.min(i / 2, 45));
            frag.append(s);
          });
          n.replaceChild(frag, t);
        }),
      ),
    { childList: true },
  );

  /* E — side sections collapse/expand with a smooth height transition */
  document.querySelectorAll(".side h3").forEach((h) => {
    const body = h.nextElementSibling;
    if (!body) return;
    h.tabIndex = 0;
    h.setAttribute("role", "button");
    h.setAttribute("aria-expanded", "true");
    const toggle = () => {
      const open = h.getAttribute("aria-expanded") === "true";
      body.style.overflow = "hidden";
      if (open) {
        body.style.maxHeight = body.scrollHeight + "px";
        raf2(() => {
          body.style.maxHeight = "0px";
          body.style.opacity = "0";
        });
        h.setAttribute("aria-expanded", "false");
      } else {
        body.style.maxHeight = body.scrollHeight + "px";
        body.style.opacity = "1";
        h.setAttribute("aria-expanded", "true");
        setTimeout(() => {
          if (h.getAttribute("aria-expanded") === "true") {
            body.style.maxHeight = "";
            body.style.overflow = "";
          }
        }, 540);
      }
    };
    h.addEventListener("click", toggle);
    h.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggle();
      }
    });
  });

  /* F — material ripples on buttons, chips and switches */
  document.addEventListener("pointerdown", (e) => {
    const b =
      e.target.closest &&
      e.target.closest(".chip,.typed button,.try button,.controls label");
    if (!b || reduce) return;
    const r = b.getBoundingClientRect(),
      s = Math.max(r.width, r.height) * 2,
      sp = make("span", "fx-rip2");
    sp.style.cssText = `width:${s}px;height:${s}px;left:${e.clientX - r.left - s / 2}px;top:${e.clientY - r.top - s / 2}px`;
    if (getComputedStyle(b).position === "static")
      b.style.position = "relative";
    b.style.overflow = "hidden";
    b.append(sp);
    setTimeout(() => sp.remove(), 720);
  });

  /* G — cursor light + 3D tilt/parallax on the orb */
  const light = make("div", "fx-light");
  light.setAttribute("aria-hidden", "true");
  document.body.prepend(light);
  if (fine && !reduce)
    addEventListener(
      "pointermove",
      (e) => {
        light.style.transform = `translate(${e.clientX}px,${e.clientY}px)`;
        light.classList.add("on");
        const r = wrapEl.getBoundingClientRect(),
          dx = (e.clientX - (r.left + r.width / 2)) / innerWidth,
          dy = (e.clientY - (r.top + r.height / 2)) / innerHeight;
        wrapEl.style.setProperty("--ry", dx * 14 + "deg");
        wrapEl.style.setProperty("--rx", -dy * 14 + "deg");
        wrapEl.style.setProperty("--tx", dx * -16 + "px");
        wrapEl.style.setProperty("--ty", dy * -16 + "px");
      },
      { passive: true },
    );

  /* H — speed slider fill + staggered diagnostic rows */
  const rate = $("rate");
  if (rate) {
    const f = () =>
      rate.style.setProperty(
        "--p",
        ((rate.value - rate.min) / (rate.max - rate.min)) * 100 + "%",
      );
    rate.addEventListener("input", f);
    f();
  }
  watch(
    $("diag"),
    () =>
      [...$("diag").children].forEach((r, i) => r.style.setProperty("--r", i)),
    { childList: true },
  );
})();
