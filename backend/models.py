from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)

from database import Base


class MenuItem(Base):
    __tablename__ = "menu_items"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False, index=True)
    price = Column(Integer, nullable=False)
    category = Column(String(80), nullable=False, index=True)

    dietary_tags = Column(JSON, nullable=False, default=list)
    ingredients = Column(JSON, nullable=False, default=list)

    description = Column(Text, nullable=False)
    spice_level = Column(String(30), nullable=False)
    available = Column(Boolean, nullable=False, default=True)

    image = Column(String(1000), nullable=False)

    # Optional operational data. NULL means "we do not have this information";
    # the system never invents values for these.
    protein_g = Column(Integer, nullable=True)
    calories = Column(Integer, nullable=True)
    nutrition_source = Column(String(20), nullable=True)  # "verified" | "estimate"
    prep_minutes = Column(Integer, nullable=True)
    # NULL = stock not tracked. A number is decremented by every order and restored on cancel.
    stock_quantity = Column(Integer, nullable=True)
    cost_price = Column(Integer, nullable=True)  # optional: unlocks true margin analysis
    archived = Column(Boolean, nullable=False, default=False)  # removed from the menu but kept for order history


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    customer_name = Column(String(120), nullable=False)
    status = Column(String(30), nullable=False, default="pending")
    total_amount = Column(Integer, nullable=False)
    created_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
    )

    # Where the order came from and whether it is demo data.
    source = Column(String(20), nullable=False, default="web")  # web | chat | voice
    session_id = Column(String(64), nullable=True, index=True)
    is_demo = Column(Boolean, nullable=False, default=False)

    # Tracking and service details.
    tracking_code = Column(String(12), nullable=True, index=True)
    eta_minutes = Column(Integer, nullable=True)          # promised at placement (an estimate)
    order_type = Column(String(12), nullable=False, default="takeaway")  # takeaway | dine_in
    table_number = Column(String(10), nullable=True)
    notes = Column(String(300), nullable=True)


class OrderItem(Base):
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True, index=True)

    order_id = Column(
        Integer,
        ForeignKey("orders.id"),
        nullable=False,
        index=True,
    )

    menu_item_id = Column(
        Integer,
        ForeignKey("menu_items.id"),
        nullable=False,
    )

    quantity = Column(Integer, nullable=False)
    unit_price = Column(Integer, nullable=False)


class ChatSession(Base):
    """Server-side conversation memory shared by all agents."""
    __tablename__ = "chat_sessions"

    id = Column(String(64), primary_key=True)
    state = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class AgentRun(Base):
    """One customer message handled by the multi-agent system."""
    __tablename__ = "agent_runs"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(64), nullable=False, index=True)
    user_message = Column(Text, nullable=False)
    intent = Column(String(40), nullable=True)
    final_reply = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="ok")  # ok | error
    duration_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)


class AgentStep(Base):
    """One agent action (tool call or decision) inside a run."""
    __tablename__ = "agent_steps"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(Integer, ForeignKey("agent_runs.id"), nullable=False, index=True)
    seq = Column(Integer, nullable=False)
    agent = Column(String(30), nullable=False)
    action = Column(String(60), nullable=False)
    input = Column(JSON, nullable=True)
    output = Column(JSON, nullable=True)
    ok = Column(Boolean, nullable=False, default=True)
    duration_ms = Column(Integer, nullable=True)


class UnmetDemand(Base):
    """Something a customer asked for that the menu could not satisfy."""
    __tablename__ = "unmet_demand"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(64), nullable=True)
    query_text = Column(Text, nullable=False)
    filters = Column(JSON, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)


class OrderStatusEvent(Base):
    """Every status change with its timestamp: the source of real timing data."""
    __tablename__ = "order_status_events"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False, index=True)
    status = Column(String(20), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class Feedback(Base):
    """Guest rating for an order, with a simple topic analysis and a follow-up flag."""
    __tablename__ = "feedback"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False, index=True)
    rating = Column(Integer, nullable=False)
    comment = Column(String(500), nullable=True)
    sentiment = Column(String(10), nullable=False)       # positive | neutral | negative
    topics = Column(JSON, nullable=True)                 # e.g. ["wait time", "temperature"]
    resolved = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)


class AiLabCase(Base):
    """A test sentence added by the owner in the AI Lab, with what it SHOULD mean."""
    __tablename__ = "ai_lab_cases"

    id = Column(Integer, primary_key=True, index=True)
    text = Column(String(300), nullable=False)
    role = Column(String(10), nullable=False, default="customer")
    state = Column(String(20), nullable=False, default="empty")
    expect = Column(JSON, nullable=False)              # list of acceptable intents
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class AiLabRun(Base):
    """A saved accuracy measurement, so progress can be shown over time."""
    __tablename__ = "ai_lab_runs"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    scope = Column(String(20), nullable=False)         # rules | assistant | llm
    set_name = Column(String(40), nullable=False)
    passed = Column(Integer, nullable=False)
    total = Column(Integer, nullable=False)
    accuracy = Column(Integer, nullable=False)         # percent, rounded
    avg_seconds = Column(Integer, nullable=True)       # tenths of a second
    model = Column(String(80), nullable=True)


class AiLabAlias(Base):
    """A phrase the OWNER taught the assistant ("kab tak milega" means "how long will my order take")."""
    __tablename__ = "ai_lab_aliases"

    id = Column(Integer, primary_key=True, index=True)
    phrase = Column(String(80), nullable=False, unique=True)
    means = Column(String(120), nullable=False)          # the canonical sentence or the exact dish name
    kind = Column(String(10), nullable=False)            # command | dish
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class Ingredient(Base):
    """An ingredient tracked at the ingredient level for inventory management."""
    __tablename__ = "ingredients"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False, index=True)
    category = Column(String(80), nullable=False, index=True)
    # Current available quantity
    quantity = Column(Integer, nullable=False, default=0)
    # Unit of measurement: kg, g, litre, ml, pieces, etc.
    unit = Column(String(20), nullable=False, default="pieces")
    # Minimum stock threshold - when quantity falls below this, it's "low stock"
    minimum_stock = Column(Integer, nullable=False, default=0)
    # Cost per unit (optional)
    cost_per_unit = Column(Integer, nullable=True)
    # Active/inactive status
    is_active = Column(Boolean, nullable=False, default=True)
    # Created and updated timestamps
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class Recipe(Base):
    """Recipe: a menu item's ingredient requirements per serving."""
    __tablename__ = "recipes"

    id = Column(Integer, primary_key=True, index=True)
    menu_item_id = Column(Integer, ForeignKey("menu_items.id"), nullable=False)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=False)
    # Quantity required per serving of the menu item
    quantity_per_serving = Column(Integer, nullable=False)
    # Unit for this recipe quantity (may differ from ingredient.unit if conversion needed)
    unit = Column(String(20), nullable=False, default="pieces")
    # Whether this is a required ingredient (vs optional)
    is_required = Column(Boolean, nullable=False, default=True)

    __table_args__ = (
        # One recipe row per (menu_item, ingredient) pair
        {"sqlite_autoincrement": True},
    )


class StockMovement(Base):
    """Every stock change is recorded here for auditability."""
    __tablename__ = "stock_movements"

    id = Column(Integer, primary_key=True, index=True)
    ingredient_id = Column(Integer, ForeignKey("ingredients.id"), nullable=False)
    # Positive = restock/add, Negative = deduction/consumption
    movement_type = Column(String(20), nullable=False)  # "restock", "consumption", "adjustment", "cancellation_reversal"
    quantity = Column(Integer, nullable=False)  # absolute quantity changed (can be negative for deductions)
    previous_balance = Column(Integer, nullable=False)
    new_balance = Column(Integer, nullable=False)
    # Reason for the movement
    reason = Column(String(200), nullable=True)
    # Related order, if applicable
    related_order_id = Column(Integer, ForeignKey("orders.id"), nullable=True)
    # Timestamp
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    # Index for fast order-based lookups
    __table_args__ = (
        Index("ix_stock_movements_order_id", "related_order_id"),
        Index("ix_stock_movements_ingredient_id", "ingredient_id"),
    )