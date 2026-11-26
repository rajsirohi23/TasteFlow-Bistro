"use strict";
/* AI Lab v2. Plain-English report of how well the assistant understands people.
   All text is inserted with textContent (the downloadable report escapes its HTML). */
(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const api = (path, opts) => TasteFlowAPI.request(path, opts || {}, "owner");
  const SET_LABEL = { "development": "Sentences I tuned on (not a fair test)", "held-out A": "Held-out set A", "fresh B": "Fresh set B", "fresh C": "Fresh set C", "your sentences": "Your own sentences" };
  const SET_NOTE = { "development": "The assistant was built against these, so a high score here proves little.", "held-out A": "Written before tuning; first run scored 79.2%, later tuned.", "fresh B": "Written fresh; first run scored 79.2%, later tuned.", "fresh C": "Written fresh; first run scored 82.1%, later tuned.", "your sentences": "Sentences you saved below." };
  let lab = null, current = "fresh C", view = null;

  const color = (p) => (p >= 90 ? "#3ecf8e" : p >= 70 ? "#ffc857" : "#ff6b6b");
  const say = (t) => { $("status").textContent = t || ""; $("status").classList.toggle("fx-busy", /^Measuring|^Testing/.test(t || "")); };
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function bars(box, rows) {
    box.replaceChildren();
    if (!rows.length) { box.append(el("p", "muted", "Nothing to show.")); return; }
    rows.forEach((r) => { const row = el("div"); row.append(el("span", "", r.name)); const t = el("div", "track"); const i = el("i"); i.style.cssText = `width:${r.pct}%;background:${color(r.pct)}`; t.append(i); row.append(t, el("b", "", `${r.passed}/${r.total} · ${r.pct}%`)); box.append(row); });
  }
  function failures(box, list, emptyText) {
    box.replaceChildren();
    if (!list.length) { box.append(el("p", "muted", emptyText)); return; }
    list.forEach((f) => { const d = el("div", "fail"); d.append(el("b", "", `“${f.t}”`)); const line = el("div", ""); line.append(el("span", "", "should: "), document.createTextNode(f.expected), el("span", "", "   did: "), document.createTextNode(f.got)); d.append(line); if (f.engine) d.append(el("span", "", `answered by: ${f.engine}`)); box.append(d); });
  }
  function renderView() {
    const s = view || lab.sets[current];
    bars($("by-cat"), s.by_category); bars($("by-lang"), s.by_language);
    $("wrong-title").textContent = view ? `(${view.title})` : `(${SET_LABEL[current] || current}, rules)`;
    failures($("wrong"), s.failures, "Nothing went wrong on this set. 🎉 (Try your own sentences below.)");
    $("set-note").textContent = view ? view.note : `${s.passed} of ${s.total} understood (${s.accuracy_pct}%). ${SET_NOTE[current] || ""}`;
  }

  // ---------------------------------------------------------------- headline cards
  function lastRun(scope) { return [...lab.history].reverse().find((h) => h.scope === scope); }
  function renderScores() {
    const fr = Object.values(lab.first_run), lo = Math.round(Math.min(...fr)), hi = Math.round(Math.max(...fr));
    $("s-honest").textContent = `${lo}–${hi}%`;
    const a = lastRun("assistant"), l = lastRun("llm");
    $("s-assistant").textContent = a ? `${a.accuracy}%` : "–"; $("s-assistant").style.color = a ? color(a.accuracy) : "";
    $("s-llm").textContent = l ? `${l.accuracy}%` : "–"; $("s-llm").style.color = l ? color(l.accuracy) : "";
    $("s-assistant-note").textContent = a ? `On “${SET_LABEL[a.set] || a.set}” (${a.total} sentences)${a.avg_seconds != null ? `, about ${a.avg_seconds} s each` : ""}.` : "Rules first, and the free AI when the rules are unsure. Press Measure.";
    const st = lab.llm;
    $("mode").textContent = st.enabled ? `🧠 Free AI is ON: ${st.provider} · ${st.model} · ${st.mode === "fallback" ? "rules first, AI when unsure" : "AI reads everything"}` : "⚙ Free AI is OFF (rules only). See OLLAMA_SETUP.md";
    $("llm-line").textContent = l ? `${l.model || ""}${l.avg_seconds != null ? ` · about ${l.avg_seconds} s per message` : ""}` : (st.enabled ? "Press Measure to see how accurate your model is." : "Not set up yet. See OLLAMA_SETUP.md.");
  }

  // ---------------------------------------------------------------- progress chart
  function chart() {
    const NS = "http://www.w3.org/2000/svg", box = $("chart"); box.replaceChildren();
    const h = lab.history;
    if (!h.length) { box.append(el("p", "muted", "No measurements yet. Press a Measure button above to start the chart.")); return; }
    const W = 760, H = 220, P = 36, X = (i) => P + (h.length === 1 ? (W - 2 * P) / 2 : (i / (h.length - 1)) * (W - 2 * P)), Y = (v) => H - P - (v / 100) * (H - 2 * P);
    const svg = document.createElementNS(NS, "svg"); svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("role", "img"); svg.setAttribute("aria-label", "Accuracy over time");
    const mk = (t, a, txt) => { const n = document.createElementNS(NS, t); Object.entries(a).forEach(([k, v]) => n.setAttribute(k, v)); if (txt !== undefined) n.textContent = txt; return n; };
    [0, 50, 100].forEach((v) => { svg.append(mk("line", { x1: P, x2: W - P, y1: Y(v), y2: Y(v), stroke: "#244237" }), mk("text", { x: 4, y: Y(v) + 4, fill: "#8da79a", "font-size": 10 }, v + "%")); });
    const colors = { rules: "#3ecf8e", assistant: "#f08a4b", llm: "#5aa9ff", stress: "#c084fc" };
    Object.keys(colors).forEach((sc) => {
      const pts = h.map((r, i) => ({ r, i })).filter((p) => p.r.scope === sc);
      if (pts.length > 1) svg.append(mk("polyline", { points: pts.map((p) => `${X(p.i)},${Y(p.r.accuracy)}`).join(" "), fill: "none", stroke: colors[sc], "stroke-width": 2 }));
      pts.forEach((p) => { const c = mk("circle", { cx: X(p.i), cy: Y(p.r.accuracy), r: 5, fill: colors[sc] }); c.append(mk("title", {}, `${new Date(p.r.at).toLocaleString()} · ${sc} · ${SET_LABEL[p.r.set] || p.r.set}: ${p.r.passed}/${p.r.total} = ${p.r.accuracy}%`)); svg.append(c); });
    });
    box.append(svg);
  }

  // ---------------------------------------------------------------- measuring
  async function measure(scope, setName) {
    say(scope === "rules" ? "Measuring…" : "Measuring… each sentence is run through the assistant, this can take a minute or two with a local AI.");
    ["m-assistant", "m-llm", "m-mine"].forEach((id) => { $(id).disabled = true; });
    try {
      const r = await api("/api/owner/ai-lab/run", { method: "POST", body: JSON.stringify({ scope, set: setName, limit: 15 }) });
      view = { title: `${scope === "assistant" ? "whole assistant" : scope === "llm" ? "free AI alone" : "rules"} on ${SET_LABEL[setName] || setName}`, passed: r.passed, total: r.total, accuracy_pct: r.accuracy_pct,
        by_category: r.by_category, by_language: r.by_language, failures: r.failures,
        note: `${r.passed} of ${r.total} understood (${r.accuracy_pct}%)${r.avg_seconds != null ? `, about ${r.avg_seconds} s per message` : ""}${r.engines ? `. Answered by rules: ${r.engines.rules}, by the free AI: ${r.engines.llm}` : ""}.` };
      await load(); renderView(); say("");
    } catch (e) { say(e.message); } finally { ["m-assistant", "m-llm", "m-mine"].forEach((id) => { $(id).disabled = false; }); }
  }

  // ---------------------------------------------------------------- playground
  function bullets(ul, intents) {
    ul.replaceChildren();
    if (!intents.length) { ul.append(el("li", "muted", "(nothing usable)")); return; }
    intents.forEach((i) => {
      const extra = [i.dishes && i.dishes.join(" / "), i.quantity != null && `×${i.quantity}`, i.kind, i.price != null && `₹${i.price}`, i.delta_pct != null && `${i.delta_pct}%`, i.filters && Object.keys(i.filters).length && Object.entries(i.filters).map(([k, v]) => `${k}: ${v}`).join(", ")].filter(Boolean).join(" · ");
      const li = el("li"); li.append(el("b", "", i.what)); if (extra) li.append(document.createTextNode(` — ${extra}`)); ul.append(li);
    });
  }
  $("probe").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const r = await api("/api/owner/ai-lab/compare", { method: "POST", body: JSON.stringify({ text: $("p-text").value, role: $("p-role").value, state: $("p-state").value }) });
      $("p-out").hidden = false; $("save").hidden = false;
      $("p-rules-ms").textContent = `${r.rules.ms} ms`; bullets($("p-rules"), r.rules.intents); $("p-norm").textContent = `rules read it as: “${r.rules.normalized}”`;
      if (r.ai) { $("p-ai-ms").textContent = `${r.ai.ms} ms`; bullets($("p-ai"), r.ai.ok ? r.ai.intents : []); if (!r.ai.ok) $("p-ai").replaceChildren(el("li", "muted", `The AI gave no usable answer (${r.ai.note}). The rules would answer instead.`)); }
      else { $("p-ai-ms").textContent = ""; $("p-ai").replaceChildren(el("li", "muted", "The free AI is off. See OLLAMA_SETUP.md to turn it on.")); }
      say(r.assistant_would_use === "llm" ? "In real chat, the free AI would answer this one." : "In real chat, the rules would answer this one.");
    } catch (err) { say(err.message); }
  });
  $("save").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await api("/api/owner/ai-lab/cases", { method: "POST", body: JSON.stringify({ text: $("p-text").value, role: $("p-role").value, state: $("p-state").value, expect: $("s-expect").value }) });
      say("Saved. It is now one of your test sentences."); await load(); await loadMine(); }
    catch (err) { say(err.message); }
  });

  async function loadMine() {
    const r = await api("/api/owner/ai-lab/cases"), box = $("mine"); box.replaceChildren();
    if (!r.cases.length) { box.append(el("p", "muted", "None yet. Try a sentence above and save it as a test.")); return; }
    r.cases.forEach((c) => {
      const d = el("div", "fail" + (c.ok ? " ok" : "")), row = el("div", "row"), left = el("div");
      left.append(el("b", "", `${c.ok ? "✓" : "✗"} “${c.text}”`), el("br"), el("span", "", `should: ${c.expected}   did: ${c.got}`));
      const x = el("button", "x", "Delete"); x.type = "button"; x.addEventListener("click", async () => { await api(`/api/owner/ai-lab/cases/${c.id}`, { method: "DELETE" }); await load(); await loadMine(); });
      row.append(left, x); d.append(row); box.append(d);
    });
  }
  // ---------------------------------------------------------------- downloadable report
  function buildReportHtml() {
    const rows = (a) => a.map((r) => `<tr><td>${esc(r.name)}</td><td>${r.passed}/${r.total}</td><td>${r.pct}%</td></tr>`).join("");
    const sets = Object.entries(lab.sets).map(([n, s]) => `<h3>${esc(SET_LABEL[n] || n)}: ${s.passed}/${s.total} (${s.accuracy_pct}%)</h3><table><tr><th>Job</th><th>Understood</th><th>%</th></tr>${rows(s.by_category)}</table>
      <table><tr><th>Language</th><th>Understood</th><th>%</th></tr>${rows(s.by_language)}</table>${s.failures.slice(0, 8).map((f) => `<p class="f">✗ “${esc(f.t)}”: should <b>${esc(f.expected)}</b>, did <b>${esc(f.got)}</b></p>`).join("")}`).join("");
    const hist = lab.history.map((h) => `<tr><td>${esc(new Date(h.at).toLocaleString())}</td><td>${esc(h.scope)}</td><td>${esc(SET_LABEL[h.set] || h.set)}</td><td>${h.passed}/${h.total}</td><td>${h.accuracy}%</td><td>${h.avg_seconds != null ? h.avg_seconds + " s" : ""}</td><td>${esc(h.model || "")}</td></tr>`).join("");
    const st = lab.llm, fr = lab.first_run;
    return `<!DOCTYPE html><html><head><meta charset="utf-8"><title>TasteFlow AI Lab report</title><style>body{font:15px/1.5 system-ui,sans-serif;max-width:860px;margin:30px auto;padding:0 16px;color:#222}h1{font-family:Georgia,serif}table{border-collapse:collapse;margin:8px 0}td,th{border:1px solid #ccc;padding:4px 10px;text-align:left}.f{margin:2px 0;font-size:.9rem}</style></head><body>
<h1>TasteFlow AI Lab report</h1><p>Generated ${esc(new Date().toLocaleString())}. Free AI: ${st.enabled ? esc(`${st.provider} · ${st.model} · mode ${st.mode}`) : "off (rules only)"}.</p>
<h2>Honest result</h2><p>First run on completely fresh sentences (before any tuning): set A ${fr["held-out A"]}%, set B ${fr["fresh B"]}%, set C ${fr["fresh C"]}%. Sets the engine was tuned on score higher and mean little.</p>
<p>All sentences were written by the developer; real guests will phrase things in unexpected ways.</p><h2>Current results by test set (rules)</h2>${sets}
<h2>Saved measurements</h2>${hist ? `<table><tr><th>When</th><th>What</th><th>Set</th><th>Understood</th><th>%</th><th>Speed</th><th>Model</th></tr>${hist}</table>` : "<p>None.</p>"}${(window.TFLab && window.TFLab.reportExtra && window.TFLab.reportExtra()) || ""}</body></html>`;
  }
  $("report").addEventListener("click", () => {
    const blob = new Blob([buildReportHtml()], { type: "text/html" });
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "tasteflow-ai-lab-report.html"; document.body.append(a); a.click(); a.remove();
  });
  window.TasteFlowLab = { buildReportHtml };

  window.TFLab = { api, el, say, color, esc, reload: () => load(), SET_LABEL, reportExtra: null };

  // ---------------------------------------------------------------- wiring
  $("set").addEventListener("change", () => { current = $("set").value; view = null; renderView(); });
  $("m-assistant").addEventListener("click", () => measure("assistant", current));
  $("m-llm").addEventListener("click", () => measure("llm", current));
  $("m-mine").addEventListener("click", () => measure("assistant", "your sentences"));
  $("llm-test").addEventListener("click", async () => {
    say("Testing…");
    try { const r = await api("/api/owner/llm/test"); say(`${r.ok ? "✓" : "✗"} ${r.message}${r.latency_ms ? ` (${r.latency_ms} ms)` : ""}${r.hint ? `  What to do: ${r.hint}` : ""}`); } catch (e) { say(e.message); }
  });

  async function load() {
    lab = await api("/api/owner/ai-lab");
    const sel = $("set"); sel.replaceChildren();
    Object.keys(lab.sets).forEach((n) => sel.append(new Option(SET_LABEL[n] || n, n)));
    if (!lab.sets[current]) current = Object.keys(lab.sets)[0];
    sel.value = current;
    const ex = $("s-expect"); if (!ex.children.length) lab.intent_choices.forEach((c) => ex.append(new Option(c.label, c.intent)));
    renderScores(); chart(); if (!view) renderView();
  }
  $("m-mine").parentElement.hidden = false;
  load().then(() => { loadMine(); if (window.TFLabReady) window.TFLabReady(); }).catch((e) => { if (e.status !== 401) say(e.message); });
})();
