"""Break-it testing and X-ray, both deterministic and honest: every number comes from running the real engine."""
import difflib
import random
import re
from collections import Counter

from agents.evaluation import STATES, check, plain
from agents.understanding import (WORDS, aliases_matching, build_context, normalize, resolve_dishes, split_clauses, understand, understand_clause, _idf)

PRE_FILL = ["umm", "uh", "bhai", "yaar", "ok so", "actually", "hey", "hi", "listen", "arre"]
POST_FILL = ["please", "plz", "thanks", "na", "yaar", "bhai", "ji", "thank you"]
RAMBLE_PRE = ["so my friends are coming over and we are really hungry,", "sorry to bother you but", "i have been thinking and", "quick question,", "okay so basically"]
RAMBLE_POST = ["that would be great, thanks a lot", "just let me know", "if that is okay", "sorry for the trouble"]
EMOJI = ["🙏", "😊", "🍕", "🔥", "👍"]
NUMW = {"1": "one", "2": "two", "3": "three", "4": "four", "5": "five"}


def _typo(t: str, rng: random.Random) -> str:
    words = t.split(" ")
    idx = [i for i, w in enumerate(words) if w.isalpha() and len(w) >= 5]
    for i in rng.sample(idx, min(len(idx), 2 if len(words) > 6 else 1)):
        w = words[i]; k = rng.randrange(1, len(w) - 1); mode = rng.choice(["swap", "drop", "double"])
        words[i] = w[:k] + w[k + 1] + w[k] + w[k + 2:] if mode == "swap" and k + 2 <= len(w) else w[:k] + w[k + 1:] if mode == "drop" else w[:k] + w[k] + w[k:]
    return " ".join(words)


def _shout(t: str, rng: random.Random) -> str:
    m = rng.choice(["upper", "upper", "title", "alt"])
    return t.upper() if m == "upper" else t.title() if m == "title" else "".join(c.upper() if i % 2 else c.lower() for i, c in enumerate(t))


def _fill(t: str, rng: random.Random) -> str:
    return f"{rng.choice(PRE_FILL)} {t} {rng.choice(POST_FILL)}"


def _voice(t: str, rng: random.Random) -> str:
    w = re.sub(r"[^\w\s]", " ", t.lower()).split()
    w = [NUMW.get(x, x) for x in w]
    if len(w) > 2:
        w.insert(rng.randrange(1, len(w)), rng.choice(["uh", "um", "hmm"]))
    j = rng.randrange(len(w)); w.insert(j, w[j]) if len(w[j]) <= 4 and w[j].isalpha() else None
    return " ".join(w)


def _ramble(t: str, rng: random.Random) -> str:
    return f"{rng.choice(RAMBLE_PRE)} {t}, {rng.choice(RAMBLE_POST)}"


def _emoji(t: str, rng: random.Random) -> str:
    return f"{t} {rng.choice(EMOJI)}" if rng.random() < .6 else f"{rng.choice(EMOJI)} {t}"


def _spacing(t: str, rng: random.Random) -> str:
    return "  ".join(t.split(" ")) + rng.choice(["!!", "...", " ??", " !!!"])


PERTURBATIONS = [
    ("Typos", "one or two misspelled words", _typo), ("SHOUTING and odd capitals", "caps lock and mixed case", _shout),
    ("Filler words", "umm, bhai, please, plz, yaar...", _fill), ("Voice style", "no punctuation, number words, stumbles", _voice),
    ("Rambling", "a long friendly intro and outro", _ramble), ("Emoji", "emoji at the start or end", _emoji), ("Messy spacing", "extra spaces and punctuation", _spacing),
]


def _primary(plan) -> str:
    return plan.intents[0]["intent"] if plan.intents else "unknown"


def pool() -> list[dict]:
    from agents.eval_data.dev_set import DEV
    from agents.eval_data.heldout_set import HELD
    from agents.eval_data.set_b import SET_B
    from agents.eval_data.set_c import SET_C
    seen, out = set(), []
    for c in DEV + HELD + SET_B + SET_C:
        k = (c["t"], c.get("role", "customer"), c.get("state", "empty"))
        if k not in seen:
            seen.add(k); out.append(c)
    return out


def stress(menu: list[dict], seed: int = 7) -> dict:
    """Take sentences the assistant understands perfectly, make them messy in 7 ways, and see what survives."""
    ctx = build_context(menu)
    base_ok = []
    for c in pool():
        plan = understand(c["t"], dict(STATES[c.get("state", "empty")]), menu, c.get("role", "customer"), ctx)
        if check(c, plan, menu)[0]:
            base_ok.append(c)
    rng = random.Random(seed)
    per, confusion = [], Counter()
    examples_conf: dict = {}
    total_pass = total_all = 0
    for name, desc, fn in PERTURBATIONS:
        passed, fails = 0, []
        for c in base_ok:
            noisy = fn(c["t"], rng)
            plan = understand(noisy, dict(STATES[c.get("state", "empty")]), menu, c.get("role", "customer"), ctx)
            ok, why = check({**c, "t": noisy}, plan, menu)
            if ok:
                passed += 1
            else:
                got = _primary(plan)
                exp = c["seq"][0] if "seq" in c else (c["expect"] if isinstance(c["expect"], str) else c["expect"][0])
                confusion[(exp, got)] += 1
                examples_conf.setdefault((exp, got), (c["t"], noisy))
                fails.append({"orig": c["t"], "noisy": noisy, "expected": plain(exp), "got": " + ".join(plain(i["intent"]) for i in plan.intents) or "nothing"})
        n = len(base_ok)
        total_pass += passed; total_all += n
        per.append({"name": name, "desc": desc, "total": n, "passed": passed, "pct": round(100 * passed / n, 1) if n else 0, "examples": fails[:6]})
    conf = [{"expected": plain(e), "got": plain(g), "count": k, "orig": examples_conf[(e, g)][0], "noisy": examples_conf[(e, g)][1]} for (e, g), k in confusion.most_common(12)]
    return {"seed": seed, "sentences": len(base_ok), "tests": total_all, "passed": total_pass, "resilience_pct": round(100 * total_pass / total_all, 1) if total_all else 0,
            "perturbations": sorted(per, key=lambda p: p["pct"]), "confusions": conf}


# ------------------------------------------------------------------ X-ray
ROUTES = {"recommend": ["kitchen", "menu"], "menu_qa": ["menu"], "add_item": ["order"], "remove_item": ["order"], "set_quantity": ["order"], "checkout": ["order", "kitchen"],
          "cancel_order": ["order"], "kitchen_status": ["kitchen"], "order_status": ["tracking"], "give_feedback": ["feedback"], "feedback_summary": ["feedback"],
          "inventory": ["inventory"], "analytics": ["intelligence"], "owner_query": ["intelligence"], "owner_price": ["menu"], "owner_availability": ["menu"],
          "owner_stock": ["inventory"], "owner_archive": ["menu"], "reorder": ["order"], "confirm_yes": ["order", "kitchen"]}


def _tok(s: str) -> list[str]:
    return re.findall(r"[\w₹%']+", s.lower())


def xray(text: str, state: dict, menu: list[dict], role: str) -> dict:
    ctx = build_context(menu)
    norm = normalize(text, ctx)
    raw, new = _tok(text), norm.split()
    steps = []
    for op, a0, a1, b0, b1 in difflib.SequenceMatcher(None, raw, new, autojunk=False).get_opcodes():
        a, b = raw[a0:a1], new[b0:b1]
        if op == "equal":
            steps += [{"raw": w, "now": w, "kind": "same"} for w in a]
        elif op == "delete":
            steps += [{"raw": w, "now": "", "kind": "ignored"} for w in a]
        elif op == "insert":
            steps += [{"raw": "", "now": w, "kind": "added"} for w in b]
        else:                                   # pair near-identical words first (typos), then explain what is left
            left_a, left_b = list(a), list(b)
            for nb in list(b):
                best = max(((difflib.SequenceMatcher(None, ra, nb).ratio(), ra) for ra in left_a), default=(0, ""))
                if best[0] >= .72 and best[1] != nb and best[1].isalpha():
                    steps.append({"raw": best[1], "now": nb, "kind": "typo fixed"}); left_a.remove(best[1]); left_b.remove(nb)
            if left_a or left_b:
                ra, nb = " ".join(left_a), " ".join(left_b)
                if not left_b:
                    kind = "ignored"
                elif any(0x900 <= ord(ch) < 0x980 for ch in ra):
                    kind = "Hindi to English"
                elif any(w in WORDS for w in left_a) or ra in WORDS:
                    kind = "Hinglish to English"
                else:
                    kind = "rewritten"
                steps.append({"raw": ra, "now": nb, "kind": kind})
    clauses = split_clauses(norm)
    parts = []
    for c in clauses:
        p = understand_clause(c, dict(state), ctx, role, None, len(clauses) == 1)
        parts.append({"clause": c, "intent": plain(p["intent"]), "raw_intent": p["intent"]})
    toks = set(re.findall(r"[a-z]+", norm))
    resolved = resolve_dishes(norm, ctx)
    cands = []
    for m in menu:
        ws = ctx.names.get(m["id"], [])
        if not ws:
            continue
        hit = [w for w in ws if w in toks or (len(w) >= 5 and difflib.get_close_matches(w, list(toks), n=1, cutoff=.86))]
        if hit:
            score = sum(_idf(ctx, w) for w in hit) / sum(_idf(ctx, w) for w in ws)
            cands.append({"name": m["name"], "score": round(min(score, 1.0), 2), "chosen": m["id"] in resolved["ids"], "ambiguous": m["id"] in resolved["ambiguous"]})
    cands.sort(key=lambda c: -c["score"])
    plan = understand(text, dict(state), menu, role)
    names = {m["id"]: m["name"] for m in menu}
    final, agents = [], []
    for i in plan.intents:
        d = {"what": plain(i["intent"]), "raw": i["intent"]}
        if i.get("item_ids"):
            d["dishes"] = [names.get(x, x) for x in i["item_ids"]]
        if i.get("quantity") is not None:
            d["quantity"] = i["quantity"]
        final.append(d)
        for a in ROUTES.get(i["intent"], []):
            if a not in agents:
                agents.append(a)
    return {"raw": text, "normalized": norm, "steps": steps, "aliases_used": aliases_matching(text), "clauses": parts, "dish_candidates": cands[:5], "final": final,
            "typical_agents": agents, "multi": len(plan.intents) > 1}
