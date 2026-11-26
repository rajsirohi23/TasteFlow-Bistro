"""Maps spelling variants of ingredient names (Panner, tomatoes, curd...) to one canonical name.
Uses the same catalogue as the one-click inventory setup, so chat and the Inventory page agree."""
import re

try:
    from services.inventory_autosetup import CATALOG
except Exception:  # pragma: no cover - lets this module load in isolation
    CATALOG = {}


def canonical(word: str):
    k = re.sub(r"\s+", " ", (word or "").strip().lower())
    for cand in (k, k[:-1] if k.endswith("s") else k, k + "s"):
        if cand in CATALOG:
            return CATALOG[cand]["name"].lower()
    return None