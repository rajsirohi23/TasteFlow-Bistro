"""Measures how well the offline engine understands messages (no database writes).
Used by the tests and by the owner "AI Lab". Case format:
  {"t": text, "role": "customer"|"owner", "state": key, "expect": intent | [acceptable intents],
   "seq": [intent, intent]  (multi-request), "dish": "name part", "qty": n, "budget": n, "kind": qa kind,
   "price": n, "delta_pct": n, "delta_abs": n, "available": bool, "stock": n, "delta": bool}"""
import re

from agents.understanding import build_context, understand

PLAIN = {
    "recommend": "Suggest dishes", "show_item": "Show one dish", "add_item": "Add to cart", "remove_item": "Remove from cart", "set_quantity": "Change quantity",
    "show_cart": "Show the cart", "clear_cart": "Empty the cart", "checkout": "Place the order", "confirm_yes": "Say yes", "decline": "Say no",
    "cancel_order": "Cancel the order", "order_status": "Where is my order?", "kitchen_status": "Kitchen wait time", "set_order_type": "Dine-in / takeaway / table",
    "add_note": "Add a note for the kitchen", "reorder": "Order the same again", "give_feedback": "Give a rating", "reset_prefs": "Forget my preferences",
    "menu_qa": "Answer a question about a dish", "chitchat": "Small talk", "greet": "Greeting", "help": "Explain what it can do", "unknown": "Not understood",
    "analytics": "Business question", "owner_price": "Change a price", "owner_availability": "Mark available / sold out", "owner_stock": "Change stock",
    "owner_archive": "Remove a dish from the menu", "owner_query": "Owner tool (alerts, forecast, simulation...)", "inventory": "Stock check",
    "feedback_summary": "Customer feedback summary", "clarify": "Ask a question back",
}
CATEGORY = {
    "recommend": "Finding food", "show_item": "Finding food",
    "add_item": "Building an order", "remove_item": "Building an order", "set_quantity": "Building an order", "show_cart": "Building an order", "clear_cart": "Building an order",
    "checkout": "Building an order", "set_order_type": "Building an order", "add_note": "Building an order", "reorder": "Building an order",
    "confirm_yes": "Yes / no answers", "decline": "Yes / no answers",
    "order_status": "After ordering", "kitchen_status": "After ordering", "cancel_order": "After ordering", "give_feedback": "After ordering",
    "menu_qa": "Questions about dishes",
    "chitchat": "Small talk and unrelated", "greet": "Small talk and unrelated", "help": "Small talk and unrelated", "unknown": "Small talk and unrelated", "reset_prefs": "Small talk and unrelated",
    "analytics": "Owner assistant", "owner_price": "Owner assistant", "owner_availability": "Owner assistant", "owner_stock": "Owner assistant", "owner_archive": "Owner assistant",
    "owner_query": "Owner assistant", "inventory": "Owner assistant", "feedback_summary": "Owner assistant",
}
_HINGLISH = re.compile(r"[\u0900-\u097F]|\b(kya|kitne|kitna|kitni|hai|hain|chahiye|dikhao|batao|karo|kardo|aur|mujhe|bhai|nahi|haan|wala|wali|sasta|teekha|meetha|khana|aaj|kal|ek|dena|bhej|hatao|kuch|bhi|mein|ka|ki|ko|lagegi|bika|hua|kamai|khatam)\b", re.I)


def plain(intent: str) -> str:
    return PLAIN.get(intent, intent)


def category_of(case: dict) -> str:
    if "seq" in case:
        return "Several requests at once"
    exp = case["expect"] if isinstance(case["expect"], list) else [case["expect"]]
    return CATEGORY.get(exp[0], "Other")


def language_of(text: str) -> str:
    return "Hindi / Hinglish" if _HINGLISH.search(text) else "English"


def expected_text(case: dict) -> str:
    if "seq" in case:
        return " + ".join(plain(i) for i in case["seq"])
    exp = case["expect"] if isinstance(case["expect"], list) else [case["expect"]]
    return " or ".join(plain(i) for i in exp)


def _row(case: dict, plan, good: bool, why: str) -> dict:
    return {"t": case["t"], "ok": good, "why": why, "role": case.get("role", "customer"), "cat": category_of(case), "lang": language_of(case["t"]),
            "expected": expected_text(case), "got": " + ".join(plain(i["intent"]) for i in plan.intents) if plan is not None else "nothing usable"}


def summarize(results: list[dict]) -> dict:
    def group(key):
        acc: dict[str, list[int]] = {}
        for r in results:
            a = acc.setdefault(r[key], [0, 0])
            a[0] += r["ok"]; a[1] += 1
        return [{"name": k, "passed": v[0], "total": v[1], "pct": round(100 * v[0] / v[1])} for k, v in sorted(acc.items())]
    return {"by_category": group("cat"), "by_language": group("lang")}

STATES = {
    "empty": {"pending": None, "cart": [], "last_shown": [], "last_order_id": None},
    "cart": {"pending": None, "cart": [{"menu_item_id": 11, "quantity": 1}, {"menu_item_id": 24, "quantity": 1}], "last_shown": [], "last_order_id": None},
    "shown1": {"pending": None, "cart": [], "last_shown": [3], "last_order_id": None},
    "shown2": {"pending": None, "cart": [], "last_shown": [1, 2], "last_order_id": None},
    "confirm": {"pending": {"type": "confirm_order"}, "cart": [{"menu_item_id": 2, "quantity": 1}], "last_shown": [], "last_order_id": None, "customer_name": "Ravi"},
    "offer": {"pending": {"type": "offer_item", "item_id": 24, "quantity": 1}, "cart": [], "last_shown": [24], "last_order_id": None},
    "placed": {"pending": None, "cart": [], "last_shown": [], "last_order_id": 5, "last_order_lines": [{"menu_item_id": 2, "quantity": 1}]},
}


def check(case: dict, plan, menu: list[dict]) -> tuple[bool, str]:
    intents = plan.intents
    names = [i["intent"] for i in intents]
    if "seq" in case:
        if names != case["seq"]:
            return False, f"got {names}"
        return True, ""
    exp = case["expect"] if isinstance(case["expect"], list) else [case["expect"]]
    first = intents[0]
    if len(intents) != 1 or first["intent"] not in exp:
        return False, f"got {names}"
    by_id = {m["id"]: m["name"] for m in menu}
    if "dish" in case:
        ids = first.get("item_ids") or first.get("ambiguous_ids") or first.get("candidate_ids") or []
        if not any(case["dish"].lower() in by_id.get(i, "").lower() for i in ids):
            return False, f"dish {case['dish']!r} not in {[by_id.get(i) for i in ids]}"
    if "qty" in case and (first.get("quantity") or 1) != case["qty"]:
        return False, f"qty {first.get('quantity')}"
    if "budget" in case and (first.get("prefs") or {}).get("budget") != case["budget"]:
        return False, f"budget {(first.get('prefs') or {}).get('budget')}"
    for k in ("kind", "price", "delta_pct", "delta_abs", "available", "stock", "delta"):
        if k in case and first.get(k) != case[k]:
            return False, f"{k}={first.get(k)!r}"
    return True, ""


def run_cases_llm(cases: list[dict], menu: list[dict], limit: int = 15) -> dict:
    """Measure the language model ALONE (each case is one real model call)."""
    import time
    from agents import llm_planner
    results, ok, total_ms = [], 0, 0
    for c in cases[:limit]:
        t0 = time.perf_counter()
        plan, note = llm_planner.plan(c["t"], dict(STATES[c.get("state", "empty")]), menu, c.get("role", "customer"))
        total_ms += (time.perf_counter() - t0) * 1000
        good, why = (False, f"no usable plan ({note})") if plan is None else check(c, plan, menu)
        ok += good
        results.append(_row(c, plan, good, why))
    return _pack(results, ok, total_ms)


def run_cases_assistant(cases: list[dict], menu: list[dict], limit: int = 15) -> dict:
    """Measure the WHOLE assistant exactly as guests experience it (rules, model, or hybrid as configured)."""
    import time
    from agents.planning import make_plan
    ctx = build_context(menu)
    results, ok, total_ms, engines = [], 0, 0, {"rules": 0, "llm": 0}
    for c in cases[:limit]:
        t0 = time.perf_counter()
        plan, engine, _ = make_plan(c["t"], dict(STATES[c.get("state", "empty")]), menu, c.get("role", "customer"), ctx)
        total_ms += (time.perf_counter() - t0) * 1000
        engines[engine] += 1
        good, why = check(c, plan, menu)
        ok += good
        results.append({**_row(c, plan, good, why), "engine": engine})
    out = _pack(results, ok, total_ms)
    out["engines"] = engines
    return out


def _pack(results: list[dict], ok: int, total_ms: float) -> dict:
    n = len(results)
    return {"total": n, "passed": ok, "accuracy_pct": round(100 * ok / n, 1) if n else 0, "avg_seconds": round(total_ms / n / 1000, 1) if n else None,
            "results": results, **summarize(results)}


def run_cases(cases: list[dict], menu: list[dict]) -> dict:
    """The rule engine alone: instant and repeatable."""
    ctx = build_context(menu)
    results, ok = [], 0
    for c in cases:
        plan = understand(c["t"], dict(STATES[c.get("state", "empty")]), menu, c.get("role", "customer"), ctx)
        good, why = check(c, plan, menu)
        ok += good
        results.append({**_row(c, plan, good, why), "normalized": plan.normalized})
    return _pack(results, ok, 0)
