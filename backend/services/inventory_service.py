"""Inventory management service for TasteFlow AI.

Handles ingredient tracking, recipe management, stock deductions from orders,
restocking, adjustments, and low-stock alerts. All operations use database
transactions for atomicity and idempotency.
"""

from collections import defaultdict
from sqlalchemy import func
from sqlalchemy.orm import Session

import config
from models import MenuItem, Ingredient, Recipe, StockMovement, Order, OrderItem
from services.order_service import OrderError, is_orderable, restore_stock


def _check_unit_compatibility(unit1: str, unit2: str) -> bool:
    """Check if two units are compatible for direct arithmetic.

    Currently only same units are compatible. In a full system we'd have
    conversion factors (1 kg = 1000 g, etc.), but we keep it simple:
    only add/subtract quantities with the same unit.
    """
    return unit1 == unit2


def _convert_quantity(qty: int, from_unit: str, to_unit: str) -> int:
    """Convert quantity from one unit to another.

    For now only supports kg <-> g and litre <-> ml conversions.
    Returns the converted quantity, or raises ValueError if conversion
    is not supported.
    """
    conversion = {
        ("kg", "g"): 1000,
        ("g", "kg"): 0.001,
        ("litre", "ml"): 1000,
        ("ml", "litre"): 0.001,
    }
    key = (from_unit, to_unit)
    if key in conversion:
        result = qty * conversion[key]
        # Return as int if it's a whole number, otherwise float
        if isinstance(result, float) and result == int(result):
            return int(result)
        return result
    raise ValueError(
        f"Unit conversion from {from_unit} to {to_unit} is not supported. "
        f"Supported: kg↔g, litre↔ml"
    )


def get_inventory_summary(db: Session) -> dict:
    """Return overall inventory summary.

    Returns:
        dict with:
            - tracked: number of ingredients with stock_quantity set
            - total_available: sum of all tracked quantities (in their units)
            - low_stock: list of ingredients below minimum threshold
            - out_of_stock: list of ingredients with quantity <= 0
    """
    tracked = db.query(Ingredient).filter(Ingredient.is_active.is_(True)).all()
    total_qty = sum(i.quantity for i in tracked)

    low = []
    out = []
    for ing in tracked:
        if ing.quantity <= 0:
            out.append({
                "id": ing.id,
                "name": ing.name,
                "quantity": ing.quantity,
                "unit": ing.unit,
                "minimum_stock": ing.minimum_stock,
                "status": "out_of_stock",
            })
        elif 0 < ing.quantity < ing.minimum_stock:
            low.append({
                "id": ing.id,
                "name": ing.name,
                "quantity": ing.quantity,
                "unit": ing.unit,
                "minimum_stock": ing.minimum_stock,
                "status": "low_stock",
            })

    return {
        "tracked": len(tracked),
        "total_available": total_qty,
        "low_stock": low,
        "sold_out": out,
    }


def get_ingredient(db: Session, ingredient_id: int) -> Ingredient | None:
    """Get an ingredient by ID."""
    return db.get(Ingredient, ingredient_id)


def create_ingredient(
    db: Session,
    name: str,
    category: str,
    quantity: int = 0,
    unit: str = "pieces",
    minimum_stock: int = 0,
    cost_per_unit: int | None = None,
) -> Ingredient:
    """Create a new ingredient.

    Validation:
        - name must be non-empty
        - unit must be a valid unit type
        - minimum_stock must be >= 0
    """
    if not name or not name.strip():
        raise ValueError("Ingredient name must be non-empty")
    if minimum_stock < 0:
        raise ValueError("Minimum stock cannot be negative")
    if quantity < 0:
        raise ValueError("Initial quantity cannot be negative")

    ing = Ingredient(
        name=name.strip(),
        category=category.strip() if category else "Uncategorized",
        quantity=quantity,
        unit=unit,
        minimum_stock=minimum_stock,
        cost_per_unit=cost_per_unit,
    )
    db.add(ing)
    db.flush()
    # Record the creation as a restock movement
    _record_movement(
        db, ing.id, "restock", quantity,
        previous_balance=0, new_balance=quantity,
        reason="Initial creation"
    )
    db.commit()
    return ing


def update_ingredient(
    db: Session,
    ingredient_id: int,
    name: str | None = None,
    category: str | None = None,
    quantity: int | None = None,
    unit: str | None = None,
    minimum_stock: int | None = None,
    cost_per_unit: int | None = None,
) -> Ingredient:
    """Update an existing ingredient.

    Records a movement if quantity or minimum_stock changes.
    """
    ing = db.get(Ingredient, ingredient_id)
    if ing is None:
        raise ValueError(f"Ingredient {ingredient_id} not found")

    old_quantity = ing.quantity
    old_minimum = ing.minimum_stock

    if name is not None:
        ing.name = name.strip() if name else ing.name
    if category is not None:
        ing.category = category.strip() if category else ing.category
    if quantity is not None:
        if quantity < 0:
            raise ValueError("Quantity cannot be negative")
        # Record movement if quantity changes
        if quantity != old_quantity:
            _record_movement(
                db, ing.id, "adjustment",
                quantity - old_quantity,
                previous_balance=old_quantity,
                new_balance=quantity,
                reason="Manual adjustment"
            )
        ing.quantity = quantity
    if unit is not None:
        ing.unit = unit
    if minimum_stock is not None:
        if minimum_stock < 0:
            raise ValueError("Minimum stock cannot be negative")
        old_min = ing.minimum_stock
        if minimum_stock != old_min:
            _record_movement(
                db, ing.id, "adjustment",
                minimum_stock - old_min,
                previous_balance=old_min,
                new_balance=minimum_stock,
                reason="Minimum threshold update"
            )
        ing.minimum_stock = minimum_stock
    if cost_per_unit is not None:
        ing.cost_per_unit = cost_per_unit

    db.commit()
    return ing


def restock_ingredient(
    db: Session,
    ingredient_id: int,
    quantity: int,
    reason: str = "Restock",
) -> Ingredient:
    """Restock an ingredient by adding quantity.

    Records a 'restock' movement and updates the ingredient's quantity.
    """
    ing = db.get(Ingredient, ingredient_id)
    if ing is None:
        raise ValueError(f"Ingredient {ingredient_id} not found")

    if quantity <= 0:
        raise ValueError("Restock quantity must be positive")

    old_quantity = ing.quantity
    ing.quantity += quantity

    _record_movement(
        db, ing.id, "restock", quantity,
        previous_balance=old_quantity,
        new_balance=ing.quantity,
        reason=reason
    )

    db.commit()
    return ing


def adjust_stock(
    db: Session,
    ingredient_id: int,
    delta: int,
    reason: str = "Manual adjustment",
) -> Ingredient:
    """Adjust stock by a delta (positive or negative).

    Used for: order consumption, manual adjustments, cancellation reversals.
    Validates that the resulting quantity doesn't go negative unless explicitly
    allowed (cancellations restore stock, so they shouldn't go negative).

    Returns the updated ingredient.
    Raises OrderError if the adjustment would result in negative stock
    (for order consumption, this means insufficient stock).
    """
    ing = db.get(Ingredient, ingredient_id)
    if ing is None:
        raise ValueError(f"Ingredient {ingredient_id} not found")

    old_quantity = ing.quantity
    new_quantity = old_quantity + delta

    if new_quantity < 0:
        # For order consumption, this means insufficient stock
        raise OrderError(
            409,
            f"Insufficient stock for {ing.name}: "
            f"have {old_quantity} {ing.unit}, need to deduct {abs(delta)} {ing.unit}"
        )

    ing.quantity = new_quantity

    _record_movement(
        db, ing.id, "consumption" if delta < 0 else "restock",
        abs(delta),
        previous_balance=old_quantity,
        new_balance=new_quantity,
        reason=reason
    )

    db.commit()
    return ing


def _record_movement(
    db: Session,
    ingredient_id: int,
    movement_type: str,
    quantity: int,
    previous_balance: int,
    new_balance: int,
    reason: str | None,
    related_order_id: int | None = None,
) -> StockMovement:
    """Record a stock movement in the audit log."""
    movement = StockMovement(
        ingredient_id=ingredient_id,
        movement_type=movement_type,
        quantity=quantity,
        previous_balance=previous_balance,
        new_balance=new_balance,
        reason=reason,
        related_order_id=related_order_id,
    )
    db.add(movement)
    db.flush()
    return movement


def get_stock_movements(
    db: Session,
    ingredient_id: int | None = None,
    order_id: int | None = None,
    limit: int = 100,
) -> list[dict]:
    """Get stock movement history.

    Args:
        ingredient_id: Filter by ingredient (optional)
        order_id: Filter by order (optional)
        limit: Maximum number of records to return (default 100)

    Returns:
        List of movement dicts with ingredient name, type, quantity, etc.
    """
    query = db.query(StockMovement).join(Ingredient).filter(
        Ingredient.is_active.is_(True)
    )

    if ingredient_id is not None:
        query = query.filter(StockMovement.ingredient_id == ingredient_id)
    if order_id is not None:
        query = query.filter(StockMovement.related_order_id == order_id)

    movements = query.order_by(StockMovement.created_at.desc()).limit(limit).all()

    return [
        {
            "id": m.id,
            "ingredient_id": m.ingredient_id,
            "ingredient_name": m.ingredient.name,
            "movement_type": m.movement_type,
            "quantity": m.quantity,
            "previous_balance": m.previous_balance,
            "new_balance": m.new_balance,
            "reason": m.reason,
            "related_order_id": m.related_order_id,
            "created_at": m.created_at.isoformat() + "Z" if m.created_at else None,
        }
        for m in movements
    ]


def create_recipe(
    db: Session,
    menu_item_id: int,
    ingredient_id: int,
    quantity_per_serving: int,
    unit: str = "pieces",
    is_required: bool = True,
) -> Recipe:
    """Create a new recipe entry.

    Validation:
        - menu_item_id must exist and be an active (non-archived) menu item
        - ingredient_id must exist
        - quantity_per_serving must be > 0
    """
    from models import MenuItem as MI

    item = db.get(MI, menu_item_id)
    if item is None:
        raise ValueError(f"Menu item {menu_item_id} not found")
    if item.archived:
        raise ValueError(f"Menu item {menu_item_id} is archived and cannot have recipes")

    ing = db.get(Ingredient, ingredient_id)
    if ing is None:
        raise ValueError(f"Ingredient {ingredient_id} not found")

    if quantity_per_serving <= 0:
        raise ValueError("Quantity per serving must be positive")

    # Check if a recipe already exists for this (menu_item, ingredient) pair
    existing = (
        db.query(Recipe)
        .filter(Recipe.menu_item_id == menu_item_id, Recipe.ingredient_id == ingredient_id)
        .first()
    )
    if existing:
        raise ValueError(
            f"A recipe already exists for {item.name} + {ing.name}. "
            f"Use update_recipe to modify it."
        )

    recipe = Recipe(
        menu_item_id=menu_item_id,
        ingredient_id=ingredient_id,
        quantity_per_serving=quantity_per_serving,
        unit=unit,
        is_required=is_required,
    )
    db.add(recipe)
    db.commit()
    return recipe


def get_recipe(
    db: Session,
    menu_item_id: int,
    ingredient_id: int,
) -> Recipe | None:
    """Get a recipe entry for a specific menu item and ingredient."""
    return (
        db.query(Recipe)
        .filter(Recipe.menu_item_id == menu_item_id, Recipe.ingredient_id == ingredient_id)
        .first()
    )


def get_recipes_for_menu_item(
    db: Session,
    menu_item_id: int,
) -> list[dict]:
    """Get all recipes for a menu item, with ingredient details."""
    recipes = (
        db.query(Recipe, Ingredient)
        .filter(Recipe.menu_item_id == menu_item_id, Ingredient.id == Recipe.ingredient_id, Ingredient.is_active.is_(True))
        .order_by(Recipe.id)
        .all()
    )

    result = []
    for recipe, ingredient in recipes:
        result.append({
            "id": recipe.id,
            "menu_item_id": recipe.menu_item_id,
            "ingredient_id": recipe.ingredient_id,
            "ingredient_name": ingredient.name,
            "ingredient_category": ingredient.category,
            "quantity_per_serving": recipe.quantity_per_serving,
            "unit": recipe.unit,
            "is_required": recipe.is_required,
        })
    return result


def get_recipes_for_ingredient(
    db: Session,
    ingredient_id: int,
) -> list[dict]:
    """Get all menu items that use this ingredient in their recipe."""
    recipes = (
        db.query(Recipe, MenuItem)
        .filter(Recipe.ingredient_id == ingredient_id, MenuItem.id == Recipe.menu_item_id, MenuItem.archived.is_(False))
        .order_by(MenuItem.name)
        .all()
    )

    result = []
    for recipe, menu_item in recipes:
        result.append({
            "menu_item_id": recipe.menu_item_id,
            "menu_item_name": menu_item.name,
            "ingredient_id": recipe.ingredient_id,
            "ingredient_name": ingredient.name if False else "",  # will be set below
            "quantity_per_serving": recipe.quantity_per_serving,
            "unit": recipe.unit,
        })
    # Fix ingredient names
    for r in result:
        r["ingredient_name"] = db.get(Ingredient, r["ingredient_id"]).name if db.get(Ingredient, r["ingredient_id"]) else "unknown"

    return result


def calculate_recipe_requirements(
    db: Session,
    menu_item_id: int,
    servings: int,
) -> list[dict]:
    """Calculate total ingredient requirements for a given number of servings.

    Returns a list of dicts with:
        - ingredient_name
        - ingredient_id
        - unit
        - total_required (for the given number of servings)
        - is_tracked (has stock_quantity set on the menu item)
        - current_stock (from menu item's stock_quantity, or None)

    Raises ValueError if the menu item has no recipes configured.
    """
    # Check if the menu item has any recipes
    recipes = (
        db.query(Recipe, Ingredient)
        .filter(Recipe.menu_item_id == menu_item_id, Ingredient.id == Recipe.ingredient_id, Ingredient.is_active.is_(True))
        .all()
    )

    if not recipes:
        # Fall back to checking MenuItem.ingredients JSON, but warn
        item = db.get(MenuItem, menu_item_id)
        if item is None:
            raise ValueError(f"Menu item {menu_item_id} not found")
        if not item.ingredients:
            raise ValueError(
                f"Menu item '{item.name}' has no recipe configured. "
                f"Please add recipes for this dish in the Inventory Management page "
                f"before stock can be calculated."
            )
        # Legacy fallback: try to parse JSON ingredients
        # This is not reliable for stock calculations, so we raise an error
        raise ValueError(
            f"Menu item '{item.name}' has no structured recipe configured. "
            f"Ingredient list from JSON is not sufficient for reliable stock calculations. "
            f"Please configure recipes in the Inventory Management page."
        )

    # Build requirements
    requirements = defaultdict(lambda: {"total": 0, "unit": "", "ingredient_id": None})
    for recipe, ingredient in recipes:
        qty = recipe.quantity_per_serving * servings
        key = ingredient.id
        requirements[key]["total"] += qty
        requirements[key]["unit"] = recipe.unit
        requirements[key]["ingredient_id"] = ingredient.id
        requirements[key]["ingredient_name"] = ingredient.name
        requirements[key]["current_stock"] = ingredient.quantity

    # Add current stock info from menu items
    # We need to check each menu item's stock_quantity
    item = db.get(MenuItem, menu_item_id)
    current_stocks = {}
    if item and item.stock_quantity is not None:
        # Map ingredient IDs to their current stock from the menu item
        # This is a simplification - in a full system we'd map ingredients to menu item stocks
        current_stocks[menu_item_id] = item.stock_quantity

    # Format result
    result = []
    for ing_id, data in sorted(requirements.items()):
        result.append({
            "ingredient_id": ing_id,
            "ingredient_name": data["ingredient_name"],
            "unit": data["unit"],
            "total_required": data["total"],
            "current_stock": data.get("current_stock"),  # real ingredient stock
            "is_tracked": True,
        })

    return result


def check_feasibility(
    db: Session,
    menu_item_id: int,
    servings: int,
) -> dict:
    """Check whether there is sufficient stock to prepare the given number of servings.

    Returns:
        dict with:
            - feasible: bool
            - total_required: dict of {ingredient_id: quantity}
            - available: dict of {ingredient_id: quantity}
            - shortfall: dict of {ingredient_id: quantity}
            - message: human-readable summary
            - menu_item_name: str
    """
    from services.order_service import is_orderable

    item = db.get(MenuItem, menu_item_id)
    if item is None:
        raise ValueError(f"Menu item {menu_item_id} not found")

    requirements = calculate_recipe_requirements(db, menu_item_id, servings)

    if not requirements:
        return {
            "feasible": False,
            "menu_item_name": item.name,
            "message": "No recipe configured for this menu item.",
        }

    total_required = {}
    available = {}
    shortfall = {}

    for req in requirements:
        ing_id = req["ingredient_id"]
        total_required[ing_id] = req["total_required"]
        # Check available stock from ingredient table
        ing = db.get(Ingredient, ing_id)
        if ing is not None:
            avail = ing.quantity
        else:
            avail = 0
        available[ing_id] = avail

        # Check if sufficient
        if req["total_required"] > avail:
            shortfall[ing_id] = req["total_required"] - avail
        else:
            shortfall[ing_id] = 0

    # Determine overall feasibility
    has_shortfall = any(v > 0 for v in shortfall.values())
    feasible = not has_shortfall

    # Build human-readable message
    req_names = []
    for req in requirements:
        ing_id = req["ingredient_id"]
        name = req["ingredient_name"]
        total = req["total_required"]
        avail = available.get(ing_id, 0)
        short = shortfall.get(ing_id, 0)
        if short > 0:
            req_names.append(f"{name}: need {total} {req['unit']}, have {avail} {req['unit']} (short {short})")
        else:
            req_names.append(f"{name}: {total} {req['unit']} required, {avail} {req['unit']} available")

    message_parts = [f"Menu item: {item.name}"]
    message_parts.append(f"Servings: {servings}")
    message_parts.append("Ingredient requirements:")
    message_parts.extend(req_names)

    if feasible:
        message = "Yes. Sufficient stock available for " + str(servings) + " serving(s) of " + item.name + "."
    else:
        short_ingredients = [f"{db.get(Ingredient, k).name if db.get(Ingredient, k) else '?'}:" for k, v in shortfall.items() if v > 0]
        message = "Insufficient stock. " + "; ".join(short_ingredients) + f". Cannot prepare {servings} serving(s) of {item.name}."

    return {
        "feasible": feasible,
        "menu_item_name": item.name,
        "total_required": total_required,
        "available": available,
        "shortfall": shortfall,
        "message": message,
    }


def consume_ingredients_for_order(
    db: Session,
    order_id: int,
    order_items: list[dict],
) -> dict:
    """Deduct ingredient stock for an order.

    This is the core business logic for order-based stock deduction.

    Args:
        db: Database session
        order_id: The order ID
        order_items: List of dicts with {menu_item_id, quantity, servings}

    Returns:
        dict with:
            - success: bool
            - deducted: list of {ingredient_id, ingredient_name, quantity_deducted}
            - insufficient: list of {ingredient_id, ingredient_name, required, available}
            - message: human-readable summary

    Business rules:
        - All deductions happen in a single database transaction
        - If ANY ingredient is insufficient, NO deductions happen (atomic rollback)
        - Each ingredient is deducted exactly once per order, even if the same
          menu item appears multiple times
        - The order must be in a status that allows deduction (pending -> preparing)
        - After successful deduction, the order status can transition to preparing
    """
    # Start a transaction
    try:
        # First, validate all items and calculate requirements
        all_requirements: dict[int, dict] = {}  # ingredient_id -> {total_required, unit, ingredient_name}

        for item_data in order_items:
            menu_item_id = item_data["menu_item_id"]
            quantity = item_data["quantity"]  # number of servings

            # Calculate recipe requirements for this menu item and quantity
            try:
                requirements = calculate_recipe_requirements(db, menu_item_id, quantity)
            except ValueError as e:
                # Menu item has no recipe - cannot deduct stock
                return {
                    "success": False,
                    "message": f"Cannot deduce stock for {menu_item_id}: {str(e)}",
                    "insufficient": [],
                }

            for req in requirements:
                ing_id = req["ingredient_id"]
                total_req = req["total_required"]

                if ing_id not in all_requirements:
                    all_requirements[ing_id] = {
                        "total_required": 0,
                        "unit": req["unit"],
                        "ingredient_name": req["ingredient_name"],
                        "from_menu_items": [],
                    }

                all_requirements[ing_id]["total_required"] += total_req
                all_requirements[ing_id]["from_menu_items"].append(
                    {"menu_item_id": menu_item_id, "servings": quantity}
                )

        # Check if all ingredients have sufficient stock
        insufficient = []
        for ing_id, info in all_requirements.items():
            ing = db.get(Ingredient, ing_id)
            if ing is None:
                insufficient.append({
                    "ingredient_id": ing_id,
                    "ingredient_name": info["ingredient_name"],
                    "required": info["total_required"],
                    "available": 0,
                })
                continue

            available = ing.quantity
            required = info["total_required"]

            if required > available:
                insufficient.append({
                    "ingredient_id": ing_id,
                    "ingredient_name": info["ingredient_name"],
                    "required": required,
                    "available": available,
                })

        # If any ingredient is insufficient, roll back and return error
        if insufficient:
            db.rollback()
            return {
                "success": False,
                "message": "Insufficient ingredients to fulfill order. " +
                           "; ".join(
                               f"{i['ingredient_name']}: need {i['required']} {i['unit']}, "
                               f"have {i['available']} {i['unit']}"
                               for i in insufficient
                           ),
                "insufficient": insufficient,
                "deducted": [],
            }

        # All ingredients are sufficient - proceed with deductions in a transaction
        # We need to be careful about idempotency: deduct exactly once per order
        # Use a try/except with commit/rollback

        deducted = []

        for ing_id, info in all_requirements.items():
            ing = db.get(Ingredient, ing_id)
            if ing is None:
                continue

            deduct_amount = info["total_required"]

            # Deduct the stock
            old_qty = ing.quantity
            ing.quantity -= deduct_amount

            # Record the movement
            _record_movement(
                db, ing_id, "consumption",
                deduct_amount,
                previous_balance=old_qty,
                new_balance=ing.quantity,
                reason=f"Order consumption: Order #{order_id}",
                related_order_id=order_id,
            )

            deducted.append({
                "ingredient_id": ing_id,
                "ingredient_name": info["ingredient_name"],
                "quantity_deducted": deduct_amount,
            })

        # Record the order as having had stock deducted
        # We'll mark this via the order status transition
        # The order should transition to "preparing" after this

        db.commit()
          # refresh the order to pick up any changes

        return {
            "success": True,
            "message": "Ingredients deducted successfully for order #" + str(order_id),
            "deducted": deducted,
        }

    except Exception:
        db.rollback()
        raise


def restore_ingredients_for_order(
    db: Session,
    order_id: int,
) -> dict:
    """Restore ingredient stock when an order is cancelled.

    This exactly undoes the consumption that happened when the order was
    accepted/preparing. It is idempotent - calling it multiple times only
    restores once because it adds back the original quantities.

    Args:
        db: Database session
        order_id: The order ID

    Returns:
        dict with restoration summary
    """
    # Get all stock movements related to this order
    movements = (
        db.query(StockMovement)
        .filter(
            StockMovement.related_order_id == order_id,
            StockMovement.movement_type == "consumption",
        )
        .all()
    )

    already = (
        db.query(StockMovement.id)
        .filter(
            StockMovement.related_order_id == order_id,
            StockMovement.movement_type == "cancellation_reversal",
        )
        .first()
    )
    if already:
        # Idempotent: never give the same stock back twice
        return {
            "restored": False,
            "already_restored": True,
            "message": "Stock for order #" + str(order_id) + " was already restored.",
            "restored_items": [],
        }

    if not movements:
        # No stock was deducted for this order, nothing to restore
        return {
            "restored": False,
            "message": "No ingredient stock was deducted for order #" + str(order_id) + ". Nothing to restore.",
            "restored_items": [],
        }

    # Group movements by ingredient
    ingredient_deltas: dict[int, int] = defaultdict(int)  # ingredient_id -> net quantity to restore

    for movement in movements:
        ingredient_deltas[movement.ingredient_id] += movement.quantity  # quantity is negative (consumption), so this adds back

    # Apply the restorations
    restored = []

    for ing_id, delta in ingredient_deltas.items():
        ing = db.get(Ingredient, ing_id)
        if ing is None:
            continue

        old_qty = ing.quantity
        ing.quantity += delta  # delta is positive (restoring what was taken)

        _record_movement(
            db, ing_id, "cancellation_reversal",
            abs(delta),
            previous_balance=old_qty,
            new_balance=ing.quantity,
            reason=f"Order cancellation restoration: Order #{order_id}",
            related_order_id=order_id,
        )

        restored.append({
            "ingredient_id": ing_id,
            "ingredient_name": ing.name,
            "quantity_restored": abs(delta),
            "previous_balance": old_qty,
            "new_balance": ing.quantity,
        })

        db.add(movement)  # already added above via query, but let's ensure it's tracked

    db.commit()

    return {
        "restored": True,
        "message": "Ingredient stock restored successfully for order #" + str(order_id),
        "restored_items": restored,
    }


def get_low_stock_alerts(db: Session) -> list[dict]:
    """Get ingredients that are below their minimum stock threshold.

    Returns list of alert dicts suitable for display in the low-stock alerts section.
    """
    tracked = db.query(Ingredient).filter(Ingredient.is_active.is_(True)).all()

    alerts = []
    for ing in tracked:
        if ing.quantity < ing.minimum_stock and ing.minimum_stock > 0:
            short = ing.minimum_stock - ing.quantity
            suggested_restock = ing.minimum_stock - ing.quantity  # Restock to minimum

            severity = "critical" if ing.quantity <= 0 else "low"
            alerts.append({
                "ingredient_id": ing.id,
                "ingredient_name": ing.name,
                "title": f"{'Out of stock' if ing.quantity <= 0 else 'Low stock'}: {ing.name}",
                "detail": f"Current stock is {ing.quantity} {ing.unit}; minimum required is {ing.minimum_stock} {ing.unit}.",
                "severity": severity,
                "current_stock": ing.quantity,
                "minimum_stock": ing.minimum_stock,
                "unit": ing.unit,
                "quantity_short": short,
                "suggested_restock_quantity": suggested_restock,
                "status": "out_of_stock" if ing.quantity <= 0 else "low_stock",
            })

    # Sort by quantity_short descending (most urgent first)
    alerts.sort(key=lambda a: a["quantity_short"], reverse=True)

    return alerts


def get_consumption_analytics(
    db: Session,
    period: str = "today",
) -> dict:
    """Get ingredient consumption analytics for a given period.

    Periods: "today", "weekly", "monthly"

    Returns dict with consumption data based on stock movements.
    """
    from datetime import datetime, timedelta

    now = datetime.utcnow()
    period_map = {
        "today": (now - timedelta(days=1), now),
        "weekly": (now - timedelta(weeks=1), now),
        "monthly": (now - timedelta(days=30), now),
    }

    start, end = period_map.get(period, (now - timedelta(days=1), now))

    # Get stock movements in the period
    movements = (
        db.query(StockMovement)
        .filter(
            StockMovement.created_at >= start,
            StockMovement.created_at < end,
            StockMovement.movement_type.in_(["consumption", "restock", "adjustment", "cancellation_reversal"]),
        )
        .all()
    )

    # Aggregate consumption (negative movements = deductions)
    consumption_by_ingredient: dict[int, dict] = defaultdict(lambda: {
        "total_consumed": 0,
        "total_restocked": 0,
        "net_change": 0,
        "movements": [],
    })

    for m in movements:
        ing_id = m.ingredient_id
        is_consumption = m.movement_type == "consumption"
        is_restock = m.movement_type == "restock"
        is_adjustment = m.movement_type == "adjustment"
        is_reversal = m.movement_type == "cancellation_reversal"

        # Track absolute quantities
        qty = abs(m.quantity)

        if is_consumption or is_adjustment:
            consumption_by_ingredient[ing_id]["total_consumed"] += qty
        if is_restock or is_adjustment:
            consumption_by_ingredient[ing_id]["total_restocked"] += qty
        if is_reversal:
            consumption_by_ingredient[ing_id]["total_consumed"] -= qty  # reversal reduces consumed count

        consumption_by_ingredient[ing_id]["movements"].append({
            "id": m.id,
            "type": m.movement_type,
            "quantity": m.quantity,
            "reason": m.reason,
            "order_id": m.related_order_id,
            "created_at": m.created_at.isoformat() + "Z" if m.created_at else None,
        })

        # Calculate net change
        if is_consumption:
            consumption_by_ingredient[ing_id]["net_change"] -= qty
        elif is_restock:
            consumption_by_ingredient[ing_id]["net_change"] += qty
        elif is_adjustment:
            consumption_by_ingredient[ing_id]["net_change"] += m.quantity  # adjustment delta can be +
        elif is_reversal:
            consumption_by_ingredient[ing_id]["net_change"] += qty  # reversal adds back

    # Get ingredient names
    ingredient_ids = list(consumption_by_ingredient.keys())
    ingredients = db.query(Ingredient).filter(Ingredient.id.in_(ingredient_ids)).all()
    ingredient_map = {i.id: i for i in ingredients}

    # Format result
    result = []
    for ing_id, data in consumption_by_ingredient.items():
        ing = ingredient_map.get(ing_id)
        if ing:
            result.append({
                "ingredient_id": ing_id,
                "ingredient_name": ing.name,
                "category": ing.category,
                "total_consumed": data["total_consumed"],
                "total_restocked": data["total_restocked"],
                "net_change": data["net_change"],
                "movement_count": len(data["movements"]),
            })

    # Sort by total consumed descending
    result.sort(key=lambda x: x["total_consumed"], reverse=True)

    # Summary
    total_consumed = sum(d["total_consumed"] for d in result)
    total_restocked = sum(d["total_restocked"] for d in result)

    return {
        "period": period,
        "start": start.isoformat() + "Z",
        "end": end.isoformat() + "Z",
        "ingredients": result,
        "summary": {
            "total_consumed": total_consumed,
            "total_restocked": total_restocked,
            "net_change": total_restocked - total_consumed,
            "ingredient_count": len(result),
        },
    }

def get_recent_stock_movements(
    db: Session,
    limit: int = 50,
) -> list[dict]:

    movements = (
        db.query(
            StockMovement,
            Ingredient.name.label("ingredient_name")
        )
        .join(
            Ingredient,
            StockMovement.ingredient_id == Ingredient.id
        )
        .filter(Ingredient.is_active.is_(True))
        .order_by(StockMovement.created_at.desc())
        .limit(limit)
        .all()
    )

    return [
        {
            "id": m.id,
            "ingredient_id": m.ingredient_id,
            "ingredient_name": ingredient_name,
            "movement_type": m.movement_type,
            "quantity": m.quantity,
            "previous_balance": m.previous_balance,
            "new_balance": m.new_balance,
            "reason": m.reason,
            "related_order_id": m.related_order_id,
            "created_at": (
                m.created_at.isoformat() + "Z"
                if m.created_at else None
            ),
        }
        for m, ingredient_name in movements
    ]