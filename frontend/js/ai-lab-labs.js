"use strict";
/* AI Lab tools: tabs, Stress test, X-ray and Teach. Everything shown comes from the real engine through
   /api/owner/ai-lab/*; nothing is estimated or mocked on the page. */
(() => {
  const L = () => window.TFLab;
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const api = (p, o) => L().api(p, o);
  const say = (t) => L().say(t);
  const AG = { menu: ["Menu", "#34d399"], order: ["Order", "#fbbf24"], kitchen: ["Kitchen", "#fb923c"], inventory: ["Inventory", "#a3e635"], intelligence: ["Intelligence", "#7cb9ff"], feedback: ["Feedback", "#c4b5fd"], tracking: ["Tracking", "#5eead4"] };
  const KIND_COLOR = { "typo fixed": "#f2b35e", "Hinglish to English": "#7cb9ff", "Hindi to English": "#b9a7ff", ignored: "#74847b", rewritten: "#f472b6", added: "#34d399" };
  let lastStress = null, seed = 7, options = null;

  // ------------------------------------------------------------------ tabs
  const tabs = [...document.querySelectorAll(".tabs [data-tab]")];
  function showTab(name) {
    if (!document.getElementById("tab-" + name)) name = "overview";
    tabs.forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === name)));
    document.querySelectorAll(".tab").forEach((p) => { p.hidden = p.id !== "tab-" + name; });
    if (location.hash !== "#" + name) history.replaceState(null, "", "#" + name);
    if (name === "teach") loadTeach();
    window.scrollTo({ top: 0 });
  }
  tabs.forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
  window.addEventListener("hashchange", () => showTab(location.hash.slice(1)));

  // ------------------------------------------------------------------ STRESS TEST
  function gauge(pct) {
    const ring = $("st-ring"); ring.style.strokeDasharray = `${pct} 100`;
    ring.style.stroke = pct >= 90 ? "#3ecf8e" : pct >= 75 ? "#ffc857" : "#ff6b6b";
    $("st-pct").textContent = `${Math.round(pct)}%`;
  }
  function renderStress(r) {
    lastStress = r; $("st-out").hidden = false; gauge(r.resilience_pct);
    $("st-seed-l").textContent = `seed ${r.seed}`;
    $("st-head").textContent = `${r.passed} of ${r.tests} messy sentences still understood`;
    $("st-sub").textContent = `From ${r.sentences} sentences the assistant gets right today, each made messy in ${r.perturbations.length} ways.`;
    const w = r.perturbations[0];
    $("st-weak").textContent = `Weakest spot: ${w.name} (${w.pct}% survive). Fixing this one would help guests the most.`;
    const box = $("st-bars"); box.replaceChildren();
    r.perturbations.forEach((p) => {
      const row = el("div", "st-row"), head = el("button", "st-head"); head.type = "button"; head.setAttribute("aria-expanded", "false");
      head.append(el("span", "st-name", p.name), el("span", "st-desc", p.desc));
      const bar = el("div", "track"), fill = el("i"); fill.style.cssText = `width:${p.pct}%;background:${L().color(p.pct)}`; bar.append(fill);
      head.append(bar, el("b", "", `${p.passed}/${p.total} · ${p.pct}%`));
      const ex = el("div", "st-ex"); ex.hidden = true;
      if (!p.examples.length) ex.append(el("p", "muted", "Nothing broke. 🎉"));
      p.examples.forEach((e) => {
        const d = el("div", "fail"), a = el("div", "row"), left = el("div");
        left.append(el("span", "", "original: "), el("b", "", `“${e.orig}”`), el("br"), el("span", "", "messy: "), el("b", "", `“${e.noisy}”`), el("br"), el("span", "", `should be ${e.expected}, but it did: ${e.got}`));
        const x = el("button", "x", "X-ray it"); x.type = "button"; x.addEventListener("click", () => openXray(e.noisy));
        a.append(left, x); d.append(a); ex.append(d);
      });
      head.addEventListener("click", () => { ex.hidden = !ex.hidden; head.setAttribute("aria-expanded", String(!ex.hidden)); });
      row.append(head, ex); box.append(row);
    });
    const cb = $("st-conf"); cb.replaceChildren();
    if (!r.confusions.length) cb.append(el("p", "muted", "No mix-ups. 🎉"));
    r.confusions.forEach((c) => {
      const d = el("div", "fail"), a = el("div", "row"), left = el("div");
      left.append(el("b", "", `${c.expected}`), el("span", "", "  →  read as  "), el("b", "", c.got), el("span", "", `   ×${c.count}`), el("br"), el("span", "", `e.g. “${c.noisy}”`));
      const x = el("button", "x", "X-ray it"); x.type = "button"; x.addEventListener("click", () => openXray(c.noisy));
      a.append(left, x); d.append(a); cb.append(d);
    });
  }
  async function runStress() {
    const b = $("st-run"); b.disabled = true; say("Measuring… breaking hundreds of sentences, a few seconds.");
    try { renderStress(await api("/api/owner/ai-lab/stress", { method: "POST", body: JSON.stringify({ seed }) })); say(""); L().reload(); }
    catch (e) { say(e.message); } finally { b.disabled = false; }
  }
  $("st-run").addEventListener("click", runStress);
  $("st-seed").addEventListener("click", () => { seed = Math.floor(Math.random() * 100000); runStress(); });

  // ------------------------------------------------------------------ X-RAY
  const EXAMPLES = ["bhai panner tikka kitne ka hai aur ek cofee add karo", "price of paneer tikka and add 2 cold coffee and how busy is the kitchen", "kuch teekha aur sasta dikhao", "PLEASE SHOW ME VEG STUFF!!!", "umm two cold cofee plz", "order kidhar hai"];
  EXAMPLES.forEach((t) => { const b = el("button", "chip-b", t); b.type = "button"; b.addEventListener("click", () => openXray(t)); $("xr-ex").append(b); });
  function stage(n, title, sub) { const s = el("section", "pipe-stage"), h = el("div", "pipe-h"); h.append(el("span", "pipe-n", String(n)), el("b", "", title), el("span", "muted", sub || "")); s.append(h); return s; }
  function renderXray(x, text) {
    const out = $("xr-out"); out.replaceChildren(); out.hidden = false;
    const s1 = stage(1, "Words", "what the assistant did to your sentence"), chips = el("div", "chips-row");
    x.steps.forEach((s) => {
      const c = el("span", "w-chip" + (s.kind === "same" ? "" : " changed"));
      if (s.kind === "same") c.textContent = s.raw;
      else { c.style.setProperty("--k", KIND_COLOR[s.kind] || "#f472b6"); const raw = el("s", "", s.raw || "·"), now = el("b", "", s.now || "∅"); c.append(raw, el("i", "", " → "), now, el("small", "", s.kind)); }
      chips.append(c);
    });
    s1.append(chips); if (x.aliases_used.length) s1.append(el("p", "fine", "Phrases you taught that were used: " + x.aliases_used.join(", ")));
    s1.append(el("p", "fine", `Normalised: “${x.normalized}”`));
    const s2 = stage(2, "Parts", x.multi ? `${x.clauses.length} separate requests found in one message` : "one request"), list = el("div", "wrong");
    x.clauses.forEach((c) => { const d = el("div", "fail ok"), r = el("div", "row"); r.append(el("span", "", `“${c.clause}”`), el("b", "", c.intent)); d.append(r); list.append(d); });
    s2.append(list);
    const s3 = stage(3, "Dishes considered", "how well each menu item matched"), db = el("div", "bars");
    if (!x.dish_candidates.length) db.append(el("p", "muted", "No dish name found in this sentence."));
    x.dish_candidates.forEach((d) => {
      const row = el("div"), pct = Math.round(d.score * 100); row.append(el("span", "", d.name + (d.chosen ? "  ✓ picked" : d.ambiguous ? "  ? ambiguous" : "")));
      const t = el("div", "track"), f = el("i"); f.style.cssText = `width:${pct}%;background:${d.chosen ? "#3ecf8e" : "#f2b35e"}`; t.append(f); row.append(t, el("b", "", `${pct}%`)); db.append(row);
    });
    s3.append(db);
    const s4 = stage(4, "Understood as", ""), fin = el("div", "chips-row"), unknown = x.final.every((f) => f.raw === "unknown");
    x.final.forEach((f) => { const c = el("span", "w-chip changed"); c.style.setProperty("--k", f.raw === "unknown" ? "#f87171" : "#34d399"); c.append(el("b", "", f.what)); const extra = [f.dishes && f.dishes.join(" / "), f.quantity != null && `×${f.quantity}`].filter(Boolean).join(" ");
      if (extra) c.append(el("small", "", extra)); fin.append(c); });
    s4.append(fin);
    const s5 = stage(5, "Agents it will wake up", "typical route; the real run is on the Agents page"), ag = el("div", "chips-row");
    if (!x.typical_agents.length) ag.append(el("span", "muted", "None needed (the orchestrator answers directly)."));
    x.typical_agents.forEach((a) => { const c = el("span", "w-chip changed"); c.style.setProperty("--k", AG[a] ? AG[a][1] : "#34d399"); c.append(el("b", "", AG[a] ? AG[a][0] : a)); ag.append(c); });
    s5.append(ag); const lk = el("a", "x", "Open the Agents page →"); lk.href = "agents.html"; s5.append(lk);
    out.append(s1, s2, s3, s4, s5);
    if (unknown) { const t = el("div", "callout"); t.append(document.createTextNode("The assistant does not understand this yet. ")); const b = el("button", "btn", "🎓 Teach it"); b.type = "button"; b.addEventListener("click", () => teachThis(text)); t.append(b); out.append(t); }
    out.scrollIntoView && out.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  async function runXray(text) {
    try { renderXray(await api("/api/owner/ai-lab/xray", { method: "POST", body: JSON.stringify({ text, role: $("xr-role").value, state: $("xr-state").value }) }), text); }
    catch (e) { say(e.message); }
  }
  function openXray(text) { showTab("xray"); $("xr-text").value = text; runXray(text); }
  $("xr-form").addEventListener("submit", (e) => { e.preventDefault(); runXray($("xr-text").value); });

  // ------------------------------------------------------------------ TEACH
  async function loadOptions() {
    if (options) return options;
    options = await api("/api/owner/ai-lab/teach/options"); return options;
  }
  function fillTargets() {
    const sel = $("te-target"); sel.replaceChildren();
    if ($("te-kind").value === "command") options.commands.forEach((c) => sel.append(new Option(`${c.text}  (${c.label})`, c.text)));
    else options.dishes.forEach((d) => sel.append(new Option(d, d)));
  }
  $("te-kind").addEventListener("change", () => { if (options) fillTargets(); });
  const body = () => ({ phrase: $("te-phrase").value, kind: $("te-kind").value, target: $("te-target").value, example: $("te-example").value || null });
  function readList(ul, items) {
    ul.replaceChildren();
    items.forEach((i) => { const li = el("li"); li.append(el("b", "", i.what)); if (i.dishes && i.dishes.length) li.append(document.createTextNode(" · " + i.dishes.join(" / "))); ul.append(li); });
  }
  $("te-preview").addEventListener("click", async () => {
    try { const r = await api("/api/owner/ai-lab/aliases/preview", { method: "POST", body: JSON.stringify(body()) });
      $("te-prev").hidden = false; readList($("te-before"), r.before); readList($("te-after"), r.after);
      say(r.changed ? "Preview: this changes how that sentence is understood." : "Preview: this would change nothing for that sentence."); }
    catch (e) { say(e.message); }
  });
  $("te-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await api("/api/owner/ai-lab/aliases", { method: "POST", body: JSON.stringify(body()) }); say("Taught. It works for guests and for you right now.");
      $("te-phrase").value = ""; $("te-example").value = ""; $("te-prev").hidden = true; await loadTeach(); }
    catch (err) { say(err.message); }
  });
  function teachThis(text) {
    showTab("teach"); const clean = text.trim().toLowerCase();
    $("te-phrase").value = /^[\w\s'\u0900-\u097F-]{3,60}$/.test(clean) ? clean : ""; $("te-example").value = text; $("te-phrase").focus();
  }
  async function loadTeach() {
    try {
      await loadOptions(); if (!$("te-target").children.length) fillTargets();
      const a = await api("/api/owner/ai-lab/aliases"), box = $("te-list"); box.replaceChildren();
      $("te-count").textContent = a.aliases.length ? `${a.aliases.length} phrase${a.aliases.length === 1 ? "" : "s"}` : "";
      if (!a.aliases.length) box.append(el("p", "muted", "Nothing taught yet. Teach it one phrase below and watch the \"could not understand\" list shrink."));
      a.aliases.forEach((x) => { const d = el("div", "fail ok"), r = el("div", "row"), left = el("div");
        left.append(el("b", "", `“${x.phrase}”`), el("span", "", `  means  `), el("b", "", x.means), el("span", "", `  (${x.kind})`));
        const del = el("button", "x", "Forget"); del.type = "button"; del.addEventListener("click", async () => { await api(`/api/owner/ai-lab/aliases/${x.id}`, { method: "DELETE" }); loadTeach(); });
        r.append(left, del); d.append(r); box.append(d); });
      const u = await api("/api/owner/ai-lab/unknown"), ub = $("unknown"); ub.replaceChildren();
      $("te-fixed").textContent = u.messages.length ? `${u.fixed} of ${u.messages.length} are understood now` : "";
      if (!u.messages.length) ub.append(el("p", "muted", "None yet. Every real message was understood."));
      u.messages.forEach((m) => { const d = el("div", "fail" + (m.now ? " ok" : "")), r = el("div", "row"), left = el("div");
        left.append(el("b", "", `“${m.message}”`), el("br"), el("span", "", `${new Date(m.at).toLocaleString()} · ` + (m.now ? `now understood as: ${m.now}` : "still not understood")));
        const box2 = el("div", "btns"); const t = el("button", "x", "Teach"); t.type = "button"; t.addEventListener("click", () => teachThis(m.message));
        const x = el("button", "x", "X-ray"); x.type = "button"; x.addEventListener("click", () => openXray(m.message)); box2.append(t, x); r.append(left, box2); d.append(r); ub.append(d); });
    } catch (e) { if (e.status !== 401) say(e.message); }
  }

  // ------------------------------------------------------------------ report: include the stress test when it was run
  L().reportExtra = () => !lastStress ? "" : `<h2>Stress test (seed ${lastStress.seed})</h2><p>${lastStress.passed} of ${lastStress.tests} messy sentences still understood (${lastStress.resilience_pct}%). Sentences the assistant already understood perfectly were made messy in 7 ways.</p><table><tr><th>Kind of mess</th><th>Survived</th><th>%</th></tr>${lastStress.perturbations.map((p) => `<tr><td>${L().esc(p.name)}</td><td>${p.passed}/${p.total}</td><td>${p.pct}%</td></tr>`).join("")}</table>`;

  window.TFLabReady = () => showTab(location.hash.slice(1) || "overview");
  window.TFLabTools = { showTab, openXray, teachThis };
})();
