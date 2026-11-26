"""Inventory management API routes for TasteFlow AI.

Role-based access:
- Owner: full read/write access (all endpoints)
- Kitchen: read-only access (summary, ingredients list, feasibility checks)
- Customer/anonymous: no access

Endpoints follow the conventions established by existing routers (orders, kitchen, owner).
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Body
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from auth import require_role
from database import get_db
from services.inventory_service import (
    get_inventory_summary,
    create_ingredient,
    update_ingredient,
    restock_ingredient,
    adjust_stock,
    get_ingredient,
    create_recipe,
    get_recipe,
    get_recipes_for_menu_item,
    get_recipes_for_ingredient,
    calculate_recipe_requirements,
    check_feasibility,
    consume_ingredients_for_order,
    restore_ingredients_for_order,
    get_low_stock_alerts,
    get_consumption_analytics,
    get_recent_stock_movements,
)
from models import MenuItem, Ingredient, Recipe


router = APIRouter(prefix="/api/inventory", tags=["Inventory"])


def _bad_request(exc: ValueError) -> HTTPException:
    """Service code raises ValueError for bad input; return a clean 4xx instead of a 500."""
    msg = str(exc)
    return HTTPException(status_code=404 if "not found" in msg.lower() else 400, detail=msg)


class IngredientCreatePayload(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category: str = Field(default="Uncategorized", max_length=80)
    quantity: int = Field(default=0, ge=0)
    unit: str = Field(default="pieces", max_length=20)
    minimum_stock: int = Field(default=0, ge=0)
    cost_per_unit: int | None = Field(default=None, ge=0)


class IngredientUpdatePayload(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    category: str | None = Field(default=None, max_length=80)
    quantity: int | None = Field(default=None, ge=0)
    unit: str | None = Field(default=None, max_length=20)
    minimum_stock: int | None = Field(default=None, ge=0)
    cost_per_unit: int | None = Field(default=None, ge=0)


# --- Owner-only endpoints ---

@router.get("/summary", dependencies=[Depends(require_role("owner"))])
def owner_summary(db: Session = Depends(get_db)):
    """Owner: complete inventory summary."""
    return get_inventory_summary(db)


@router.get("/ingredients", dependencies=[Depends(require_role("owner"))])
def owner_list_ingredients(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    search: str | None = Query(default=None),
    category: str | None = Query(default=None),
    min_stock: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """Owner: list all ingredients with filtering and search.

    Query parameters:
        - search: search by ingredient name
        - category: filter by category
        - min_stock: minimum current stock to show (show ingredients with quantity >= min_stock)
    """
    query = db.query(Ingredient).filter(Ingredient.is_active.is_(True))

    if search:
        query = query.filter(Ingredient.name.ilike(f"%{search}%"))

    if category:
        query = query.filter(Ingredient.category.ilike(f"%{category}%"))

    if min_stock is not None:
        query = query.filter(Ingredient.quantity >= min_stock)

    ingredients = query.offset(skip).limit(limit).all()
    total = query.count()

    return {
        "ingredients": [
            {
                "id": ing.id,
                "name": ing.name,
                "category": ing.category,
                "quantity": ing.quantity,
                "unit": ing.unit,
                "minimum_stock": ing.minimum_stock,
                "cost_per_unit": ing.cost_per_unit,
                "is_active": ing.is_active,
                "updated_at": ing.updated_at.isoformat() if getattr(ing, "updated_at", None) else None,
                "status": _ingredient_status(ing),
            }
            for ing in ingredients
        ],
        "total": total,
    }


@router.post("/ingredients", dependencies=[Depends(require_role("owner"))])
def owner_create_ingredient(
    payload: IngredientCreatePayload = Body(...),
    db: Session = Depends(get_db),
):
    """Owner: create a new ingredient from a JSON request body."""
    try:
        ing = create_ingredient(db, **payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "id": ing.id,
        "name": ing.name,
        "category": ing.category,
        "quantity": ing.quantity,
        "unit": ing.unit,
        "minimum_stock": ing.minimum_stock,
        "cost_per_unit": ing.cost_per_unit,
        "status": _ingredient_status(ing),
    }


@router.put("/ingredients/{ingredient_id}", dependencies=[Depends(require_role("owner"))])
def owner_update_ingredient(
    ingredient_id: int,
    payload: IngredientUpdatePayload = Body(...),
    db: Session = Depends(get_db),
):
    """Owner: update ingredient details from a JSON request body."""
    try:
        ing = update_ingredient(db, ingredient_id, **payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "id": ing.id,
        "name": ing.name,
        "category": ing.category,
        "quantity": ing.quantity,
        "unit": ing.unit,
        "minimum_stock": ing.minimum_stock,
        "cost_per_unit": ing.cost_per_unit,
        "status": _ingredient_status(ing),
    }


@router.post("/ingredients/{ingredient_id}/restock", dependencies=[Depends(require_role("owner"))])
def owner_restock_ingredient(
    ingredient_id: int,
    quantity: int = Query(...),
    reason: str = Query(default="Restock"),
    db: Session = Depends(get_db),
):
    """Owner: restock an ingredient (add quantity)."""
    try:
        ing = restock_ingredient(db, ingredient_id, quantity, reason=reason)
    except ValueError as exc:
        raise _bad_request(exc) from exc
    return {
        "id": ing.id,
        "name": ing.name,
        "quantity": ing.quantity,
        "unit": ing.unit,
        "minimum_stock": ing.minimum_stock,
        "message": f"Restocked {quantity} {ing.unit}. New stock: {ing.quantity} {ing.unit}.",
    }


@router.post("/ingredients/{ingredient_id}/adjust", dependencies=[Depends(require_role("owner"))])
def owner_adjust_stock(
    ingredient_id: int,
    delta: int = Query(...),
    reason: str = Query(default="Manual adjustment"),
    db: Session = Depends(get_db),
):
    """Owner: adjust stock by a delta (positive or negative).

    Positive delta = add stock, Negative delta = deduct stock.
    For order consumption, the backend handles the deduction via the order lifecycle.
    This is for manual adjustments (e.g., waste, spoilage, stocktake corrections).
    """
    from services.order_service import OrderError

    try:
        ing = adjust_stock(db, ingredient_id, delta, reason=reason)
    except ValueError as exc:
        raise _bad_request(exc) from exc
    except OrderError as exc:  # would take stock below zero
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    direction = "added" if delta > 0 else "deducted"
    return {
        "id": ing.id,
        "name": ing.name,
        "quantity": ing.quantity,
        "unit": ing.unit,
        "message": f"{direction} {abs(delta)} {ing.unit}. New stock: {ing.quantity} {ing.unit}.",
    }


@router.get("/ingredients/{ingredient_id:int}", dependencies=[Depends(require_role("owner"))])
def owner_get_ingredient(
    ingredient_id: int,
    db: Session = Depends(get_db),
):
    """Owner: get a specific ingredient."""
    ing = get_ingredient(db, ingredient_id)
    if ing is None:
        raise HTTPException(status_code=404, detail=f"Ingredient {ingredient_id} not found")
    return {
        "id": ing.id,
        "name": ing.name,
        "category": ing.category,
        "quantity": ing.quantity,
        "unit": ing.unit,
        "minimum_stock": ing.minimum_stock,
        "cost_per_unit": ing.cost_per_unit,
        "is_active": ing.is_active,
        "status": _ingredient_status(ing),
    }


@router.delete("/ingredients/{ingredient_id}", dependencies=[Depends(require_role("owner"))])
def owner_delete_ingredient(ingredient_id: int, db: Session = Depends(get_db)):
    """Soft-delete an ingredient so historical stock movements remain intact."""
    ing = db.get(Ingredient, ingredient_id)
    if ing is None or not ing.is_active:
        raise HTTPException(status_code=404, detail=f"Ingredient {ingredient_id} not found")
    ing.is_active = False
    db.commit()
    return {"success": True, "message": f"{ing.name} was removed from active inventory."}


# --- Recipe management (Owner) ---

@router.get("/recipes/menu/{menu_item_id}", dependencies=[Depends(require_role("owner"))])
def owner_recipes_for_menu_item(
    menu_item_id: int,
    db: Session = Depends(get_db),
):
    """Owner: get all recipes for a menu item."""
    recipes = get_recipes_for_menu_item(db, menu_item_id)
    item = db.get(MenuItem, menu_item_id)
    return {
        "menu_item_id": menu_item_id,
        "menu_item_name": item.name if item else "unknown",
        "recipes": recipes,
    }


@router.post("/recipes", dependencies=[Depends(require_role("owner"))])
def owner_create_recipe(
    menu_item_id: int = Query(...),
    ingredient_id: int = Query(...),
    quantity_per_serving: int = Query(...),
    unit: str = Query(default="pieces"),
    is_required: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    """Owner: create a new recipe entry."""
    try:
        recipe = create_recipe(
            db, menu_item_id=menu_item_id,
            ingredient_id=ingredient_id,
            quantity_per_serving=quantity_per_serving,
            unit=unit, is_required=is_required,
        )
    except ValueError as exc:
        raise _bad_request(exc) from exc
    return {
        "id": recipe.id,
        "menu_item_id": recipe.menu_item_id,
        "ingredient_id": recipe.ingredient_id,
        "quantity_per_serving": recipe.quantity_per_serving,
        "unit": recipe.unit,
        "is_required": recipe.is_required,
    }


@router.put("/recipes/{recipe_id}", dependencies=[Depends(require_role("owner"))])
def owner_update_recipe(
    recipe_id: int,
    quantity_per_serving: int | None = None,
    unit: str | None = None,
    is_required: bool | None = None,
    db: Session = Depends(get_db),
):
    """Owner: update a recipe entry."""
    recipe = db.get(Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail=f"Recipe {recipe_id} not found")

    if quantity_per_serving is not None:
        if quantity_per_serving <= 0:
            raise HTTPException(status_code=400, detail="Quantity per serving must be positive")
        recipe.quantity_per_serving = quantity_per_serving
    if unit is not None:
        recipe.unit = unit
    if is_required is not None:
        recipe.is_required = is_required

    db.commit()
    db.refresh(recipe)
    return {
        "id": recipe.id,
        "menu_item_id": recipe.menu_item_id,
        "ingredient_id": recipe.ingredient_id,
        "quantity_per_serving": recipe.quantity_per_serving,
        "unit": recipe.unit,
        "is_required": recipe.is_required,
    }


@router.delete("/recipes/{recipe_id}", dependencies=[Depends(require_role("owner"))])
def owner_delete_recipe(recipe_id: int, db: Session = Depends(get_db)):
    """Owner: remove one ingredient line from a dish's recipe."""
    recipe = db.get(Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail=f"Recipe {recipe_id} not found")
    db.delete(recipe)
    db.commit()
    return {"success": True, "id": recipe_id}


@router.get("/forecast", dependencies=[Depends(require_role("owner"))])
def owner_forecast(
    days: int = Query(default=7, ge=1, le=60),
    cover_days: int = Query(default=7, ge=1, le=30),
    db: Session = Depends(get_db),
):
    """Owner: usage rate, days of stock left and a suggested purchase quantity per ingredient.

    Usage = consumption minus cancellation reversals over the last `days` days.
    Suggested buy = enough for `cover_days` of average use plus the minimum level.
    """
    import math
    from datetime import datetime, timedelta
    from sqlalchemy import func
    from models import StockMovement

    since = datetime.utcnow() - timedelta(days=days)
    sums = dict(
        db.query(StockMovement.ingredient_id, func.sum(StockMovement.quantity))
        .filter(StockMovement.movement_type == "consumption", StockMovement.created_at >= since)
        .group_by(StockMovement.ingredient_id).all()
    )
    back = dict(
        db.query(StockMovement.ingredient_id, func.sum(StockMovement.quantity))
        .filter(StockMovement.movement_type == "cancellation_reversal", StockMovement.created_at >= since)
        .group_by(StockMovement.ingredient_id).all()
    )
    out = []
    for ing in db.query(Ingredient).filter(Ingredient.is_active.is_(True)).all():
        used = max((sums.get(ing.id) or 0) - (back.get(ing.id) or 0), 0)
        daily = used / days
        days_left = round(ing.quantity / daily, 1) if daily > 0 else None
        if daily > 0:
            target = math.ceil(daily * cover_days) + (ing.minimum_stock or 0)
        else:
            target = (ing.minimum_stock or 0) * 2 if ing.quantity < (ing.minimum_stock or 0) else 0
        out.append({
            "ingredient_id": ing.id, "name": ing.name, "category": ing.category, "unit": ing.unit,
            "quantity": ing.quantity, "used": used, "daily_use": round(daily, 1),
            "days_left": days_left, "suggested_buy": max(target - ing.quantity, 0),
        })
    return {"days": days, "cover_days": cover_days, "ingredients": out}


@router.post("/sync-availability", dependencies=[Depends(require_role("owner"))])
def owner_sync_availability(db: Session = Depends(get_db)):
    """Owner: hide dishes that cannot be made with current stock and show them again once restocked.

    Only dishes that have a recipe are touched.
    """
    changed = []
    for dish in owner_dish_availability(db)["dishes"]:
        if dish["status"] == "no_recipe":
            continue
        item = db.get(MenuItem, dish["id"])
        should_sell = dish["status"] != "out"
        if item is not None and item.available != should_sell:
            item.available = should_sell
            changed.append({"id": item.id, "name": item.name, "available": should_sell})
    db.commit()
    return {"changed": changed}


@router.post("/auto-setup", dependencies=[Depends(require_role("owner"))])
def owner_auto_setup(db: Session = Depends(get_db)):
    """Owner: create all missing ingredients and dish recipes from the menu, with editable starting values.

    Safe to run repeatedly: existing ingredients and dishes that already have a recipe are left untouched.
    """
    from services.inventory_autosetup import auto_setup_inventory

    return auto_setup_inventory(db)


@router.get("/dish-availability", dependencies=[Depends(require_role("owner"))])
def owner_dish_availability(db: Session = Depends(get_db)):
    """Owner: for every dish, how many servings the CURRENT ingredient stock allows.

    A low ingredient only affects the dishes whose recipe uses it.
    """
    from collections import defaultdict

    by_dish = defaultdict(list)
    rows = (
        db.query(Recipe, Ingredient)
        .filter(Ingredient.id == Recipe.ingredient_id, Ingredient.is_active.is_(True))
        .all()
    )
    for recipe, ing in rows:
        by_dish[recipe.menu_item_id].append((recipe, ing))

    dishes = db.query(MenuItem).filter(MenuItem.archived.is_(False)).order_by(MenuItem.id).all()
    result = []
    for dish in dishes:
        lines = by_dish.get(dish.id, [])
        if not lines:
            result.append({"id": dish.id, "name": dish.name, "category": dish.category,
                           "status": "no_recipe", "servings": None, "limiting": None, "ingredients": []})
            continue
        per_line = [(ing.quantity // max(r.quantity_per_serving, 1), ing) for r, ing in lines]
        servings, limiting = min(per_line, key=lambda t: t[0])
        status = "out" if servings <= 0 else ("limited" if servings < 5 else "ok")
        result.append({
            "id": dish.id, "name": dish.name, "category": dish.category,
            "status": status, "servings": servings, "limiting": limiting.name,
            "ingredients": [{"ingredient_id": ing.id, "name": ing.name,
                             "quantity_per_serving": r.quantity_per_serving, "unit": r.unit}
                            for r, ing in lines],
        })
    return {"dishes": result}


# --- Kitchen read-only endpoints ---

@router.get("/summary/kitchen", dependencies=[Depends(require_role("kitchen"))])
def kitchen_summary(db: Session = Depends(get_db)):
    """Kitchen: view-only inventory summary."""
    summary = get_inventory_summary(db)
    # Kitchen sees the same data but cannot modify
    return summary


@router.get("/ingredients/kitchen", dependencies=[Depends(require_role("kitchen"))])
def kitchen_list_ingredients(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """Kitchen: view ingredient stock (read-only)."""
    ingredients = db.query(Ingredient).filter(Ingredient.is_active.is_(True)).offset(skip).limit(limit).all()

    return {
        "ingredients": [
            {
                "id": ing.id,
                "name": ing.name,
                "quantity": ing.quantity,
                "unit": ing.unit,
                "minimum_stock": ing.minimum_stock,
                "status": _ingredient_status(ing),
            }
            for ing in ingredients
        ]
    }


@router.get("/feasibility", dependencies=[Depends(require_role("kitchen"))])
def kitchen_check_feasibility(
    menu_item_id: int = Query(...),
    servings: int = Query(default=1),
    db: Session = Depends(get_db),
):
    """Kitchen: check if there's sufficient stock for X servings of a menu item.

    This is used by the kitchen to know whether they can prepare an order
    before starting preparation.
    """
    result = check_feasibility(db, menu_item_id, servings)
    return result


@router.get("/requirements", dependencies=[Depends(require_role("kitchen"))])
def kitchen_order_requirements(
    menu_item_id: int = Query(...),
    servings: int = Query(default=1),
    db: Session = Depends(get_db),
):
    """Kitchen: calculate ingredient requirements for an order.

    Returns the total ingredient quantities needed for the given number of servings,
    and whether those ingredients are available in the kitchen inventory.
    """
    try:
        requirements = calculate_recipe_requirements(db, menu_item_id, servings)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return {
        "menu_item_id": menu_item_id,
        "servings": servings,
        "requirements": requirements,
    }


# --- Shared endpoints (owner context via chat/agent) ---

@router.get("/alerts", dependencies=[Depends(require_role("owner"))])
def owner_low_stock_alerts(db: Session = Depends(get_db)):
    """Owner: get low-stock alerts."""
    return {"alerts": get_low_stock_alerts(db)}


@router.get("/consumption", dependencies=[Depends(require_role("owner"))])
def owner_consumption_analytics(
    period: str = Query(default="today", pattern="^(today|weekly|monthly)$"),
    db: Session = Depends(get_db),
):
    """Owner: get ingredient consumption analytics."""
    return get_consumption_analytics(db, period=period)


@router.get("/movements/recent", dependencies=[Depends(require_role("owner"))])
def recent_stock_movements(
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """Owner: get recent stock movement history."""
    return {"movements": get_recent_stock_movements(db, limit=limit)}


def _ingredient_status(ing) -> str:
    """Return visual status color name for an ingredient."""
    if ing.quantity <= 0:
        return "out_of_stock"
    if 0 < ing.quantity < ing.minimum_stock:
        return "low_stock"
    return "in_stock"