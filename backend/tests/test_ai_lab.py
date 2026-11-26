"""AI Lab v2: cleanup of small-model output, whole-assistant measurement, custom test sentences, saved runs."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import database
from agents import llm_planner
from agents.eval_data.dev_set import DEV
from agents.evaluation import run_cases
from agents.orchestrator import _menu_snapshot
from auth import create_token
from database import Base, get_db
from init_db import load_demo_menu
from main import app
from models import MenuItem

ANON = {"Authorization": ""}
OWNER = {"Authorization": f"Bearer {create_token('owner')}"}


@pytest.fixture()
def env():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with Session() as db:
        db.add_all(MenuItem(**r) for r in load_demo_menu())
        db.commit()

    def override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    yield TestClient(app), Session
    app.dependency_overrides.clear()


@pytest.fixture()
def ollama(monkeypatch):
    def install(actions):
        monkeypatch.setenv("LLM_PROVIDER", "ollama"); monkeypatch.setenv("LLM_MODEL", "qwen2.5:3b")
        monkeypatch.delenv("LLM_MODE", raising=False)

        def handler(request: httpx.Request):
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": [{"name": "qwen2.5:3b"}]})
            return httpx.Response(200, json={"message": {"content": json.dumps({"actions": actions})}})

        monkeypatch.setattr(llm_planner, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    return install


@pytest.fixture()
def menu():
    with database.SessionLocal() as db:
        return _menu_snapshot(db)


def ids(menu, part):
    return [m["id"] for m in menu if part.lower() in m["name"].lower()]


# ---------------------------------------------------------------- cleanup of small-model slips (the ones seen in practice)
def test_clean_removes_repeated_actions_and_merges_searches(menu):
    rec = {"intent": "recommend", "text": "x", "prefs": {"diet": "vegetarian"}, "exclusions": []}
    out = llm_planner.clean([dict(rec), dict(rec), dict(rec)], "hey could you show me whatever veg stuff you have", {}, menu)
    assert [p["intent"] for p in out] == ["recommend"]
    two = llm_planner.clean([{**rec, "prefs": {"diet": "vegetarian"}}, {**rec, "prefs": {"budget": 200}}], "veg under 200", {}, menu)
    assert len(two) == 1 and two[0]["prefs"] == {"diet": "vegetarian", "budget": 200}


def test_clean_fills_a_forgotten_dish_and_a_missed_budget(menu):
    qa = {"intent": "menu_qa", "kind": "ingredients", "text": "t", "item_ids": []}
    out = llm_planner.clean([qa], "tell me the ingredients of the cheesecake", {}, menu)
    assert out[0]["item_ids"] == ids(menu, "Cheesecake")[:1]
    rec = {"intent": "recommend", "text": "t", "prefs": {"spice_level": "Hot"}, "exclusions": []}
    out = llm_planner.clean([rec], "any spicy snacks under 250?", {}, menu)
    assert out[0]["prefs"]["budget"] == 250 and out[0]["prefs"]["spice_level"] == "Hot"


def test_clean_drops_nonsense_next_to_real_actions(menu):
    qa = {"intent": "menu_qa", "kind": "spice", "text": "t", "item_ids": ids(menu, "Chicken Biryani")}
    assert [p["intent"] for p in llm_planner.clean([qa, {"intent": "unknown", "text": "t"}], "how spicy is the chicken biryani", {}, menu)] == ["menu_qa"]
    yes = {"intent": "confirm_yes", "text": "t"}
    assert llm_planner.clean([yes], "wait, don't do it", {}, menu) == []                         # nothing was asked, so there is nothing to confirm
    assert llm_planner.clean([yes], "yes", {"pending": {"type": "confirm_order"}}, menu) == [yes]


def test_clean_asks_instead_of_guessing_when_no_dish_is_found(menu):
    out = llm_planner.clean([{"intent": "menu_qa", "kind": "price", "text": "t", "item_ids": []}], "how much is it", {}, menu)
    assert out[0]["intent"] == "clarify"
    out = llm_planner.clean([{"intent": "menu_qa", "kind": "price", "text": "t", "item_ids": []}], "how much is it", {"last_shown": [ids(menu, "Pizza")[0]]}, menu)
    assert out[0]["item_ids"] == [ids(menu, "Pizza")[0]]                                        # "it" = the dish just shown


def test_repeated_model_actions_do_not_repeat_the_reply(env, ollama):
    client, _ = env
    rec = {"intent": "recommend", "diet": "vegetarian"}
    ollama([rec, rec, rec])
    r = client.post("/api/chat", json={"session_id": "lab-clean-0001", "message": "veg stuff dikhao"}, headers=ANON).json()
    assert r["engine"] in ("llm", "rules") and r["reply"].count("Here are") <= 1


# ---------------------------------------------------------------- report structure
def test_results_are_in_plain_english_and_broken_down(menu):
    r = run_cases(DEV, menu)
    assert sum(c["total"] for c in r["by_category"]) == r["total"] and sum(c["total"] for c in r["by_language"]) == r["total"]
    assert {"Finding food", "Building an order", "Questions about dishes", "Owner assistant"} <= {c["name"] for c in r["by_category"]}
    assert {"English", "Hindi / Hinglish"} == {c["name"] for c in r["by_language"]}
    bad = run_cases([{"t": "pizza kitne ka hai", "expect": "add_item"}], menu)["results"][0]
    assert bad["ok"] is False and bad["expected"] == "Add to cart" and bad["got"] == "Answer a question about a dish"


# ---------------------------------------------------------------- endpoints
def test_lab_report_has_history_first_run_and_choices(env):
    client, _ = env
    lab = client.get("/api/owner/ai-lab", headers=OWNER).json()
    assert lab["first_run"] == {"held-out A": 79.2, "fresh B": 79.2, "fresh C": 82.1}
    assert lab["history"] == [] and any(c["intent"] == "add_item" and c["label"] == "Add to cart" for c in lab["intent_choices"])
    assert all(s["by_category"] for s in lab["sets"].values())


def test_owner_can_add_check_and_delete_own_test_sentences(env):
    client, _ = env
    assert client.post("/api/owner/ai-lab/cases", json={"text": "x", "expect": "add_item"}, headers=ANON).status_code == 401
    assert client.post("/api/owner/ai-lab/cases", json={"text": "pizza kitne ka hai", "expect": "nonsense"}, headers=OWNER).status_code == 422
    assert client.post("/api/owner/ai-lab/cases", json={"text": "pizza kitne ka hai", "expect": "menu_qa"}, headers=OWNER).status_code == 201
    client.post("/api/owner/ai-lab/cases", json={"text": "pizza kitne ka hai", "expect": "add_item"}, headers=OWNER)   # deliberately wrong expectation
    cases = client.get("/api/owner/ai-lab/cases", headers=OWNER).json()["cases"]
    assert [c["ok"] for c in cases] == [False, True] and cases[0]["expected"] == "Add to cart" and cases[0]["got"] == "Answer a question about a dish"
    lab = client.get("/api/owner/ai-lab", headers=OWNER).json()
    assert lab["sets"]["your sentences"]["passed"] == 1 and lab["sets"]["your sentences"]["total"] == 2
    assert client.delete(f"/api/owner/ai-lab/cases/{cases[0]['id']}", headers=OWNER).status_code == 200
    assert client.delete("/api/owner/ai-lab/cases/9999", headers=OWNER).status_code == 404


def test_runs_are_saved_and_shown_as_history(env):
    client, _ = env
    r = client.post("/api/owner/ai-lab/run", json={"scope": "rules", "set": "fresh C"}, headers=OWNER).json()
    assert r["total"] == 39 and r["accuracy_pct"] >= 90 and r["by_category"]
    a = client.post("/api/owner/ai-lab/run", json={"scope": "assistant", "set": "fresh B", "limit": 10}, headers=OWNER).json()
    assert a["total"] == 10 and a["engines"] == {"rules": 10, "llm": 0}                      # smart mode is off: everything is rules
    hist = client.get("/api/owner/ai-lab", headers=OWNER).json()["history"]
    assert [(h["scope"], h["set"]) for h in hist] == [("rules", "fresh C"), ("assistant", "fresh B")]
    assert client.post("/api/owner/ai-lab/run", json={"scope": "llm", "set": "fresh C"}, headers=OWNER).status_code == 400
    assert client.post("/api/owner/ai-lab/run", json={"scope": "rules", "set": "nope"}, headers=OWNER).status_code == 422


def test_whole_assistant_measurement_counts_which_engine_answered(env, ollama):
    client, _ = env
    ollama([{"intent": "unknown"}])
    a = client.post("/api/owner/ai-lab/run", json={"scope": "assistant", "set": "fresh C", "limit": 39}, headers=OWNER).json()
    assert a["mode"] == "fallback" and a["engines"]["rules"] > 0 and a["engines"]["llm"] > 0 and a["engines"]["rules"] + a["engines"]["llm"] == 39
    assert any(h["model"] == "ollama:qwen2.5:3b" for h in client.get("/api/owner/ai-lab", headers=OWNER).json()["history"])


def test_side_by_side_comparison(env, ollama):
    client, _ = env
    body = {"text": "bhai ek pizza aur do cold coffee add kar do", "role": "customer", "state": "empty"}
    off = client.post("/api/owner/ai-lab/compare", json=body, headers=OWNER).json()
    assert off["ai"] is None and off["assistant_would_use"] == "rules" and len(off["rules"]["intents"]) == 2 and off["rules"]["intents"][0]["what"] == "Add to cart"
    ollama([{"intent": "add_item", "dish_ids": [3], "quantity": 1}])
    on = client.post("/api/owner/ai-lab/compare", json=body, headers=OWNER).json()
    assert on["ai"]["ok"] is True and on["ai"]["intents"][0]["what"] == "Add to cart" and on["ai"]["ms"] >= 0
    assert client.post("/api/owner/ai-lab/compare", json=body, headers=ANON).status_code == 401
