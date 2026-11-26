"""Optional LLM understanding layer ("Smart mode").

Set LLM_PROVIDER (openai | anthropic), LLM_API_KEY and LLM_MODEL in backend/.env to switch it on.
The model NEVER answers business questions or touches the database. It only turns a message (any
language, Hinglish, typos, slang, several requests at once) into structured ACTIONS from a fixed list.
Those actions are validated here (dish ids must exist, numbers are range-checked, owner-only actions need
the owner role) and then executed by the same deterministic handlers as the rule engine, so prices,
totals, stock and order saving stay under backend control. Any failure falls back to the rule engine.

Privacy: the message, the dish list (names/prices/tags) and a small state summary are sent to your LLM
provider. Customer names and contact details are never sent."""
import json
import logging
import os
import re

import httpx

from agents.lexicon import CONCEPTS
from agents.supervisor_agent import extract_menu_preferences
from agents.understanding import Plan, build_context, normalize, resolve_dishes

log = logging.getLogger("tasteflow.llm")

CUSTOMER_INTENTS = ["recommend", "show_item", "add_item", "remove_item", "set_quantity", "show_cart", "clear_cart", "checkout", "confirm_yes", "decline", "cancel_order",
                    "order_status", "kitchen_status", "set_order_type", "add_note", "reorder", "give_feedback", "reset_prefs", "menu_qa", "chitchat", "unknown"]
OWNER_INTENTS = ["analytics", "owner_price", "owner_availability", "owner_stock", "owner_archive", "owner_query", "inventory", "feedback_summary"]
QA_KINDS = ["price", "spice", "ingredients", "nutrition", "allergy", "diet", "availability", "describe", "compare", "superlative", "popular", "overview"]
OWNER_QUERY_KINDS = ["alerts", "briefing", "forecast", "simulate", "combos", "menu_engineering", "floor"]
SPICE = ["Mild", "Medium", "Hot", "Extra Hot"]
DIETS = ["vegetarian", "vegan", "non-vegetarian", "gluten-free", "dairy-free"]


def provider() -> str:
    return (os.getenv("LLM_PROVIDER") or "").lower()


def enabled() -> bool:
    p = provider()
    if not os.getenv("LLM_MODEL"):
        return False
    if p == "ollama":                              # free, local: no API key needed
        return True
    return p in ("openai", "anthropic") and bool(os.getenv("LLM_API_KEY"))


def mode() -> str:
    """"always": the LLM reads every message first.  "fallback": the fast rule engine goes first and the
    LLM is only asked when the rules are unsure (default for local Ollama: much faster on a laptop)."""
    m = (os.getenv("LLM_MODE") or "").lower()
    return m if m in ("always", "fallback") else ("fallback" if provider() == "ollama" else "always")


def rules_unsure(plan: Plan) -> bool:
    return any(i["intent"] in ("unknown", "empty") or i.get("fallback_search") for i in plan.intents)


def status() -> dict:
    return {"enabled": enabled(), "provider": provider() or None, "model": os.getenv("LLM_MODEL") or None, "mode": mode() if enabled() else None}


def _client() -> httpx.Client:                     # replaced in tests
    default = "90" if provider() == "ollama" else "10"      # a local model may need time to load the first time
    return httpx.Client(timeout=float(os.getenv("LLM_TIMEOUT", default)))


def provider_name() -> str:
    return provider()


def ollama_base() -> str:
    return (os.getenv("LLM_BASE_URL") or "http://localhost:11434").rstrip("/")


def schema(role: str) -> dict:
    intents = CUSTOMER_INTENTS + (OWNER_INTENTS if role == "owner" else [])
    action = {"type": "object", "properties": {
        "intent": {"type": "string", "enum": intents},
        "dish_ids": {"type": "array", "items": {"type": "integer"}, "description": "Ids from the dish list only. Empty if no specific dish."},
        "quantity": {"type": "integer"}, "ordinal": {"type": "integer", "description": "1-based position in the list just shown, if the user said 'the second one'"},
        "wants_all": {"type": "boolean"}, "last": {"type": "boolean", "description": "refers to the last cart item"},
        "kind": {"type": "string", "enum": QA_KINDS + OWNER_QUERY_KINDS + ["thanks", "bye", "greet", "identity", "howareyou", "free"]},
        "which": {"type": "string", "enum": ["cheapest", "priciest"]},
        "diet": {"type": "string", "enum": DIETS}, "budget": {"type": "integer"}, "category": {"type": "string"},
        "spice_level": {"type": "string", "enum": SPICE}, "max_spice_level": {"type": "string", "enum": SPICE}, "protein_focus": {"type": "boolean"},
        "exclude_ingredients": {"type": "array", "items": {"type": "string"}}, "include_ingredients": {"type": "array", "items": {"type": "string"}},
        "descriptors": {"type": "array", "items": {"type": "string"}, "description": "taste/style words like creamy, light, crispy, sweet"},
        "free_terms": {"type": "array", "items": {"type": "string"}}, "wants_other": {"type": "boolean"}, "cheaper": {"type": "boolean"},
        "price": {"type": "integer"}, "delta_pct": {"type": "number"}, "delta_abs": {"type": "integer"}, "available": {"type": "boolean"},
        "stock": {"type": "integer"}, "delta": {"type": "boolean"}, "orders": {"type": "integer"}, "minutes": {"type": "integer"}, "stations": {"type": "integer"},
        "order_type": {"type": "string", "enum": ["takeaway", "dine_in"]}, "table_number": {"type": "string"}, "note": {"type": "string"},
        "rating": {"type": "integer"}, "comment": {"type": "string"},
        "question": {"type": "string", "description": "for analytics: the owner's question rewritten in plain English"},
        "reply": {"type": "string", "description": "ONLY for chitchat/free: a short friendly answer. Never state prices, stock or order status."}},
        "required": ["intent"]}
    return {"type": "object", "properties": {"actions": {"type": "array", "items": action, "maxItems": 6},
                                              "clarify": {"type": "string", "description": "A short question if the request is truly ambiguous."}}, "required": ["actions"]}


def system_prompt(role: str) -> str:
    owner = ("The user is the RESTAURANT OWNER. They may also ask business questions (intent analytics, put their question in `question`), "
             "manage the menu (owner_price / owner_availability / owner_stock / owner_archive) and query owner tools (owner_query with a kind). ") if role == "owner" else \
            "The user is a GUEST. Never use owner intents. "
    return ("You are the understanding layer of TasteFlow, a restaurant assistant. Read the user's message (English, Hindi, Hinglish, typos, slang; possibly several requests) "
            "and call the `plan` tool with an ordered list of actions. " + owner +
            "Rules: use only dish ids from the dish list; never invent dishes, prices, stock or order status; "
            "for facts about a dish (price, spice, ingredients, diet, availability, comparison) use intent menu_qa with the right kind and the dish ids; "
            "'add X and place my order' = add_item then checkout; answer yes/no only when a question is pending (see state); "
            "use chitchat for greetings/thanks/identity; use unknown if the message is unrelated to food, the order, the kitchen or the restaurant; "
            "ask `clarify` only when you truly cannot choose. Keep numbers exactly as the user said them. "
            'Output JSON only, shaped {"actions":[{"intent":...,...}],"clarify":null}. Examples: '
            '"bhai ek pizza aur do cold coffee add kar do" -> {"actions":[{"intent":"add_item","dish_ids":[<pizza id>],"quantity":1},{"intent":"add_item","dish_ids":[<coffee id>],"quantity":2}]}; '
            '"kuch teekha aur sasta dikhao" -> {"actions":[{"intent":"recommend","spice_level":"Hot","cheaper":true}]}; '
            '"paneer tikka kitne ka hai" -> {"actions":[{"intent":"menu_qa","kind":"price","dish_ids":[<paneer tikka id>]}]}; '
            '"thanks" -> {"actions":[{"intent":"chitchat","kind":"thanks"}]}; '
            '"what is the capital of france" -> {"actions":[{"intent":"unknown"}]}.')


def _context(state: dict, menu: list[dict], role: str, message: str) -> str:
    by_id = {m["id"]: m["name"] for m in menu}
    st = {"cart": [{"dish": by_id.get(l["menu_item_id"]), "qty": l["quantity"]} for l in state.get("cart", [])],
          "last_shown": [by_id.get(i) for i in state.get("last_shown", [])], "pending_question": (state.get("pending") or {}).get("type"),
          "has_placed_order": bool(state.get("last_order_id")), "preferences": state.get("prefs", {})}
    dishes = "\n".join(f"{m['id']}|{m['name']}|₹{m['price']}|{m['category']}|{','.join(m.get('dietary_tags', []))}|{m['spice_level']}|{'available' if m['available'] else 'unavailable'}" for m in menu)
    return f"STATE: {json.dumps(st, ensure_ascii=False)}\nDISHES (id|name|price|category|tags|spice|status):\n{dishes}\n\nUSER MESSAGE: {message}"


def _call(role: str, user: str) -> dict:
    prov, model, key = provider_name(), os.getenv("LLM_MODEL"), os.getenv("LLM_API_KEY")
    sc, sp = schema(role), system_prompt(role)
    if prov == "ollama":
        sc = json.loads(json.dumps(sc).replace('"maxItems": 6', '"maxItems": 6'))
        with _client() as c:
            r = c.post(ollama_base() + "/api/chat", json={"model": model, "stream": False, "format": sc, "keep_alive": "30m", "options": {"temperature": 0, "num_ctx": 4096},
                                                           "messages": [{"role": "system", "content": sp}, {"role": "user", "content": user}]})
            r.raise_for_status()
            return json.loads(r.json()["message"]["content"])
    with _client() as c:
        if prov == "anthropic":
            r = c.post(os.getenv("LLM_BASE_URL") or "https://api.anthropic.com/v1/messages", headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                       json={"model": model, "max_tokens": 900, "system": sp, "messages": [{"role": "user", "content": user}],
                             "tools": [{"name": "plan", "description": "Return the structured plan.", "input_schema": sc}], "tool_choice": {"type": "tool", "name": "plan"}})
            r.raise_for_status()
            for block in r.json().get("content", []):
                if block.get("type") == "tool_use" and block.get("name") == "plan":
                    return block["input"]
            raise ValueError("no plan in response")
        r = c.post(os.getenv("LLM_BASE_URL") or "https://api.openai.com/v1/chat/completions", headers={"Authorization": f"Bearer {key}", "content-type": "application/json"},
                   json={"model": model, "temperature": 0, "messages": [{"role": "system", "content": sp}, {"role": "user", "content": user}],
                         "tools": [{"type": "function", "function": {"name": "plan", "description": "Return the structured plan.", "parameters": sc}}],
                         "tool_choice": {"type": "function", "function": {"name": "plan"}}})
        r.raise_for_status()
        return json.loads(r.json()["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"])


# ---------------------------------------------------------------- validation: never trust the model
def _ints(v, lo, hi):
    return v if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi else None


def _grounded(reply: str, menu: list[dict]) -> bool:
    if not reply or len(reply) > 400 or re.search(r"https?://|www\.", reply):
        return False
    prices = {str(m["price"]) for m in menu}
    return all(n.replace(",", "") in prices for n in re.findall(r"₹\s?([\d,]+)", reply))


def to_parsed(a: dict, menu: list[dict], role: str, message: str) -> dict | None:
    ids_ok = {m["id"] for m in menu}
    intent = a.get("intent")
    if intent not in CUSTOMER_INTENTS + OWNER_INTENTS or (intent in OWNER_INTENTS and role != "owner"):
        return None
    ids = [i for i in (a.get("dish_ids") or []) if isinstance(i, int) and i in ids_ok][:3]
    base = {"intent": intent, "text": message, "item_ids": ids}
    if intent == "recommend":
        cats = {m["category"].lower(): m["category"] for m in menu}
        prefs: dict = {}
        if a.get("diet") in DIETS: prefs["diet"] = a["diet"]
        if _ints(a.get("budget"), 1, 100000): prefs["budget"] = a["budget"]
        if isinstance(a.get("category"), str) and a["category"].lower() in cats: prefs["category"] = cats[a["category"].lower()]
        if a.get("spice_level") in SPICE: prefs["spice_level"] = a["spice_level"]
        if a.get("max_spice_level") in SPICE: prefs["max_spice_level"] = a["max_spice_level"]
        if a.get("protein_focus") is True: prefs["protein_focus"] = True
        desc = [d for d in (a.get("descriptors") or []) if isinstance(d, str) and d.lower() in CONCEPTS][:4]
        free = [w.lower() for w in (a.get("free_terms") or []) + [d for d in (a.get("descriptors") or []) if isinstance(d, str) and d.lower() not in CONCEPTS] if isinstance(w, str) and 3 <= len(w) <= 30][:5]
        if desc: prefs["descriptors"] = [d.lower() for d in desc]
        if free: prefs["free_terms"] = free
        inc = [w.lower() for w in (a.get("include_ingredients") or []) if isinstance(w, str) and 2 < len(w) <= 30][:3]
        if inc: prefs["include_ingredients"] = inc
        exc = [w.lower() for w in (a.get("exclude_ingredients") or []) if isinstance(w, str) and 2 < len(w) <= 30][:5]
        vocab = {i.lower() for m in menu for i in m.get("ingredients", [])}
        return {**base, "prefs": prefs, "exclusions": [e for e in exc if e in vocab or any(e in v for v in vocab)], "exclude_terms": exc,
                "wants_other": bool(a.get("wants_other")), "cheaper": bool(a.get("cheaper")), "allergy": bool(exc), "relative_spice": False}
    if intent in ("add_item", "remove_item", "set_quantity", "show_item", "owner_price", "owner_availability", "owner_stock", "owner_archive"):
        out = {**base, "quantity": _ints(a.get("quantity"), 1, 50), "ordinal": _ints(a.get("ordinal"), 1, 10), "wants_all": bool(a.get("wants_all")), "last": bool(a.get("last"))}
        if intent in ("owner_price", "owner_availability", "owner_stock", "owner_archive") and len(ids) != 1:
            return {"intent": "clarify", "question": "Which dish do you mean? Please give its full name.", "text": message}
        if intent == "owner_price":
            if _ints(a.get("price"), 1, 100000): out["price"] = a["price"]
            elif isinstance(a.get("delta_pct"), (int, float)) and -95 <= a["delta_pct"] <= 500: out["delta_pct"] = float(a["delta_pct"])
            elif _ints(a.get("delta_abs"), -100000, 100000): out["delta_abs"] = a["delta_abs"]
            else: return {"intent": "clarify", "question": "What should the new price be?", "text": message}
        if intent == "owner_availability":
            if not isinstance(a.get("available"), bool): return None
            out["available"] = a["available"]
        if intent == "owner_stock":
            if _ints(a.get("stock"), 0, 100000) is None: return None
            out.update(stock=a["stock"], delta=bool(a.get("delta")))
        return out
    if intent == "menu_qa":
        if a.get("kind") not in QA_KINDS: return None
        prefs = {k: a[k] for k in ("diet", "category") if isinstance(a.get(k), str)}
        return {**base, "kind": a["kind"], "which": a.get("which") or "cheapest", "prefs": prefs, "ambiguous": len(ids) > 1}
    if intent == "owner_query":
        if a.get("kind") not in OWNER_QUERY_KINDS: return None
        return {**base, "kind": a["kind"], "orders": _ints(a.get("orders"), 1, 300) or 30, "minutes": _ints(a.get("minutes"), 1, 240) or 10, "stations": _ints(a.get("stations"), 1, 20)}
    if intent == "analytics":
        q = a.get("question") if isinstance(a.get("question"), str) and a["question"].strip() else message
        return {**base, "text": q[:300]}
    if intent == "chitchat":
        kind = a.get("kind") if a.get("kind") in ("thanks", "bye", "greet", "identity", "howareyou", "free") else "free"
        if kind == "free":
            reply = a.get("reply") if isinstance(a.get("reply"), str) else ""
            if not _grounded(reply, menu): return None                      # ungrounded free text is discarded -> rule engine
            return {**base, "kind": "free", "reply": reply.strip()}
        return {**base, "kind": kind}
    if intent == "set_order_type":
        t = a.get("order_type") if a.get("order_type") in ("takeaway", "dine_in") else "takeaway"
        tn = re.sub(r"\D", "", str(a.get("table_number") or ""))[:3] or None
        return {**base, "order_type": t, "table_number": tn if t == "dine_in" else None}
    if intent == "add_note":
        n = (a.get("note") or "").strip()[:200]
        return {**base, "note": n} if len(n) >= 3 else None
    if intent == "give_feedback":
        r = _ints(a.get("rating"), 1, 5)
        return {**base, "rating": r, "comment": (a.get("comment") or "")[:300]} if r else None
    return base


NEEDS_DISH = {"add_item", "remove_item", "set_quantity", "show_item", "owner_price", "owner_availability", "owner_stock", "owner_archive"}
QA_NEEDS_DISH = {"price", "spice", "ingredients", "diet", "availability", "describe", "compare"}


def clean(parsed: list[dict], message: str, state: dict, menu: list[dict]) -> list[dict]:
    """Repair typical small-model slips BEFORE execution: repeated actions, a forgotten dish name, a
    missed budget, answers to questions nobody asked, and a stray "unknown" next to real actions."""
    ctx = build_context(menu)
    norm = normalize(message, ctx)
    pending = (state.get("pending") or {}).get("type")
    last = state.get("last_shown") or []
    found = None
    out: list[dict] = []
    seen: set[str] = set()
    for p in parsed:
        if p["intent"] in ("confirm_yes", "decline") and not pending:
            continue
        needs = p["intent"] in NEEDS_DISH or (p["intent"] == "menu_qa" and p.get("kind") in QA_NEEDS_DISH)
        if needs and not p.get("item_ids"):
            found = found or resolve_dishes(norm, ctx)
            if found["ids"]:
                p = {**p, "item_ids": found["ids"][:3 if p["intent"] == "menu_qa" else 1]}
            elif found["ambiguous"]:
                p = {**p, "item_ids": found["ambiguous"][:3], "ambiguous": True} if p["intent"] == "menu_qa" else {**p, "ambiguous_ids": found["ambiguous"], "ambiguous": True}
            elif len(last) == 1 and re.search(r"\b(it|this|that|its|iska|iski|uska|uski)\b", norm):
                p = {**p, "item_ids": list(last)}
        if p["intent"] == "recommend":
            pre = extract_menu_preferences(norm)
            prefs = dict(p.get("prefs") or {})
            for k in ("budget", "diet"):
                if k not in prefs and k in pre:
                    prefs[k] = pre[k]
            p = {**p, "prefs": prefs}
        sig = json.dumps({k: v for k, v in p.items() if k != "text"}, sort_keys=True, default=str)
        if sig not in seen:
            seen.add(sig)
            out.append(p)
    recs = [p for p in out if p["intent"] == "recommend"]
    if len(recs) > 1:                                  # several "recommend" actions = one search with all the filters
        merged = {**recs[0], "prefs": {}, "exclusions": []}
        for r in recs:
            merged["prefs"].update(r.get("prefs") or {})
            merged["exclusions"] = sorted(set(merged["exclusions"]) | set(r.get("exclusions") or []))
        out = [merged if p is recs[0] else p for p in out if p["intent"] != "recommend" or p is recs[0]]
    if len(out) > 1:
        out = [p for p in out if p["intent"] != "unknown"]
    final = []
    for p in out:
        if p["intent"] == "menu_qa" and p.get("kind") in QA_NEEDS_DISH and not p.get("item_ids"):
            final.append({"intent": "clarify", "question": "Which dish do you mean? Tell me its name.", "text": message})
        else:
            final.append(p)
    return final


def plan(message: str, state: dict, menu: list[dict], role: str) -> tuple[Plan | None, str]:
    """Return (Plan, note) or (None, reason). Never raises."""
    try:
        raw = _call(role, _context(state, menu, role, message))
        actions = raw.get("actions") or []
        parsed = [p for p in (to_parsed(a, menu, role, message) for a in actions[:6] if isinstance(a, dict)) if p]
        parsed = clean(parsed, message, state, menu)
        clar = raw.get("clarify")
        if not parsed and isinstance(clar, str) and clar.strip():
            parsed = [{"intent": "clarify", "question": clar.strip()[:200], "text": message}]
        if not parsed:
            return None, "llm returned no usable action"
        return Plan(parsed, message, engine="llm"), f"{os.getenv('LLM_PROVIDER')}:{os.getenv('LLM_MODEL')}"
    except Exception as exc:  # noqa: BLE001 - any failure means: use the rule engine
        log.warning("LLM planner failed (%s); falling back to rules", type(exc).__name__)
        return None, f"llm failed: {type(exc).__name__}"


def check() -> dict:
    """Owner-facing connectivity test with plain-language fixes (used by AI Lab)."""
    import time
    st = status()
    if not st["enabled"]:
        return {**st, "ok": False, "message": "Smart mode is off.", "hint": "Set LLM_PROVIDER=ollama and LLM_MODEL=<model> in backend/.env, then restart the backend."}
    out = {**st, "ok": False, "installed_models": None}
    if provider() == "ollama":
        try:
            with _client() as c:
                tags = c.get(ollama_base() + "/api/tags")
                tags.raise_for_status()
            names = [m.get("name", "") for m in tags.json().get("models", [])]
            out["installed_models"] = names
            want = os.getenv("LLM_MODEL", "")
            if not any(n == want or n == want + ":latest" or (":" not in want and n.split(":")[0] == want) for n in names):
                out.update(message=f"Ollama is running, but the model '{want}' is not installed.", hint=f"Run:  ollama pull {want}   (installed: {', '.join(names) or 'none'})")
                return out
        except Exception as exc:  # noqa: BLE001
            out.update(message=f"Cannot reach Ollama at {ollama_base()} ({type(exc).__name__}).", hint="Start Ollama (open the Ollama app, or run  ollama serve  in a terminal), then try again.")
            return out
    t0 = time.perf_counter()
    try:
        raw = _call("customer", "STATE: {}\nDISHES (id|name|price|category|tags|spice|status):\n1|Paneer Tikka|₹279|Starters|vegetarian|Medium|available\n\nUSER MESSAGE: paneer tikka kitne ka hai")
        acts = raw.get("actions") or []
        out.update(ok=bool(acts), latency_ms=round((time.perf_counter() - t0) * 1000), understood=acts[:2],
                   message="Connected. The model answered in the required format." if acts else "The model answered but not in the required format.",
                   hint="" if acts else "Try a larger model (for example qwen2.5:7b) or switch LLM_MODE=fallback.")
    except Exception as exc:  # noqa: BLE001
        out.update(message=f"The model did not answer correctly ({type(exc).__name__}).", hint="The first request after starting Ollama can be slow while the model loads: set LLM_TIMEOUT=120 and try again.")
    return out
