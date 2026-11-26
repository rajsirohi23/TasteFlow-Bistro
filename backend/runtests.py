#!/usr/bin/env python3
import os
os.chdir('/Users/rajsirohi/Desktop/tasteflow-v8-ailab 2/backend')

import sys
sys.path.insert(0, '.')

from database import engine, Base
from sqlalchemy import inspect

# First, create all tables to ensure schema is up to date
Base.metadata.create_all(bind=engine)

from sqlalchemy import inspect
insp = inspect(engine)
print("Tables after create_all:", insp.get_table_names())

# Check our new tables exist
new_tables = ['ingredients', 'recipes', 'stock_movements']
for t in new_tables:
    exists = t in insp.get_table_names()
    print(f"Table '{t}': {'EXISTS' if exists else 'MISSING'}")

# Verify old tables still exist
old_tables = ['menu_items', 'orders', 'order_items']
for t in old_tables:
    exists = t in insp.get_table_names()
    print(f"Table '{t}': {'EXISTS' if exists else 'MISSING'}")

print("\nSchema verification complete!")