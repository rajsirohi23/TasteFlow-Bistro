"""Teach the assistant new phrases without touching code. Safe by design: a taught phrase can only mean
one of a fixed list of commands the engine already understands, or an exact dish name from the live menu."""
import re
import threading

from sqlalchemy.orm import Session

from agents.understanding import set_aliases

# (canonical sentence, who may use it). The label shown in the UI is computed from what the engine really understands.
CANONICAL = [
    ("place my order", "customer"), ("show my cart", "customer"), ("where is my order", "customer"), ("how long will my order take", "customer"),
    ("how busy is the kitchen", "customer"), ("cancel my order", "customer"), ("clear my cart", "customer"), ("order the same again", "customer"),
    ("what can you do", "customer"), ("show me the menu", "customer"), ("show vegetarian dishes", "customer"), ("show spicy dishes", "customer"),
    ("show cheap dishes", "customer"), ("show recent feedback", "owner"), ("inventory check", "owner"), ("show alerts", "owner"), ("how are we doing today", "owner"),
]
CANONICAL_TEXTS = {c for c, _ in CANONICAL}
BLOCKED = set("a an the and or but to of in on at is are was were be do does did it its this that with for from by as if so no yes ok okay hi hello hey please plz thanks".split())
_lock = threading.Lock()


def valid_phrase(p: str) -> str | None:
    """Return an error message, or None when the phrase is acceptable."""
    p = p.strip().lower()
    if not 3 <= len(p) <= 60:
        return "Use between 3 and 60 characters."
    if not re.fullmatch(r"[\w\s'\u0900-\u097F-]+", p):
        return "Use letters and spaces only."
    if re.fullmatch(r"[\d\s]+", p):
        return "A phrase cannot be only numbers."
    if p in BLOCKED:
        return "That word is too common to teach on its own."
    return None


def refresh_aliases(db: Session) -> list[tuple[str, str]]:
    from models import AiLabAlias
    rows = [(a.phrase, a.means) for a in db.query(AiLabAlias).all()]
    with _lock:
        set_aliases(rows)
    return rows


def with_candidate(db: Session, phrase: str, means: str, fn):
    """Run fn() with an extra, UNSAVED alias applied (for the before/after preview), then restore the real list."""
    from models import AiLabAlias
    base = [(a.phrase, a.means) for a in db.query(AiLabAlias).all()]
    with _lock:
        try:
            set_aliases(base + [(phrase, means)])
            return fn()
        finally:
            set_aliases(base)
