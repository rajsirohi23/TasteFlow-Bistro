"""One-click inventory setup.

Reads every active dish's ingredient list from the menu and creates, for anything missing:
  * an Ingredient row (category, unit, opening stock, minimum level)
  * a Recipe row per dish/ingredient (quantity per serving)

Starting values come from a built-in catalogue of typical restaurant quantities. They are
ESTIMATES meant to be edited by the owner. Nothing that already exists is overwritten:
existing ingredients keep their stock, and dishes that already have a recipe are skipped.
"""
import re

# display | aliases (;) | category | unit | per serving | opening stock | minimum level
_CATALOG = """
Lettuce||Vegetables|g|60|5000|1000
Cucumber||Vegetables|g|70|4000|800
Tomato|tomatoes|Vegetables|g|80|8000|1500
Capsicum|bell pepper|Vegetables|g|60|3000|600
Spinach||Vegetables|g|60|3000|600
Green Peas|peas|Vegetables|g|50|3000|600
Potatoes|potato|Vegetables|g|120|10000|2000
Carrots|carrot|Vegetables|g|50|3000|600
Beans|green beans|Vegetables|g|50|3000|600
Mushrooms|mushroom|Vegetables|g|100|3000|600
Onions|onion|Vegetables|g|60|8000|1500
Green Chilies|green chili;green chilli|Vegetables|g|5|500|100
Ginger||Vegetables|g|5|1000|200
Garlic||Vegetables|g|8|1500|300
Avocado||Fruits|g|100|3000|600
Banana||Fruits|g|100|4000|800
Mango||Fruits|g|150|6000|1200
Strawberries|strawberry|Fruits|g|100|3000|600
Watermelon||Fruits|g|250|10000|2000
Lemon||Fruits|g|30|2000|400
Lime||Fruits|g|25|2000|400
Seasonal Vegetables||Vegetables|g|150|6000|1200
Vegetables|mixed vegetables|Vegetables|g|120|6000|1200
Sweet Corn|corn|Vegetables|g|80|4000|800
Olives|olive|Vegetables|g|30|1500|300
Basil||Herbs|g|5|300|60
Herbs|mixed herbs|Herbs|g|5|500|100
Chicken||Meat & Fish|g|200|10000|2000
Chicken Patty||Meat & Fish|pieces|1|60|15
Vegetable Patty|veg patty|Frozen|pieces|1|60|15
Fish Fillet|fish|Meat & Fish|g|180|6000|1200
Eggs|egg|Dairy & Eggs|pieces|1|120|30
Paneer|panner|Dairy & Eggs|g|120|8000|1500
Milk||Dairy & Eggs|ml|150|20000|4000
Yogurt|curd;dahi|Dairy & Eggs|g|60|6000|1200
Cream||Dairy & Eggs|ml|40|5000|1000
Butter||Dairy & Eggs|g|20|3000|600
Cheese||Dairy & Eggs|g|25|4000|800
Mozzarella||Dairy & Eggs|g|60|4000|800
Cream Cheese||Dairy & Eggs|g|80|3000|600
Basmati Rice||Grains & Dry|g|120|15000|3000
Brown Rice||Grains & Dry|g|120|8000|1500
Rice||Grains & Dry|g|120|15000|3000
Pasta||Grains & Dry|g|100|8000|1500
Pizza Dough||Bakery|g|150|6000|1200
Burger Bun||Bakery|pieces|1|80|20
Whole-Grain Bread|whole grain bread;bread|Bakery|pieces|2|100|20
Flour|maida;all purpose flour|Grains & Dry|g|50|8000|1500
Bread Crumbs|breadcrumbs|Bakery|g|30|3000|600
Biscuit Base|biscuit|Bakery|g|60|3000|600
Yellow Lentils|dal;toor dal|Grains & Dry|g|80|6000|1200
Chickpeas|chana|Grains & Dry|g|80|6000|1200
Sugar||Pantry|g|25|6000|1200
Chocolate||Pantry|g|50|4000|800
Coffee||Pantry|g|15|1500|300
Salt||Pantry|g|3|2000|400
Black Pepper|pepper|Spices|g|2|500|100
Cumin|jeera|Spices|g|3|500|100
Sesame|sesame seeds|Spices|g|5|500|100
Chili Flakes|chilli flakes|Spices|g|2|500|100
Spices||Spices|g|5|1500|300
Indian Spices||Spices|g|5|1500|300
Biryani Spices|biryani masala|Spices|g|8|1000|200
Tandoori Spices|tandoori masala|Spices|g|6|1000|200
Oil|cooking oil|Pantry|ml|40|10000|2000
Olive Oil||Pantry|ml|15|3000|600
Soy Sauce||Sauces|ml|15|2000|400
Sauce||Sauces|ml|30|3000|600
BBQ Sauce|bbq sauce|Sauces|ml|30|3000|600
Tomato Sauce|ketchup|Sauces|ml|60|4000|800
Lemon Dressing||Sauces|ml|30|3000|600
Ice||Pantry|g|100|20000|4000
"""
DEFAULT = ("g", 50, 3000, 600, "Other")  # unit, per serving, opening, minimum, category


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _build_catalog() -> dict:
    index = {}
    for line in _CATALOG.strip().splitlines():
        display, aliases, cat, unit, per, opening, minimum = line.split("|")
        entry = {"name": display, "category": cat, "unit": unit,
                 "per_serving": int(per), "opening": int(opening), "minimum": int(minimum)}
        for key in [display] + [a for a in aliases.split(";") if a]:
            index[_norm(key)] = entry
    return index


CATALOG = _build_catalog()


def resolve(raw_name: str) -> dict:
    """Map a dish's ingredient name to a catalogue entry (or sensible defaults if unknown)."""
    key = _norm(raw_name)
    for candidate in (key, key[:-1] if key.endswith("s") else key, key + "s"):
        if candidate in CATALOG:
            return {**CATALOG[candidate], "known": True}
    unit, per, opening, minimum, cat = DEFAULT
    return {"name": raw_name.strip().title(), "category": cat, "unit": unit,
            "per_serving": per, "opening": opening, "minimum": minimum, "known": False}


def auto_setup_inventory(db) -> dict:
    from models import Ingredient, MenuItem, Recipe, StockMovement

    dishes = db.query(MenuItem).filter(MenuItem.archived.is_(False)).order_by(MenuItem.id).all()
    existing = {_norm(i.name): i for i in db.query(Ingredient).all()}
    # an existing ingredient may be saved under an alias (e.g. "Panner"), so index those too
    by_entry = {}
    for ing in existing.values():
        by_entry.setdefault(_norm(resolve(ing.name)["name"]), ing)

    has_recipe = {r.menu_item_id for r in db.query(Recipe.menu_item_id).distinct().all()}
    made_ing, made_rec, configured, skipped, unknown = 0, 0, 0, 0, set()
    new_ids, reused_ids = set(), set()

    for dish in dishes:
        if dish.id in has_recipe:
            skipped += 1  # never overwrite a recipe the owner already set
            continue
        used = set()
        for raw in dish.ingredients or []:
            spec = resolve(raw)
            if not spec["known"]:
                unknown.add(spec["name"])
            canon = _norm(spec["name"])
            ing = by_entry.get(canon) or existing.get(canon)
            if ing is None:
                ing = Ingredient(name=spec["name"], category=spec["category"], quantity=spec["opening"],
                                 unit=spec["unit"], minimum_stock=spec["minimum"], is_active=True)
                db.add(ing)
                db.flush()
                db.add(StockMovement(ingredient_id=ing.id, movement_type="restock", quantity=spec["opening"],
                                     previous_balance=0, new_balance=spec["opening"],
                                     reason="Opening stock (auto-setup)"))
                existing[canon] = by_entry[canon] = ing
                new_ids.add(ing.id)
                made_ing += 1
            elif ing.id not in new_ids:
                reused_ids.add(ing.id)
            if ing.id in used:
                continue  # same ingredient listed twice on one dish
            used.add(ing.id)
            qty = spec["per_serving"]
            if ing.unit != spec["unit"]:  # keep the recipe in the ingredient's own unit
                factor = {("g", "kg"): 0.001, ("kg", "g"): 1000, ("ml", "litre"): 0.001, ("litre", "ml"): 1000}.get((spec["unit"], ing.unit))
                if factor is None:
                    continue
                qty = max(1, round(qty * factor))
            db.add(Recipe(menu_item_id=dish.id, ingredient_id=ing.id, quantity_per_serving=qty,
                          unit=ing.unit, is_required=True))
            made_rec += 1
        configured += 1
    db.commit()
    return {"ingredients_created": made_ing, "ingredients_existing": len(reused_ids), "recipes_created": made_rec,
            "dishes_configured": configured, "dishes_skipped": skipped,
            "unknown_ingredients": sorted(unknown)}