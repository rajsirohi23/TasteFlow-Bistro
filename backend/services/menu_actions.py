"""Owner menu changes made through the assistant (price, availability, stock, archive).
Each change is first PREPARED as a human-readable summary and only APPLIED after the owner confirms.
The same rules as the Menu Manager API apply, so the assistant can never do more than the dashboard."""
from sqlalchemy.orm import Session

from models import MenuItem

MAX_PRICE = 100000


def inr(n) -> str:
    return f"₹{int(n):,}"


def prepare(item: MenuItem, kind: str, **p) -> tuple[dict | None, str]:
    """Return (action, summary) or (None, error message)."""
    if kind == "price":
        old = item.price
        if p.get("price") is not None:
            new = int(p["price"])
        elif p.get("delta_pct") is not None:
            new = round(old * (1 + float(p["delta_pct"]) / 100))
        elif p.get("delta_abs") is not None:
            new = old + int(p["delta_abs"])
        else:
            return None, "Tell me the new price, for example “set paneer tikka price to 299”."
        if not 1 <= new <= MAX_PRICE:
            return None, f"A price of {inr(new)} isn't allowed (it must be between ₹1 and {inr(MAX_PRICE)})."
        if new == old:
            return None, f"{item.name} is already {inr(old)}."
        pct = round(100 * (new - old) / old)
        warn = f" That is a {abs(pct)}% {'increase' if pct > 0 else 'decrease'}." if abs(pct) >= 30 else ""
        return {"kind": "price", "item_id": item.id, "price": new}, f"Change {item.name} from {inr(old)} to {inr(new)}.{warn}"
    if kind == "availability":
        want = bool(p.get("available"))
        if item.archived and want:
            return None, f"{item.name} was removed from the menu. Restore it in Menu Manager first."
        if bool(item.available) == want:
            return None, f"{item.name} is already {'available' if want else 'unavailable'}."
        return {"kind": "availability", "item_id": item.id, "available": want}, f"Mark {item.name} as {'available' if want else 'unavailable (guests will no longer see it as orderable)'}."
    if kind == "stock":
        cur = item.stock_quantity
        new = (cur or 0) + int(p["stock"]) if p.get("delta") else int(p["stock"])
        if not 0 <= new <= MAX_PRICE:
            return None, "That stock quantity isn't valid."
        how = f"Add {p['stock']} to the stock of {item.name} ({cur if cur is not None else 'not tracked'} -> {new})" if p.get("delta") else f"Set the stock of {item.name} to {new}"
        return {"kind": "stock", "item_id": item.id, "stock": new}, how + (" It will become unavailable at 0." if new == 0 else ".")
    if kind == "archive":
        if item.archived:
            return None, f"{item.name} is already removed from the menu."
        return {"kind": "archive", "item_id": item.id}, f"Remove {item.name} from the menu. Past orders are unaffected and you can restore it later."
    return None, "I can't do that change."


def apply(db: Session, action: dict) -> str:
    item = db.get(MenuItem, action["item_id"])
    if item is None:
        return "That dish no longer exists."
    k = action["kind"]
    if k == "price":
        old, item.price = item.price, action["price"]
        return f"Done. {item.name} is now {inr(item.price)} (was {inr(old)}). Guests see the new price immediately."
    if k == "availability":
        item.available = bool(action["available"])
        return f"Done. {item.name} is now {'available' if item.available else 'unavailable'}."
    if k == "stock":
        item.stock_quantity = action["stock"]
        if not item.archived:
            item.available = action["stock"] > 0
        return f"Done. {item.name} stock is now {item.stock_quantity}" + ("; it is marked unavailable." if item.stock_quantity == 0 else ".")
    if k == "archive":
        item.archived, item.available = True, False
        return f"Done. {item.name} was removed from the menu (restorable in Menu Manager)."
    return "Nothing was changed."
