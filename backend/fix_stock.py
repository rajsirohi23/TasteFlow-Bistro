"""One-time stock correction for Paneer, Chocolate and Chicken.

Run from the backend folder (server can stay running):
    python fix_stock.py

What it does (a backup copy of tasteflow.db is saved first):
  * sets realistic stock and minimum levels for the three ingredients
  * renames "Panner" to "Paneer"
  * clears an unrealistic cost-per-unit (the system stores whole rupees per unit, so a
    per-gram price cannot be stored accurately)
  * writes an audit entry to the stock history for every change
Values are in grams. Edit TARGETS below if your kitchen differs.
"""
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

DB = Path(__file__).resolve().parent / "tasteflow.db"
# name (lowercase, with spelling variants) -> (display name, stock in g, minimum in g, category)
TARGETS = {
    ("paneer", "panner"): ("Paneer", 8000, 1500, "Dairy & Eggs"),
    ("chocolate",): ("Chocolate", 4000, 800, "Pantry"),
    ("chicken",): ("Chicken", 10000, 2000, "Meat & Fish"),
}

if not DB.exists():
    raise SystemExit(f"Database not found: {DB}")
backup = DB.with_name(f"tasteflow.backup-{datetime.now():%Y%m%d-%H%M%S}.db")
shutil.copy2(DB, backup)
print(f"Backup saved: {backup.name}")

con = sqlite3.connect(DB)
now = datetime.utcnow().isoformat(sep=" ")
for names, (display, qty, minimum, category) in TARGETS.items():
    rows = con.execute(
        "SELECT id, name, quantity, unit, minimum_stock FROM ingredients WHERE lower(name) IN (%s) ORDER BY id"
        % ",".join("?" * len(names)), names).fetchall()
    if not rows:
        print(f"- {display}: not found (open the Inventory page once so auto-setup creates it, then re-run)")
        continue
    keep, extras = rows[0], rows[1:]
    ing_id, old_name, old_qty, unit, old_min = keep
    if unit != "g":
        print(f"- {display}: unit is '{unit}', not grams. Skipped, fix it on the Inventory page.")
        continue
    con.execute("UPDATE ingredients SET name=?, category=?, quantity=?, minimum_stock=?, cost_per_unit=NULL, "
                "is_active=1, updated_at=? WHERE id=?", (display, category, qty, minimum, now, ing_id))
    con.execute("INSERT INTO stock_movements (ingredient_id, movement_type, quantity, previous_balance, new_balance, "
                "reason, created_at) VALUES (?,?,?,?,?,?,?)",
                (ing_id, "adjustment", qty - old_qty, old_qty, qty, "Quantity corrected (fix_stock.py)", now))
    print(f"- {display}: {old_qty} g -> {qty} g, minimum {old_min} -> {minimum} g")
    for dup_id, dup_name, *_ in extras:
        con.execute("UPDATE ingredients SET is_active=0 WHERE id=?", (dup_id,))
        print(f"  duplicate '{dup_name}' (id {dup_id}) hidden; re-link its recipes on the Inventory page if it had any")
con.commit()
con.close()
print("Done. Refresh the Inventory page.")