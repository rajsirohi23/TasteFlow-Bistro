"""Owner Command Center API (owner login required)."""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from auth import require_role
from database import get_db
from models import MenuItem
from services import command_service as cs
from services.copilot_service import answer
from agents import llm_planner
from models import AgentRun, AiLabAlias, AiLabCase, AiLabRun

router = APIRouter(prefix="/api/owner", tags=["Command Center"], dependencies=[Depends(require_role("owner"))])


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=300)


class Probe(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    role: str = Field(default="customer", pattern="^(customer|owner)$")
    state: str = "empty"


class CostUpdate(BaseModel):
    cost_price: int | None = Field(default=None, ge=0, le=100000)


@router.get("/pulse")
def pulse(db: Session = Depends(get_db)):
    return cs.pulse(db)


@router.get("/heatmap")
def heatmap(db: Session = Depends(get_db)):
    return cs.heatmap(db)


@router.get("/forecast")
def forecast(db: Session = Depends(get_db)):
    return cs.forecast(db)


@router.get("/alerts")
def alerts(db: Session = Depends(get_db)):
    return {"alerts": cs.alerts(db)}


@router.get("/menu-engineering")
def menu_engineering(db: Session = Depends(get_db)):
    return cs.menu_engineering(db)


@router.get("/combos")
def combos(db: Session = Depends(get_db)):
    return cs.combos(db)


@router.get("/simulate-rush")
def simulate_rush(orders: int = Query(20, ge=1, le=300), minutes: int = Query(10, ge=1, le=240),
                  stations: int | None = Query(None, ge=1, le=20), seed: int = 7, db: Session = Depends(get_db)):
    return cs.simulate_rush(db, orders, minutes, stations, seed)


@router.get("/floor")
def floor(db: Session = Depends(get_db)):
    return cs.floor(db)


@router.get("/activity")
def activity(limit: int = Query(25, ge=1, le=100), db: Session = Depends(get_db)):
    return {"events": cs.activity(db, limit)}


@router.get("/briefing")
def briefing(db: Session = Depends(get_db)):
    return cs.briefing(db)


@router.post("/copilot")
def copilot(body: Question, db: Session = Depends(get_db)):
    return answer(db, body.question)


@router.patch("/menu/{item_id}/cost")
def set_cost(item_id: int, body: CostUpdate, db: Session = Depends(get_db)):
    item = db.get(MenuItem, item_id)
    if item is None:
        raise HTTPException(404, "Menu item not found")
    item.cost_price = body.cost_price
    db.commit()
    return {"id": item.id, "name": item.name, "cost_price": item.cost_price}


FIRST_RUN = {"held-out A": 79.2, "fresh B": 79.2, "fresh C": 82.1}      # recorded the first time each set was run, before any tuning


def _sets(db: Session) -> dict:
    from agents.eval_data.dev_set import DEV
    from agents.eval_data.heldout_set import HELD
    from agents.eval_data.set_b import SET_B
    from agents.eval_data.set_c import SET_C
    sets = {"development": DEV, "held-out A": HELD, "fresh B": SET_B, "fresh C": SET_C}
    mine = [_case_dict(c) for c in db.query(AiLabCase).order_by(AiLabCase.id).all()]
    if mine:
        sets["your sentences"] = mine
    return sets


def _case_dict(c: AiLabCase) -> dict:
    return {"t": c.text, "role": c.role, "state": c.state, "expect": list(c.expect), "id": c.id}


def _save_run(db: Session, scope: str, set_name: str, r: dict) -> None:
    st = llm_planner.status()
    db.add(AiLabRun(scope=scope, set_name=set_name, passed=r["passed"], total=r["total"], accuracy=round(r["accuracy_pct"]),
                    avg_seconds=round(r["avg_seconds"] * 10) if r.get("avg_seconds") is not None else None, model=(f"{st['provider']}:{st['model']}" if scope != "rules" and st["enabled"] else None)))
    db.commit()


@router.get("/ai-lab")
def ai_lab(db: Session = Depends(get_db)):
    """The AI Lab report: rule-engine accuracy per test set (with a breakdown), saved history, smart-mode status."""
    from agents.evaluation import PLAIN, run_cases
    from agents.orchestrator import _menu_snapshot
    menu = _menu_snapshot(db)
    out = {}
    for name, cases in _sets(db).items():
        r = run_cases(cases, menu)
        out[name] = {"total": r["total"], "passed": r["passed"], "accuracy_pct": r["accuracy_pct"], "by_category": r["by_category"], "by_language": r["by_language"],
                     "failures": [x for x in r["results"] if not x["ok"]][:25]}
    runs = db.query(AiLabRun).order_by(AiLabRun.id.desc()).limit(40).all()
    return {"engine": "offline rules (Hinglish, typos, multi-request, menu Q&A, owner actions)", "llm": llm_planner.status(), "sets": out,
            "first_run": FIRST_RUN,
            "history": [{"at": r.created_at.isoformat() + "Z", "scope": r.scope, "set": r.set_name, "passed": r.passed, "total": r.total, "accuracy": r.accuracy,
                         "avg_seconds": r.avg_seconds / 10 if r.avg_seconds is not None else None, "model": r.model} for r in reversed(runs)],
            "intent_choices": [{"intent": k, "label": v} for k, v in PLAIN.items() if k not in ("clarify",)],
            "note": "Sets were written by the developer. Sets A and B were used for tuning after their first run; real guests will phrase things in unexpected ways. Turn on smart mode (LLM) for open-ended language."}


class RunRequest(BaseModel):
    scope: str = Field(default="rules", pattern="^(rules|assistant|llm)$")
    set: str = "fresh C"
    limit: int = Field(default=15, ge=1, le=60)


@router.post("/ai-lab/run")
def run_lab(body: RunRequest, db: Session = Depends(get_db)):
    """Run and SAVE a measurement. scope: rules = rule engine alone, llm = language model alone, assistant = the whole assistant as guests experience it."""
    from agents.evaluation import run_cases, run_cases_assistant, run_cases_llm
    from agents.orchestrator import _menu_snapshot
    sets = _sets(db)
    if body.set not in sets:
        raise HTTPException(422, f"Unknown set. Choose one of: {', '.join(sets)}")
    if body.scope in ("llm",) and not llm_planner.enabled():
        raise HTTPException(400, "Smart mode is off. Set LLM_PROVIDER and LLM_MODEL in backend/.env first (see OLLAMA_SETUP.md).")
    menu = _menu_snapshot(db)
    r = run_cases(sets[body.set], menu) if body.scope == "rules" else run_cases_assistant(sets[body.set], menu, body.limit) if body.scope == "assistant" else run_cases_llm(sets[body.set], menu, body.limit)
    _save_run(db, body.scope, body.set, r)
    return {"scope": body.scope, "set": body.set, "mode": llm_planner.status().get("mode") if body.scope == "assistant" else None, "total": r["total"], "passed": r["passed"],
            "accuracy_pct": r["accuracy_pct"], "avg_seconds": r["avg_seconds"], "engines": r.get("engines"), "by_category": r["by_category"], "by_language": r["by_language"],
            "failures": [x for x in r["results"] if not x["ok"]][:25]}


class CaseIn(BaseModel):
    text: str = Field(min_length=2, max_length=300)
    role: str = Field(default="customer", pattern="^(customer|owner)$")
    state: str = Field(default="empty", pattern="^(empty|cart|shown1|shown2|confirm|offer|placed)$")
    expect: str


@router.post("/ai-lab/cases", status_code=201)
def add_case(body: CaseIn, db: Session = Depends(get_db)):
    """Save a sentence and what it SHOULD mean; it is added to the 'your sentences' test set."""
    from agents.evaluation import PLAIN
    if body.expect not in PLAIN:
        raise HTTPException(422, "Unknown meaning. Pick one from the list.")
    c = AiLabCase(text=body.text.strip(), role=body.role, state=body.state, expect=[body.expect])
    db.add(c); db.commit(); db.refresh(c)
    return {"id": c.id}


@router.get("/ai-lab/cases")
def list_cases(db: Session = Depends(get_db)):
    from agents.evaluation import expected_text, run_cases
    from agents.orchestrator import _menu_snapshot
    rows = db.query(AiLabCase).order_by(AiLabCase.id.desc()).all()
    cases = [_case_dict(c) for c in rows]
    res = run_cases(cases, _menu_snapshot(db))["results"] if cases else []
    return {"cases": [{"id": c["id"], "text": c["t"], "role": c["role"], "state": c["state"], "expected": expected_text(c), "ok": r["ok"], "got": r["got"]} for c, r in zip(cases, res)]}


@router.delete("/ai-lab/cases/{case_id}")
def delete_case(case_id: int, db: Session = Depends(get_db)):
    c = db.get(AiLabCase, case_id)
    if c is None:
        raise HTTPException(404, "Not found")
    db.delete(c); db.commit()
    return {"deleted": case_id}


@router.post("/ai-lab/compare")
def compare_engines(body: "Probe", db: Session = Depends(get_db)):
    """Run the SAME sentence through the rule engine and the language model side by side (nothing is executed)."""
    import time
    from agents.evaluation import STATES, plain
    from agents.orchestrator import _menu_snapshot
    from agents.planning import make_plan
    from agents.understanding import understand
    menu = _menu_snapshot(db)
    names = {m["id"]: m["name"] for m in menu}
    state = dict(STATES.get(body.state, STATES["empty"]))

    def show(plan):
        out = []
        for i in plan.intents:
            d = {"what": plain(i["intent"])}
            for k in ("item_ids", "ambiguous_ids", "candidate_ids"):
                if i.get(k):
                    d["dishes"] = [names.get(x, x) for x in i[k]]
            for k in ("quantity", "kind", "price", "delta_pct", "stock", "available", "order_type", "table_number"):
                if i.get(k) is not None:
                    d[k] = i[k]
            if i.get("prefs"):
                d["filters"] = {k: v for k, v in i["prefs"].items() if v not in (None, [], False)}
            out.append(d)
        return out

    t0 = time.perf_counter()
    rules = understand(body.text, dict(state), menu, body.role)
    rules_ms = round((time.perf_counter() - t0) * 1000)
    ai = None
    if llm_planner.enabled():
        t0 = time.perf_counter()
        plan, note = llm_planner.plan(body.text, dict(state), menu, body.role)
        ai = {"ms": round((time.perf_counter() - t0) * 1000), "ok": plan is not None, "note": note, "intents": show(plan) if plan else []}
    _, engine, _ = make_plan(body.text, dict(state), menu, body.role)
    return {"rules": {"ms": rules_ms, "intents": show(rules), "normalized": rules.normalized}, "ai": ai, "assistant_would_use": engine}


@router.get("/ai-lab/unknown")
def unknown_messages(limit: int = Query(30, ge=1, le=100), db: Session = Depends(get_db)):
    """Recent messages the assistant could not understand, plus what it understands them as NOW (after anything you taught it)."""
    from agents.aliases import refresh_aliases
    from agents.evaluation import STATES, plain
    from agents.orchestrator import _menu_snapshot
    from agents.understanding import understand
    refresh_aliases(db)
    menu = _menu_snapshot(db)
    rows = db.query(AgentRun).filter(AgentRun.intent == "unknown").order_by(AgentRun.id.desc()).limit(limit).all()
    out = []
    for r in rows:
        now = None
        for role in ("customer", "owner"):
            p = understand(r.user_message, dict(STATES["empty"]), menu, role)
            if p.intents and p.intents[0]["intent"] not in ("unknown", "chitchat"):
                now = " + ".join(plain(i["intent"]) for i in p.intents); break
        out.append({"message": r.user_message, "at": r.created_at.isoformat() + "Z", "now": now})
    return {"messages": out, "fixed": sum(1 for m in out if m["now"])}


@router.post("/ai-lab/understand")
def understand_probe(body: Probe, db: Session = Depends(get_db)):
    """Dry run: show how a sentence is understood WITHOUT executing anything."""
    from agents.evaluation import STATES
    from agents.orchestrator import _menu_snapshot
    from agents.understanding import understand
    menu = _menu_snapshot(db)
    names = {m["id"]: m["name"] for m in menu}
    plan = understand(body.text, dict(STATES.get(body.state, STATES["empty"])), menu, body.role)
    clean = []
    for i in plan.intents:
        d = {k: v for k, v in i.items() if k not in ("text",) and v not in (None, [], {}, False, "")}
        for key in ("item_ids", "ambiguous_ids", "candidate_ids"):
            if key in d:
                d[key] = [names.get(x, x) for x in d[key]]
        clean.append(d)
    return {"engine": "offline rules", "normalized": plan.normalized, "intents": clean}


@router.get("/llm/test")
def llm_test():
    """Connectivity + format test for the configured language model (Ollama, OpenAI or Anthropic)."""
    return llm_planner.check()


@router.get("/ai-lab/llm-eval")
def llm_eval(set: str = Query("fresh C"), limit: int = Query(15, ge=1, le=60), db: Session = Depends(get_db)):
    """Measure YOUR configured model on labelled sentences. Each sentence is one real model call, so it can take a while."""
    from agents.evaluation import run_cases_llm
    from agents.eval_data.dev_set import DEV
    from agents.eval_data.heldout_set import HELD
    from agents.eval_data.set_b import SET_B
    from agents.eval_data.set_c import SET_C
    from agents.orchestrator import _menu_snapshot
    if not llm_planner.enabled():
        raise HTTPException(400, "Smart mode is off. Set LLM_PROVIDER and LLM_MODEL in backend/.env first.")
    sets = {"development": DEV, "held-out A": HELD, "fresh B": SET_B, "fresh C": SET_C}
    if set not in sets:
        raise HTTPException(422, f"Unknown set. Choose one of: {', '.join(sets)}")
    r = run_cases_llm(sets[set], _menu_snapshot(db), limit)
    return {"set": set, "model": llm_planner.status(), **{k: r[k] for k in ("total", "passed", "accuracy_pct", "avg_seconds")}, "failures": [x for x in r["results"] if not x["ok"]]}


# ---------------------------------------------------------------- stress test, X-ray, and teaching phrases
class StressIn(BaseModel):
    seed: int = Field(default=7, ge=0, le=1_000_000)


@router.post("/ai-lab/stress")
def run_stress(body: StressIn, db: Session = Depends(get_db)):
    """Make sentences the assistant already understands messy in 7 ways and measure what survives. Saved to the history."""
    from agents.aliases import refresh_aliases
    from agents.orchestrator import _menu_snapshot
    from agents.stress import stress
    refresh_aliases(db)
    r = stress(_menu_snapshot(db), body.seed)
    db.add(AiLabRun(scope="stress", set_name="stress test", passed=r["passed"], total=r["tests"], accuracy=round(r["resilience_pct"])))
    db.commit()
    return r


class XrayIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    role: str = Field(default="customer", pattern="^(customer|owner)$")
    state: str = "empty"


@router.post("/ai-lab/xray")
def run_xray(body: XrayIn, db: Session = Depends(get_db)):
    """Show every step of how one sentence is understood. Nothing is executed."""
    from agents.aliases import refresh_aliases
    from agents.evaluation import STATES
    from agents.orchestrator import _menu_snapshot
    from agents.stress import xray
    refresh_aliases(db)
    return xray(body.text, dict(STATES.get(body.state, STATES["empty"])), _menu_snapshot(db), body.role)


class AliasIn(BaseModel):
    phrase: str = Field(min_length=1, max_length=80)
    kind: str = Field(pattern="^(command|dish)$")
    target: str = Field(min_length=1, max_length=120)
    example: str | None = Field(default=None, max_length=300)


def _alias_target(db: Session, body: AliasIn) -> str:
    from agents.aliases import CANONICAL_TEXTS, valid_phrase
    from agents.orchestrator import _menu_snapshot
    err = valid_phrase(body.phrase)
    if err:
        raise HTTPException(422, err)
    if body.kind == "command":
        if body.target not in CANONICAL_TEXTS:
            raise HTTPException(422, "Pick one of the listed commands.")
        return body.target
    names = {m["name"].lower(): m["name"] for m in _menu_snapshot(db)}
    if body.target.lower() not in names:
        raise HTTPException(422, "Pick a dish from the menu.")
    return names[body.target.lower()].lower()


@router.get("/ai-lab/teach/options")
def teach_options(db: Session = Depends(get_db)):
    """What a taught phrase may mean: fixed commands (labelled by what the engine really understands) or a live menu dish."""
    from agents.aliases import CANONICAL
    from agents.evaluation import STATES, plain
    from agents.orchestrator import _menu_snapshot
    from agents.understanding import understand, set_aliases
    menu = _menu_snapshot(db)
    base = [(a.phrase, a.means) for a in db.query(AiLabAlias).all()]
    set_aliases([])                                       # label commands without any taught phrase interfering
    try:
        cmds = []
        for text, who in CANONICAL:
            label = "Not understood"
            for st in ("empty", "cart", "placed"):
                p = understand(text, dict(STATES[st]), menu, who)
                if p.intents and p.intents[0]["intent"] != "unknown":
                    label = plain(p.intents[0]["intent"]); break
            cmds.append({"text": text, "label": label, "for": who})
    finally:
        set_aliases(base)
    return {"commands": cmds, "dishes": [m["name"] for m in menu]}


@router.post("/ai-lab/aliases/preview")
def preview_alias(body: AliasIn, db: Session = Depends(get_db)):
    """Before/after: how a sentence is understood without, then with, the phrase you are about to teach. Nothing is saved."""
    from agents.aliases import CANONICAL, with_candidate
    from agents.evaluation import STATES, plain
    from agents.orchestrator import _menu_snapshot
    from agents.understanding import understand
    means = _alias_target(db, body)
    menu = _menu_snapshot(db)
    example = (body.example or body.phrase).strip()
    names = {m["id"]: m["name"] for m in menu}

    def read(role):
        p = understand(example, dict(STATES["empty"]), menu, role)
        return [{"what": plain(i["intent"]), "dishes": [names.get(x, x) for x in i.get("item_ids", [])]} for i in p.intents]
    role = "owner" if any(c == body.target and w == "owner" for c, w in CANONICAL) else "customer"
    before = read(role)
    after = with_candidate(db, body.phrase.strip().lower(), means, lambda: read(role))
    return {"example": example, "before": before, "after": after, "changed": before != after}


@router.post("/ai-lab/aliases", status_code=201)
def add_alias(body: AliasIn, db: Session = Depends(get_db)):
    from agents.aliases import refresh_aliases
    means = _alias_target(db, body)
    phrase = body.phrase.strip().lower()
    if db.query(AiLabAlias).filter(AiLabAlias.phrase == phrase).first():
        raise HTTPException(409, "You already taught that phrase.")
    a = AiLabAlias(phrase=phrase, means=means, kind=body.kind)
    db.add(a); db.commit(); db.refresh(a)
    refresh_aliases(db)
    return {"id": a.id}


@router.get("/ai-lab/aliases")
def list_aliases(db: Session = Depends(get_db)):
    rows = db.query(AiLabAlias).order_by(AiLabAlias.id.desc()).all()
    return {"aliases": [{"id": a.id, "phrase": a.phrase, "means": a.means, "kind": a.kind, "at": a.created_at.isoformat() + "Z"} for a in rows]}


@router.delete("/ai-lab/aliases/{alias_id}")
def delete_alias(alias_id: int, db: Session = Depends(get_db)):
    from agents.aliases import refresh_aliases
    a = db.get(AiLabAlias, alias_id)
    if a is None:
        raise HTTPException(404, "Not found")
    db.delete(a); db.commit()
    refresh_aliases(db)
    return {"deleted": alias_id}
