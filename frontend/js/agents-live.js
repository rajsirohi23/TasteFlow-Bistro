"use strict";
/* Agent Command Center. Every light, particle, popup and timeline row is driven by a REAL event from the backend:
   GET /api/agents/stream (Server-Sent Events, owner token) carries run_start, step_start, step_end, run_end and system events.
   Replays of recorded runs are labelled REPLAY. Nothing on this page is simulated. */
(() => {
  const $ = (id) => document.getElementById(id);
  const NS = "http://www.w3.org/2000/svg";
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const BASE = TasteFlowAPI.BASE;
  const SESSION_KEY = "tasteflow.agents.session";
  const CX = 500,
    CY = 320,
    RX = 385,
    RY = 232;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  const META = {
    supervisor: {
      short: "Orchestrator",
      color: "#34d399",
      icon: "M12 9.2a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6zM12 3v4M12 17v4M3 12h4M17 12h4",
      preset: "hello",
    },
    menu: {
      short: "Menu",
      color: "#34d399",
      icon: "M6 5h12M6 10h12M6 15h8M6 20h5",
      preset: "price of paneer tikka?",
    },
    order: {
      short: "Order",
      color: "#fbbf24",
      icon: "M6 8h12l-1 11H7L6 8zM9 8a3 3 0 0 1 6 0",
      preset: "add 2 cold coffee",
    },
    kitchen: {
      short: "Kitchen",
      color: "#fb923c",
      icon: "M12 3c1 3 4 4.5 4 8a4 4 0 0 1-8 0c0-1.5.7-2.5 1.5-3.5C10 9 11 6 12 3z",
      preset: "how busy is the kitchen?",
    },
    inventory: {
      short: "Inventory",
      color: "#a3e635",
      icon: "M4 8l8-4 8 4v8l-8 4-8-4V8zM4 8l8 4 8-4M12 12v8",
      preset: "inventory check",
    },
    intelligence: {
      short: "Intelligence",
      color: "#7cb9ff",
      icon: "M5 19V9M10 19V5M15 19v-7M20 19V8",
      preset: "how are we doing today",
    },
    feedback: {
      short: "Feedback",
      color: "#c4b5fd",
      icon: "M12 4l2.4 5 5.4.7-4 3.7 1 5.4L12 16l-4.8 2.8 1-5.4-4-3.7 5.4-.7z",
      preset: "show recent feedback",
    },
    tracking: {
      short: "Tracking",
      color: "#5eead4",
      icon: "M12 7v5l3 2M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z",
      preset: "how long will my order take?",
    },
    system: { short: "System", color: "#94a3b8", icon: "M5 12h14M12 5v14" },
  };
  const RING = [
    "menu",
    "order",
    "kitchen",
    "inventory",
    "intelligence",
    "feedback",
    "tracking",
  ];
  const FALLBACK = {
    supervisor: [
      "Supervisor Agent",
      "Understands intent, routes, keeps shared state",
    ],
    menu: [
      "Smart Menu & Nutrition Agent",
      "Searches the real menu, explains matches, suggests add-ons",
    ],
    order: [
      "Intelligent Order Agent",
      "Builds the cart, asks for confirmation, saves the order via the backend",
    ],
    kitchen: [
      "Kitchen Coordination Agent",
      "Estimates kitchen workload and ready time",
    ],
    intelligence: [
      "Restaurant Intelligence Agent",
      "Logs unmet demand and produces data-backed insights (staff only)",
    ],
    tracking: [
      "Order Tracking Agent",
      "Answers 'how many minutes left?' from real timestamps and the promised ETA",
    ],
    feedback: [
      "Feedback & Service Recovery Agent",
      "Collects ratings, finds complaint topics, flags low scores for follow-up",
    ],
    inventory: [
      "Inventory Agent",
      "Watches tracked stock, hides sold-out dishes, warns when running low (staff only)",
    ],
  };

  const st = {};
  Object.keys(META).forEach((id) => {
    st[id] = {
      id,
      inflight: 0,
      current: null,
      lastInput: null,
      lastOutput: null,
      lastAction: null,
      lastAt: null,
      lastMs: null,
      steps: 0,
      partners: {},
      engine: null,
    };
  });
  const usedSet = new Set(); // agents that worked on the CURRENT message stay softly lit, so the whole team is visible at once
  let registry = {},
    history = [],
    runsInFlight = 0,
    lastRunStartAt = 0,
    ctrl = null,
    backoff = 1000,
    destroyed = false;
  const runs = new Map(),
    pos = {},
    paths = {},
    nodes = {},
    bubbles = {},
    timers = new Set();
  let svg, core, particlesG;

  // ------------------------------------------------------------ small helpers
  const short = (s, n) => {
    s = String(s == null ? "" : s);
    return s.length > n ? s.slice(0, n - 1) + "…" : s;
  };
  const fmtVal = (v) =>
    Array.isArray(v)
      ? v.slice(0, 4).join(", ") + (v.length > 4 ? "…" : "")
      : v && typeof v === "object"
        ? short(JSON.stringify(v), 60)
        : String(v);
  const kv = (o, n = 3) =>
    Object.entries(o || {})
      .filter(
        ([, v]) => v !== null && v !== "" && !(Array.isArray(v) && !v.length),
      )
      .slice(0, n)
      .map(([k, v]) => `${k.replace(/_/g, " ")}: ${fmtVal(v)}`)
      .join(" · ");
  const label = (id) =>
    (registry[id] && registry[id].label) ||
    (FALLBACK[id] && FALLBACK[id][0]) ||
    (META[id] && META[id].short) ||
    id;
  const role = (id) =>
    (registry[id] && registry[id].role) ||
    (FALLBACK[id] && FALLBACK[id][1]) ||
    "";
  const later = (fn, ms) => {
    const t = setTimeout(() => {
      timers.delete(t);
      fn();
    }, ms);
    timers.add(t);
    return t;
  };
  function fmtTime(iso) {
    const d = iso ? new Date(iso) : new Date(),
      p = (n, l = 2) => String(n).padStart(l, "0");
    return `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}.${p(d.getMilliseconds(), 3)}`;
  }
  function node(tag, attrs, parent, text) {
    const n = document.createElementNS(NS, tag);
    Object.entries(attrs || {}).forEach(([k, v]) => n.setAttribute(k, v));
    if (text !== undefined) n.textContent = text;
    if (parent) parent.appendChild(n);
    return n;
  }
  function icon(id) {
    const s = node("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" });
    node("path", { d: META[id].icon }, s);
    return s;
  }

  // ------------------------------------------------------------ what an action means, in plain words (using the real data)
  const DOING = {
    understand_message: "Understanding the request",
    search_menu: "Searching the live menu",
    relax_search: "Relaxing filters to find a match",
    suggest_addon: "Looking for a helpful add-on",
    market_basket_lookup: "Checking what guests usually order together",
    answer_menu_question: "Answering a question from the menu data",
    lookup_matching_dishes: "Listing matching dishes",
    log_unmet_demand: "Recording a request the menu could not meet",
    add_to_cart: "Updating the cart",
    remove_from_cart: "Removing from the cart",
    set_quantity: "Changing a quantity",
    set_order_type: "Setting dine-in or takeaway",
    add_note: "Saving a note for the kitchen",
    place_order: "Saving the order",
    cancel_order: "Cancelling the order",
    check_workload: "Checking kitchen workload",
    estimate_ready_time: "Estimating the ready time",
    queue_order: "Sending the order to the kitchen",
    lookup_order: "Looking up the order",
    lookup_tracking: "Checking order progress",
    save_feedback: "Saving the guest's rating",
    summarise_feedback: "Summarising guest feedback",
    check_stock_levels: "Checking stock levels",
    answer_business_question: "Answering a business question",
    build_insights: "Building insights from real data",
    prepare_menu_change: "Preparing a menu change",
    apply_menu_change: "Applying a confirmed menu change",
    unrecognised_message: "Could not recognise the request",
  };
  const doing = (a) =>
    DOING[a] ||
    (a.startsWith("owner_")
      ? "Running owner tool: " + a.slice(6).replace(/_/g, " ")
      : a.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()));
  function detailIn(a, i) {
    return a === "understand_message" && i
      ? `Reading “${short(i.message, 90)}”`
      : kv(i) || "Working on the request";
  }
  function detailOut(a, o, i) {
    if (!o) return kv(i);
    if (o.error)
      return `Failed (${o.error}). The request was handled safely and nothing was changed.`;
    if (a === "understand_message")
      return `Engine: ${o.engine}. Understood as: ${(o.intents || []).join(", ") || "?"}.`;
    if (o.matches)
      return o.matches.length
        ? `Found ${fmtVal(o.matches)}`
        : "No dish matched";
    if (a === "place_order" && o.order_id)
      return `Order #${o.order_id} saved. Total ₹${o.total}. Tracking code ${o.tracking_code}.`;
    if (a === "estimate_ready_time")
      return `About ${o.estimated_ready_minutes} min (kitchen is ${o.level}).`;
    if (a === "check_workload")
      return `Kitchen is ${o.level}; about ${o.wait_min} min before a new order starts.`;
    if (a === "queue_order")
      return `Ticket created. About ${o.estimated_wait_minutes} min in the queue.`;
    return kv(o) || kv(i) || "Done";
  }

  // ------------------------------------------------------------ the network (SVG)
  function buildNet() {
    svg = $("net");
    const defs = node("defs", {}, svg);
    const rg = node("radialGradient", { id: "agGlow" }, defs);
    node(
      "stop",
      { offset: "0", "stop-color": "#10b981", "stop-opacity": ".22" },
      rg,
    );
    node(
      "stop",
      { offset: "1", "stop-color": "#10b981", "stop-opacity": "0" },
      rg,
    );
    const pat = node(
      "pattern",
      {
        id: "agDots",
        width: "26",
        height: "26",
        patternUnits: "userSpaceOnUse",
      },
      defs,
    );
    node(
      "circle",
      { cx: "1.5", cy: "1.5", r: "1", fill: "rgba(255,255,255,.12)" },
      pat,
    );
    node(
      "rect",
      { width: "1000", height: "640", fill: "url(#agDots)", opacity: ".55" },
      svg,
    );
    node("circle", { cx: CX, cy: CY, r: "300", fill: "url(#agGlow)" }, svg);
    const edges = node("g", {}, svg),
      nodesG = node("g", {}, svg),
      bubblesG = node("g", {}, svg);
    particlesG = node("g", {}, svg);
    RING.forEach((id, i) => {
      const a = -Math.PI / 2 + (i * 2 * Math.PI) / RING.length,
        x = CX + RX * Math.cos(a),
        y = CY + RY * Math.sin(a);
      pos[id] = { x, y };
      const dx = x - CX,
        dy = y - CY,
        len = Math.hypot(dx, dy),
        bend = (i % 2 ? 1 : -1) * 38;
      const qx = (CX + x) / 2 + (-dy / len) * bend,
        qy = (CY + y) / 2 + (dx / len) * bend;
      const edge = node(
        "path",
        { class: "ag-edge", d: `M${CX},${CY} Q${qx},${qy} ${x},${y}` },
        edges,
      );
      edge.style.setProperty("--c", META[id].color);
      paths[id] = {
        d: `M${CX},${CY} Q${qx},${qy} ${x},${y}`,
        rd: `M${x},${y} Q${qx},${qy} ${CX},${CY}`,
        edge,
      };
    });
    core = node(
      "g",
      {
        class: "ag-core",
        tabindex: "0",
        role: "button",
        "aria-label": "Orchestrator: open details",
        style: "cursor:pointer;outline:none",
      },
      nodesG,
    );
    node("circle", { class: "ring", cx: CX, cy: CY, r: "100" }, core);
    node("circle", { class: "ring dash", cx: CX, cy: CY, r: "84" }, core);
    node("circle", { class: "body", cx: CX, cy: CY, r: "62" }, core);
    node("text", { class: "label", x: CX, y: CY - 8 }, core, "ORCHESTRATOR");
    const engine = node(
      "text",
      { class: "engine", x: CX, y: CY + 12 },
      core,
      "engine: waiting",
    );
    node("text", { class: "state", x: CX, y: CY + 30 }, core, "IDLE").id =
      "core-state";
    engine.id = "core-engine";
    core.addEventListener("click", () => openDrawer("supervisor"));
    core.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openDrawer("supervisor");
      }
    });
    RING.forEach((id) => {
      const { x, y } = pos[id],
        m = META[id];
      const g = node(
        "g",
        {
          class: "ag-node",
          tabindex: "0",
          role: "button",
          "aria-label": `${label(id)}: open details`,
          transform: `translate(${x},${y})`,
        },
        nodesG,
      );
      g.style.setProperty("--c", m.color);
      g.dataset.agent = id;
      node("circle", { class: "halo", r: "44" }, g);
      node("circle", { class: "body", r: "40" }, g);
      const ig = node("g", { transform: "translate(-16,-16) scale(1.33)" }, g);
      node("path", { class: "icon", d: m.icon }, ig);
      node("text", { class: "name", y: "66" }, g, m.short);
      node("text", { class: "sub", y: "81" }, g, "IDLE").id = `sub-${id}`;
      g.addEventListener("click", () => openDrawer(id));
      g.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          openDrawer(id);
        }
      });
      nodes[id] = g;
      const b = node("g", { class: "ag-bubble" }, bubblesG);
      b.style.setProperty("--c", m.color);
      const r = node("rect", { rx: "9", height: "24" }, b),
        t = node("text", { y: "16", x: "10" }, b);
      bubbles[id] = { g: b, rect: r, text: t, y: y < CY ? y + 94 : y - 112, x };
    });
  }
  const setBubble = (id, text) => {
    const b = bubbles[id];
    if (!b) return;
    if (!text) {
      b.g.classList.remove("on");
      return;
    }
    b.text.textContent = short(text, 34);
    const w = Math.max(80, b.text.textContent.length * 6.3 + 20);
    b.rect.setAttribute("width", w);
    b.rect.setAttribute("x", 0);
    b.g.setAttribute(
      "transform",
      `translate(${Math.min(Math.max(b.x - w / 2, 6), 994 - w)},${b.y})`,
    );
    b.text.setAttribute("x", 10);
    b.g.classList.add("on");
  };
  function particles(id, reverse) {
    if (reduce || !paths[id]) return;
    const now =
      typeof svg.getCurrentTime === "function" ? svg.getCurrentTime() : 0;
    for (let i = 0; i < 3; i++) {
      const c = node(
        "circle",
        { class: "ag-particle", r: "3.6", cx: "0", cy: "0", opacity: "0" },
        particlesG,
      );
      c.style.setProperty("--c", META[id].color);
      node(
        "animateMotion",
        {
          dur: ".85s",
          begin: String(now + i * 0.16),
          path: reverse ? paths[id].rd : paths[id].d,
          fill: "freeze",
          calcMode: "spline",
          keyTimes: "0;1",
          keySplines: ".4 0 .2 1",
        },
        c,
      );
      later(() => c.setAttribute("opacity", "1"), i * 160 + 20);
      later(() => c.remove(), 1800);
    }
  }
  function refresh() {
    const active = RING.filter((id) => st[id].inflight > 0),
      any = active.length > 0;
    RING.forEach((id) => {
      const on = st[id].inflight > 0,
        used = usedSet.has(id);
      nodes[id].classList.toggle("active", on);
      nodes[id].classList.toggle("dim", any && !on);
      nodes[id].classList.toggle("used", used && !on);
      paths[id].edge.classList.toggle("on", on);
      paths[id].edge.classList.toggle("used", used && !on);
      $(`sub-${id}`).textContent = on
        ? "WORKING"
        : st[id].steps
          ? `${st[id].steps} STEPS`
          : "IDLE";
    });
    const coreOn = st.supervisor.inflight > 0 || runsInFlight > 0;
    core.classList.toggle("active", coreOn);
    $("core-state").textContent =
      st.supervisor.inflight > 0
        ? "UNDERSTANDING"
        : runsInFlight > 0
          ? "ROUTING"
          : "IDLE";
    $("st-active").textContent =
      active.length + (st.supervisor.inflight > 0 ? 1 : 0);
  }
  function flash(id, cls) {
    const n = id === "supervisor" ? core : nodes[id];
    if (!n) return;
    n.classList.remove("done", "error");
    void n.getBoundingClientRect();
    n.classList.add(cls);
    later(() => n.classList.remove(cls), 1200);
  }

  // ------------------------------------------------------------ popup queue: one popup at a time, never stacked
  const dock = $("dock");
  let showing = null,
    popEl = null,
    hideTimer = 0,
    leaving = false;
  const queue = [];
  const idleEl = dock.querySelector(".ag-idle");
  function badgeQueue() {
    let q = dock.querySelector(".ag-queue");
    if (!queue.length) {
      if (q) q.remove();
      return;
    }
    if (!q) {
      q = document.createElement("div");
      q.className = "ag-queue";
      dock.appendChild(q);
    }
    q.textContent = `+${queue.length} queued`;
  }
  function enqueue(item) {
    queue.push(item);
    pump();
    badgeQueue();
  }
  function pump() {
    if (showing || leaving || !queue.length) return;
    showing = queue.shift();
    showing.shownAt = Date.now();
    buildPop();
    if (showing.status !== "processing") schedule();
    badgeQueue();
  }
  function buildPop() {
    const it = showing,
      m = META[it.agent] || META.system;
    if (idleEl) idleEl.hidden = true;
    popEl = document.createElement("div");
    popEl.className = "ag-pop";
    popEl.style.setProperty("--c", m.color);
    const top = document.createElement("div");
    top.className = "top";
    const ico = document.createElement("div");
    ico.className = "ico";
    ico.appendChild(icon(META[it.agent] ? it.agent : "system"));
    const who = document.createElement("div");
    const kick = document.createElement("div");
    kick.className = "kick";
    kick.textContent =
      it.agent === "system"
        ? "SYSTEM EVENT"
        : it.agent === "supervisor"
          ? "ORCHESTRATOR ACTIVE"
          : "AGENT ACTIVATED";
    const name = document.createElement("div");
    name.className = "who";
    name.textContent =
      it.agent === "system" ? "TasteFlow backend" : label(it.agent);
    who.append(kick, name);
    const x = document.createElement("button");
    x.type = "button";
    x.className = "x";
    x.setAttribute("aria-label", "Dismiss");
    x.textContent = "×";
    x.addEventListener("click", hideNow);
    top.append(ico, who, x);
    const d = document.createElement("p");
    d.className = "doing";
    const det = document.createElement("p");
    det.className = "detail";
    const meter = document.createElement("div");
    meter.className = "meter";
    meter.appendChild(document.createElement("i"));
    const foot = document.createElement("div");
    foot.className = "foot";
    const badge = document.createElement("span");
    badge.className = "badge";
    const ts = document.createElement("span");
    ts.className = "ts";
    const dur = document.createElement("span");
    dur.className = "dur";
    foot.append(badge, ts, dur);
    if (it.replay) {
      const rp = document.createElement("span");
      rp.className = "badge replay";
      rp.textContent = "Replay";
      foot.append(rp);
    }
    popEl.append(top, d, det, meter, foot);
    dock.prepend(popEl);
    paintPop();
    clearTimeout(showing.safety);
    showing.safety = setTimeout(hideNow, 90000);
  }
  function paintPop() {
    if (!popEl || !showing) return;
    const it = showing;
    popEl.dataset.status = it.status;
    popEl.querySelector(".doing").textContent = it.doing;
    popEl.querySelector(".detail").textContent = it.detail || "";
    const b = popEl.querySelector(".badge");
    b.className = `badge ${it.status}`;
    b.textContent =
      it.status === "processing"
        ? "Processing"
        : it.status === "done"
          ? "Completed"
          : "Failed";
    popEl.querySelector(".ts").textContent = fmtTime(it.ts);
    popEl.querySelector(".dur").textContent =
      it.ms != null ? `${it.ms} ms` : "";
  }
  function schedule() {
    clearTimeout(hideTimer);
    const min = queue.length > 3 ? 450 : queue.length ? 800 : 2400;
    hideTimer = setTimeout(
      hideNow,
      Math.max(min - (Date.now() - showing.shownAt), 450),
    );
  }
  function hideNow() {
    clearTimeout(hideTimer);
    if (!popEl) {
      showing = null;
      pump();
      return;
    }
    const el = popEl,
      it = showing;
    clearTimeout(it && it.safety);
    popEl = null;
    showing = null;
    leaving = true;
    el.classList.add("leaving");
    later(
      () => {
        el.remove();
        leaving = false;
        if (!showing && !queue.length && idleEl) idleEl.hidden = false;
        pump();
        badgeQueue();
      },
      reduce ? 0 : 280,
    );
  }
  function patchPop(key, patch) {
    if (showing && showing.key === key) {
      Object.assign(showing, patch);
      paintPop();
      if (showing.status !== "processing") schedule();
      return;
    }
    const q = queue.find((x) => x.key === key);
    if (q) Object.assign(q, patch);
  }

  // ------------------------------------------------------------ timeline
  function addTl(ts, who, text, cls, replay) {
    const ol = $("timeline"),
      li = document.createElement("li");
    li.className = cls || "";
    if (who)
      li.style.setProperty("--c", META[who] ? META[who].color : "#34d399");
    const t = document.createElement("time");
    t.textContent = fmtTime(ts);
    const d = document.createElement("div");
    d.className = "t";
    if (who) {
      const b = document.createElement("b");
      b.textContent =
        who === "supervisor"
          ? "Orchestrator"
          : META[who]
            ? META[who].short
            : who;
      d.append(b, document.createTextNode(" "));
    }
    d.append(document.createTextNode(text));
    if (replay) {
      const r = document.createElement("i");
      r.textContent = "  [replay]";
      d.append(r);
    }
    li.append(t, d);
    ol.prepend(li);
    while (ol.children.length > 120) ol.lastChild.remove();
    $("tl-count").textContent =
      `${ol.children.length} event${ol.children.length === 1 ? "" : "s"}`;
  }

  // ------------------------------------------------------------ events (live from the stream, or a labelled replay)
  function onRunStart(ev, replay) {
    if (runsInFlight === 0) usedSet.clear();
    runs.set(ev.run, { message: ev.message, agents: new Set() });
    runsInFlight++;
    addTl(
      ev.ts,
      "supervisor",
      `received a request${ev.role === "owner" ? " (owner)" : ""}: “${short(ev.message, 80)}”`,
      "",
      replay,
    );
    refresh();
  }
  function onStepStart(ev, replay) {
    const id = ev.agent,
      s = st[id];
    if (!s) return;
    s.inflight++;
    s.current = doing(ev.action);
    s.lastInput = ev.input;
    s.lastAction = ev.action;
    const run = runs.get(ev.run);
    if (run) {
      run.agents.forEach((o) => {
        if (o !== id) {
          s.partners[o] = (s.partners[o] || 0) + 1;
          st[o].partners[id] = (st[o].partners[id] || 0) + 1;
        }
      });
      run.agents.add(id);
    }
    if (id !== "supervisor") {
      particles(id, false);
      setBubble(id, s.current + "…");
    }
    enqueue({
      key: `${ev.run}:${ev.seq}`,
      agent: id,
      status: "processing",
      doing: s.current,
      detail: detailIn(ev.action, ev.input),
      ts: ev.ts,
      replay,
    });
    addTl(ev.ts, id, `started: ${s.current}`, "", replay);
    refresh();
  }
  function onStepEnd(ev, replay) {
    const id = ev.agent,
      s = st[id];
    if (!s) return;
    s.inflight = Math.max(0, s.inflight - 1);
    s.lastOutput = ev.output;
    s.lastMs = ev.duration_ms;
    s.lastAt = ev.ts;
    s.steps++;
    s.lastAction = ev.action;
    s.current = s.inflight ? s.current : null;
    if (id === "supervisor" && ev.output && ev.output.engine) {
      s.engine = ev.output.engine;
      $("core-engine").textContent =
        `engine: ${ev.output.engine === "llm" ? "free AI" : "rules"}`;
    }
    if (id !== "supervisor") {
      particles(id, true);
      setBubble(id, null);
    }
    flash(id, ev.ok ? "done" : "error");
    if (id !== "supervisor") usedSet.add(id);
    const text = detailOut(ev.action, ev.output, s.lastInput);
    patchPop(`${ev.run}:${ev.seq}`, {
      status: ev.ok ? "done" : "error",
      ms: ev.duration_ms,
      detail: text,
    });
    addTl(
      ev.ts,
      id,
      `${ev.ok ? "finished" : "FAILED"} in ${ev.duration_ms} ms: ${text}`,
      ev.ok ? "" : "bad",
      replay,
    );
    refresh();
  }
  function onRunEnd(ev, replay) {
    runsInFlight = Math.max(0, runsInFlight - 1);
    flash("supervisor", ev.status === "ok" ? "done" : "error");
    runs.delete(ev.run);
    addTl(
      ev.ts,
      "supervisor",
      `workflow ${ev.status === "ok" ? "completed" : "ended with an error"}: ${ev.intent || "unknown"}, ${ev.steps} steps, ${ev.duration_ms} ms`,
      ev.status === "ok" ? "" : "bad",
      replay,
    );
    refresh();
    if (!replay) later(loadHistory, 500);
    later(() => {
      if (runsInFlight === 0) {
        usedSet.clear();
        refresh();
      }
    }, 4500); // the team fades out a few seconds after the workflow ends
  }
  function onSystem(ev, replay) {
    let text = "";
    if (ev.kind === "order_created")
      text = `Order #${ev.order_id} saved (${ev.source}, ₹${ev.total}${ev.order_type === "dine_in" ? ", dine-in" : ""}). It is now on the kitchen board, ready in about ${ev.eta_minutes} min.`;
    else if (ev.kind === "order_status")
      text = `Order #${ev.order_id} is now ${ev.status}.`;
    else if (ev.kind === "feedback")
      text = `A ${ev.rating}-star rating came in for order #${ev.order_id} (${ev.sentiment}).`;
    else return;
    addTl(ev.ts, null, text, "sys", replay);
    enqueue({
      key: `sys:${ev.id}`,
      agent: "system",
      status: "done",
      doing: text.split(".")[0],
      detail: ev.kind === "order_created" ? "Kitchen ticket created." : "",
      ts: ev.ts,
      replay,
    });
  }
  // Presentation pacer. Events are REAL and keep their real timestamps; this only spaces out what the eye sees.
  // A step that finishes in 3 ms would otherwise light up and switch off inside one frame. Order is always preserved.
  const pending = [];
  let draining = false;
  const holds = new Map();
  function push(ev) {
    if (ev.type === "run_start") lastRunStartAt = Date.now();
    pending.push(ev);
    drain();
  }
  async function drain() {
    if (draining) return;
    draining = true;
    while (pending.length) {
      const ev = pending.shift(),
        fast = pending.length > 12; // a big backlog catches up quickly
      if (ev.type === "step_end") {
        const wait = (holds.get(ev.run + ":" + ev.seq) || 0) - Date.now();
        if (wait > 0) await sleep(wait);
        holds.delete(ev.run + ":" + ev.seq);
      }
      handle(ev, false);
      if (ev.type === "step_start")
        holds.set(
          ev.run + ":" + ev.seq,
          Date.now() + (fast ? 250 : reduce ? 150 : 700),
        );
      if (ev.type === "step_end") {
        const gap = fast ? 80 : reduce ? 0 : 260;
        if (gap) await sleep(gap);
      }
    }
    draining = false;
  }
  function handle(ev, replay) {
    if (ev.type === "run_start") onRunStart(ev, replay);
    else if (ev.type === "step_start") onStepStart(ev, replay);
    else if (ev.type === "step_end") onStepEnd(ev, replay);
    else if (ev.type === "run_end") onRunEnd(ev, replay);
    else if (ev.type === "system") onSystem(ev, replay);
  }

  // ------------------------------------------------------------ the live stream (fetch + reader, so the Authorization header works)
  function setLive(state, text) {
    const p = $("st-live");
    p.dataset.state = state;
    p.querySelector("b").textContent = text;
  }
  async function connect() {
    if (destroyed) return;
    setLive("connecting", "Connecting");
    ctrl = new AbortController();
    try {
      const res = await fetch(`${BASE}/api/agents/stream`, {
        headers: {
          Authorization: `Bearer ${TasteFlowAPI.tokenFor("owner")}`,
          Accept: "text/event-stream",
        },
        signal: ctrl.signal,
      });
      if (res.status === 401 || res.status === 403) {
        TasteFlowAPI.redirectToLogin("owner");
        return;
      }
      if (!res.ok || !res.body) throw new Error("stream " + res.status);
      setLive("live", "Live");
      backoff = 1000;
      const reader = res.body.getReader(),
        dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const frame = buf.slice(0, i);
          buf = buf.slice(i + 2);
          frame.split("\n").forEach((line) => {
            if (line.startsWith("data: ")) {
              try {
                push(JSON.parse(line.slice(6)));
              } catch {
                /* ignore a malformed frame */
              }
            }
          });
        }
      }
    } catch (e) {
      if (e.name === "AbortError" || destroyed) return;
    }
    if (destroyed) return;
    setLive("reconnecting", "Reconnecting");
    later(connect, backoff);
    backoff = Math.min(backoff * 1.7, 10000);
  }

  // ------------------------------------------------------------ recorded runs: list, counters, replay
  async function loadHistory() {
    try {
      history = await TasteFlowAPI.request(
        "/api/agents/runs?limit=100",
        {},
        "owner",
      );
      const ms = history.map((r) => r.duration_ms).filter((n) => n != null);
      $("st-runs").textContent = history.length;
      $("st-avg").textContent = ms.length
        ? Math.round(ms.reduce((a, b) => a + b, 0) / ms.length) + " ms"
        : "-";
      [...history].reverse().forEach((r) =>
        r.steps.forEach((s) => {
          const a = st[s.agent];
          if (a && !a.lastAt) {
            a.lastInput = s.input;
            a.lastOutput = s.output;
            a.lastAction = s.action;
            a.lastMs = s.duration_ms;
            a.lastAtRecorded = r.created_at;
          }
        }),
      );
      const ul = $("history");
      ul.replaceChildren();
      if (!history.length) {
        const li = document.createElement("li");
        li.textContent = "No recorded runs yet. Send a request above.";
        ul.append(li);
      }
      history.slice(0, 10).forEach((r) => {
        const li = document.createElement("li"),
          left = document.createElement("div");
        left.textContent = `“${short(r.message, 54)}”`;
        const sm = document.createElement("small");
        sm.textContent = `${r.intent || "unknown"} · ${r.steps.length} steps · ${r.duration_ms} ms · ${fmtTime(r.created_at).slice(0, 8)}`;
        left.append(sm);
        const b = document.createElement("button");
        b.type = "button";
        b.className = "ghost small";
        b.textContent = "Replay";
        b.addEventListener("click", () => replay(r));
        li.append(left, b);
        ul.append(li);
      });
    } catch (e) {
      if (e.status === 401) return;
    }
  }
  async function replay(r) {
    const key = "replay-" + Date.now(),
      t = () => new Date().toISOString();
    handle(
      {
        type: "run_start",
        run: key,
        message: r.message,
        role: "owner",
        ts: t(),
      },
      true,
    );
    for (const s of r.steps) {
      handle(
        {
          type: "step_start",
          run: key,
          seq: s.seq,
          agent: s.agent,
          action: s.action,
          input: s.input,
          ts: t(),
        },
        true,
      );
      await sleep(Math.min(Math.max(s.duration_ms, 380), 900));
      handle(
        {
          type: "step_end",
          run: key,
          seq: s.seq,
          agent: s.agent,
          action: s.action,
          ok: s.ok,
          output: s.output,
          duration_ms: s.duration_ms,
          ts: t(),
        },
        true,
      );
      await sleep(260);
    }
    handle(
      {
        type: "run_end",
        run: key,
        intent: r.intent,
        status: r.status || "ok",
        duration_ms: r.duration_ms,
        steps: r.steps.length,
        ts: t(),
      },
      true,
    );
  }

  // ------------------------------------------------------------ run a REAL request
  async function runRequest(text) {
    text = text.trim();
    if (!text) return;
    const started = Date.now(),
      out = $("run-reply");
    out.textContent = "Sending a real request…";
    try {
      const r = await TasteFlowAPI.request(
        "/api/chat",
        {
          method: "POST",
          body: JSON.stringify({
            session_id: sessionStorage.getItem(SESSION_KEY),
            message: text,
          }),
        },
        "owner",
      );
      sessionStorage.setItem(SESSION_KEY, r.session_id);
      out.textContent = `Reply: ${r.reply}`;
      await sleep(700);
      if (lastRunStartAt < started) {
        // the stream did not deliver it: replay from the response, and say so
        out.textContent +=
          "  (The live stream is unavailable, so this is a replay of the response trace.)";
        replay({
          message: text,
          steps: r.trace.steps,
          intent: r.intent,
          duration_ms: r.trace.duration_ms,
          status: "ok",
        });
      }
    } catch (e) {
      out.textContent = e.message;
    }
  }

  // ------------------------------------------------------------ agent control panel
  const drawer = $("drawer"),
    dIn = $("drawer-in"),
    scrim = $("scrim");
  let opener = null;
  function sec(title, child) {
    const s = document.createElement("div");
    s.className = "dr-sec";
    const h = document.createElement("h3");
    h.textContent = title;
    s.append(h, child);
    return s;
  }
  const pre = (v) => {
    const p = document.createElement("pre");
    p.textContent = v ? JSON.stringify(v, null, 1) : "Nothing yet";
    return p;
  };
  const para = (t) => {
    const p = document.createElement("p");
    p.textContent = t;
    return p;
  };
  function openDrawer(id) {
    const s = st[id],
      m = META[id];
    opener = document.activeElement;
    dIn.replaceChildren();
    dIn.style.setProperty("--c", m.color);
    const head = document.createElement("div");
    head.className = "dr-head";
    const ico = document.createElement("div");
    ico.className = "ico";
    ico.appendChild(icon(id));
    const nm = document.createElement("div");
    const h2 = document.createElement("h2");
    h2.id = "dr-name";
    h2.textContent = label(id);
    const bd = document.createElement("span");
    bd.className = `badge ${s.inflight ? "processing" : "done"}`;
    bd.textContent = s.inflight ? "Working now" : "Idle";
    nm.append(h2, bd);
    const cl = document.createElement("button");
    cl.type = "button";
    cl.className = "dr-close";
    cl.setAttribute("aria-label", "Close");
    cl.textContent = "×";
    cl.addEventListener("click", closeDrawer);
    head.append(ico, nm, cl);
    dIn.append(head);
    dIn.append(sec("Purpose", para(role(id))));
    const tools = (registry[id] && registry[id].tools) || [];
    if (tools.length) {
      const ul = document.createElement("ul");
      tools.forEach((t) => {
        const li = document.createElement("li");
        li.textContent = doing(t);
        ul.append(li);
      });
      dIn.append(sec("Responsibilities (its tools)", ul));
    }
    dIn.append(
      sec("Current task", para(s.current || "Idle. Waiting for a request.")),
    );
    dIn.append(sec("Last input received", pre(s.lastInput)));
    dIn.append(
      sec(
        "Last processing step",
        para(s.lastAction ? doing(s.lastAction) : "No activity recorded yet."),
      ),
    );
    dIn.append(sec("Last output", pre(s.lastOutput)));
    const when = s.lastAt
      ? `${fmtTime(s.lastAt)} (live), ${s.lastMs} ms`
      : s.lastAtRecorded
        ? `${fmtTime(s.lastAtRecorded)} (from the recorded history), ${s.lastMs} ms`
        : "Not run yet";
    dIn.append(sec("Last execution", para(when)));
    if (id === "supervisor" && s.engine)
      dIn.append(
        sec(
          "Understanding engine",
          para(
            s.engine === "llm"
              ? "Free AI (language model)"
              : "Built-in rule engine",
          ),
        ),
      );
    const rel = Object.entries(s.partners)
      .sort((a, b) => b[1] - a[1])
      .map(([k]) => k);
    const chips = document.createElement("div");
    chips.className = "dr-chips";
    if (!rel.length) chips.textContent = "No collaboration seen yet.";
    rel.forEach((k) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = META[k].short;
      b.style.setProperty("--c", META[k].color);
      b.addEventListener("click", () => openDrawer(k));
      chips.append(b);
    });
    dIn.append(sec("Works with", chips));
    const act = document.createElement("div");
    act.className = "dr-act";
    if (m.preset) {
      const go = document.createElement("button");
      go.type = "button";
      go.className = "go";
      go.textContent = `Run a real example: “${short(m.preset, 28)}”`;
      go.addEventListener("click", () => {
        closeDrawer();
        runRequest(m.preset);
      });
      act.append(go);
    }
    const last = history.find((r) => r.steps.some((x) => x.agent === id));
    if (last) {
      const rp = document.createElement("button");
      rp.type = "button";
      rp.textContent = "Replay last run that used it";
      rp.addEventListener("click", () => {
        closeDrawer();
        replay(last);
      });
      act.append(rp);
    }
    dIn.append(sec("Available actions", act));
    drawer.classList.add("open");
    drawer.setAttribute("aria-hidden", "false");
    scrim.hidden = false;
    setTimeout(() => dIn.focus(), 60);
  }
  function closeDrawer() {
    drawer.classList.remove("open");
    drawer.setAttribute("aria-hidden", "true");
    scrim.hidden = true;
    if (opener && opener.focus) opener.focus();
  }

  // ------------------------------------------------------------ boot
  async function init() {
    buildNet();
    const pres = $("presets");
    Object.entries(META).forEach(([id, m]) => {
      if (!m.preset) return;
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = m.preset;
      b.style.setProperty("--c", m.color);
      b.title = `Exercises: ${label(id)}`;
      b.addEventListener("click", () => runRequest(m.preset));
      pres.append(b);
    });
    document
      .querySelectorAll("#multi button[data-say]")
      .forEach((b) =>
        b.addEventListener("click", () => runRequest(b.dataset.say)),
      );
    $("run").addEventListener("submit", (e) => {
      e.preventDefault();
      const v = $("run-text").value;
      $("run-text").value = "";
      runRequest(v);
    });
    $("reload").addEventListener("click", loadHistory);
    scrim.addEventListener("click", closeDrawer);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (drawer.classList.contains("open")) closeDrawer();
        else if (popEl) hideNow();
      }
    });
    if ("IntersectionObserver" in window)
      new IntersectionObserver((es) =>
        $("stage").classList.toggle("is-off", !es[0].isIntersecting),
      ).observe($("stage"));
    try {
      const r = await TasteFlowAPI.request("/api/agents/registry");
      r.agents.forEach((a) => {
        registry[a.id] = a;
      });
      $("st-agents").textContent = r.agents.length;
    } catch {
      /* fallback labels are used */
    }
    refresh();
    await loadHistory();
    connect();
  }
  window.addEventListener("pagehide", () => {
    destroyed = true;
    if (ctrl) ctrl.abort();
    timers.forEach(clearTimeout);
  });
  window.TFAgents = { st, handle };
  init();
})();
