#!/usr/bin/env python3
from database import engine, Base, upgrade_schema
import models  # this registers all tables on Base

added = upgrade_schema(engine)
print("Schema upgraded. Columns added:", added)

from sqlalchemy import inspect
insp = inspect(engine)
print("\nAll tables:", insp.get_table_names())
EOF