#!/usr/bin/env python3
import sys
sys.path.insert(0, '.')

from models import StockMovement, Ingredient, Recipe, MenuItem, Order, OrderItem

print("✓ All models imported successfully!")
print("✓ StockMovement tablename:", StockMovement.__tablename__)
print("✓ Ingredient tablename:", Ingredient.__tablename__)
print("✓ Recipe tablename:", Recipe.__tablename__)
print("✓ Model import verification PASSED!")