"""Offline understanding engine v2.

Turns free-form messages (English, Hindi, Hinglish, typos, slang) into structured intents that the
orchestrator's deterministic handlers execute. Pipeline:

  normalize  ->  split into clauses  ->  per clause: menu questions / owner actions / owner queries
             ->  the original rule parser (agents.nlu)  ->  fuzzy dish resolution  ->  fallbacks

It is deliberately transparent and testable. It is NOT a language model: for truly open-ended
language the optional LLM planner (agents/llm_planner.py) can run first and this engine is the fallback.
"""
import difflib
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from agents import nlu
from agents.lexicon import CONCEPTS, KEYWORDS, PHRASES, STOP_NAME_WORDS, WORDS

ACTION_INTENTS = {"add_item", "remove_item", "set_quantity", "checkout", "show_cart", "set_order_type", "add_note", "clear_cart", "reorder", "order_status", "cancel_order"}
GENERIC_WORDS = set(CONCEPTS) | {"spicy", "mild", "hot", "classic", "fresh", "garden", "power", "new", "york", "white", "sauce", "french", "seasonal", "herbs", "bhara", "hara", "creamy", "plate", "with", "style"}
COMMON = set("""the a an is are was were be been am do does did can could would should will may might must have has had not no yes you your yours me my mine we our us it its this that these those
what which who whom whose when where why how all any some more most less least much many few other another each every both either neither one two three four five six seven eight nine ten
and or but if then else for from with without into onto over under above below between among about after before during until while at by in on of off out up down to as so than too very just only also
please thanks thank hello hi hey okay sure good great nice best better worst bad new old big small hot cold warm sweet sour salty bitter spicy mild plain fresh tasty yummy delicious
want need like love get give take bring send make made let know tell show see look find check think say said ask help try buy pay cost price total bill table food eat drink meal dish item items""".split())
CHAR_FIX = {"₹ ": "₹"}
PRE_PHRASES = [
    (r"₹?\s*(\d{2,5})\s*(?:ke andar|ke ander|tak ka|tak mein|tak me|tak|ke niche|ke neeche|se kam|ke bheetar|rupees ke andar|rupaye ke andar)\b", r" under \1 "),
    (r"\bbudget(?:\s+(?:hai|is|of|only|sirf|bas|about|around|max))*\s*₹?\s*(\d{2,5})\b|\b₹?\s*(\d{2,5})\s*(?:ka|ki|ke|wala)?\s*budget\b", lambda m: f" under {m.group(1) or m.group(2)} "),
    (r"\b(?:sirf|only|bas)\s+₹?\s*(\d{2,5})\s*(?:rupees|rupaye|rs)\b", r" under \1 "),
    (r"\b(?:upto|up to|max(?:imum)?|at most|not more than|less than|below|within|around|about)\s*₹?\s*(\d{2,5})\b", r" under \1 "),
    (r"₹\s*(\d)", r"₹\1"),
    (r"(\d+(?:\.\d+)?)\s*(?:percent|per cent|pct|prtishat|pratishat)", r"\1%"),
]
_PRE = [(re.compile(p), r) for p, r in PRE_PHRASES]
_PHR = [(re.compile(p), r) for p, r in PHRASES]


@dataclass
class Ctx:
    menu: list
    known: set
    dish_words: set
    ing_words: set
    names: dict
    df: Counter
    vocab: set
    by_id: dict = field(default_factory=dict)
    desc_words: set = field(default_factory=set)


def build_context(menu: list[dict]) -> Ctx:
    names, df, dish_words, ing_words, desc_words = {}, Counter(), set(), set(), set()
    for m in menu:
        desc_words.update(w for w in re.findall(r"[a-z]+", (m.get("description") or "").lower()) if len(w) > 3)
        ws = [w for w in re.findall(r"[a-z]+", m["name"].lower()) if w not in STOP_NAME_WORDS and len(w) > 2]
        names[m["id"]] = ws
        df.update(set(ws)); dish_words.update(ws)
        for ing in m.get("ingredients", []):
            ing_words.update(w for w in re.findall(r"[a-z]+", ing.lower()) if len(w) > 2)
    vocab = set()
    for m in menu:
        for ing in m.get("ingredients", []):
            ing = ing.lower().strip(); vocab.add(ing); vocab.update(w for w in re.findall(r"[a-z]+", ing) if len(w) > 2)
    known = set(KEYWORDS) | dish_words | ing_words | set(CONCEPTS)
    return Ctx(menu, known, dish_words, ing_words, names, df, vocab, {m["id"]: m for m in menu}, desc_words)


# ------------------------------------------------------------------ normalisation
def normalize(text: str, ctx: Ctx) -> str:
    t = nlu.normalize_hindi(unicodedata.normalize("NFKC", text)).lower().replace("’", "'")
    t = re.sub(r"[^\w\s₹%'/.\-?+&,;:#]", " ", t)
    for rx, rep in _PRE:
        t = rx.sub(rep, t)
    for rx, rep in _PHR:
        t = rx.sub(rep, t)
    toks = re.findall(r"₹?\d+(?:\.\d+)?%?|[a-z]+(?:'[a-z]+)?|[?,;]", t)
    out: list[str] = []
    for tok in toks:
        mapped = WORDS.get(tok, tok)
        out.extend(mapped.split())
    # "do" before a food word means the number two ("do pizza"); otherwise keep the English verb.
    for i, tok in enumerate(out[:-1]):
        if tok == "do" and out[i + 1] in ctx.dish_words | {"pizza", "coffee", "tea", "burger", "biryani", "naan", "roti", "paneer"}:
            out[i] = "2"
    known_list = sorted(ctx.known)
    fixed = []
    for tok in out:
        if tok.isalpha() and len(tok) >= 5 and tok not in ctx.known and tok not in COMMON:
            if tok.endswith("s") and tok[:-1] in ctx.known:
                tok = tok[:-1]
            else:
                cand = [k for k in difflib.get_close_matches(tok, known_list, n=3, cutoff=0.8) if k[0] == tok[0] and abs(len(k) - len(tok)) <= 1]
                if cand:
                    tok = cand[0]
        fixed.append(tok)
    return " ".join(fixed).replace(" ?", " ?").strip()


def split_clauses(norm: str) -> list[str]:
    parts = re.split(r"\s*(?:\band then\b|\bthen\b|\band also\b|\balso\b|\bplus\b|\band\b|[;,]|\bbut\b)\s*", norm)
    return [p.strip(" ?") for p in parts if p and p.strip(" ?")]


# ------------------------------------------------------------------ dish resolution
def _idf(ctx: Ctx, w: str) -> float:
    return math.log(1 + len(ctx.menu) / max(1, ctx.df.get(w, 1)))


def resolve_dishes(t: str, ctx: Ctx, only_ids: list[int] | None = None) -> dict:
    tokens = re.findall(r"[a-z]+", t)
    tokset = set(tokens)
    long_tokens = [x for x in tokens if len(x) >= 5]
    best: list[tuple[float, int, str]] = []
    weak: list[tuple[float, int, set]] = []
    for m in ctx.menu:
        if only_ids is not None and m["id"] not in only_ids:
            continue
        ws = ctx.names[m["id"]]
        if not ws:
            continue
        if m["name"].lower() in t:
            best.append((1.0, m["id"], "full")); continue
        matched = {w for w in ws if w in tokset or (len(w) >= 5 and difflib.get_close_matches(w, long_tokens, n=1, cutoff=0.86))}
        if not matched:
            continue
        cover = sum(_idf(ctx, w) for w in matched) / sum(_idf(ctx, w) for w in ws)
        specific = {w for w in matched if w not in GENERIC_WORDS}
        unique = any(ctx.df[w] == 1 and len(w) >= 4 for w in specific)
        if specific and (cover > 0.55 or unique):
            best.append((cover if cover < 1 else 1.0, m["id"], "match"))
        elif specific and cover >= 0.15:
            weak.append((cover, m["id"], specific))
    best.sort(key=lambda x: (-x[0], x[1]))
    if best:
        top = best[0][0]
        ties = [b for b in best if abs(b[0] - top) < 0.05 and top < 1.0]
        if len(ties) > 1 and not any(b[2] == "full" for b in best):
            return {"ids": [], "ambiguous": [b[1] for b in ties][:4]}
        return {"ids": [b[1] for b in best if b[0] >= top - 0.05][:3] if top == 1.0 else [best[0][1]], "ambiguous": []}
    if weak:
        words = set.intersection(*[w[2] for w in weak]) if len(weak) > 1 else weak[0][2]
        if words:
            return {"ids": [], "ambiguous": [w[1] for w in sorted(weak, key=lambda x: (-x[0], x[1]))][:4]}
    return {"ids": [], "ambiguous": []}


# ------------------------------------------------------------------ helpers
def _numbers(t: str) -> list[float]:
    return [float(x) for x in re.findall(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w%])", t.replace("₹", " "))]


def _is_question(t: str) -> bool:
    return "?" in t or bool(re.match(r"^(what|which|how|is|are|does|do|can|could|will|would|any|tell|explain|describe|who|where|when)\b", t))


def food_relevant(t: str, ctx: Ctx) -> bool:
    toks = set(re.findall(r"[a-z]+", t))
    base = {"food", "eat", "hungry", "meal", "snack", "dish", "dishes", "menu", "recommend", "suggest", "something", "anything", "options", "vegetarian", "vegan", "spicy",
            "sweet", "cheap", "cheaper", "budget", "under", "protein", "healthy", "order", "lunch", "dinner", "breakfast", "tasty", "quick", "popular", "dessert", "drinks", "hot", "cold"}
    return bool(toks & (base | ctx.dish_words | ctx.ing_words | set(CONCEPTS)))


def extract_recommend_extras(t: str, ctx: Ctx, prefs: dict) -> dict:
    """Descriptors (creamy, light ...), required ingredients and list size for a discovery request."""
    toks = re.findall(r"[a-z]+", t)
    extras: dict = {}
    cat_words = {"dessert": "Desserts", "desserts": "Desserts", "drinks": "Drinks", "drink": "Drinks", "beverage": "Drinks", "beverages": "Drinks", "breakfast": "Breakfast",
                 "salad": "Salads", "salads": "Salads", "bowl": "Bowls", "bowls": "Bowls", "starter": "Starters", "starters": "Starters", "appetizer": "Starters", "appetizers": "Starters",
                 "mains": "Main Course", "main": "Main Course", "dinner": "Main Course"}
    if "category" not in prefs:
        cats = {cat_words[w] for w in toks if w in cat_words}
        if len(cats) == 1:
            extras["category"] = cats.pop()
    desc = [w for w in dict.fromkeys(toks) if w in CONCEPTS and w not in cat_words and w not in {"tasty", "good", "meal", "lunch"}]
    if desc:
        extras["descriptors"] = desc[:4]
    inc = []
    for i, w in enumerate(toks):
        if w in ctx.ing_words and w not in {"spices", "salt", "oil", "sauce"} and w not in cat_words and not any(x in {"no", "without", "avoid", "except", "allergic"} for x in toks[max(0, i - 2):i]):
            inc.append(w)
    if inc:
        extras["include_ingredients"] = list(dict.fromkeys(inc))[:3]
    if re.search(r"\b(all|every|full|entire|list|options|everything|menu)\b", t):
        extras["list_all"] = True
    if re.search(r"\bquick\b", t):
        extras["prefer_fast"] = True
    return extras


# ------------------------------------------------------------------ menu questions
def detect_menu_qa(t: str, ctx: Ctx, state: dict, role: str = "customer") -> dict | None:
    q = _is_question(t)
    r = resolve_dishes(t, ctx)
    ids = r["ids"] or r["ambiguous"]
    last = (state.get("last_shown") or [])
    ref = bool(re.search(r"\b(it|its|this|that|first|second|third|last one)\b", t)) and not ids
    if ref and len(last) == 1:
        ids = [last[0]]
    base = {"intent": "menu_qa", "text": t, "item_ids": ids[:3], "ambiguous": bool(r["ambiguous"] and not r["ids"])}
    has_add = re.search(r"\b(add|remove|place|checkout|cart|cancel)\b", t)
    if re.search(r"\b(compare|difference|versus|vs)\b|\bwhich is better\b|\b(?:or)\b", t) and q is not None:
        parts = re.split(r"\b(?:vs|versus|or|and|between|compare)\b", t)
        found = []
        for p in parts:
            rr = resolve_dishes(p, ctx)
            for i in (rr["ids"][:1] or rr["ambiguous"][:2]):
                if i not in found:
                    found.append(i)
        if len(found) >= 2 and not has_add:
            return {**base, "kind": "compare", "item_ids": found[:3], "ambiguous": False}
    if re.search(r"\bcheapest\b|\bmost expensive\b", t) and not has_add:
        return {**base, "kind": "superlative", "which": "cheapest" if "cheapest" in t else "priciest", "item_ids": [],
                "prefs": _qa_prefs(t, ctx)}
    if re.search(r"\bpopular dishes\b|\btop selling\b", t) and not re.search(r"\b(revenue|sales|week|month|today|yesterday|last|how many)\b", t):
        return {**base, "kind": "popular", "item_ids": []}
    if re.search(r"\bshow menu\b|\bfull menu\b|\bwhole menu\b|^menu\??$", t):
        return {**base, "kind": "overview", "item_ids": []}
    if not ids or has_add:
        if re.search(r"\b(calories?|kcal|nutrition|nutritional|macros|carbs|how healthy)\b", t) and not has_add:
            return {**base, "kind": "nutrition"}
        if re.search(r"\ballerg\w*\b|\bnut[- ]?free\b|\bgluten[- ]?free\b|\bcontain(?:s)? (?:nuts|gluten|dairy|egg)", t) and q and not has_add:
            return {**base, "kind": "allergy"}
        return None
    if re.search(r"\b(calories?|kcal|nutrition|nutritional|macros|carbs|how healthy)\b", t):
        return {**base, "kind": "nutrition"}
    if re.search(r"\b(?:any|no|with|have|has|contains?|containing)\s+(?:nuts?|peanuts?|gluten|dairy|eggs?|soy|shellfish)\b|\ballerg\w*|\b(?:nut|gluten|dairy)[- ]?free\b", t) and not has_add:
        return {**base, "kind": "allergy"}
    if re.search(r"\bprice\b|\bcost\b|\bhow much\b|\brate\b", t) and not re.search(r"\b(set|change|update|increase|decrease|reduce|raise|lower|make)\b", t) and not ((_numbers(t) or re.search(r"\d\s*%", t)) and not q):
        return {**base, "kind": "price"}
    if re.search(r"\bhow spicy\b|\bspice level\b|\b(?:is|are) (?:it|this|that|.+?) (?:spicy|hot|mild)\b|\bspicy\b.*\?|\bmirch\b", t) and q:
        return {**base, "kind": "spice"}
    if re.search(r"\bingredients?\b|what'?s in\b|what is in\b|made (?:of|with|from)\b|\bcontains?\b|what goes in\b|\bwhat (?:is|are) .* made\b", t):
        return {**base, "kind": "ingredients"}
    if re.search(r"\b(calories?|kcal|nutrition|nutritional|protein|macros|carbs|how healthy)\b", t) and q:
        return {**base, "kind": "nutrition"}
    if re.search(r"\ballerg\w*\b|\bnut[- ]?free\b|\bgluten[- ]?free\b|\bdairy[- ]?free\b|\bcontain(?:s)? (?:nuts|gluten|dairy|egg)", t):
        return {**base, "kind": "allergy"}
    if re.search(r"\b(?:is|are) (?:it|this|that|.+?) (vegetarian|vegan|non-vegetarian)\b", t) and q:
        return {**base, "kind": "diet"}
    if re.search(r"\bavailable\b|\bdo you (?:have|serve)\b|\bis there\b|\bgot any\b|\bsold out\b|\bin stock\b", t) and not re.search(r"\b(mark|make|set|turn|put|switch|enable|disable)\b", t) and not (_numbers(t) and not q) and not (role == "owner" and not q and re.search(r"\b(sold out|unavailable|out of stock)\b", t)):
        return {**base, "kind": "availability"}
    if q and re.match(r"^(what|tell|describe|explain|which)\b|\bwhat(?:'s| is| are)\b", t) and not re.search(r"\b(recommend|suggest|show|options)\b", t):
        return {**base, "kind": "describe"}
    return None


def _qa_prefs(t: str, ctx: Ctx) -> dict:
    p: dict = {}
    if "non-vegetarian" in t:
        p["diet"] = "non-vegetarian"
    elif "vegan" in t:
        p["diet"] = "vegan"
    elif "vegetarian" in t:
        p["diet"] = "vegetarian"
    p.update({k: v for k, v in extract_recommend_extras(t, ctx, {}).items() if k == "category"})
    return p


# ------------------------------------------------------------------ owner actions + queries
def detect_owner(t: str, ctx: Ctx) -> dict | None:
    r = resolve_dishes(t, ctx)
    ids = r["ids"] or r["ambiguous"]
    nums = _numbers(t)
    pct = re.search(r"(\d+(?:\.\d+)?)\s*%", t)
    base = {"text": t, "item_ids": ids[:1], "ambiguous": bool(r["ambiguous"] and not r["ids"]), "ambiguous_ids": (r["ambiguous"] if not r["ids"] else [])}
    price_word = re.search(r"\b(price|prices|rate|cost)\b", t)
    change_verb = re.search(r"\b(set|change|update|make|increase|decrease|reduce|raise|lower|hike|cut|drop|revise|badha|badhao)\b", t)
    dir_word = re.search(r"\b(cheaper|lower|reduce|decrease|discount|costlier|dearer|expensive|increase|raise|hike)\b", t)
    if ids and pct and dir_word and not price_word and not _is_question(t):
        v = float(pct.group(1))
        return {**base, "intent": "owner_price", "delta_pct": -v if re.search(r"\b(cheaper|lower|reduce|decrease|discount)\b", t) else v}
    if ids and price_word and (change_verb or ((nums or pct) and not _is_question(t))) and (nums or pct):
        down = bool(re.search(r"\b(decrease|reduce|lower|cut|drop|less|down|discount)\b", t))
        up = bool(re.search(r"\b(increase|raise|hike|up|badha|badhao|more)\b", t))
        if pct:
            v = float(pct.group(1))
            return {**base, "intent": "owner_price", "delta_pct": -v if down else v}
        if (up or down) and re.search(r"\bby\b", t):
            return {**base, "intent": "owner_price", "delta_abs": -int(nums[-1]) if down else int(nums[-1])}
        return {**base, "intent": "owner_price", "price": int(nums[-1])}
    if ids and re.search(r"\bstock\b|\brestock\b|\bunits?\b|\bportions?\b", t) and nums and not _is_question(t):
        delta = bool(re.search(r"\b(add|restock|increase|plus|more|received|got)\b|\+", t))
        return {**base, "intent": "owner_stock", "stock": int(nums[-1]), "delta": delta}
    if ids and (re.search(r"\bmenu\b", t) and re.search(r"\b(remove|delete|archive|discontinue|hide|drop|delist|take|off)\b", t) or re.search(r"\bdelist\b|\bdiscontinue\b|\bstop (?:selling|serving)\b", t)):
        return {**base, "intent": "owner_archive"}
    off = re.search(r"\b(unavailable|not available|sold out|out of stock|disable|disabled|turn off|switch off|hide|disable)\b", t)
    on = re.search(r"\b(enable|enabled|back in stock|resume|restart|turn on|switch on|bring back|put back|restore|relist|re-?enable|reactivate)\b", t) or (re.search(r"\bavailable\b", t) and re.search(r"\b(make|mark|set|put|turn)\b", t))
    if ids and (off or on) and (re.search(r"\b(mark|make|set|turn|switch|put|disable|enable|resume|restart|hide)\b", t) or not _is_question(t)) and not re.search(r"\b(do you|is there|can i|can we|have)\b", t):
        return {**base, "intent": "owner_availability", "available": bool(on and not off)}
    if re.search(r"\balerts?\b|\bwarnings?\b|\bwhat needs attention\b|\bany problems?\b|\bissues?\b|\banything wrong\b|\bwhat'?s wrong\b|\bsomething wrong\b|\bany trouble\b|\bneeds? my attention\b", t):
        return {"intent": "owner_query", "kind": "alerts", "text": t}
    if re.search(r"\b(briefing|brief|morning report|good morning report|daily report)\b", t):
        return {"intent": "owner_query", "kind": "briefing", "text": t}
    if re.search(r"\bsimulat\w*\b|\bstress test\b|\bwhat if\b.*\borders?\b|\brush test\b", t):
        o = re.search(r"(\d+)\s*orders?", t); m = re.search(r"(?:in|within|over)\s*(\d+)\s*(?:min|minutes?)", t); s = re.search(r"(\d+)\s*(?:stations?|cooks?|chefs?)", t)
        return {"intent": "owner_query", "kind": "simulate", "text": t, "orders": int(o.group(1)) if o else 30, "minutes": int(m.group(1)) if m else 10, "stations": int(s.group(1)) if s else None}
    if re.search(r"\bforecast\b|\bpredict\w*\b|\bexpected orders\b|\bhow busy will\b|\bstaffing\b|\bhow many (?:cooks|staff|chefs)\b", t):
        return {"intent": "owner_query", "kind": "forecast", "text": t}
    if re.search(r"\bcombos?\b|\bbought together\b|\bgo together\b|\bpair(?:s|ing)?\b|\bfrequently ordered\b", t):
        return {"intent": "owner_query", "kind": "combos", "text": t}
    if re.search(r"\bmenu engineering\b|\bwhich dishes should i (?:remove|drop|promote|keep)\b|\bunderperform\w*\b|\bunderperforming dishes\b", t):
        return {"intent": "owner_query", "kind": "menu_engineering", "text": t}
    if re.search(r"\btables?\b", t) and re.search(r"\b(free|empty|occupied|status|busy|available|taken)\b", t) and not re.search(r"\btable \d+\b", t):
        return {"intent": "owner_query", "kind": "floor", "text": t}
    return None


# ------------------------------------------------------------------ per-clause understanding
@dataclass
class Plan:
    intents: list
    normalized: str
    engine: str = "rules"
    notes: list = field(default_factory=list)


UNKNOWN_HINT = {"intent": "unknown"}


def understand_clause(c: str, state: dict, ctx: Ctx, role: str, prev: dict | None, whole: bool) -> dict:
    pending = (state.get("pending") or {}).get("type")
    # an answer to a question we just asked keeps priority
    if pending in ("confirm_order", "offer_item", "confirm_cancel", "owner_confirm"):
        p = nlu.parse_message(c, state, ctx.menu, ctx.vocab)
        if p["intent"] in ("confirm_yes", "decline"):
            return p
    if not pending or pending not in ("confirm_order", "confirm_cancel"):
        if role == "owner" and re.search(r"\btop\s*\d*\s*(?:dishes|items|sellers)\b|\bbest sellers?\b|\bworst (?:dishes|sellers)\b|\btop selling\b|\bnever sell\b", c):
            return {"intent": "analytics", "text": c}
        qa = detect_menu_qa(c, ctx, state, role)
        if qa:
            return qa
    own = detect_owner(c, ctx)
    if own:
        return own
    if role == "owner" and re.search(r"\btop\s*\d*\s*(?:dishes|items|sellers)\b|\bbest sellers?\b|\bworst (?:dishes|sellers)\b", c):
        return {"intent": "analytics", "text": c}
    if not pending and re.match(r"^(?:yes\s+)?(?:place|confirm|send|submit|finali[sz]e|go ahead|proceed)(?:\s+(?:it|that|this|now|order))?$|^yes go ahead$", c):
        return {"intent": "checkout", "text": c}
    p = nlu.parse_message(c, state, ctx.menu, ctx.vocab)
    intent = p["intent"]
    r = resolve_dishes(c, ctx)
    add_words = re.search(r"\b(add|want|need|give|get|bring|send|take|have|buy|order|grab|pick|i'?ll have|i will have|i'?d like|i would like|would like|can i (?:have|get)|could i (?:have|get)|may i have|let me (?:have|get))\b", c)
    if state.get("last_order_id") and re.search(r"\bwhere(?:'s| is)\b.*\b(food|order|meal|dish)\b|\bhow much longer\b|\bwhen (?:will|is)\b.*\b(ready|come|arrive|here)\b|\bis (?:it|my food|my order) ready\b|\bready yet\b", c):
        return {"intent": "order_status", "text": c}
    if re.search(r"\b(?:customers?|guests?|people|diners)\b.*\b(?:saying|say|think|feel|feedback|reviews?|complain\w*|rate|rating)\b|\bwhat are (?:customers|guests|people) (?:saying|thinking)\b", c):
        return {"intent": "feedback_summary", "text": c}
    m_allergy = re.search(r"\b(?:allergic to|allergy to|can'?t eat|cannot eat|don'?t eat|do not eat|avoid|intolerant to)\s+([a-z]+)", c)
    if m_allergy and (food_relevant(c, ctx) or re.search(r"\b(what|show|anything|something|options|suggest|recommend)\b", c)) and not re.search(r"\b(add|remove)\b", c):
        term = m_allergy.group(1).rstrip("s") if m_allergy.group(1).endswith("s") and len(m_allergy.group(1)) > 3 else m_allergy.group(1)
        return {"intent": "recommend", "text": c, "prefs": extract_recommend_extras(c, ctx, {}), "exclusions": [term] if term in ctx.vocab else [], "exclude_terms": [term],
                "wants_other": False, "cheaper": False, "allergy": True, "relative_spice": False}
    words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
    m_qty = re.search(r"\b(?:change|make|set|update|switch)\b.*?\b(?:to|into|that|it)?\s*(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\s*$", c)
    if m_qty and state.get("cart") and not re.search(r"\b(price|stock)\b", c):
        rr = resolve_dishes(c, ctx)
        q = m_qty.group(1)
        return {"intent": "set_quantity", "quantity": int(q) if q.isdigit() else words[q], "item_ids": rr["ids"][:1], "last": not rr["ids"], "text": c}

    qty_only = bool(re.match(r"^(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\b", c)) and not _is_question(c)
    if r["ambiguous"] and not r["ids"] and re.search(r"\b(vegetarian|vegan|non-vegetarian)\b", c):
        want = "non-vegetarian" if "non-vegetarian" in c else "vegan" if "vegan" in c else "vegetarian"
        keep = [i for i in r["ambiguous"] if want in [x.lower() for x in ctx.by_id[i].get("dietary_tags", [])] and not (want == "vegetarian" and "non-vegetarian" in [x.lower() for x in ctx.by_id[i].get("dietary_tags", [])])]
        if len(keep) == 1:
            r = {"ids": keep, "ambiguous": []}
    remove_words = re.search(r"\b(remove|delete|drop|take out|get rid of|skip)\b", c)
    if r["ids"] and remove_words and not re.search(r"\bmenu\b", c) and (state.get("cart") or role != "owner"):
        return {"intent": "remove_item", "item_ids": r["ids"][:1], "ordinal": None, "last": False, "text": c}
    if re.search(r"\bcancel\b", c) and re.search(r"\border(?:ed)?\b", c) and not r["ids"]:
        return {"intent": "cancel_order", "text": c}
    if intent in ("add_item", "remove_item", "set_quantity", "show_item") or (intent in ("recommend", "general", "yes_no_context") and (r["ids"] or r["ambiguous"])):
        if (r["ids"] or r["ambiguous"]) and intent in ("recommend", "general", "show_item", "yes_no_context") and qty_only and not add_words:
            add_words = True
        if r["ids"] and intent in ("recommend", "general", "show_item", "yes_no_context") and (add_words or (prev and prev["intent"] == "add_item")) and intent != "remove_item":
            p = {**p, "intent": "add_item", "quantity": p.get("quantity") or nlu._quantity(c), "item_ids": r["ids"][:1], "ordinal": None, "wants_all": False}
        elif r["ids"]:
            if p["intent"] in ("general", "yes_no_context") or (p["intent"] == "recommend" and set(p.get("prefs") or {}) <= {"diet"} and not p.get("exclusions")):
                p = {"intent": "show_item", "item_ids": r["ids"][:1], "text": c}
            else:
                p["item_ids"] = r["ids"][:1]
        elif r["ambiguous"]:
            if p["intent"] in ("add_item", "remove_item", "set_quantity") or add_words:
                p = {**p, "intent": "add_item" if p["intent"] not in ("remove_item", "set_quantity") else p["intent"], "ambiguous_ids": r["ambiguous"], "item_ids": [], "quantity": p.get("quantity") or nlu._quantity(c)}
            else:
                p = {"intent": "recommend", "text": c, "prefs": {}, "exclusions": [], "candidate_ids": r["ambiguous"], "wants_other": False, "cheaper": False, "allergy": False, "relative_spice": False}
    if p["intent"] == "recommend":
        prefs = p.get("prefs") or {}
        extras = extract_recommend_extras(c, ctx, prefs)
        p = {**p, "prefs": {**prefs, **extras}}
        weak = not (prefs or p.get("exclusions") or p.get("wants_other") or p.get("cheaper") or extras or p.get("candidate_ids"))
        if weak and not food_relevant(c, ctx):
            p = {"intent": "unknown", "text": c}
    if p["intent"] in ("general", "yes_no_context", "empty") or p["intent"] == "unknown":
        low = {"thanks": "thanks", "bye": "bye", "hello": "greet"}
        toks = set(c.split())
        for k, v in low.items():
            if k in toks and len(toks) <= 4:
                return {"intent": "chitchat", "kind": v, "text": c}
        if re.search(r"\b(who are you|what are you|are you (?:a )?(?:bot|ai|human|robot|real)|your name|who made you)\b", c):
            return {"intent": "chitchat", "kind": "identity", "text": c}
        if re.search(r"\bhow are you\b|\bwhat'?s up\b|\bhow do you do\b|\bhow(?:'s| is) it going\b", c):
            return {"intent": "chitchat", "kind": "howareyou", "text": c}
        if p["intent"] == "yes_no_context":
            return p
        extras0 = extract_recommend_extras(c, ctx, {})
        if extras0 and (extras0.get("descriptors") or extras0.get("category") or extras0.get("include_ingredients")):
            return {"intent": "recommend", "text": c, "prefs": extras0, "exclusions": [], "wants_other": False, "cheaper": False, "allergy": False, "relative_spice": False}
        free = [w for w in dict.fromkeys(re.findall(r"[a-z]{4,}", c)) if w not in COMMON and w not in {"show", "want", "dish", "dishes", "food", "menu", "give", "something"}]
        free = [w for w in free if w in ctx.dish_words or w in ctx.ing_words or w in ctx.desc_words]      # words the menu knows about
        if free:
            return {"intent": "recommend", "text": c, "prefs": {"free_terms": free[:5], **extract_recommend_extras(c, ctx, {})}, "exclusions": [], "wants_other": False, "cheaper": False, "allergy": False, "relative_spice": False, "fallback_search": True}
        return {"intent": "unknown", "text": c}
    return p


def understand(text: str, state: dict, menu: list[dict], role: str = "customer", ctx: Ctx | None = None) -> Plan:
    ctx = ctx or build_context(menu)
    pending = (state.get("pending") or {}).get("type")
    if pending == "ask_name":                       # never rewrite a person's name
        return Plan([nlu.parse_message(text, state, menu, ctx.vocab)], text)
    norm = normalize(text, ctx)
    if not norm:
        return Plan([{"intent": "empty", "text": ""}], norm)
    if pending == "choose_item":
        ids = list(state.get("last_shown") or [])
        o = nlu._ordinal(norm)
        if o:
            return Plan([{"intent": "add_item", "quantity": None, "item_ids": [], "ordinal": o, "text": norm}], norm)
        if re.search(r"\b(both|all)\b", norm):
            return Plan([{"intent": "add_item", "quantity": None, "item_ids": [], "ordinal": None, "wants_all": True, "text": norm}], norm)
        toks = set(re.findall(r"[a-z]+", norm))
        diet = "non-vegetarian" if re.search(r"\bnon-vegetarian\b|\bchicken\b|\bfish\b", norm) else "vegetarian" if "vegetarian" in toks else None
        scored = []
        for i in ids:
            m = ctx.by_id.get(i)
            if not m:
                continue
            s = sum(1 for w in ctx.names[i] if w in toks or difflib.get_close_matches(w, list(toks), n=1, cutoff=0.85))
            if diet and diet in [x.lower() for x in m.get("dietary_tags", [])]:
                s += 1
            if diet == "vegetarian" and "non-vegetarian" in [x.lower() for x in m.get("dietary_tags", [])]:
                s -= 2
            scored.append((s, i))
        scored.sort(reverse=True)
        if scored and scored[0][0] > 0 and (len(scored) == 1 or scored[0][0] > scored[1][0]):
            return Plan([{"intent": "add_item", "quantity": None, "item_ids": [scored[0][1]], "ordinal": None, "text": norm}], norm)
    clauses = split_clauses(norm) or [norm]
    intents: list[dict] = []
    for c in clauses:
        intents.append(understand_clause(c, state, ctx, role, intents[-1] if intents else None, len(clauses) == 1))
    merged: list[dict] = []
    for p in intents:
        if merged and p["intent"] == "set_order_type" and merged[-1]["intent"] == "set_order_type":
            merged[-1] = {**merged[-1], "table_number": p.get("table_number") or merged[-1].get("table_number"), "order_type": "dine_in" if (p.get("table_number") or "dine_in" in (p["order_type"], merged[-1]["order_type"])) else p["order_type"]}
        else:
            merged.append(p)
    intents = merged
    for i in range(len(intents) - 2, -1, -1):
        if intents[i]["intent"] == "show_item" and intents[i + 1]["intent"] in ("add_item", "checkout", "set_order_type") and intents[i].get("item_ids"):
            intents[i] = {**intents[i], "intent": "add_item", "quantity": nlu._quantity(clauses[i]), "ordinal": None, "wants_all": False}
    if len(intents) > 1 and not all(p["intent"] in ACTION_INTENTS for p in intents):
        intents = [understand_clause(norm, state, ctx, role, None, True)]
    for p in intents:                                # notes go to the kitchen exactly as the guest wrote them
        if p["intent"] == "add_note":
            m = re.search(r"(?:note|notes|special instructions?|instructions?)\s*[:\-]\s*(.+)$", text, re.I)
            if m:
                p["note"] = m.group(1).strip()[:200]
    return Plan(intents, norm)
