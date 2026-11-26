from database import engine, Base, upgrade_schema
from migrate import upgrade_schema as ms
# First register the new models
import models  # this registers all tables on Base
# Run the upgrade
added = upgrade_schema(engine)
print("Schema upgraded. Columns added:", added)
# Verify new tables exist
from sqlalchemy import inspect
insp = inspect(engine)
print("\nAll tables:", insp.get_table_names())