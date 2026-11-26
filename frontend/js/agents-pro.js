"use strict";
/* Agent Command Center: pro layer.
   Purely additive. agents-live.js still owns the stream, the network and every number.
   Everything here reacts to REAL changes that agents-live.js makes in the DOM (node states,
   timeline rows, counters) or reads its real counters (window.TFAgents.st).
   Nothing is simulated: with no events, the page stays calm. */
(() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fine = matchMedia("(hover: hover) and (pointer: fine)").matches;
  const $ = (id) => document.getElementById(id);
  const stage = $("stage"),
    net = $("net");
  if (!stage || !net) return;
  const NS = "http://www.w3.org/2000/svg";
  const RING = [
    "menu",
    "order",
    "kitchen",
    "inventory",
    "intelligence",
    "feedback",
    "tracking",
  ];
  const COLOR = {
    supervisor: "#34d399",
    menu: "#34d399",
    order: "#fbbf24",
    kitchen: "#fb923c",
    inventory: "#a3e635",
    intelligence: "#7cb9ff",
    feedback: "#c4b5fd",
    tracking: "#5eead4",
  };
  const NAME = {
    supervisor: "Orchestrator",
    menu: "Menu",
    order: "Order",
    kitchen: "Kitchen",
    inventory: "Inventory",
    intelligence: "Intelligence",
    feedback: "Feedback",
    tracking: "Tracking",
  };
  const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
  const svgEl = (tag, attrs, parent) => {
    const n = document.createElementNS(NS, tag);
    Object.entries(attrs || {}).forEach(([k, v]) => n.setAttribute(k, v));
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

  /* ---------- entrance: starts only once the staff-session guard has revealed the page ---------- */
  const curtain = $("ap-curtain");
  const go = () => {
    if (document.documentElement.style.visibility === "hidden")
      return requestAnimationFrame(go);
    document.body.classList.add("go");
    if (curtain) {
      curtain.classList.add("lift");
      setTimeout(() => curtain.remove(), 2200);
    }
  };
  go();
  setTimeout(() => {
    if (curtain) curtain.remove();
  }, 6000);

  /* ---------- kinetic headline ---------- */
  const h1 = document.querySelector(".ag-title h1");
  if (h1 && !reduce) {
    let n = 0;
    const unit = (node) => {
      const w = el("b", "kw"),
        i = el("b", "ki", undefined, w);
      i.style.setProperty("--i", n++);
      i.appendChild(node);
      return w;
    };
    [...h1.childNodes].forEach((node) => {
      if (node.nodeType === 3) {
        const frag = document.createDocumentFragment();
        node.textContent.split(/(\s+)/).forEach((t) => {
          if (!t) return;
          frag.appendChild(
            /^\s+$/.test(t)
              ? document.createTextNode(" ")
              : unit(document.createTextNode(t)),
          );
        });
        node.replaceWith(frag);
      } else if (node.nodeName === "SPAN")
        node.replaceWith(unit(node.cloneNode(true)));
    });
  }

  /* ---------- overlay layer + HUD ---------- */
  const fx = el("div", "pro-fx", undefined, stage);
  fx.setAttribute("aria-hidden", "true");
  const hud = el("div", "pro-hud", undefined, stage);
  hud.setAttribute("aria-hidden", "true");
  const tl = el("div", "hud-tl", undefined, hud);
  el("span", "", "EVENTS", tl);
  const evCount = el("b", "", "0", tl);
  const tr = el("div", "hud-tr", undefined, hud);
  el("span", "", "LAST STEP", tr);
  const lastMs = el("b", "", "-", tr);
  const bl = el("div", "hud-bl", undefined, hud);
  el("span", "hud-k", "REAL EVENTS PER SECOND · LAST 40 S", bl);
  const pulse = el("canvas", "hud-pulse", undefined, bl);
  const soundBtn = el("button", "pro-sound", "Sound off", stage);
  soundBtn.type = "button";
  soundBtn.setAttribute("aria-pressed", "false");
  const hint = stage.querySelector(".ag-hint");
  if (hint)
    hint.textContent =
      "Click an agent, or press 1–7. Press / to type a request.";

  /* ---------- decorate nodes, core and edges (SVG) ---------- */
  document.querySelectorAll(".ag-node").forEach((g) => {
    const orbit = svgEl("g", { class: "pro-orbit" });
    svgEl("circle", { class: "pro-orbit-ring", r: 56 }, orbit);
    [0, 120, 240].forEach((a) =>
      svgEl(
        "circle",
        {
          class: "pro-sat",
          r: 3.4,
          cx: Math.cos((a * Math.PI) / 180) * 56,
          cy: Math.sin((a * Math.PI) / 180) * 56,
        },
        orbit,
      ),
    );
    g.insertBefore(orbit, g.querySelector(".body"));
  });
  const core = net.querySelector(".ag-core");
  if (core) {
    const rig = svgEl("g", { class: "pro-reactor" });
    svgEl("circle", { class: "pr-ticks", cx: 500, cy: 320, r: 148 }, rig);
    svgEl("circle", { class: "pr-arc a1", cx: 500, cy: 320, r: 120 }, rig);
    svgEl("circle", { class: "pr-arc a2", cx: 500, cy: 320, r: 132 }, rig);
    svgEl("circle", { class: "pr-core", cx: 500, cy: 320, r: 62 }, rig);
    core.insertBefore(rig, core.firstChild);
  }
  net.querySelectorAll(".ag-edge").forEach((edge) => {
    const c = edge.cloneNode(false);
    c.setAttribute("class", "pro-comet");
    edge.after(c);
  });

  /* ---------- shockwaves + shards, driven by real node state changes ---------- */
  let audio = null,
    soundOn = false;
  const blip = (freqs, dur = 0.16, vol = 0.035) => {
    if (!soundOn || !audio) return;
    freqs.forEach((f, i) => {
      const o = audio.createOscillator(),
        g = audio.createGain(),
        t = audio.currentTime + i * 0.07;
      o.type = "sine";
      o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(vol, t + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      o.connect(g);
      g.connect(audio.destination);
      o.start(t);
      o.stop(t + dur + 0.05);
    });
  };
  const PITCH = [523, 587, 659, 784, 880, 988, 1047];
  const center = (g) => {
    const b = g.querySelector(".body") || g,
      r = b.getBoundingClientRect(),
      s = stage.getBoundingClientRect();
    return {
      x: r.left + r.width / 2 - s.left,
      y: r.top + r.height / 2 - s.top,
      d: r.width,
    };
  };
  const ripple = (g, color, big) => {
    if (reduce) return;
    const { x, y, d } = center(g);
    for (let i = 0; i < (big ? 3 : 2); i++) {
      const r = el("i", "pro-ripple", undefined, fx);
      r.style.cssText = `left:${x}px;top:${y}px;width:${d}px;height:${d}px;--c:${color};animation-delay:${i * 160}ms`;
      r.addEventListener("animationend", () => r.remove());
    }
  };
  const shards = (g, color, count) => {
    if (reduce) return;
    const { x, y, d } = center(g);
    for (let i = 0; i < count; i++) {
      const s = el("i", "pro-shard", undefined, fx);
      s.style.cssText = `left:${x}px;top:${y}px;background:${color};box-shadow:0 0 10px ${color}`;
      const a = (i / count) * Math.PI * 2 + Math.random() * 0.4,
        dist = d * 0.55 + Math.random() * d * 0.7;
      s.animate(
        [
          { transform: "translate(-50%,-50%) scale(1)", opacity: 1 },
          {
            transform: `translate(calc(-50% + ${Math.cos(a) * dist}px),calc(-50% + ${Math.sin(a) * dist}px)) scale(0.2)`,
            opacity: 0,
          },
        ],
        {
          duration: 700 + Math.random() * 300,
          easing: "cubic-bezier(.16,1,.3,1)",
        },
      ).onfinish = () => s.remove();
    }
  };
  const watch = (g, id, idx) => {
    const color = COLOR[id] || "#34d399";
    let was = { active: false, done: false, error: false };
    new MutationObserver(() => {
      const c = g.classList,
        now = {
          active: c.contains("active"),
          done: c.contains("done"),
          error: c.contains("error"),
        };
      if (now.active && !was.active) {
        ripple(g, color, id === "supervisor");
        blip([PITCH[idx % PITCH.length]]);
      }
      if (now.done && !was.done) {
        shards(g, color, id === "supervisor" ? 20 : 12);
        if (id === "supervisor") blip([523, 659, 784], 0.22, 0.04);
      }
      if (now.error && !was.error) {
        shards(g, "#f87171", 10);
        blip([196], 0.3, 0.05);
      }
      was = now;
    }).observe(g, { attributes: true, attributeFilter: ["class"] });
  };
  document
    .querySelectorAll(".ag-node")
    .forEach((g, i) => watch(g, g.dataset.agent, i));
  if (core) watch(core, "supervisor", 0);

  soundBtn.addEventListener("click", () => {
    soundOn = !soundOn;
    if (soundOn && !audio) {
      try {
        audio = new (window.AudioContext || window.webkitAudioContext)();
      } catch (_) {
        soundOn = false;
      }
    }
    soundBtn.textContent = soundOn ? "Sound on" : "Sound off";
    soundBtn.setAttribute("aria-pressed", String(soundOn));
    soundBtn.classList.toggle("on", soundOn);
    if (soundOn) blip([659, 880], 0.14);
  });

  /* ---------- 3D stage: pointer tilt + parallax depth ---------- */
  if (fine && !reduce) {
    let rx = 0,
      ry = 0,
      tx = 0,
      ty = 0,
      raf = 0;
    const loop = () => {
      rx += (tx - rx) * 0.12;
      ry += (ty - ry) * 0.12;
      stage.style.setProperty("--rx", `${rx.toFixed(2)}deg`);
      stage.style.setProperty("--ry", `${ry.toFixed(2)}deg`);
      stage.style.setProperty("--px", `${(ry * 1.6).toFixed(2)}px`);
      stage.style.setProperty("--py", `${(-rx * 1.6).toFixed(2)}px`);
      raf =
        Math.abs(tx - rx) + Math.abs(ty - ry) > 0.01
          ? requestAnimationFrame(loop)
          : 0;
    };
    stage.addEventListener("pointermove", (e) => {
      const r = stage.getBoundingClientRect();
      ty = ((e.clientX - r.left) / r.width - 0.5) * 7;
      tx = (0.5 - (e.clientY - r.top) / r.height) * 5;
      if (!raf) raf = requestAnimationFrame(loop);
    });
    stage.addEventListener("pointerleave", () => {
      tx = 0;
      ty = 0;
      if (!raf) raf = requestAnimationFrame(loop);
    });
  }

  /* ---------- real-event throughput monitor ---------- */
  const SECS = 40,
    buckets = new Array(SECS).fill(0);
  let bucketSec = Math.floor(Date.now() / 1000),
    totalEvents = 0,
    visible = true,
    lastDraw = 0;
  const roll = () => {
    const now = Math.floor(Date.now() / 1000);
    while (bucketSec < now) {
      buckets.shift();
      buckets.push(0);
      bucketSec++;
    }
  };
  const tlist = $("timeline");
  const tickAnim = (node) => {
    if (reduce) return;
    node.classList.remove("bump");
    void node.offsetWidth;
    node.classList.add("bump");
  };
  if (tlist) {
    new MutationObserver((muts) => {
      muts.forEach((m) =>
        m.addedNodes.forEach((li) => {
          if (!(li instanceof HTMLElement)) return;
          roll();
          buckets[SECS - 1]++;
          totalEvents++;
          evCount.textContent = String(totalEvents);
          tickAnim(evCount);
          li.classList.add("pro-new");
          const t = li.querySelector(".t"),
            ms = t && /in (\d+) ms/.exec(t.textContent);
          if (ms) {
            const v = Number(ms[1]);
            lastMs.textContent = `${v} ms`;
            tickAnim(lastMs);
            const bar = el("span", "pro-ms");
            const i = el("i", "", undefined, bar);
            i.style.setProperty(
              "--w",
              `${clamp((Math.log10(v + 1) / Math.log10(3000)) * 100, 4, 100).toFixed(1)}%`,
            );
            t.after(bar);
          }
        }),
      );
    }).observe(tlist, { childList: true });
  }
  const ctx = pulse.getContext("2d");
  const sizePulse = () => {
    const dpr = Math.min(window.devicePixelRatio || 1, 2),
      r = pulse.getBoundingClientRect();
    pulse.width = Math.max(1, Math.round(r.width * dpr));
    pulse.height = Math.max(1, Math.round(r.height * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  };
  const drawPulse = (t) => {
    requestAnimationFrame(drawPulse);
    if (!visible || document.hidden || t - lastDraw < 50) return;
    lastDraw = t;
    roll();
    const W = pulse.clientWidth,
      H = pulse.clientHeight;
    if (!W || !H) return;
    ctx.clearRect(0, 0, W, H);
    const max = Math.max(4, ...buckets),
      bw = W / SECS,
      any = buckets.some((v) => v > 0);
    ctx.strokeStyle = "rgba(255,255,255,.1)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, H - 0.5);
    ctx.lineTo(W, H - 0.5);
    ctx.stroke();
    buckets.forEach((v, i) => {
      if (!v) return;
      const h = Math.max(3, (v / max) * (H - 6)),
        x = i * bw + 1;
      const g = ctx.createLinearGradient(0, H - h, 0, H);
      g.addColorStop(0, "#34d399");
      g.addColorStop(1, "rgba(52,211,153,.15)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.roundRect
        ? ctx.roundRect(x, H - h, Math.max(2, bw - 2), h, 2)
        : ctx.rect(x, H - h, Math.max(2, bw - 2), h);
      ctx.fill();
    });
    // moving cursor: a calm sweep, the only non-data element (it just shows the clock is running)
    const sx = ((t / 40) % (W + 40)) - 20;
    const sg = ctx.createLinearGradient(sx - 18, 0, sx, 0);
    sg.addColorStop(0, "rgba(52,211,153,0)");
    sg.addColorStop(1, any ? "rgba(52,211,153,.28)" : "rgba(255,255,255,.12)");
    ctx.fillStyle = sg;
    ctx.fillRect(sx - 18, 0, 18, H);
  };
  sizePulse();
  if ("ResizeObserver" in window) new ResizeObserver(sizePulse).observe(pulse);
  if ("IntersectionObserver" in window)
    new IntersectionObserver((es) => {
      visible = es[0].isIntersecting;
    }).observe(stage);
  if (!reduce) requestAnimationFrame(drawPulse);

  /* ---------- team activity panel (real counters from agents-live.js) ---------- */
  const side = document.querySelector(".ag-side"),
    dock = $("dock");
  let rows = null;
  if (side && dock) {
    const panel = el("section", "panel pro-team");
    panel.setAttribute("data-no-reveal", "");
    const head = el("div", "ag-tl-head", undefined, panel);
    el("h2", "", "Team activity", head);
    const tot = el("span", "muted", "0 steps", head);
    const list = el("ol", "pt-list", undefined, panel);
    el(
      "p",
      "fine",
      "Bars show how many real steps each agent has run in this session.",
      panel,
    );
    dock.after(panel);
    rows = {};
    ["supervisor", ...RING].forEach((id) => {
      const li = el("li", "", undefined, list);
      li.style.setProperty("--c", COLOR[id]);
      el("i", "pt-dot", undefined, li);
      el("b", "pt-name", NAME[id], li);
      const track = el("span", "pt-track", undefined, li);
      const fill = el("i", "", undefined, track);
      const n = el("em", "pt-n", "0", li);
      rows[id] = { li, fill, n, steps: -1, busy: null };
    });
    let lastOrder = "";
    const update = () => {
      const st = window.TFAgents && window.TFAgents.st;
      if (!st || !visible) return;
      const ids = Object.keys(rows);
      const max = Math.max(1, ...ids.map((id) => (st[id] ? st[id].steps : 0)));
      let sum = 0;
      ids.forEach((id) => {
        const s = st[id] ? st[id].steps : 0,
          busy = st[id] ? st[id].inflight > 0 : false,
          r = rows[id];
        sum += s;
        if (s !== r.steps) {
          r.steps = s;
          r.n.textContent = String(s);
          tickAnim(r.n);
          r.fill.style.setProperty("--w", `${(s / max) * 100}%`);
        }
        if (busy !== r.busy) {
          r.busy = busy;
          r.li.classList.toggle("busy", busy);
        }
      });
      tot.textContent = `${sum} step${sum === 1 ? "" : "s"}`;
      const order = ids
        .slice()
        .sort(
          (a, b) =>
            (st[b] ? st[b].steps : 0) - (st[a] ? st[a].steps : 0) ||
            ids.indexOf(a) - ids.indexOf(b),
        );
      const key = order.join();
      if (key !== lastOrder) {
        const first = new Map(
          ids.map((id) => [id, rows[id].li.getBoundingClientRect().top]),
        );
        order.forEach((id) => list.appendChild(rows[id].li));
        lastOrder = key;
        if (!reduce)
          order.forEach((id) => {
            const dy = first.get(id) - rows[id].li.getBoundingClientRect().top;
            if (Math.abs(dy) > 1)
              rows[id].li.animate(
                [{ transform: `translateY(${dy}px)` }, { transform: "none" }],
                { duration: 600, easing: "cubic-bezier(.22,1,.36,1)" },
              );
          });
      }
    };
    setInterval(update, 400);
    update();
  }

  /* ---------- counters pop when real numbers change ---------- */
  ["st-runs", "st-avg", "st-active", "st-agents"].forEach((id) => {
    const n = $(id);
    if (!n) return;
    let last = n.textContent;
    new MutationObserver(() => {
      if (n.textContent !== last) {
        last = n.textContent;
        tickAnim(n);
      }
    }).observe(n, { childList: true, characterData: true, subtree: true });
  });

  /* ---------- keyboard: / focuses the request box, 1-7 opens an agent ---------- */
  const typing = () =>
    /^(input|textarea|select)$/i.test(
      (document.activeElement || {}).tagName || "",
    );
  document.addEventListener("keydown", (e) => {
    if (e.metaKey || e.ctrlKey || e.altKey || typing()) return;
    if (e.key === "/") {
      const i = $("run-text");
      if (i) {
        e.preventDefault();
        i.focus();
        i.scrollIntoView({
          block: "center",
          behavior: reduce ? "auto" : "smooth",
        });
      }
    } else if (
      /^[1-7]$/.test(e.key) &&
      !($("drawer") && $("drawer").classList.contains("open"))
    ) {
      const g = document.querySelector(
        `.ag-node[data-agent="${RING[Number(e.key) - 1]}"]`,
      );
      if (g) g.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    }
  });

  /* ---------- history rows glide in whenever agents-live.js re-renders them ---------- */
  const hist = $("history");
  if (hist && !reduce) {
    new MutationObserver(() =>
      hist.querySelectorAll("li").forEach((li, i) => {
        if (li.dataset.pro) return;
        li.dataset.pro = "1";
        li.style.setProperty("--i", i);
        li.classList.add("pro-in");
      }),
    ).observe(hist, { childList: true });
  }
})();
