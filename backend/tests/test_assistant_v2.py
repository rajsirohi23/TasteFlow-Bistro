"""Assistant v2: Hinglish/typo/multi-request understanding, menu Q&A from data, owner actions with
confirmation, AI Lab, and the optional LLM planner (tested with a simulated provider)."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import database
from agents import llm_planner
from agents.evaluation import run_cases
from agents.eval_data.dev_set import DEV
from agents.eval_data.heldout_set import HELD
from agents.eval_data.set_b import SET_B
from agents.eval_data.set_c import SET_C
from agents.orchestrator import _menu_snapshot
from auth import create_token
from database import Base, get_db
from init_db import load_demo_menu
from main import app
from models import MenuItem, UnmetDemand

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


class Talk:
    def __init__(self, client, sid="v2-session-0001", headers=ANON):
        self.client, self.sid, self.headers = client, sid, headers

    def say(self, m):
        r = self.client.post("/api/chat", json={"session_id": self.sid, "message": m}, headers=self.headers)
        assert r.status_code == 200, r.text
        return r.json()


# ---------------------------------------------------------------- measured understanding
@pytest.mark.parametrize("name,cases,minimum", [("dev", DEV, 95), ("heldout-A", HELD, 90), ("fresh-B", SET_B, 90), ("fresh-C", SET_C, 90)])
def test_understanding_accuracy_on_labelled_sentences(name, cases, minimum):
    with database.SessionLocal() as db:
        r = run_cases(cases, _menu_snapshot(db))
    assert r["accuracy_pct"] >= minimum, [x for x in r["results"] if not x["ok"]]


# ---------------------------------------------------------------- guest conversations
def test_hinglish_questions_and_pronoun_followups_use_real_data(env):
    client, Session = env
    t = Talk(client)
    r = t.say("pizza kitne ka hai")
    with Session() as db:
        price = db.query(MenuItem).filter(MenuItem.name.like("%Margherita%")).one().price
    assert r["intent"] == "menu_qa" and f"₹{price}" in r["reply"]
    assert "vegetarian" in t.say("is it veg?")["reply"]
    assert "mozzarella" in t.say("uski ingredients kya hai")["reply"]       # "its ingredients?" refers to the pizza


def test_ambiguous_dish_is_asked_then_resolved_by_a_word(env):
    client, _ = env
    t = Talk(client)
    r = t.say("biryani chahiye")
    assert "Which one" in r["reply"] and r["cart"]["total_items"] == 0 and r["pending"]["type"] == "choose_item"
    r = t.say("veg wali")
    assert r["cart"]["lines"][0]["name"] == "Vegetable Biryani"


def test_several_requests_in_one_message_in_any_style(env):
    client, _ = env
    r = Talk(client).say("ek pizza aur do cold coffee add karo")
    assert {(l["name"], l["quantity"]) for l in r["cart"]["lines"]} == {("Classic Margherita Pizza", 1), ("Cold Coffee", 2)}
    r2 = Talk(client, "v2-session-0002").say("add pizza and place my order")
    assert r2["pending"]["type"] == "ask_name"            # added, then moved on to checkout
    assert Talk(client, "v2-session-0003").say("bhai paneer tikka add kar do aur ek cold coffee bhi")["cart"]["total_items"] == 2


def test_typos_and_slang_are_understood(env):
    client, _ = env
    assert Talk(client).say("panner tikka plz")["cards"][0]["name"] == "Paneer Tikka"
    r = Talk(client, "v2-session-0004").say("add 2 cofee")
    assert r["cart"]["lines"][0]["name"] == "Cold Coffee" and r["cart"]["lines"][0]["quantity"] == 2


def test_finish_is_not_corrected_to_fish(env):
    client, _ = env
    t = Talk(client)
    t.say("add pizza")
    assert t.say("finish the order")["pending"]["type"] == "ask_name"


def test_menu_questions_are_answered_from_data_and_stay_honest(env):
    client, Session = env
    t = Talk(client)
    with Session() as db:
        cheapest = min((m for m in db.query(MenuItem).filter(MenuItem.category == "Desserts")), key=lambda m: m.price)
    r = t.say("sabse sasta dessert kya hai")
    assert cheapest.name in r["reply"] and f"₹{cheapest.price}" in r["reply"]
    assert "don't have nutrition values" in t.say("kitni calories hai paneer tikka mein")["reply"]         # no invented numbers
    a = t.say("any nuts in the brownie?")["reply"]
    assert "No listed ingredient" in a and "verified allergen data" in a
    assert "cheaper by" in t.say("paneer tikka or mushroom tikka which is better")["reply"]


def test_free_descriptions_find_real_dishes_with_reasons(env):
    client, _ = env
    r = Talk(client).say("something creamy and cheesy")
    assert r["cards"] and any("creamy" in x.lower() or "cheesy" in x.lower() for c in r["cards"] for x in c["reasons"])
    r = Talk(client, "v2-session-0005").say("paneer wala kuch")
    assert {c["name"] for c in r["cards"]} >= {"Paneer Tikka", "Creamy Paneer Butter Masala"}


def test_allergy_statement_gets_a_safe_honest_answer(env):
    client, _ = env
    r = Talk(client).say("I'm allergic to peanuts what can I have")
    assert r["cards"] and "verified allergen data" in r["reply"]


def test_unrelated_messages_get_a_helpful_reply_and_do_not_pollute_unmet_demand(env):
    client, Session = env
    r = Talk(client).say("do you have wifi")
    assert r["intent"] == "unknown" and "Try something like" in r["reply"]
    assert Talk(client, "v2-session-0006").say("what is the wifi password")["intent"] == "unknown"
    with Session() as db:
        assert db.query(UnmetDemand).count() == 0


def test_note_is_passed_exactly_as_written(env):
    client, _ = env
    t = Talk(client)
    t.say("add pizza")
    assert "extra crispy, no coriander please" in t.say("note: extra crispy, no coriander please")["reply"]


# ---------------------------------------------------------------- owner assistant: actions need confirmation
def owner(client, sid="v2-owner-0001"):
    return Talk(client, sid, OWNER)


def price_of(client, name):
    return next(m["price"] for m in client.get("/api/menu", headers=ANON).json() if m["name"] == name)


def test_owner_price_change_needs_confirmation_and_then_reaches_guests(env):
    client, _ = env
    o = owner(client)
    old = price_of(client, "Paneer Tikka")
    r = o.say("set paneer tikka price to 299")
    assert r["pending"]["type"] == "owner_confirm" and "Confirm" not in r["reply"] and price_of(client, "Paneer Tikka") == old   # nothing changed yet
    r = o.say("haan")                                                                                                           # Hinglish "yes"
    assert price_of(client, "Paneer Tikka") == 299 and r["menu_changed"]
    o.say("paneer tikka ka price 250 kar do")
    assert price_of(client, "Paneer Tikka") == 299
    o.say("nahi")                                                                                                               # declined
    assert price_of(client, "Paneer Tikka") == 299
    assert "₹299" in Talk(client, "v2-guest-0001").say("price of paneer tikka")["reply"]


def test_owner_availability_stock_and_archive_by_conversation(env):
    client, _ = env
    o = owner(client)
    o.say("mark cheesecake as sold out"); o.say("yes")
    assert next(m for m in client.get("/api/menu", headers=ANON).json() if "Cheesecake" in m["name"])["available"] is False
    o.say("restock cold coffee by 20"); o.say("yes")
    stock = next(m for m in client.get("/api/owner/menu", headers=OWNER).json() if m["name"] == "Cold Coffee")["stock_quantity"]
    assert stock == 20
    o.say("remove chocolate brownie from menu"); o.say("yes")
    assert "Chocolate Brownie" not in [m["name"] for m in client.get("/api/menu", headers=ANON).json()]


def test_owner_actions_are_validated_and_ambiguity_is_asked(env):
    client, _ = env
    o = owner(client)
    assert "isn't allowed" in o.say("set paneer tikka price to 9999999")["reply"]
    assert price_of(client, "Paneer Tikka") != 9999999
    assert "Which dish" in o.say("remove biryani from menu")["reply"]
    assert o.say("increase chicken biryani price by 10%")["pending"]["type"] == "owner_confirm"


def test_a_guest_cannot_change_the_menu_through_chat(env):
    client, _ = env
    old = price_of(client, "Paneer Tikka")
    t = Talk(client, "v2-guest-0002")
    assert "owner-only" in t.say("set paneer tikka price to 1")["reply"]
    t.say("yes")
    assert price_of(client, "Paneer Tikka") == old


def test_owner_tools_and_business_questions_through_chat(env):
    client, _ = env
    o = owner(client)
    assert "alert" in o.say("show me alerts")["reply"].lower() or "all clear" in o.say("show me alerts")["reply"].lower()
    assert "target" in o.say("simulate 40 orders in 10 minutes with 3 cooks")["reply"]
    assert "Today so far" in o.say("how are we doing today")["reply"]
    assert "₹" in o.say("aaj kitna revenue hua")["reply"]
    assert "staff only" in Talk(client, "v2-guest-0003").say("how many orders today")["reply"]


# ---------------------------------------------------------------- AI Lab
def test_ai_lab_reports_accuracy_to_the_owner_only(env):
    client, _ = env
    assert client.get("/api/owner/ai-lab", headers=ANON).status_code == 401
    lab = client.get("/api/owner/ai-lab", headers=OWNER).json()
    assert set(lab["sets"]) == {"development", "held-out A", "fresh B", "fresh C"} and lab["llm"]["enabled"] is False
    assert all(s["accuracy_pct"] >= 90 for s in lab["sets"].values())
    Talk(client).say("what is the wifi password")
    assert "wifi password" in client.get("/api/owner/ai-lab/unknown", headers=OWNER).json()["messages"][0]["message"]


# ---------------------------------------------------------------- optional LLM planner (simulated provider)
@pytest.fixture()
def smart(monkeypatch):
    calls = []

    def install(handler, provider="anthropic"):
        monkeypatch.setenv("LLM_PROVIDER", provider); monkeypatch.setenv("LLM_API_KEY", "test-key"); monkeypatch.setenv("LLM_MODEL", "test-model")

        def wrapped(request: httpx.Request):
            calls.append(request)
            return handler(request, json.loads(request.content))

        monkeypatch.setattr(llm_planner, "_client", lambda: httpx.Client(transport=httpx.MockTransport(wrapped)))
        return calls

    return install


def anthropic_plan(*actions, clarify=None):
    return lambda req, body: httpx.Response(200, json={"content": [{"type": "tool_use", "name": "plan", "input": {"actions": list(actions), **({"clarify": clarify} if clarify else {})}}]})


def test_llm_is_off_without_configuration(env):
    client, _ = env
    assert llm_planner.enabled() is False
    assert Talk(client).say("pizza kitne ka hai")["engine"] == "rules"


def test_llm_plan_is_validated_and_executed_by_the_backend(env, smart):
    client, Session = env
    calls = smart(anthropic_plan({"intent": "add_item", "dish_ids": [3], "quantity": 2}))
    r = Talk(client).say("arre yaar woh cheese wala italian gol cheez do baar daal de")      # nothing a rulebook would catch
    assert r["engine"] == "llm" and r["cart"]["lines"][0]["name"] == "Classic Margherita Pizza" and r["cart"]["lines"][0]["quantity"] == 2
    with Session() as db:
        assert r["cart"]["total_amount"] == 2 * db.get(MenuItem, 3).price             # priced by the backend, not the model
    req, body = calls[0], json.loads(calls[0].content)
    assert req.url.host == "api.anthropic.com" and req.headers["x-api-key"] == "test-key"
    assert body["tool_choice"] == {"type": "tool", "name": "plan"} and body["model"] == "test-model"
    intents = body["tools"][0]["input_schema"]["properties"]["actions"]["items"]["properties"]["intent"]["enum"]
    assert "owner_price" not in intents and "add_item" in intents                    # guests are never offered owner actions
    assert "Margherita" in body["messages"][0]["content"] and "STATE" in body["messages"][0]["content"]


def test_openai_provider_format(env, smart):
    client, _ = env
    handler = lambda req, body: httpx.Response(200, json={"choices": [{"message": {"tool_calls": [{"function": {"name": "plan", "arguments": json.dumps({"actions": [{"intent": "menu_qa", "kind": "price", "dish_ids": [2]}]})}}]}}]})
    calls = smart(handler, provider="openai")
    r = Talk(client).say("kya rate hai us tikka ka")
    assert r["engine"] == "llm" and "Paneer Tikka costs" in r["reply"]
    assert calls[0].url.host == "api.openai.com" and calls[0].headers["authorization"] == "Bearer test-key"
    assert json.loads(calls[0].content)["tool_choice"]["function"]["name"] == "plan"


def test_hallucinated_dishes_and_guest_owner_actions_are_rejected(env, smart):
    client, _ = env
    smart(anthropic_plan({"intent": "add_item", "dish_ids": [9999], "quantity": 1}))
    r = Talk(client).say("add the unicorn burger")
    assert r["cart"]["total_items"] == 0                                              # an invented dish id adds nothing
    smart(anthropic_plan({"intent": "owner_price", "dish_ids": [2], "price": 1}))
    old = price_of(client, "Paneer Tikka")
    r = Talk(client, "v2-guest-0009").say("make paneer tikka free")
    assert r["engine"] == "rules" and price_of(client, "Paneer Tikka") == old         # unusable plan -> rule engine, nothing changed


def test_llm_owner_price_still_requires_confirmation(env, smart):
    client, _ = env
    smart(anthropic_plan({"intent": "owner_price", "dish_ids": [2], "price": 1}))
    old = price_of(client, "Paneer Tikka")
    r = owner(client).say("make that tikka basically free")
    assert r["engine"] == "llm" and r["pending"]["type"] == "owner_confirm" and price_of(client, "Paneer Tikka") == old


def test_llm_free_text_must_be_grounded(env, smart):
    client, _ = env
    smart(anthropic_plan({"intent": "chitchat", "kind": "free", "reply": "Our paneer tikka is only ₹5 today!"}))
    assert Talk(client).say("tell me something nice")["engine"] == "rules"           # a made-up price is rejected
    smart(anthropic_plan({"intent": "chitchat", "kind": "free", "reply": "Happy to help, take your time deciding."}))
    r = Talk(client, "v2-guest-0010").say("tell me something nice")
    assert r["engine"] == "llm" and "take your time" in r["reply"]


@pytest.mark.parametrize("failure", ["http500", "garbage", "timeout"])
def test_llm_failures_fall_back_to_the_rule_engine(env, smart, failure):
    client, _ = env
    def handler(req, body):
        if failure == "timeout":
            raise httpx.ConnectTimeout("slow")
        return httpx.Response(500) if failure == "http500" else httpx.Response(200, json={"content": [{"type": "text", "text": "hello"}]})
    smart(handler)
    r = Talk(client).say("price of pizza")
    assert r["engine"] == "rules" and "costs" in r["reply"]
    step = next(s for s in r["trace"]["steps"] if s["action"] == "understand_message")
    assert str(step["output"]["llm"]).startswith("llm failed") or step["output"]["llm"] is None


def test_llm_clarify_is_passed_through(env, smart):
    client, _ = env
    smart(anthropic_plan(clarify="Do you mean the veg or the chicken biryani?"))
    assert "veg or the chicken" in Talk(client).say("that rice thing").get("reply", "")


# ---------------------------------------------------------------- free local AI: Ollama (simulated server)
@pytest.fixture()
def ollama(monkeypatch):
    calls = []

    def install(plan_actions, models=("qwen2.5:3b",), mode=None, down=False):
        monkeypatch.setenv("LLM_PROVIDER", "ollama"); monkeypatch.setenv("LLM_MODEL", "qwen2.5:3b")
        monkeypatch.delenv("LLM_API_KEY", raising=False)
        monkeypatch.delenv("LLM_MODE", raising=False)
        if mode:
            monkeypatch.setenv("LLM_MODE", mode)

        def handler(request: httpx.Request):
            calls.append(request)
            if down:
                raise httpx.ConnectError("refused")
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": [{"name": m} for m in models]})
            return httpx.Response(200, json={"message": {"role": "assistant", "content": json.dumps({"actions": plan_actions})}})

        monkeypatch.setattr(llm_planner, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
        return calls

    return install


def test_ollama_needs_no_api_key_and_defaults_to_hybrid_mode(ollama):
    ollama([])
    assert llm_planner.enabled() is True and llm_planner.mode() == "fallback"
    assert llm_planner.status()["provider"] == "ollama"


def test_ollama_request_format_and_execution_by_backend(env, ollama):
    client, Session = env
    calls = ollama([{"intent": "menu_qa", "kind": "price", "dish_ids": [3]}], mode="always")
    r = Talk(client).say("arre woh gol cheese wali cheez ka bhav kya hai")
    assert r["engine"] == "llm" and "costs" in r["reply"]
    req, body = calls[0], json.loads(calls[0].content)
    assert str(req.url) == "http://localhost:11434/api/chat" and "authorization" not in req.headers
    assert body["model"] == "qwen2.5:3b" and body["stream"] is False and body["keep_alive"] and body["options"]["temperature"] == 0
    assert body["format"]["type"] == "object" and "actions" in body["format"]["properties"]      # structured output, any model
    assert "Margherita" in body["messages"][1]["content"] and "kitne ka hai" in body["messages"][0]["content"]  # dish list + few-shot examples


def test_hybrid_mode_only_calls_the_model_when_rules_are_unsure(env, ollama):
    client, _ = env
    calls = ollama([{"intent": "menu_qa", "kind": "price", "dish_ids": [3]}])               # default mode: fallback
    r = Talk(client).say("price of pizza")                                                   # rules are confident
    assert r["engine"] == "rules" and calls == []                                            # instant, no model call
    r = Talk(client, "v2-ollama-0002").say("qwertyuiop mnbvcx")                              # rules cannot place this at all
    assert r["engine"] == "llm" and len(calls) == 1 and "costs" in r["reply"]


def test_always_mode_asks_the_model_first(env, ollama):
    client, _ = env
    calls = ollama([{"intent": "menu_qa", "kind": "price", "dish_ids": [3]}], mode="always")
    assert Talk(client).say("price of pizza")["engine"] == "llm" and len(calls) == 1


def test_ollama_down_falls_back_to_rules_silently(env, ollama):
    client, _ = env
    ollama([], down=True, mode="always")
    r = Talk(client).say("price of pizza")
    assert r["engine"] == "rules" and "costs" in r["reply"]


def test_connection_check_gives_plain_language_fixes(ollama):
    ollama([{"intent": "chitchat", "kind": "thanks"}])
    ok = llm_planner.check()
    assert ok["ok"] is True and ok["latency_ms"] is not None and "qwen2.5:3b" in ok["installed_models"]
    ollama([], models=("llama3.2:3b",))
    missing = llm_planner.check()
    assert missing["ok"] is False and "ollama pull qwen2.5:3b" in missing["hint"]
    ollama([], down=True)
    down = llm_planner.check()
    assert down["ok"] is False and "ollama serve" in down["hint"]


def test_owner_can_test_and_measure_the_model(env, ollama):
    client, _ = env
    assert client.get("/api/owner/llm/test", headers=ANON).status_code == 401
    ollama([{"intent": "unknown"}])
    assert client.get("/api/owner/llm/test", headers=OWNER).json()["ok"] is True
    ev = client.get("/api/owner/ai-lab/llm-eval", params={"set": "fresh C", "limit": 3}, headers=OWNER).json()
    assert ev["total"] == 3 and "accuracy_pct" in ev and ev["model"]["provider"] == "ollama"
    assert client.get("/api/owner/ai-lab/llm-eval", params={"set": "nope"}, headers=OWNER).status_code == 422


def test_llm_eval_needs_smart_mode(env):
    client, _ = env
    assert client.get("/api/owner/ai-lab/llm-eval", headers=OWNER).status_code == 400
