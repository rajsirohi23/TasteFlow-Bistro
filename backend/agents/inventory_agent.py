"""Inventory Agent: answers, in plain words, everything the Owner Inventory page shows.

  overview · low stock · shopping list · dish availability · order simulator ("can we serve 40 X?")
  days-left forecast · usage · stock activity · recipes · a single ingredient

Read-only. It reads the same tables as the Inventory page (ingredients, recipes, stock_movements) and
every number is computed by code here, never by a language model. Database access is imported lazily so
`classify` and `compose` can be tested without a database.
"""
import math
import re
from datetime import datetime, timedelta

LIMITED_BELOW = 5          # "limited" = fewer than 5 servings possible (same rule as the page)
MAX_ROWS = 8


# ------------------------------------------------------------------ small helpers
def fmt(q, unit: str) -> str:
    q = float(q or 0)
    if unit == "g" and abs(q) >= 1000:
        return f"{q / 1000:,.2f}".rstrip("0").rstrip(".") + " kg"
    if unit == "ml" and abs(q) >= 1000:
        return f"{q / 1000:,.2f}".rstrip("0").rstrip(".") + " L"
    return f"{q:,.0f} {unit}" if not (unit == "pieces" and q == 1) else "1 piece"


def status(i: dict) -> str:
    if i["quantity"] <= 0:
        return "out"
    return "low" if i["minimum"] > 0 and i["quantity"] < i["minimum"] else "ok"


def health(ings: list, dishes: list) -> int:
    if not ings:
        return 0
    pts = sum(1 if status(i) == "ok" else 0.5 if status(i) == "low" else 0 for i in ings) / len(ings)
    rec = [d for d in dishes if d["status"] != "no_recipe"]
    dpts = (sum(1 for d in rec if d["status"] == "ok") / len(rec)) if rec else 1
    return round((pts * 0.6 + dpts * 0.4) * 100)


def _more(items: list, n: int = MAX_ROWS) -> str:
    return "\n".join(items[:n]) + (f"\n…and {len(items) - n} more." if len(items) > n else "")


def _dishes_using(dishes: list, ing_id: int) -> list:
    return [d for d in dishes if any(x["ingredient_id"] == ing_id for x in d["ingredients"])]


# ------------------------------------------------------------------ understanding
_ACTION = re.compile(r"^(mark|make|set|turn|put|switch|disable|enable|hide|resume|add|remove|delete|change|update|increase|decrease|reduce|restock|log|record)\b")
_TIME = re.compile(r"\b(minutes?|mins?|stations?|within|hours?)\b")


def classify(text: str, ing_words=frozenset(), has_dish: bool = False) -> dict | None:
    """Return {"kind": ..., "servings": n?} when the message is an inventory question, else None."""
    t = (text or "").lower().strip()
    if not t or _ACTION.match(t):
        return None
    words = set(re.findall(r"[a-z]+", t))
    nums = [int(x) for x in re.findall(r"(?<![\w.])(\d{1,5})(?![\w%.])", t)]
    stockish = bool(re.search(r"\b(stock|stocks|inventory|supplies|supply|pantry|restock\w*|ingredients?)\b", t))
    strong = bool(re.search(r"\b(stock|stocks|inventory|supplies|supply|restock\w*)\b", t))
    ing_hit = bool(words & set(ing_words))

    if re.search(r"\b(inventory|stock) (agent|help|commands?)\b|\bwhat can (?:the )?inventory\b", t):
        return {"kind": "help"}
    if nums and not _TIME.search(t) and (
            re.search(r"\b(can|could|will|are)\b.*\b(we|i|you)\b.*\b(serve|make|cook|prepare|fulfil\w*|handle|supply|do|deliver)\b", t)
            or re.search(r"\b(enough|sufficient)\b.*\b(stock|ingredients?|supplies)\b", t)
            or re.search(r"\b(stock|ingredients?) for \d+\b", t) or re.search(r"\bsimulat\w* (?:an? )?(?:order|stock)\b", t)):
        return {"kind": "simulate", "servings": nums[0]}
    if re.search(r"\b(shopping|purchase|purchasing|buying|grocery|procurement|restock|reorder|re-order) (list|plan)\b|\bwhat (?:should|do|shall) (?:i|we) (?:buy|order|purchase|restock|reorder)\b"
                 r"|\bwhat to (?:buy|order|purchase|restock|reorder)\b|\bneed to (?:buy|restock|reorder|order)\b|\bsuggested (?:buy|purchase|restock)\b|\bwhat(?:'s| is) (?:needed|to buy)\b", t):
        return {"kind": "shopping"}
    if re.search(r"\b(stock|inventory) (activity|movements?|history|log|changes?|timeline|transactions?)\b|\brecent (stock|inventory) (activity|movements?|changes?)\b"
                 r"|\bwaste (log|history|report)\b|\bwhat changed in (?:the )?(?:stock|inventory)\b|\bstock (?:in|out)\b.*\brecent\b", t):
        return {"kind": "activity"}
    if re.search(r"\b(ingredients?|stock|inventory)\s+(usage|consumption)\b|\bconsumption\b|\bmost used\b|\b(?:consum\w+|used|use)\b.*\b(today|this week|this month|last 7 days|last 30 days)\b"
                 r"|\b(usage|consumption)\b.*\b(ingredients?|stock|inventory)\b|\bwhat did we (?:use|consume)\b|\bhow much\b.*\b(?:did we|have we) (?:use|used|consume|consumed)\b", t):
        return {"kind": "usage"}
    if (strong or ing_hit or stockish) and re.search(
            r"\bdays?\b.*\b(left|remaining|of stock)\b|\bhow long\b.*\b(last|run out|stock)\b|\brun(?:ning)? out\b.*\b(when|how|by|soon)\b|\bwhen will\b.*\b(run out|finish|end)\b"
            r"|\bburn rate\b|\busage rate\b|\bstock forecast\b|\binventory forecast\b|\bwill\b.*\blast\b", t):
        return {"kind": "forecast"}
    if re.search(r"\brecipes?\b", t):
        return {"kind": "recipe"}
    if re.search(r"\bdish(?:es)? availability\b|\bmenu availability\b|\bblocked dishes\b|\bdishes? (?:that are |which are )?(?:blocked|unavailable|limited|short)\b"
                 r"|\b(which|what) (?:dishes|items|food)\b.*\b(blocked|unavailable|limited|available|can|cannot|can't|make|serve|cook|short|out)\b"
                 r"|\bwhat (?:can|could) (?:we|i) (?:make|serve|cook|sell)\b|\bservings?\b|\bportions? (?:left|possible|available)\b|\bhow many\b.*\b(servings|portions|plates)\b", t):
        return {"kind": "dishes"}
    if re.search(r"\blow (?:on )?(?:stock|inventory)\b|\brunning (?:low|out)\b|\bout of stock\b|\bstock[- ]?outs?\b|\bneeds? (?:to be )?restock\w*\b|\bbelow (?:the )?minimum\b"
                 r"|\bwhat(?:'s| is| are) (?:low|running low|finished|short)\b|\b(?:stock|inventory|ingredient) alerts?\b|\blow inventory\b|\bsold out\b|\bshort(?:age| of)\b", t) and (strong or ing_hit or "ingredient" in t or not has_dish):
        return {"kind": "low"}
    if ing_hit and not has_dish and re.search(r"\bhow (?:much|many)\b|\bleft\b|\bremaining\b|\bdo (?:we|i) have\b|\bhave we got\b|\bon hand\b|\bin stock\b|\bstock\b|\bquantity\b|\blevels?\b|\binventory\b|\bstatus\b|\blow\b|\bshort\b|\benough\b|\bfinished\b|\bout of\b", t):
        return {"kind": "ingredient"}
    if has_dish and strong:
        return {"kind": "dishes"}
    if re.search(r"\binventory\b|\bstock (?:levels?|status|check|summary|overview|report|health|value)\b|\b(?:stock|inventory) value\b|\bhealth score\b|\bhow(?:'s| is| are) (?:our |the )?(?:stock|inventory)\b"
                 r"|\bkitchen stock\b|\bpantry\b|\bingredients? (?:stock|levels?|status|list)\b", t) or (strong and len(words) <= 4):
        return {"kind": "overview"}
    return None


# ------------------------------------------------------------------ database loaders (lazy imports)
def _load_ingredients(db) -> list:
    from models import Ingredient
    rows = db.query(Ingredient).filter(Ingredient.is_active.is_(True)).order_by(Ingredient.name).all()
    return [{"id": i.id, "name": i.name, "category": i.category, "unit": i.unit, "quantity": i.quantity,
             "minimum": i.minimum_stock or 0, "cost": i.cost_per_unit} for i in rows]


def _load_dishes(db) -> list:
    from collections import defaultdict
    from models import Ingredient, MenuItem, Recipe
    by_dish = defaultdict(list)
    for r, ing in db.query(Recipe, Ingredient).filter(Ingredient.id == Recipe.ingredient_id, Ingredient.is_active.is_(True)).all():
        by_dish[r.menu_item_id].append((r, ing))
    out = []
    for d in db.query(MenuItem).filter(MenuItem.archived.is_(False)).order_by(MenuItem.id).all():
        lines = by_dish.get(d.id, [])
        if not lines:
            out.append({"id": d.id, "name": d.name, "status": "no_recipe", "servings": None, "limiting": None, "ingredients": []})
            continue
        servings, limiting = min(((ing.quantity // max(r.quantity_per_serving, 1), ing.name) for r, ing in lines), key=lambda x: x[0])
        out.append({"id": d.id, "name": d.name, "status": "out" if servings <= 0 else ("limited" if servings < LIMITED_BELOW else "ok"),
                    "servings": servings, "limiting": limiting,
                    "ingredients": [{"ingredient_id": ing.id, "name": ing.name, "quantity_per_serving": r.quantity_per_serving, "unit": r.unit} for r, ing in lines]})
    return out


def _load_forecast(db, ings: list, days: int = 7, cover: int = 7) -> dict:
    from sqlalchemy import func
    from models import StockMovement
    since = datetime.utcnow() - timedelta(days=days)

    def sums(kind):
        return dict(db.query(StockMovement.ingredient_id, func.sum(StockMovement.quantity))
                    .filter(StockMovement.movement_type == kind, StockMovement.created_at >= since).group_by(StockMovement.ingredient_id).all())
    used, back = sums("consumption"), sums("cancellation_reversal")
    out = {}
    for i in ings:
        net = max((used.get(i["id"]) or 0) - (back.get(i["id"]) or 0), 0)
        daily = net / days
        target = (math.ceil(daily * cover) + i["minimum"]) if daily > 0 else (i["minimum"] * 2 if i["quantity"] < i["minimum"] else 0)
        out[i["id"]] = {"daily_use": round(daily, 1), "days_left": round(i["quantity"] / daily, 1) if daily > 0 else None,
                        "suggested_buy": max(target - i["quantity"], 0), "used": net}
    return out


def _load_usage(db) -> dict:
    from services.inventory_service import get_consumption_analytics
    res = {}
    for p in ("today", "weekly", "monthly"):
        res[p] = get_consumption_analytics(db, p)
    return res


def _load_moves(db, limit: int = 8) -> list:
    from services.inventory_service import get_recent_stock_movements
    return get_recent_stock_movements(db, limit=limit)


def _ago(iso) -> str:
    if not iso:
        return ""
    try:
        d = (datetime.utcnow() - datetime.fromisoformat(iso.replace("Z", ""))).total_seconds()
    except ValueError:
        return ""
    return "just now" if d < 60 else f"{int(d // 60)} min ago" if d < 3600 else f"{int(d // 3600)} h ago" if d < 86400 else f"{int(d // 86400)} d ago"


# ------------------------------------------------------------------ matching names in the message
def _find_ingredient(text: str, ings: list):
    t = text.lower()
    from agents.inventory_autosetup_names import canonical  # tiny wrapper, see below
    words = re.findall(r"[a-z]+", t)
    cands = {canonical(w) for w in words} | {canonical(" ".join(p)) for p in zip(words, words[1:])}
    cands.discard(None)
    best = None
    for i in ings:
        name = i["name"].lower()
        if re.search(rf"\b{re.escape(name)}s?\b", t) or canonical(name) in cands:
            if best is None or len(name) > len(best["name"]):
                best = i
    return best


def _find_dish(text: str, dishes: list, ids=None):
    if ids:
        for d in dishes:
            if d["id"] in ids:
                return d
    t = text.lower()
    hit = [d for d in dishes if d["name"].lower() in t]
    return max(hit, key=lambda d: len(d["name"])) if hit else None


# ------------------------------------------------------------------ compose answers (pure)
def compose(kind: str, text: str, parsed: dict, d: dict) -> tuple[str, dict]:
    ings, dishes, fc = d.get("ings", []), d.get("dishes", []), d.get("fc", {})
    if kind == "help":
        return ("I'm the Inventory Agent. Ask me things like:\n• inventory overview / health score\n• what's running low?\n• shopping list\n• which dishes can we make?\n"
                "• can we serve 40 paneer tikka?\n• how much paneer do we have?\n• how many days of chicken are left?\n• ingredient usage this week\n• recent stock activity\n• recipe for paneer tikka", {})
    if not ings:
        return ("No ingredients are set up yet. Open the Owner Inventory page once: it fills in ingredients and recipes automatically from your menu. Then ask me again.", {})

    low = [i for i in ings if status(i) == "low"]
    out = [i for i in ings if status(i) == "out"]
    hs = health(ings, dishes)

    if kind == "overview":
        by = {s: [x for x in dishes if x["status"] == s] for s in ("out", "limited", "ok", "no_recipe")}
        value = sum(i["quantity"] * i["cost"] for i in ings if i["cost"])
        lines = [f"Inventory: {len(ings)} ingredients: {len(ings) - len(low) - len(out)} healthy, {len(low)} low, {len(out)} out of stock. Health score {hs}/100.",
                 f"Menu: {len(by['ok'])} dishes available, {len(by['limited'])} limited, {len(by['out'])} blocked, {len(by['no_recipe'])} without a recipe."]
        if value:
            lines.append(f"Stock value: ₹{value:,.0f}.")
        worst = sorted(out + low, key=lambda i: i["quantity"])[:4]
        if worst:
            lines.append("Needs attention: " + ", ".join(f"{i['name']} ({fmt(i['quantity'], i['unit'])})" for i in worst) + ".")
        buy = sorted((i for i in ings if fc.get(i["id"], {}).get("suggested_buy", 0) > 0), key=lambda i: (fc[i["id"]]["days_left"] if fc[i["id"]]["days_left"] is not None else 9e9))[:3]
        if buy:
            lines.append("Buy soon: " + ", ".join(f"{i['name']} {fmt(fc[i['id']]['suggested_buy'], i['unit'])}" for i in buy) + ".")
        u = d.get("usage")
        if u:
            g = lambda p: (u[p].get("summary") or {}).get("total_consumed", 0)
            lines.append(f"Usage: {g('today'):,} today, {g('weekly'):,} in 7 days, {g('monthly'):,} in 30 days.")
        return "\n".join(lines), {"ingredients": len(ings), "low": len(low), "out": len(out), "health": hs,
                                  "dishes": {k: len(v) for k, v in by.items()}, "stock_value": value or None}

    if kind == "low":
        named = _find_ingredient(text, ings)
        if named:                                   # "is paneer running low?" is about one ingredient
            return compose("ingredient", text, parsed, d)
        bad = sorted(out + low, key=lambda i: i["quantity"])
        if not bad:
            return "All clear: every ingredient is above its minimum level.", {"low": 0, "out": 0}
        rows = []
        for i in bad:
            use = [x["name"] for x in _dishes_using(dishes, i["id"])]
            rows.append(f"• {i['name']}: " + ("OUT OF STOCK" if status(i) == "out" else f"{fmt(i['quantity'], i['unit'])} left (min {fmt(i['minimum'], i['unit'])})")
                        + (f" · affects {', '.join(use[:3])}{'…' if len(use) > 3 else ''}" if use else " · not used in any recipe"))
        return f"{len(out)} out of stock, {len(low)} running low:\n" + _more(rows), {"low": [i["name"] for i in low], "out": [i["name"] for i in out]}

    if kind == "shopping":
        buy = sorted((i for i in ings if fc.get(i["id"], {}).get("suggested_buy", 0) > 0), key=lambda i: (fc[i["id"]]["days_left"] if fc[i["id"]]["days_left"] is not None else 9e9))
        if not buy:
            return "Nothing to buy right now: stock covers the next week of expected use and every minimum level.", {"items": []}
        rows = [f"• {i['name']}: buy {fmt(fc[i['id']]['suggested_buy'], i['unit'])}" + (f" ({fc[i['id']]['days_left']} days left)" if fc[i["id"]]["days_left"] is not None else " (below minimum)") for i in buy]
        return "Shopping list (covers 7 days of use plus your minimum level):\n" + _more(rows, 10), {"items": [{"name": i["name"], "buy": fc[i["id"]]["suggested_buy"], "unit": i["unit"]} for i in buy]}

    if kind in ("dishes", "simulate"):
        dish = _find_dish(text, dishes, parsed.get("item_ids"))
        if kind == "simulate":
            n = int(parsed.get("servings") or 1)
            if not dish or dish["status"] == "no_recipe":
                return ("Which dish should I check? Name a dish that has a recipe, for example “can we serve 40 paneer tikka?”." if not dish
                        else f"{dish['name']} has no recipe yet, so I can't calculate its ingredients. Add one on the Inventory page.", {})
            rows, short = [], 0
            for r in dish["ingredients"]:
                ing = next((i for i in ings if i["id"] == r["ingredient_id"]), None)
                need, have = r["quantity_per_serving"] * n, ing["quantity"] if ing else 0
                if need > have:
                    short += 1
                    rows.append(f"• {r['name']}: need {fmt(need, r['unit'])}, have {fmt(have, r['unit'])}, short {fmt(need - have, r['unit'])}")
                else:
                    rows.append(f"• {r['name']}: need {fmt(need, r['unit'])}, have {fmt(have, r['unit'])} ✓")
            head = f"Yes, you can serve {n} × {dish['name']}." if not short else f"No: not enough stock for {n} × {dish['name']} ({short} ingredient{'s' if short != 1 else ''} short). You can serve {dish['servings']}."
            return head + "\n" + _more(rows, 10), {"dish": dish["name"], "servings_asked": n, "ok": not short, "max_servings": dish["servings"]}
        if dish:
            if dish["status"] == "no_recipe":
                return f"{dish['name']} has no recipe yet, so ingredient stock isn't tracked for it.", {}
            lim = f" Limited by {dish['limiting']}." if dish["status"] != "ok" else ""
            return (f"{dish['name']}: {dish['servings']} serving{'s' if dish['servings'] != 1 else ''} possible ({dish['status'].replace('out', 'blocked')}).{lim}\nUses: "
                    + ", ".join(f"{r['name']} {fmt(r['quantity_per_serving'], r['unit'])}" for r in dish["ingredients"]), {"dish": dish["name"], "servings": dish["servings"]})
        by = {s: [x for x in dishes if x["status"] == s] for s in ("out", "limited", "ok", "no_recipe")}
        rows = [f"• {x['name']}: blocked (out of {x['limiting']})" for x in by["out"]] + [f"• {x['name']}: {x['servings']} left (limited by {x['limiting']})" for x in sorted(by["limited"], key=lambda x: x["servings"])]
        head = f"Dishes: {len(by['ok'])} available, {len(by['limited'])} limited, {len(by['out'])} blocked, {len(by['no_recipe'])} without a recipe."
        return head + ("\n" + _more(rows) if rows else "\nEvery dish with a recipe can be made right now."), {k: len(v) for k, v in by.items()}

    if kind == "forecast":
        ing = _find_ingredient(text, ings)
        rows = [(i, fc[i["id"]]) for i in ings if fc.get(i["id"], {}).get("days_left") is not None and (ing is None or i["id"] == ing["id"])]
        if not rows:
            return "I can't forecast days left yet: no ingredient usage has been recorded in the last 7 days. Place orders for dishes that have a recipe first.", {}
        rows.sort(key=lambda r: r[1]["days_left"])
        lines = [f"• {i['name']}: {f['days_left']} days left at ~{fmt(f['daily_use'], i['unit'])}/day" for i, f in rows]
        return "Stock forecast (based on the last 7 days):\n" + _more(lines), {"items": [{"name": i["name"], "days_left": f["days_left"]} for i, f in rows[:MAX_ROWS]]}

    if kind == "usage":
        u = d.get("usage") or {}
        g = lambda p: (u.get(p, {}).get("summary") or {}).get("total_consumed", 0)
        if not any(g(p) for p in ("today", "weekly", "monthly")):
            return "No ingredient consumption is recorded yet. It appears once orders are placed for dishes that have a recipe.", {}
        top = [x for x in (u.get("monthly", {}).get("ingredients") or []) if x.get("total_consumed", 0) > 0][:5]
        return (f"Ingredient usage: {g('today'):,} today · {g('weekly'):,} in 7 days · {g('monthly'):,} in 30 days.\nMost used (30 days): "
                + (", ".join(f"{x['ingredient_name']} ({x['total_consumed']:,})" for x in top) or "none"), {"today": g("today"), "week": g("weekly"), "month": g("monthly")})

    if kind == "activity":
        mv = d.get("moves") or []
        if not mv:
            return "No stock activity has been recorded yet.", {}
        rows = []
        for m in mv:
            ch = m["new_balance"] - m["previous_balance"]
            u = next((i["unit"] for i in ings if i["name"] == m["ingredient_name"]), "")
            tag = "waste" if re.match(r"waste", (m.get("reason") or ""), re.I) else (m["movement_type"] or "").replace("_", " ")
            rows.append(f"• {m['ingredient_name']} {'+' if ch > 0 else '−' if ch < 0 else ''}{fmt(abs(ch), u) if u else abs(ch)} · {tag}"
                        + (f" · order #{m['related_order_id']}" if m.get("related_order_id") else "") + (f" · {_ago(m['created_at'])}" if m.get("created_at") else ""))
        return "Recent stock activity:\n" + "\n".join(rows), {"count": len(mv)}

    if kind == "recipe":
        dish = _find_dish(text, dishes, parsed.get("item_ids"))
        if dish:
            if dish["status"] == "no_recipe":
                return f"{dish['name']} has no recipe yet. Add its ingredients on the Inventory page (Dish recipes).", {}
            return (f"Recipe for {dish['name']} (per serving): " + ", ".join(f"{r['name']} {fmt(r['quantity_per_serving'], r['unit'])}" for r in dish["ingredients"]) + ".",
                    {"dish": dish["name"]})
        miss = [x["name"] for x in dishes if x["status"] == "no_recipe"]
        return (f"{len(dishes) - len(miss)} of {len(dishes)} dishes have a recipe." + (f" Without one: {', '.join(miss[:6])}{'…' if len(miss) > 6 else ''}." if miss else " All dishes are covered."),
                {"with_recipe": len(dishes) - len(miss), "without": len(miss)})

    if kind == "ingredient":
        ing = _find_ingredient(text, ings)
        if not ing:
            return "I couldn't find that ingredient. Try “inventory overview” to see what's tracked.", {}
        f, st = fc.get(ing["id"], {}), status(ing)
        use = _dishes_using(dishes, ing["id"])
        line = f"{ing['name']}: {fmt(ing['quantity'], ing['unit'])} in stock (minimum {fmt(ing['minimum'], ing['unit'])}), {'OUT OF STOCK' if st == 'out' else 'low stock' if st == 'low' else 'healthy'}."
        if f.get("days_left") is not None:
            line += f" Usage ≈ {fmt(f['daily_use'], ing['unit'])}/day, about {f['days_left']} days left."
        if f.get("suggested_buy"):
            line += f" Suggested buy: {fmt(f['suggested_buy'], ing['unit'])}."
        if use:
            line += "\nUsed in: " + ", ".join(f"{x['name']} ({fmt(next(r['quantity_per_serving'] for r in x['ingredients'] if r['ingredient_id'] == ing['id']), ing['unit'])})" for x in use[:6]) + ("…" if len(use) > 6 else "")
        return line, {"ingredient": ing["name"], "quantity": ing["quantity"], "status": st}
    return compose("overview", text, parsed, d)


# ------------------------------------------------------------------ entry point used by the orchestrator
def run(ctx: dict, parsed: dict) -> dict:
    db, tracer = ctx["db"], ctx["tracer"]
    text = parsed.get("text") or ctx.get("message") or ""
    kind = parsed.get("kind") or (classify(text, has_dish=bool(parsed.get("item_ids"))) or {}).get("kind") or "overview"
    if parsed.get("servings") is None and kind == "simulate":
        m = re.search(r"\d{1,5}", text)
        parsed = {**parsed, "servings": int(m.group()) if m else 1}
    need = {"help": set(), "overview": {"dishes", "fc", "usage"}, "low": {"dishes"}, "shopping": {"fc"}, "dishes": {"dishes"}, "simulate": {"dishes"},
            "forecast": {"fc"}, "usage": {"usage"}, "activity": {"moves"}, "recipe": {"dishes"}, "ingredient": {"dishes", "fc"}}.get(kind, {"dishes", "fc", "usage"})
    action = {"help": "list_capabilities", "overview": "check_stock_levels", "low": "find_low_stock", "shopping": "build_shopping_list", "dishes": "check_dish_availability",
              "simulate": "simulate_order", "forecast": "forecast_days_left", "usage": "read_ingredient_usage", "activity": "read_stock_activity",
              "recipe": "read_recipes", "ingredient": "lookup_ingredient"}.get(kind, "check_stock_levels")
    with tracer.step("inventory", action, {"question": text, "kind": kind}) as s:
        data: dict = {}
        if kind != "help":
            data["ings"] = _load_ingredients(db)
            if "dishes" in need:
                data["dishes"] = _load_dishes(db)
            if "fc" in need:
                data["fc"] = _load_forecast(db, data["ings"])
            if "usage" in need:
                data["usage"] = _load_usage(db)
            if "moves" in need:
                data["moves"] = _load_moves(db)
        reply, payload = compose(kind, text, parsed, data)
        s["output"] = {"kind": kind, **{k: v for k, v in payload.items() if isinstance(v, (int, float, str, bool))}}
    return {"reply": reply, "owner_data": {"inventory": {"kind": kind, **payload}}}