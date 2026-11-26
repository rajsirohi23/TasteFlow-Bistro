"""Order business rules. The ONLY place that prices, validates and saves orders.

Web checkout, the chat agents and voice all call these functions, so the LLM
can never decide a price, a total, a stock level or whether an order was saved.
"""
import secrets
from collections import defaultdict

from sqlalchemy.orm import Session, object_session

import config
from models import Ingredient, MenuItem, Order, OrderItem, OrderStatusEvent, Recipe
from order_schemas import OrderItemResponse, OrderResponse
from services.kitchen_service import get_kitchen_load


ALLOWED_STATUS_TRANSITIONS = {
    "pending": {"preparing"},
    "preparing": {"ready"},
    "ready": {"completed"},
    "completed": set(),
    "cancelled": set(),
}


def is_valid_status_transition(current_status: str, new_status: str) -> bool:
    """Check whether an order can move to the requested status."""
    if current_status == new_status:
        return True
    return new_status in ALLOWED_STATUS_TRANSITIONS.get(current_status, set())


class OrderError(Exception):
    """A business-rule failure that maps cleanly to an HTTP status."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def is_orderable(item: MenuItem) -> bool:
    return bool(item.available) and (item.stock_quantity is None or item.stock_quantity > 0)


def price_lines(db: Session, lines: list[tuple[int, int]]) -> dict:
    """Validate (menu_item_id, quantity) pairs and price them from the DB.

    Raises OrderError(404) for unknown dishes, 409 for unavailable / sold-out /
    insufficient stock, 422 when the order is too large.
    """
    merged: dict[int, int] = defaultdict(int)
    for item_id, quantity in lines:
        merged[item_id] += quantity

    priced, total_amount, total_items = [], 0, 0
    for item_id, quantity in merged.items():
        item = db.get(MenuItem, item_id)
        if item is None:
            raise OrderError(404, f"Menu item {item_id} was not found")
        if not is_orderable(item):
            raise OrderError(409, f"{item.name} is currently unavailable")
        if item.stock_quantity is not None and quantity > item.stock_quantity:
            raise OrderError(409, f"Only {item.stock_quantity} {item.name} left")
        subtotal = item.price * quantity
        priced.append({"menu_item_id": item.id, "name": item.name,
                       "quantity": quantity, "unit_price": item.price,
                       "subtotal": subtotal, "category": item.category})
        total_amount += subtotal
        total_items += quantity

    if total_items > config.MAX_ITEMS_PER_ORDER:
        raise OrderError(
            422, f"An order can contain at most {config.MAX_ITEMS_PER_ORDER} items"
        )
    return {"lines": priced, "total_items": total_items, "total_amount": total_amount}


def _new_tracking_code(db: Session) -> str:
    while True:
        code = secrets.token_hex(4).upper()
        if not db.query(Order.id).filter(Order.tracking_code == code).first():
            return code


def create_order(
    db: Session,
    customer_name: str,
    lines: list[tuple[int, int]],
    source: str = "web",
    session_id: str | None = None,
    is_demo: bool = False,
    order_type: str = "takeaway",
    table_number: str | None = None,
    notes: str | None = None,
) -> Order:
    """Price, validate, reserve stock and save an order in ONE transaction.

    Stock rules:
        - Dishes WITH a recipe: ingredient stock is checked and deducted
          (all-or-nothing) and every deduction is linked to the order id, so a
          cancellation can restore it exactly once.
        - Dishes WITHOUT a recipe: the old per-dish stock_quantity is used
          (price_lines already checked it); it is reduced here.
    """
    # Imported here because inventory_service itself imports this module
    # (a top-level import would be circular).
    from services.inventory_service import (
        calculate_recipe_requirements,
        consume_ingredients_for_order,
    )

    priced = price_lines(db, lines)

    # Step 1: split lines into recipe-based and legacy, and total the ingredient needs
    recipe_lines: list[dict] = []
    legacy_lines: list[dict] = []
    needed: dict[int, dict] = {}  # ingredient_id -> {total_required, ingredient_name}

    for line in priced["lines"]:
        try:
            requirements = calculate_recipe_requirements(
                db, line["menu_item_id"], line["quantity"]
            )
        except ValueError:
            legacy_lines.append(line)  # no recipe configured -> old stock_quantity rules
            continue
        recipe_lines.append(line)
        for req in requirements:
            entry = needed.setdefault(req["ingredient_id"], {
                "total_required": 0,
                "ingredient_name": req["ingredient_name"],
            })
            entry["total_required"] += req["total_required"]

    # Step 2: every ingredient must be in stock BEFORE anything is saved
    insufficient = []
    for ing_id, info in needed.items():
        ing = db.get(Ingredient, ing_id)
        available = ing.quantity if ing is not None else 0
        if info["total_required"] > available:
            insufficient.append(
                f"{info['ingredient_name']}: need {info['total_required']}, have {available}"
            )
    if insufficient:
        raise OrderError(
            409, "Insufficient ingredients to fulfill order. " + "; ".join(insufficient)
        )

    # Step 3: kitchen ETA
    load = get_kitchen_load(
        db, [(l["menu_item_id"], l["quantity"]) for l in priced["lines"]]
    )
    eta = max(config.MIN_ETA_MINUTES, load["estimated_ready_minutes"])

    # Step 4: save the order and deduct stock in one transaction
    try:
        order = Order(
            customer_name=customer_name.strip(),
            status="pending",
            total_amount=priced["total_amount"],
            source=source,
            session_id=session_id,
            is_demo=is_demo,
            tracking_code=_new_tracking_code(db),
            eta_minutes=eta,
            order_type=order_type if order_type in ("takeaway", "dine_in") else "takeaway",
            table_number=(table_number or None),
            notes=((notes or "").strip()[:300] or None),
        )
        db.add(order)
        db.flush()  # gives order.id
        db.add(OrderStatusEvent(order_id=order.id, status="pending"))
        for line in priced["lines"]:
            db.add(OrderItem(order_id=order.id, menu_item_id=line["menu_item_id"],
                             quantity=line["quantity"], unit_price=line["unit_price"]))

        # legacy per-dish stock
        for line in legacy_lines:
            item = db.get(MenuItem, line["menu_item_id"])
            if item is not None and item.stock_quantity is not None:
                item.stock_quantity -= line["quantity"]
                if item.stock_quantity <= 0:
                    item.available = False

        # ingredient stock, linked to this order id (this call commits)
        if recipe_lines:
            result = consume_ingredients_for_order(db, order.id, recipe_lines)
            if not result["success"]:
                raise OrderError(409, result.get("message", "Could not deduct ingredients"))

        db.commit()
        db.refresh(order)
        return order
    except Exception:
        db.rollback()
        raise


def restore_stock(db: Session, order: Order) -> None:
    """Give stock back when an order is cancelled (exactly once).

    - Ingredient stock is restored from the movements linked to this order.
    - Dishes that have NO recipe get their legacy stock_quantity back.
    """
    from services.inventory_service import restore_ingredients_for_order

    result = restore_ingredients_for_order(db, order.id)
    if result.get("already_restored"):
        return

    for oi in db.query(OrderItem).filter(OrderItem.order_id == order.id).all():
        if db.query(Recipe.id).filter(Recipe.menu_item_id == oi.menu_item_id).first():
            continue  # recipe dish: handled by the ingredient restore above
        item = db.get(MenuItem, oi.menu_item_id)
        if item is not None and item.stock_quantity is not None:
            was_zero = item.stock_quantity <= 0
            item.stock_quantity += oi.quantity
            if was_zero and item.stock_quantity > 0:
                item.available = True


def set_status(db: Session, order: Order, new_status: str) -> None:
    """Change status, record the timestamped event, restore stock on cancel.

    Stock deduction flow:
        - Order created -> status "pending" (no deduction yet - deduction happens
          at creation time via create_order)
        - Kitchen advances to "preparing" - no additional deduction (already done)
        - Order "completed" - no additional deduction
        - Order "cancelled" - restores all previously deducted ingredients

    Note: The actual ingredient deduction occurs in create_order() as part of
    the order creation transaction. set_status only handles cancellation
    restoration.
    """
    if order.status == new_status:
        return
    order.status = new_status
    db.add(OrderStatusEvent(order_id=order.id, status=new_status))
    if new_status == "cancelled":
        restore_stock(db, order)



def _items_by_order(db: Session, order_ids: list[int]) -> dict[int, list[OrderItem]]:
    """Load the line items for many orders in one query."""
    grouped: dict[int, list[OrderItem]] = defaultdict(list)
    if order_ids:
        rows = (
            db.query(OrderItem)
            .filter(OrderItem.order_id.in_(order_ids))
            .order_by(OrderItem.id)
            .all()
        )
        for row in rows:
            grouped[row.order_id].append(row)
    return grouped


def _build_response(order: Order, items: list[OrderItem]) -> OrderResponse:
    # The Order model has no `items` attribute, so the line items are passed in explicitly.
    return OrderResponse(
        id=order.id,
        customer_name=order.customer_name,
        status=order.status,
        total_amount=order.total_amount,
        created_at=order.created_at,
        items=[OrderItemResponse.model_validate(i) for i in items],
        tracking_code=order.tracking_code,
        eta_minutes=order.eta_minutes,
        order_type=order.order_type or "takeaway",
        table_number=order.table_number,
        notes=order.notes,
    )


def order_to_response(db_or_order, order: Order | None = None) -> OrderResponse:
    """Convert an Order into an API response (with its items).

    Works with both call styles used in the project:
        order_to_response(db, order)   and   order_to_response(order)
    """
    if order is None:
        order = db_or_order
        db = object_session(order)
    else:
        db = db_or_order
    return _build_response(order, _items_by_order(db, [order.id]).get(order.id, []))


def orders_to_responses(db_or_orders, orders: list[Order] | None = None) -> list[OrderResponse]:
    """Convert a list of Orders into API responses (works with or without the db argument)."""
    if orders is None:
        orders = list(db_or_orders)
        db = object_session(orders[0]) if orders else None
    else:
        db = db_or_orders
    if not orders:
        return []
    grouped = _items_by_order(db, [o.id for o in orders])
    return [_build_response(o, grouped.get(o.id, [])) for o in orders]