"""One place that decides HOW a message is understood: rules, language model, or both (hybrid).
Used by the live assistant and by the AI Lab, so the lab measures exactly what guests experience."""
from agents import llm_planner
from agents.understanding import Plan, understand


def make_plan(message: str, state: dict, menu: list[dict], role: str, ctx=None) -> tuple[Plan, str, str | None]:
    """Return (plan, engine, note). engine is "llm" or "rules"."""
    note = None
    rule_plan = None
    plan = None
    if llm_planner.enabled() and (state.get("pending") or {}).get("type") != "ask_name":
        if llm_planner.mode() == "always":
            plan, note = llm_planner.plan(message, state, menu, role)
        else:                                       # hybrid: fast rules first, the model only when the rules are unsure
            rule_plan = understand(message, state, menu, role, ctx)
            if llm_planner.rules_unsure(rule_plan):
                plan, note = llm_planner.plan(message, state, menu, role)
            else:
                note = "rules were confident: language model not needed"
    if plan is not None:
        return plan, "llm", note
    return (rule_plan or understand(message, state, menu, role, ctx)), "rules", note
