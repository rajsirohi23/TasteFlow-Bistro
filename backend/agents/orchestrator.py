# """Multi-agent orchestrator.

# One customer message goes through:
#   Supervisor (understand + route)  ->  specialist agent(s)  ->  composed reply

# Specialists (each action is a recorded, inspectable step):
#   menu          Smart Menu & Nutrition Agent
#   order         Intelligent Order Agent
#   kitchen       Kitchen Coordination Agent
#   intelligence  Restaurant Intelligence Agent (staff only)

# Safety rule: agents only DECIDE what to do. Prices, totals, availability, order
# confirmation and saving are done by backend functions (services/*), never by
# text generation. An order is only reported as placed after create_order()
# returned an order id.
# """
# import logging
# import re

# from sqlalchemy.orm import Session

# from collections import Counter

# from agents import llm_planner
# from agents.planning import make_plan
# from agents.menu_agent import get_dish_popularity, get_recommendation_reasons, recommend_menu_items, semantic_info
# from agents.state import load_session, normalize_session_id, save_session
# from agents.tracer import Tracer
# from models import MenuItem, Order, UnmetDemand
# from services.kitchen_service import get_kitchen_load, prep_minutes_for
# from services import menu_actions
# from services.feedback_service import recovery_message, submit_feedback
# from services.order_service import OrderError, create_order, price_lines, set_status
# from services.tracking_service import get_tracking

# log = logging.getLogger("tasteflow.agents")

# AGENT_LABELS = {
#     "supervisor": "Supervisor Agent",
#     "menu": "Smart Menu & Nutrition Agent",
#     "order": "Intelligent Order Agent",
#     "kitchen": "Kitchen Coordination Agent",
#     "intelligence": "Restaurant Intelligence Agent",
#     "tracking": "Order Tracking Agent",
#     "feedback": "Feedback & Service Recovery Agent",
#     "inventory": "Inventory Agent",
# }
# ROUTES = {
#     "recommend": "menu", "show_item": "menu",
#     "add_item": "order", "remove_item": "order", "set_quantity": "order",
#     "show_cart": "order", "clear_cart": "order", "checkout": "order",
#     "provide_name": "order", "confirm_yes": "order", "decline": "order",
#     "modify_order": "order", "cancel_order": "order", "order_status": "tracking",
#     "set_order_type": "order", "add_note": "order", "reorder": "order",
#     "give_feedback": "feedback", "feedback_summary": "feedback", "inventory": "inventory",
#     "kitchen_status": "kitchen", "analytics": "intelligence", "menu_qa": "menu", "owner_price": "menu", "owner_archive": "menu",
#     "owner_availability": "inventory", "owner_stock": "inventory", "owner_query": "intelligence",
# }
# CAPABILITIES = ("I can recommend dishes (try: “vegetarian under ₹300, not too spicy”), manage your cart, "
#                 "set dine-in or takeaway, place your order after you confirm it, track how many minutes are left, "
#                 "reorder, and take your feedback.")


# def inr(n) -> str:
#     return f"₹{int(n):,}" if float(n).is_integer() else f"₹{n:,.2f}"


# # ---------------------------------------------------------------- helpers
# def _menu_snapshot(db: Session) -> list[dict]:
#     return [{"id": m.id, "name": m.name, "price": m.price, "category": m.category,
#              "available": m.available, "spice_level": m.spice_level, "image": m.image,
#              "dietary_tags": m.dietary_tags or [], "ingredients": m.ingredients or [], "description": m.description or ""}
#             for m in db.query(MenuItem).filter(MenuItem.archived.is_(False)).order_by(MenuItem.id).all()]


# def _vocab(menu: list[dict]) -> set[str]:
#     words: set[str] = set()
#     for m in menu:
#         for ing in m["ingredients"]:
#             ing = ing.lower().strip()
#             words.add(ing)
#             words.update(w for w in re.findall(r"[a-z]+", ing) if len(w) > 2)
#     return words


# def describe_prefs(p: dict) -> str:
#     parts = []
#     if p.get("diet"): parts.append(p["diet"])
#     if p.get("category"): parts.append(p["category"].lower())
#     if p.get("budget") is not None: parts.append(f"under {inr(p['budget'])}")
#     if p.get("max_spice_level"): parts.append(f"spice up to {p['max_spice_level']}")
#     if p.get("spice_level"): parts.append(f"{p['spice_level']} spice")
#     if p.get("protein_focus"): parts.append("protein-rich")
#     if p.get("descriptors"): parts.append(", ".join(p["descriptors"]))
#     if p.get("include_ingredients"): parts.append("with " + ", ".join(p["include_ingredients"]))
#     if p.get("free_terms"): parts.append("matching " + ", ".join(p["free_terms"]))
#     if p.get("exclude_ingredients"): parts.append("no " + ", no ".join(p["exclude_ingredients"]))
#     return " · ".join(parts) or "no filters"


# def cart_view(db: Session, state: dict) -> dict:
#     """Priced cart from the DB. Dishes that vanished or sold out are dropped and reported."""
#     keep, removed = [], []
#     for line in state["cart"]:
#         item = db.get(MenuItem, line["menu_item_id"])
#         if item is None or not item.available:
#             removed.append(item.name if item else f"item {line['menu_item_id']}")
#         else:
#             keep.append(line)
#     state["cart"] = keep
#     if not keep:
#         return {"lines": [], "total_items": 0, "total_amount": 0, "removed": removed}
#     priced = price_lines(db, [(l["menu_item_id"], l["quantity"]) for l in keep])
#     return {**priced, "removed": removed}


# def cart_text(view: dict) -> str:
#     if not view["lines"]:
#         return "Your cart is empty."
#     rows = "; ".join(f"{l['quantity']} × {l['name']} ({inr(l['subtotal'])})" for l in view["lines"])
#     return f"{rows}. Total {inr(view['total_amount'])}."


# def _card(item: MenuItem, reasons: list[str]) -> dict:
#     return {"id": item.id, "name": item.name, "price": item.price, "category": item.category,
#             "spice_level": item.spice_level, "dietary_tags": item.dietary_tags or [],
#             "image": item.image, "reasons": reasons}


# def _add_to_cart(state: dict, item_id: int, qty: int) -> None:
#     for line in state["cart"]:
#         if line["menu_item_id"] == item_id:
#             line["quantity"] = min(line["quantity"] + qty, 50)
#             return
#     state["cart"].append({"menu_item_id": item_id, "quantity": min(qty, 50)})


# # ---------------------------------------------------------------- Menu agent
# def _menu_search(ctx, prefs: dict, exclude_ids: set[int], prefer_fast: bool, explicit: set[str] = frozenset(), limit: int = 4):
#     db, tr = ctx["db"], ctx["tracer"]
#     args = dict(budget=prefs.get("budget"), diet=prefs.get("diet"), category=prefs.get("category"),
#                 spice_level=prefs.get("spice_level"), max_spice_level=prefs.get("max_spice_level"),
#                 exclude_ingredients=prefs.get("exclude_ingredients") or None,
#                 protein_focus=bool(prefs.get("protein_focus")), prefer_fast=prefer_fast,
#                 exclude_ids=exclude_ids or None, limit=limit, descriptors=prefs.get("descriptors") or None,
#                 include_ingredients=prefs.get("include_ingredients") or None, free_terms=prefs.get("free_terms") or None)
#     with tr.step("menu", "search_menu", {k: v for k, v in args.items() if v}) as s:
#         items = recommend_menu_items(db, **args)
#         s["output"] = {"matches": [i.name for i in items]}
#     relaxed: list[str] = []
#     if not items:
#         # Try progressively looser searches (never the diet: that is not negotiable).
#         for label, drop in (("taste description", "descriptors"), ("search words", "free_terms"), ("protein focus", "protein_focus"), ("spice limit", "max_spice_level"),
#                             ("spice level", "spice_level"), ("budget", "budget")):
#             if not args.get(drop) or drop in explicit:
#                 continue  # never relax something the guest just asked for
#             args[drop] = False if drop == "protein_focus" else None
#             relaxed.append(label)
#             with tr.step("menu", "relax_search", {"dropped": relaxed}) as s:
#                 items = recommend_menu_items(db, **args)
#                 s["output"] = {"matches": [i.name for i in items]}
#             if items:
#                 break
#     return items, relaxed, args


# def _recommend(ctx, parsed: dict) -> dict:
#     db, state, tr = ctx["db"], ctx["state"], ctx["tracer"]
#     prefs = state["prefs"]
#     delta = dict(parsed.get("prefs") or {})
#     req = {k: delta.pop(k) for k in ("list_all", "prefer_fast") if k in delta}
#     state["pending"] = None  # a new search replaces any older "add it?" offer
#     if parsed.get("candidate_ids"):               # the guest named something that matches several dishes: list them
#         items = [m for m in (db.get(MenuItem, i) for i in parsed["candidate_ids"]) if m and not m.archived]
#         with tr.step("menu", "lookup_matching_dishes", {"ids": parsed["candidate_ids"]}) as s:
#             s["output"] = {"matches": [i.name for i in items]}
#         shown = [i for i in items if i.available and (i.stock_quantity is None or i.stock_quantity > 0)]
#         if not shown:
#             return {"reply": "Those dishes are unavailable right now. Can I suggest something else?", "cards": None}
#         state["last_shown"] = [i.id for i in shown]
#         cards = [_card(i, ["Matches what you asked for"]) for i in shown]
#         return {"reply": "Here's what matches: " + "; ".join(f"{n+1}) {i.name} {inr(i.price)}" for n, i in enumerate(shown)) + ". Say “add the first one”, or tell me a name.", "cards": cards}

#     if parsed.get("relative_spice") and state["cart"] and ("max_spice_level" in delta):
#         note = ("I can't change the spice of a single dish yet, so here are milder alternatives. ")
#     else:
#         note = ""
#     # Standing preferences (diet, budget, spice, exclusions) persist. Request-scoped ones
#     # (category, protein focus) apply only to the request that stated them, unless the
#     # guest is refining the previous result ("another", "cheaper", "less spicy").
#     refinement = bool(parsed.get("wants_other") or parsed.get("cheaper")
#                       or (delta and set(delta) <= {"max_spice_level"}))
#     if not refinement:
#         for key in ("category", "protein_focus", "spice_level", "descriptors", "include_ingredients", "free_terms"):
#             if key not in delta:
#                 prefs.pop(key, None)
#     explicit = set(delta) - {"descriptors", "free_terms"}   # descriptive words may be relaxed; hard filters may not
#     if "spice_level" in delta: prefs.pop("max_spice_level", None)
#     if "max_spice_level" in delta: prefs.pop("spice_level", None)
#     prefs.update(delta)
#     if parsed.get("exclusions") or parsed.get("exclude_terms"):
#         prefs["exclude_ingredients"] = sorted(set(prefs.get("exclude_ingredients", [])) | set(parsed.get("exclusions") or []) | set(parsed.get("exclude_terms") or []))
#     if parsed.get("cheaper"):
#         shown = [i for i in state["last_shown"]]
#         ceiling = None
#         if shown:
#             prices = [db.get(MenuItem, i).price for i in shown if db.get(MenuItem, i)]
#             ceiling = (max(prices) - 1) if prices else None
#         elif prefs.get("budget"):
#             ceiling = int(prefs["budget"] * 0.8)
#         if ceiling:
#             prefs["budget"] = ceiling

#     with tr.step("kitchen", "check_workload", {"purpose": "kitchen-aware ranking"}) as s:
#         load = get_kitchen_load(db)
#         s["output"] = {"level": load["level"], "wait_min": load["estimated_wait_minutes"]}
#     prefer_fast = load["level"] == "busy" or bool(req.get("prefer_fast"))

#     exclude = set(state["last_shown"]) if parsed.get("wants_other") else set()
#     items, relaxed, used = _menu_search(ctx, prefs, exclude, prefer_fast, explicit, 8 if req.get("list_all") else 4)

#     if (relaxed or not items) and not (parsed.get("fallback_search") and not items):
#         with tr.step("intelligence", "log_unmet_demand", {"filters": prefs, "relaxed": relaxed}) as s:
#             db.add(UnmetDemand(session_id=ctx["session_id"], query_text=ctx["message"][:500], filters=dict(prefs)))
#             s["output"] = {"logged": True}

#     popularity = get_dish_popularity(db)
#     cards = []
#     for it in items:
#         reasons = get_recommendation_reasons(
#             it, used.get("budget"), used.get("diet"), used.get("category"), used.get("spice_level"),
#             popularity, max_spice_level=used.get("max_spice_level"),
#             protein_focus=bool(used.get("protein_focus")), prefer_fast=prefer_fast,
#             prep_minutes=prep_minutes_for(it))
#         _, matched = semantic_info(it, used.get("descriptors"), used.get("free_terms"))
#         if matched:
#             reasons.insert(0, "Matches “" + "; ".join(matched[:2]) + "”")
#         cards.append(_card(it, reasons))

#     if not items and parsed.get("fallback_search"):
#         return _unknown(ctx, parsed)
#     if not items:
#         state["last_shown"] = []
#         return {"reply": note + f"I couldn't find any available dish for {describe_prefs(prefs)}. "
#                 "I've noted this request so the restaurant can see what guests are looking for. "
#                 "You can say “reset my preferences” or relax a filter.", "cards": None}

#     state["last_shown"] = [c["id"] for c in cards]
#     lead = f"Here {'is' if len(cards)==1 else 'are'} {len(cards)} option{'s' if len(cards)>1 else ''} for {describe_prefs({**{k: v for k, v in used.items() if v}, 'exclude_ingredients': prefs.get('exclude_ingredients')})}"
#     if relaxed:
#         lead = f"Nothing matched all your filters, so I relaxed {', '.join(relaxed)}. " + lead
#     spoken = "; ".join(f"{i+1}) {c['name']} {inr(c['price'])}" for i, c in enumerate(cards))
#     extras = []
#     if prefs.get("protein_focus") and any(i.protein_g is None for i in items):
#         extras.append("Protein is judged from the ingredient list because exact protein values aren't recorded yet.")
#     if prefer_fast:
#         extras.append(f"The kitchen is busy (about {load['estimated_wait_minutes']} min wait), so I favoured quicker dishes.")
#     if parsed.get("allergy") or prefs.get("exclude_ingredients"):
#         extras.append("Note: I don't have verified allergen data. I only filtered by listed ingredients, so please confirm allergies with our staff.")
#     if len(cards) == 1:
#         state["pending"] = {"type": "offer_item", "item_id": cards[0]["id"], "quantity": 1}
#         tail = " Would you like me to add it to your cart?"
#     else:
#         tail = " Say “add the first one”, or tell me a name."
#     return {"reply": note + lead + f": {spoken}." + tail + (" " + " ".join(extras) if extras else ""), "cards": cards}


# def _suggest_addon(ctx) -> str:
#     """Menu agent proposes ONE relevant add-on based on the real cart and menu."""
#     db, state, tr = ctx["db"], ctx["state"], ctx["tracer"]
#     view = cart_view(db, state)
#     categories = {l["category"] for l in view["lines"]}
#     if not view["lines"] or "Drinks" in categories or state.get("pending"):
#         return ""
#     prefs = state["prefs"]
#     remaining = None
#     if prefs.get("budget") is not None:
#         remaining = prefs["budget"] - view["total_amount"]
#         if remaining <= 0:
#             return ""
#     in_cart = {l["menu_item_id"] for l in state["cart"]}
#     from services.command_service import best_companion
#     with tr.step("menu", "market_basket_lookup", {"cart": sorted(in_cart)}) as s:
#         combo = best_companion(db, in_cart, in_cart, remaining, prefs.get("diet"))
#         s["output"] = ({"companion": combo["item"].name, "confidence_pct": combo["confidence_pct"], "lift": combo["lift"]} if combo else {"companion": None, "reason": "not enough order history or no strong pair"})
#     if combo:
#         d = combo["item"]
#         state["pending"] = {"type": "offer_item", "item_id": d.id, "quantity": 1, "addon": True}
#         return (f" {combo['confidence_pct']}% of guests who ordered {combo['if_name']} also ordered {d.name} "
#                 f"({combo['orders_together']} of {combo['of_orders']} orders). Add {d.name} ({inr(d.price)})?")
#     with tr.step("menu", "suggest_addon", {"cart_categories": sorted(categories), "remaining_budget": remaining}) as s:
#         drinks = recommend_menu_items(db, budget=remaining, diet=prefs.get("diet") if prefs.get("diet") == "vegan" else None,
#                                       category="Drinks", exclude_ids=in_cart, limit=1)
#         s["output"] = {"suggestion": drinks[0].name if drinks else None}
#     if not drinks:
#         return ""
#     d = drinks[0]
#     state["pending"] = {"type": "offer_item", "item_id": d.id, "quantity": 1, "addon": True}
#     return f" Your order has no drink yet — would you like to add {d.name} ({inr(d.price)})?"


# # ---------------------------------------------------------------- Order agent
# def _resolve_targets(ctx, parsed) -> tuple[list[int], str | None]:
#     state, db = ctx["state"], ctx["db"]
#     pending = state.get("pending") or {}
#     if parsed.get("item_ids"):
#         return parsed["item_ids"][:1], None
#     if parsed.get("ambiguous_ids"):
#         ids = [i for i in parsed["ambiguous_ids"] if db.get(MenuItem, i)]
#         state["last_shown"] = ids
#         return [], "Which one would you like? " + ", ".join(f"{n+1}) {db.get(MenuItem, x).name} ({inr(db.get(MenuItem, x).price)})" for n, x in enumerate(ids)) + "."
#     shown = state["last_shown"]
#     if parsed.get("ordinal"):
#         i = parsed["ordinal"] - 1
#         return ([shown[i]], None) if 0 <= i < len(shown) else ([], "I don't see that option number. Could you tell me the dish name?")
#     if parsed.get("wants_all") and shown:
#         return shown, None
#     if pending.get("type") == "offer_item":
#         return [pending["item_id"]], None
#     if len(shown) == 1:
#         return shown, None
#     if len(shown) > 1:
#         names = ", ".join(f"{i+1}) {db.get(MenuItem, x).name}" for i, x in enumerate(shown))
#         return [], f"Which one would you like? {names}."
#     return [], "Which dish would you like to add? Tell me a name, or ask me for recommendations."


# def _order_add(ctx, parsed) -> dict:
#     db, state, tr = ctx["db"], ctx["state"], ctx["tracer"]
#     qty = parsed.get("quantity") or (state["pending"] or {}).get("quantity") or 1
#     ids, ask = _resolve_targets(ctx, parsed)
#     if ask:
#         if "Which one" in ask:  # remember how many they wanted for the next message
#             state["pending"] = {"type": "choose_item", "quantity": qty}
#         return {"reply": ask}
#     added, problems = [], []
#     for item_id in ids:
#         with tr.step("order", "add_to_cart", {"menu_item_id": item_id, "quantity": qty}) as s:
#             try:
#                 # Validate the WHOLE prospective cart (availability + max items) before saving.
#                 prospective = [dict(l) for l in state["cart"]]
#                 _add_to_cart({"cart": prospective}, item_id, qty)
#                 priced = price_lines(db, [(l["menu_item_id"], l["quantity"]) for l in prospective])
#                 state["cart"] = prospective
#                 name = next(l["name"] for l in priced["lines"] if l["menu_item_id"] == item_id)
#                 added.append(f"{qty} × {name}")
#                 s["output"] = {"added": added[-1], "cart_total": priced["total_amount"]}
#             except OrderError as exc:
#                 problems.append(exc.message if exc.status_code != 422 else
#                                 f"{exc.message}, so I didn't add that.")
#                 s["output"] = {"rejected": exc.message}
#     state["pending"] = None
#     view = cart_view(db, state)
#     reply = ("Added " + " and ".join(added) + ". " if added else "") + (" ".join(problems) + " " if problems else "")
#     reply += cart_text(view) if not view["lines"] else "Your cart: " + cart_text(view)
#     if added and not ctx.get("multi"):
#         reply += _suggest_addon(ctx)
#     return {"reply": reply.strip()}


# def _order_remove(ctx, parsed) -> dict:
#     state, db, tr = ctx["state"], ctx["db"], ctx["tracer"]
#     cart = state["cart"]
#     if not cart:
#         return {"reply": "Your cart is already empty."}
#     target = None
#     ids = parsed.get("item_ids") or []
#     if not ids and parsed.get("ambiguous_ids"):
#         inc = [i for i in parsed["ambiguous_ids"] if any(l["menu_item_id"] == i for l in cart)]
#         ids = inc if len(inc) == 1 else []
#     if ids:
#         target = next((l for l in cart if l["menu_item_id"] in ids), None)
#         if target is None and parsed.get("item_ids"):
#             m = db.get(MenuItem, ids[0])
#             return {"reply": f"{m.name if m else 'That dish'} isn't in your cart. " + cart_text(cart_view(db, state))}
#     elif parsed.get("ordinal") and 0 < parsed["ordinal"] <= len(cart):
#         target = cart[parsed["ordinal"] - 1]
#     elif parsed.get("last") or len(cart) == 1:
#         target = cart[-1]
#     if target is None:
#         return {"reply": "Which item should I remove? " + cart_text(cart_view(db, state))}
#     name = db.get(MenuItem, target["menu_item_id"]).name
#     with tr.step("order", "remove_from_cart", {"menu_item_id": target["menu_item_id"]}) as s:
#         cart.remove(target)
#         s["output"] = {"removed": name}
#     state["pending"] = None
#     return {"reply": f"Removed {name}. " + cart_text(cart_view(db, state))}


# def _order_set_qty(ctx, parsed) -> dict:
#     state, db, tr = ctx["state"], ctx["db"], ctx["tracer"]
#     if not state["cart"]:
#         return {"reply": "Your cart is empty, so there's nothing to change yet."}
#     target = next((l for l in state["cart"] if l["menu_item_id"] in (parsed.get("item_ids") or [])), state["cart"][-1])
#     with tr.step("order", "set_quantity", {"menu_item_id": target["menu_item_id"], "quantity": parsed["quantity"]}) as s:
#         target["quantity"] = parsed["quantity"]
#         s["output"] = {"quantity": parsed["quantity"]}
#     name = db.get(MenuItem, target["menu_item_id"]).name
#     return {"reply": f"Updated {name} to {parsed['quantity']}. " + cart_text(cart_view(db, state))}


# def _checkout(ctx) -> dict:
#     db, state, tr = ctx["db"], ctx["state"], ctx["tracer"]
#     view = cart_view(db, state)
#     if not view["lines"]:
#         extra = f" ({', '.join(view['removed'])} became unavailable and was removed.)" if view["removed"] else ""
#         return {"reply": "Your cart is empty. Tell me what you'd like and I'll add it." + extra}
#     if not state.get("customer_name"):
#         state["pending"] = {"type": "ask_name"}
#         return {"reply": "Happy to place that. What name should I put the order under?"}
#     with tr.step("kitchen", "estimate_ready_time", {"cart_items": view["total_items"]}) as s:
#         load = get_kitchen_load(db, [(l["menu_item_id"], l["quantity"]) for l in view["lines"]])
#         s["output"] = {"estimated_ready_minutes": load["estimated_ready_minutes"], "level": load["level"]}
#     state["pending"] = {"type": "confirm_order"}
#     meta = state.get("order_meta") or {}
#     where = "Dine-in" + (f", table {meta['table_number']}" if meta.get("table_number") else "") if meta.get("order_type") == "dine_in" else "Takeaway"
#     where += f" · note: {meta['notes']}" if meta.get("notes") else ""
#     removed = f" Note: {', '.join(view['removed'])} became unavailable and was removed. " if view["removed"] else " "
#     return {"reply": f"Please confirm your order for {state['customer_name']}: {cart_text(view)}{removed}"
#                      f"{where}. Estimated ready in about {load['estimated_ready_minutes']} minutes (an estimate). "
#                      "Shall I place it? (yes / no)", "kitchen": load}


# def _provide_name(ctx, parsed) -> dict:
#     raw = re.sub(r"^(my name is|i am|i'm|it's|its|this is|name is|mera naam|naam)\s+", "", parsed["text"]).strip(" .!")
#     if not re.fullmatch(r"[a-zA-Z][a-zA-Z .'-]{1,59}", raw):
#         return {"reply": "Sorry, I didn't catch a valid name. Please type just your name (letters only)."}
#     ctx["state"]["customer_name"] = raw.title()
#     ctx["state"]["pending"] = None
#     return _checkout(ctx)


# def _place_order(ctx) -> dict:
#     db, state, tr = ctx["db"], ctx["state"], ctx["tracer"]
#     view = cart_view(db, state)
#     if not view["lines"]:
#         state["pending"] = None
#         return {"reply": "Your cart is empty, so I haven't placed anything."}
#     with tr.step("order", "place_order", {"customer": state["customer_name"], "lines": len(view["lines"])}) as s:
#         try:
#             meta = state.get("order_meta") or {}
#             order = create_order(db, state["customer_name"], [(l["menu_item_id"], l["quantity"]) for l in view["lines"]],
#                                  source="chat", session_id=ctx["session_id"], order_type=meta.get("order_type", "takeaway"),
#                                  table_number=meta.get("table_number"), notes=meta.get("notes"))
#         except OrderError as exc:
#             state["pending"] = None
#             s["output"] = {"rejected": exc.message}
#             return {"reply": f"I couldn't place the order: {exc.message}. Nothing was saved; your cart is unchanged."}
#         s["output"] = {"order_id": order.id, "total": order.total_amount, "tracking_code": order.tracking_code, "eta_minutes": order.eta_minutes}
#     with tr.step("kitchen", "queue_order", {"order_id": order.id}) as s:
#         load = get_kitchen_load(db)
#         s["output"] = {"estimated_wait_minutes": load["estimated_wait_minutes"]}
#     state["last_order_lines"] = [{"menu_item_id": l["menu_item_id"], "quantity": l["quantity"]} for l in view["lines"]]
#     state["cart"], state["pending"], state["last_order_id"] = [], None, order.id
#     state["order_meta"] = {**(state.get("order_meta") or {}), "notes": None}
#     return {"reply": f"Order #{order.id} is placed for {state['customer_name']}. Total {inr(order.total_amount)} (calculated by our system). "
#                      f"Estimated ready in about {order.eta_minutes} minutes (an estimate). Track it live with code {order.tracking_code}.",
#             "order": {"id": order.id, "total_amount": order.total_amount, "status": order.status,
#                       "tracking_code": order.tracking_code, "eta_minutes": order.eta_minutes}, "kitchen": load}


# def _decline(ctx) -> dict:
#     p = (ctx["state"].get("pending") or {}).get("type")
#     ctx["state"]["pending"] = None
#     if p == "confirm_cancel":
#         return {"reply": "Okay, I've left your order as it is."}
#     if p == "owner_confirm":
#         return {"reply": "Okay, no changes were made."}
#     if p == "offer_item":
#         return {"reply": "No problem. What else can I help you with?"}
#     return {"reply": "Okay, I haven't placed any order. Your cart is saved — say “place my order” when you're ready, or tell me what to change."}


# def _cancel_order(ctx) -> dict:
#     db, state = ctx["db"], ctx["state"]
#     oid = state.get("last_order_id")
#     order = db.get(Order, oid) if oid else None
#     if order is None:
#         return {"reply": "I don't see an order placed in this chat. Your cart can be emptied by saying “clear my cart”."}
#     if order.status != "pending":
#         return {"reply": f"Order #{order.id} is already {order.status}, so it can no longer be cancelled here. Please speak to our staff."}
#     state["pending"] = {"type": "confirm_cancel", "order_id": order.id}
#     return {"reply": f"Do you want to cancel order #{order.id} ({inr(order.total_amount)})? (yes / no)"}


# def _confirm_yes(ctx, parsed) -> dict:
#     state, db = ctx["state"], ctx["db"]
#     p = state.get("pending") or {}
#     if p.get("type") == "owner_confirm":
#         state["pending"] = None
#         if ctx["role"] != "owner":
#             return {"reply": "Only the owner can confirm menu changes."}
#         with ctx["tracer"].step("menu" if p["action"]["kind"] in ("price", "archive") else "inventory", "apply_menu_change", p["action"]) as s:
#             msg = menu_actions.apply(db, p["action"])
#             s["output"] = {"result": msg}
#         return {"reply": msg, "menu_changed": True}
#     if p.get("type") == "confirm_order":
#         return _place_order(ctx)
#     if p.get("type") == "offer_item":
#         return _order_add(ctx, {"item_ids": [p["item_id"]], "quantity": p.get("quantity", 1)})
#     if p.get("type") == "confirm_cancel":
#         order = db.get(Order, p["order_id"])
#         state["pending"] = None
#         if order and order.status == "pending":
#             with ctx["tracer"].step("order", "cancel_order", {"order_id": order.id}) as s:
#                 set_status(db, order, "cancelled")
#                 s["output"] = {"status": "cancelled", "stock_restored": True}
#             return {"reply": f"Order #{order.id} has been cancelled."}
#         return {"reply": "That order can no longer be cancelled."}
#     return {"reply": "Sure! " + CAPABILITIES}


# # ---------------------------------------------------------------- Kitchen / Intelligence
# def _kitchen_status(ctx) -> dict:
#     with ctx["tracer"].step("kitchen", "check_workload") as s:
#         load = get_kitchen_load(ctx["db"])
#         s["output"] = {"level": load["level"], "wait_min": load["estimated_wait_minutes"]}
#     word = {"light": "quiet", "moderate": "moderately busy", "busy": "busy"}[load["level"]]
#     return {"reply": f"The kitchen is {word} right now: {load['active_orders']} active order{'s' if load['active_orders'] != 1 else ''}, about "
#                      f"{load['estimated_wait_minutes']} minutes before a new order starts" + (f"; {load['late_orders']} running late" if load.get("late_orders") else "") + ". This is an estimate.", "kitchen": load}


# def _order_status(ctx) -> dict:
#     """Order Tracking Agent: real minutes-left from timestamps and the promised ETA."""
#     db, state = ctx["db"], ctx["state"]
#     order = db.get(Order, state["last_order_id"]) if state.get("last_order_id") else None
#     if order is None:
#         return {"reply": "I don't see an order placed in this chat yet."}
#     with ctx["tracer"].step("tracking", "lookup_tracking", {"order_id": order.id}) as s:
#         t = get_tracking(db, order)
#         s["output"] = {"status": t["status"], "state": t["state"], "remaining_seconds": t["remaining_seconds"], "orders_ahead": t["orders_ahead"]}
#     return {"reply": f"Order #{order.id}: {t['message']}", "tracking": t,
#             "order": {"id": order.id, "status": order.status, "total_amount": order.total_amount,
#                       "tracking_code": order.tracking_code, "eta_minutes": order.eta_minutes}}


# def _set_order_type(ctx, parsed) -> dict:
#     meta = ctx["state"].setdefault("order_meta", {"order_type": "takeaway", "table_number": None, "notes": None})
#     with ctx["tracer"].step("order", "set_order_type", {"order_type": parsed["order_type"], "table": parsed.get("table_number")}) as s:
#         meta["order_type"] = parsed["order_type"]
#         meta["table_number"] = parsed.get("table_number") if parsed["order_type"] == "dine_in" else None
#         s["output"] = dict(meta)
#     if parsed["order_type"] == "dine_in":
#         tail = f"Dine-in at table {meta['table_number']}." if meta["table_number"] else "Dine-in. Tell me your table number (e.g. “table 4”) so we can bring it over."
#     else:
#         tail = "Takeaway — we'll have it packed for pickup."
#     return {"reply": tail + " Say “place my order” when you're ready."}


# def _add_note(ctx, parsed) -> dict:
#     note = parsed["note"][:200]
#     with ctx["tracer"].step("order", "add_note", {"note": note}) as s:
#         ctx["state"].setdefault("order_meta", {})["notes"] = note
#         s["output"] = {"saved": True}
#     return {"reply": f"Noted for the kitchen: “{note}”. This is passed on as written; the kitchen decides what's possible."}


# def _reorder(ctx) -> dict:
#     state, tr = ctx["state"], ctx["tracer"]
#     lines = state.get("last_order_lines") or []
#     if not lines:
#         return {"reply": "I don't have a previous order from this chat to repeat. Tell me what you'd like."}
#     added, problems = [], []
#     for line in lines:
#         with tr.step("order", "add_to_cart", {"menu_item_id": line["menu_item_id"], "quantity": line["quantity"], "reorder": True}) as s:
#             try:
#                 prospective = [dict(l) for l in state["cart"]]
#                 _add_to_cart({"cart": prospective}, line["menu_item_id"], line["quantity"])
#                 priced = price_lines(ctx["db"], [(l["menu_item_id"], l["quantity"]) for l in prospective])
#                 state["cart"] = prospective
#                 name = next(l["name"] for l in priced["lines"] if l["menu_item_id"] == line["menu_item_id"])
#                 added.append(f"{line['quantity']} × {name}")
#                 s["output"] = {"added": added[-1]}
#             except OrderError as exc:
#                 problems.append(exc.message)
#                 s["output"] = {"rejected": exc.message}
#     state["pending"] = None
#     view = cart_view(ctx["db"], state)
#     reply = ("Added your previous order. " if added else "") + (" ".join(problems) + " " if problems else "")
#     return {"reply": (reply + cart_text(view) + " Say “place my order” to confirm.").strip()}


# def _give_feedback(ctx, parsed) -> dict:
#     db, state = ctx["db"], ctx["state"]
#     order = db.get(Order, state["last_order_id"]) if state.get("last_order_id") else None
#     if order is None:
#         return {"reply": "I can take feedback once you've placed an order in this chat."}
#     with ctx["tracer"].step("feedback", "save_feedback", {"order_id": order.id, "rating": parsed["rating"]}) as s:
#         try:
#             row = submit_feedback(db, order, parsed["rating"], parsed.get("comment"))
#         except OrderError as exc:
#             s["output"] = {"rejected": exc.message}
#             return {"reply": exc.message}
#         s["output"] = {"sentiment": row.sentiment, "topics": row.topics, "flagged_for_follow_up": not row.resolved}
#     return {"reply": recovery_message(parsed["rating"])}


# def _feedback_summary(ctx) -> dict:
#     if ctx["role"] != "owner":
#         return {"reply": "Guest feedback summaries are available to restaurant staff only. You can rate your own order by saying, for example, “rate 5 stars, loved it”."}
#     from services.ops_service import feedback_summary
#     with ctx["tracer"].step("feedback", "summarise_feedback") as s:
#         fb = feedback_summary(ctx["db"])
#         s["output"] = {"count": fb["count"], "average": fb["average"], "follow_up": fb["needs_follow_up"]}
#     if not fb["count"]:
#         return {"reply": "No guest feedback has been recorded yet."}
#     top = fb["top_complaints"][0] if fb["top_complaints"] else None
#     return {"reply": f"{fb['count']} rating(s), average {fb['average']}/5; {fb['needs_follow_up']} need follow-up." +
#                      (f" Top complaint: {top['topic']} ({top['count']}×)." if top else ""), "feedback": fb}


# def _inventory(ctx) -> dict:
#     if ctx["role"] != "owner":
#         return {"reply": "Inventory details are available to restaurant staff only. I can tell you if a specific dish is available."}
#     from services.ops_service import inventory_summary
#     with ctx["tracer"].step("inventory", "check_stock_levels") as s:
#         inv = inventory_summary(ctx["db"])
#         s["output"] = {"low": len(inv["low_stock"]), "sold_out": len(inv["sold_out"]), "tracked": inv["tracked"]}
#     if not inv["tracked"]:
#         return {"reply": "Stock tracking isn't switched on for any dish yet. Set a stock quantity on a dish (owner panel) and I'll warn you when it runs low.", "inventory": inv}
#     parts = [f"{len(inv['sold_out'])} sold out" if inv["sold_out"] else None, f"{len(inv['low_stock'])} running low" if inv["low_stock"] else None]
#     names = ", ".join(f"{m['name']} ({m['stock']})" for m in (inv["sold_out"] + inv["low_stock"])[:5])
#     return {"reply": f"Tracking stock for {inv['tracked']} dish{'es' if inv['tracked'] != 1 else ''}. " + (" and ".join(p for p in parts if p) + f": {names}." if any(parts) else "Nothing is running low."), "inventory": inv}


# def _analytics(ctx, parsed: dict | None = None) -> dict:
#     question = (parsed or {}).get("text") or ctx["message"]
#     if ctx["role"] != "owner":
#         return {"reply": "Business analytics is available to restaurant staff only. I can help with the menu, your order, or kitchen wait times."}
#     from services.copilot_service import answer as copilot_answer
#     with ctx["tracer"].step("intelligence", "answer_business_question", {"question": question}) as s:
#         ans = copilot_answer(ctx["db"], question)
#         s["output"] = {"intent": ans["intent"], "period": ans["period"], "basis": ans["basis"]}
#     if ans["intent"] != "help":
#         return {"reply": ans["answer"], "copilot": ans}
#     from services.insights_service import build_insights
#     with ctx["tracer"].step("intelligence", "build_insights", {"source": "SQL over orders and unmet_demand"}) as s:
#         data = build_insights(ctx["db"])
#         s["output"] = {"sufficient_data": data["data_sufficiency"]["sufficient"], "insights": len(data["insights"])}
#     lines = [i["text"] for i in data["insights"][:4]] or ["There is not enough data yet for insights."]
#     return {"reply": " ".join(lines), "insights": data}


# def _show_item(ctx, parsed) -> dict:
#     db, state = ctx["db"], ctx["state"]
#     item = db.get(MenuItem, parsed["item_ids"][0])
#     if not item.available:
#         return {"reply": f"{item.name} is currently unavailable."}
#     state["last_shown"] = [item.id]
#     state["pending"] = {"type": "offer_item", "item_id": item.id, "quantity": 1}
#     ing = ", ".join(item.ingredients or [])
#     return {"reply": f"{item.name} — {inr(item.price)}, {item.spice_level} spice. {item.description} Ingredients: {ing}. Add it to your cart?",
#             "cards": [_card(item, ["You asked about this dish"])]}


# # ---------------------------------------------------------------- entry point
# # ---------------------------------------------------------------- menu questions (answered from real data)
# ALLERGENS = ("peanut", "nut", "gluten", "dairy", "egg", "soy", "shellfish")


# def _live_items(db: Session, ids: list[int]) -> list[MenuItem]:
#     out = []
#     for i in ids:
#         m = db.get(MenuItem, i)
#         if m is not None and not m.archived:
#             out.append(m)
#     return out


# def _orderable(m: MenuItem) -> bool:
#     return bool(m.available) and (m.stock_quantity is None or m.stock_quantity > 0)


# def _offer(state: dict, items: list[MenuItem]) -> str:
#     state["last_shown"] = [i.id for i in items]
#     if len(items) == 1 and _orderable(items[0]):
#         state["pending"] = {"type": "offer_item", "item_id": items[0].id, "quantity": 1}
#         return " Would you like me to add it to your cart?"
#     return ""


# def _qa_answer(ctx, kind: str, items: list[MenuItem], parsed: dict, text: str) -> dict:
#     db, state = ctx["db"], ctx["state"]
#     if kind in {"price", "spice", "ingredients", "diet", "availability", "describe", "compare"} and not items:
#         return {"reply": "Which dish do you mean? Tell me its name, or say “show menu”."}
#     cards_items = list(items)
#     if kind == "price":
#         reply = " ".join(f"{i.name} costs {inr(i.price)}." for i in items)
#     elif kind == "spice":
#         reply = " ".join(f"{i.name} is {i.spice_level} spice." for i in items)
#     elif kind in ("ingredients", "describe"):
#         reply = " ".join(f"{i.name} ({i.category}, {inr(i.price)}, {i.spice_level} spice): {i.description} Ingredients: {', '.join(i.ingredients or []) or 'not listed'}." for i in items[:2])
#     elif kind == "nutrition":
#         if not items:
#             reply = "I don't have calorie or nutrition values recorded for the menu yet, so I won't guess. I can show a dish's listed ingredients, or find protein-rich dishes by their ingredients."
#         else:
#             reply = " ".join((f"{i.name}: {i.protein_g} g protein, {i.calories} kcal ({i.nutrition_source or 'recorded'})." if (i.calories is not None or i.protein_g is not None)
#                               else f"I don't have nutrition values recorded for {i.name}. Its listed ingredients are {', '.join(i.ingredients or [])}.") for i in items[:2])
#     elif kind == "allergy":
#         asked = [a for a in ALLERGENS if re.search(rf"\b{a}s?\b", text)]
#         if not items:
#             reply = "I don't have verified allergen data for the menu, so I can't confirm any dish is safe. I can show a dish's listed ingredients; please tell our staff about any allergy."
#         else:
#             parts = []
#             for i in items[:2]:
#                 ing = [x.lower() for x in (i.ingredients or [])]
#                 hit = [a for a in asked if any(a in x for x in ing)]
#                 parts.append(f"{i.name} lists {', '.join(hit)} among its ingredients." if asked and hit else f"No listed ingredient of {i.name} mentions {', '.join(asked)}." if asked else f"{i.name} lists: {', '.join(ing) or 'no ingredients'}.")
#             reply = " ".join(parts) + " Note: I don't have verified allergen data and cross-contact can't be ruled out, so please confirm any allergy with our staff."
#     elif kind == "diet":
#         asked = "non-vegetarian" if "non-vegetarian" in text else "vegan" if "vegan" in text else "vegetarian"
#         lines = []
#         for i in items:
#             tags = [t.lower() for t in (i.dietary_tags or [])]
#             lines.append(f"Yes, {i.name} is tagged {asked}." if asked in tags else f"Yes, {i.name} is vegan, so it is vegetarian too." if asked == "vegetarian" and "vegan" in tags
#                          else f"{i.name} is not tagged {asked} (tags: {', '.join(tags) or 'none'}).")
#         reply = " ".join(lines)
#     elif kind == "availability":
#         lines = []
#         for i in items:
#             if _orderable(i):
#                 lines.append(f"Yes, {i.name} is available ({inr(i.price)})." + (f" Only {i.stock_quantity} left." if i.stock_quantity is not None and i.stock_quantity <= 5 else ""))
#             else:
#                 alt = recommend_menu_items(db, category=i.category, limit=2, exclude_ids={i.id})
#                 lines.append(f"Sorry, {i.name} is currently unavailable." + (f" Similar: {', '.join(a.name for a in alt)}." if alt else ""))
#         reply = " ".join(lines)
#     elif kind == "compare":
#         lines = [f"{i.name}: {inr(i.price)}, {i.spice_level} spice, {', '.join(i.dietary_tags or []) or 'no tags'}" for i in items]
#         cheaper = min(items, key=lambda i: i.price)
#         diff = max(i.price for i in items) - cheaper.price
#         reply = "; ".join(lines) + (f". {cheaper.name} is cheaper by {inr(diff)}." if diff else ". They cost the same.") + " I can't say which tastes better, but I can tell you what's in them."
#     elif kind == "superlative":
#         pr = parsed.get("prefs") or {}
#         pool = recommend_menu_items(db, diet=pr.get("diet"), category=pr.get("category"), limit=60)
#         if not pool:
#             return {"reply": "I couldn't find any available dish for that."}
#         pool.sort(key=lambda m: m.price, reverse=parsed.get("which") == "priciest")
#         cards_items = pool[:3]
#         word = "most expensive" if parsed.get("which") == "priciest" else "cheapest"
#         reply = f"The {word}{' ' + pr['diet'] if pr.get('diet') else ''} {pr['category'].lower() if pr.get('category') else 'dishes'}: " + "; ".join(f"{m.name} {inr(m.price)}" for m in cards_items) + "."
#     elif kind == "popular":
#         pop = get_dish_popularity(db)
#         pool = recommend_menu_items(db, limit=60)
#         pool.sort(key=lambda m: (-pop.get(m.id, 0), m.id))
#         if not any(pop.get(m.id, 0) for m in pool[:3]):
#             seen, picks = set(), []
#             for m in pool:
#                 if m.category not in seen:
#                     seen.add(m.category); picks.append(m)
#             cards_items, lead = picks[:4], "I don't have enough order history to rank dishes yet, so here's a taste of each section"
#         else:
#             cards_items, lead = [m for m in pool if pop.get(m.id, 0)][:4], "Guest favourites right now"
#         reply = f"{lead}: " + "; ".join(f"{m.name} {inr(m.price)}" for m in cards_items) + "."
#     else:  # overview
#         pool = recommend_menu_items(db, limit=100)
#         counts = Counter(m.category for m in pool)
#         pop = get_dish_popularity(db)
#         pool.sort(key=lambda m: (-pop.get(m.id, 0), m.id))
#         cards_items = pool[:4]
#         reply = f"We have {len(pool)} dishes available: " + ", ".join(f"{c} ({n})" for c, n in counts.most_common()) + ". Ask for any section, e.g. “show desserts”."
#     tail = ""
#     if kind in ("price", "spice", "ingredients", "diet", "describe", "nutrition", "allergy", "availability") and items:
#         tail = _offer(state, items[:3] if len(items) > 1 else items)
#     elif cards_items:
#         state["last_shown"] = [m.id for m in cards_items]
#     cards = [_card(i, ["Asked about"]) for i in cards_items[:4]] if cards_items else None
#     return {"reply": reply + tail, "cards": cards}


# def _menu_qa(ctx, parsed: dict) -> dict:
#     db, tr = ctx["db"], ctx["tracer"]
#     items = _live_items(db, parsed.get("item_ids") or [])
#     with tr.step("menu", "answer_menu_question", {"kind": parsed.get("kind"), "dishes": [i.name for i in items]}) as s:
#         out = _qa_answer(ctx, parsed.get("kind", "describe"), items, parsed, parsed.get("text", ""))
#         s["output"] = {"answered_from": "menu database"}
#     return out


# def _chitchat(ctx, parsed: dict) -> dict:
#     k = parsed.get("kind")
#     cart = ctx["state"].get("cart")
#     if k == "thanks":
#         return {"reply": "You're welcome! Anything else I can get you?"}
#     if k == "bye":
#         return {"reply": "Goodbye! Come back soon." + (" Your cart stays saved in this chat." if cart else "")}
#     if k == "greet":
#         return {"reply": "Hello! Welcome to TasteFlow Bistro. " + CAPABILITIES}
#     if k == "identity":
#         return {"reply": "I'm TasteFlow's AI host: a computer program, not a person. " + CAPABILITIES}
#     if k == "howareyou":
#         return {"reply": "I'm doing well, thanks for asking! What can I get you?"}
#     if k == "free" and parsed.get("reply"):
#         return {"reply": parsed["reply"]}
#     return {"reply": CAPABILITIES}


# def _unknown(ctx, parsed: dict | None = None) -> dict:
#     state, role = ctx["state"], ctx["role"]
#     if role == "owner":
#         ex = "“revenue this week vs last week”, “set paneer tikka price to 299”, “show alerts”"
#     elif state.get("cart"):
#         ex = "“show my cart”, “place my order”, “what's in the paneer tikka?”"
#     elif state.get("last_order_id"):
#         ex = "“how long will my order take?”, “order the same again”, “rate 5 stars”"
#     else:
#         ex = "“vegetarian under ₹300”, “price of cold coffee?”, “add 2 pizza and place my order”"
#     with ctx["tracer"].step("supervisor", "unrecognised_message", {"note": "no rule or dish matched"}) as s:
#         s["output"] = {"asked_to_rephrase": True}
#     return {"reply": "Sorry, I couldn't tell what you meant. I can help with the menu, your order and the kitchen. Try something like " + ex + "."}


# def _clarify(ctx, parsed: dict) -> dict:
#     return {"reply": parsed.get("question") or "Could you tell me a bit more?"}


# # ---------------------------------------------------------------- owner assistant: menu changes (with confirmation) and tools
# def _owner_gate(ctx) -> dict | None:
#     if ctx["role"] == "owner":
#         return None
#     return {"reply": "That's an owner-only action. Staff can sign in from the “Staff login” link to manage the menu and see business controls."}


# def _owner_prepare(ctx, parsed: dict, kind: str, agent: str) -> dict:
#     gate = _owner_gate(ctx)
#     if gate:
#         return gate
#     db, state, tr = ctx["db"], ctx["state"], ctx["tracer"]
#     ids = parsed.get("item_ids") or []
#     if parsed.get("ambiguous") or (not ids and parsed.get("ambiguous_ids")):
#         names = [db.get(MenuItem, i).name for i in (parsed.get("ambiguous_ids") or ids) if db.get(MenuItem, i)]
#         return {"reply": f"Which dish do you mean: {', '.join(names)}? Please use the full dish name."}
#     item = db.get(MenuItem, ids[0]) if ids else None
#     if item is None:
#         return {"reply": "Which dish do you mean? Please give its name."}
#     params = {k: parsed[k] for k in ("price", "delta_pct", "delta_abs", "available", "stock", "delta") if parsed.get(k) is not None or k in ("available", "delta") and k in parsed}
#     with tr.step(agent, "prepare_menu_change", {"kind": kind, "dish": item.name, **params}) as s:
#         action, summary = menu_actions.prepare(item, kind, **params)
#         s["output"] = {"ready_to_confirm": action is not None, "summary": summary}
#     if action is None:
#         return {"reply": summary}
#     state["pending"] = {"type": "owner_confirm", "action": action, "summary": summary}
#     return {"reply": summary + " Shall I apply it? (yes / no)"}


# def _owner_query(ctx, parsed: dict) -> dict:
#     gate = _owner_gate(ctx)
#     if gate:
#         return gate
#     from services import command_service as cs
#     db, kind = ctx["db"], parsed["kind"]
#     with ctx["tracer"].step("intelligence", f"owner_{kind}", {"kind": kind}) as s:
#         if kind == "alerts":
#             data = cs.alerts(db)
#             reply = "All clear: nothing needs attention right now." if not data else "Needs attention: " + " ".join(f"{n+1}) {a['title']}: {a['detail']}" for n, a in enumerate(data[:5]))
#         elif kind == "briefing":
#             data = cs.briefing(db); reply = data["speech"]
#         elif kind == "forecast":
#             data = cs.forecast(db)
#             if not data.get("hours"):
#                 reply = data.get("reason", "No forecast available yet.")
#             else:
#                 nxt = [h for h in data["hours"][:6] if h["expected_orders"] > 0]
#                 reply = ("" if data["available"] else "Low-data estimate (indicative only): ") + f"Peak around {data['peak']['label']} with ~{data['peak']['expected_orders']} orders (plan {data['peak']['recommended_stations']} station(s)). " + \
#                         "Next hours: " + (", ".join(f"{h['label']} ~{h['expected_orders']} orders / {h['recommended_stations']} station(s)" for h in nxt) or "quiet")
#         elif kind == "simulate":
#             data = cs.simulate_rush(db, parsed.get("orders") or 30, parsed.get("minutes") or 10, parsed.get("stations"))
#             reply = data["verdict"] + f" Average wait {data['avg_wait_min']} min, 90% finished within {data['p90_total_min']} min, longest wait {data['max_wait_min']} min. (A scenario, not a prediction.)"
#         elif kind == "combos":
#             data = cs.combos(db)
#             reply = f"Needs 30+ orders (have {data['orders']})." if not data["sufficient"] else "Frequently bought together: " + "; ".join(f"{c['if_name']} → {c['then_name']} ({c['confidence_pct']}%)" for c in data["combos"][:3])
#         elif kind == "menu_engineering":
#             data = cs.menu_engineering(db)
#             dogs = [i["name"] for i in data["items"] if i["quadrant"] == "dog"][:5]
#             puz = [i["name"] for i in data["items"] if i["quadrant"] == "puzzle"][:5]
#             reply = "Not enough sales yet for a reliable analysis." if not data["sufficient"] else f"Consider reworking or removing: {', '.join(dogs) or 'none'}. Worth promoting: {', '.join(puz) or 'none'}. (Based on {data['basis']}.)"
#         else:
#             data = cs.floor(db)
#             c = data["counts"]; serve = [f"T{t['table']}" for t in data["tables"] if t["state"] == "serve"]
#             reply = f"{c.get('free', 0)} tables free, {c.get('ordered', 0)} ordered, {c.get('cooking', 0)} cooking, {c.get('dining', 0)} dining." + (f" Serve now: {', '.join(serve)}." if serve else "")
#         s["output"] = {"kind": kind}
#     return {"reply": reply, "owner_data": {kind: data}}


# def _dispatch(ctx, parsed: dict) -> dict:
#     db, state = ctx["db"], ctx["state"]
#     intent = parsed["intent"]
#     handlers = {
#         "recommend": lambda: _recommend(ctx, parsed), "show_item": lambda: _show_item(ctx, parsed),
#         "add_item": lambda: _order_add(ctx, parsed), "remove_item": lambda: _order_remove(ctx, parsed),
#         "set_quantity": lambda: _order_set_qty(ctx, parsed),
#         "show_cart": lambda: {"reply": cart_text(cart_view(db, state))},
#         "clear_cart": lambda: (state.update(cart=[], pending=None) or {"reply": "I've emptied your cart."}),
#         "checkout": lambda: _checkout(ctx), "provide_name": lambda: _provide_name(ctx, parsed),
#         "confirm_yes": lambda: _confirm_yes(ctx, parsed), "decline": lambda: _decline(ctx),
#         "modify_order": lambda: (state.update(pending=None) or {"reply": "Of course — nothing has been placed. " + cart_text(cart_view(db, state)) + " Tell me what to add, remove or change."}),
#         "cancel_order": lambda: _cancel_order(ctx), "order_status": lambda: _order_status(ctx),
#         "set_order_type": lambda: _set_order_type(ctx, parsed), "add_note": lambda: _add_note(ctx, parsed),
#         "reorder": lambda: _reorder(ctx), "give_feedback": lambda: _give_feedback(ctx, parsed),
#         "feedback_summary": lambda: _feedback_summary(ctx), "inventory": lambda: _inventory(ctx),
#         "kitchen_status": lambda: _kitchen_status(ctx), "analytics": lambda: _analytics(ctx, parsed),
#         "menu_qa": lambda: _menu_qa(ctx, parsed), "chitchat": lambda: _chitchat(ctx, parsed), "clarify": lambda: _clarify(ctx, parsed),
#         "owner_price": lambda: _owner_prepare(ctx, parsed, "price", "menu"), "owner_archive": lambda: _owner_prepare(ctx, parsed, "archive", "menu"),
#         "owner_availability": lambda: _owner_prepare(ctx, parsed, "availability", "inventory"), "owner_stock": lambda: _owner_prepare(ctx, parsed, "stock", "inventory"),
#         "owner_query": lambda: _owner_query(ctx, parsed),
#         "reset_prefs": lambda: (state.update(prefs={}, last_shown=[], pending=None) or {"reply": "Done — I've cleared your preferences. What are you in the mood for?"}),
#         "greet": lambda: {"reply": "Welcome to TasteFlow Bistro! " + CAPABILITIES},
#         "help": lambda: {"reply": CAPABILITIES},
#         "empty": lambda: {"reply": "I didn't catch that. " + CAPABILITIES},
#         "yes_no_context": lambda: {"reply": "Sure! " + CAPABILITIES},
#     }
#     return handlers.get(intent, lambda: _unknown(ctx, parsed))()


# def handle_message(db: Session, session_id: str | None, message: str, role: str = "customer") -> dict:
#     session_id = normalize_session_id(session_id)
#     tracer = Tracer(session_id, message)
#     row, state = load_session(db, session_id)
#     ctx = {"db": db, "state": state, "tracer": tracer, "session_id": session_id, "role": role, "message": message}
#     extra: dict = {}
#     intent, engine = None, "rules"
#     try:
#         menu = _menu_snapshot(db)
#         with tracer.step("supervisor", "understand_message", {"message": message, "smart_mode": llm_planner.enabled()}) as s:
#             plan, engine, note = make_plan(message, state, menu, role)
#             intents = plan.intents
#             intent = intents[0]["intent"]
#             s["output"] = {"engine": engine, "intents": [i["intent"] for i in intents], "normalized": plan.normalized if engine == "rules" else None,
#                            "route": ROUTES.get(intent, "supervisor"), "pending": (state.get("pending") or {}).get("type"), "llm": note}
#         state["turns"] += 1
#         ctx["multi"] = len(intents) > 1
#         replies: list[str] = []
#         for parsed in intents:
#             if (state.get("pending") or {}).get("type") == "offer_item" and parsed["intent"] not in ("confirm_yes", "decline", "add_item", "menu_qa", "recommend", "show_item", "yes_no_context"):
#                 state["pending"] = None          # an unanswered "add it?" must not hijack an unrelated request
#             outcome = _dispatch(ctx, parsed)
#             replies.append(outcome["reply"])
#             for k in ("cards", "order", "kitchen", "tracking", "copilot", "menu_changed", "owner_data"):
#                 if outcome.get(k):
#                     extra[k] = outcome[k]
#             if (state.get("pending") or {}).get("type") in ("ask_name", "confirm_order", "owner_confirm", "choose_item", "confirm_cancel"):
#                 break
#         if intents[-1]["intent"] != "add_item" and (state.get("pending") or {}).get("type") == "choose_item":
#             state["pending"] = None  # a stale "which one?" must not hijack later messages
#         reply = " ".join(replies)
#         view = cart_view(db, state)
#         save_session(db, row, state)
#         trace = tracer.finish(db, intent, reply)
#         db.commit()
#     except Exception:  # noqa: BLE001
#         log.exception("agent run failed")
#         db.rollback()
#         reply = "Sorry — something went wrong on our side. Nothing was changed; please try again."
#         trace = tracer.finish(db, intent, reply, status="error")
#         db.commit()
#         view = {"lines": [], "total_items": 0, "total_amount": 0}
#         extra = {}

#     return {
#         "session_id": session_id,
#         "reply": reply,
#         "intent": intent,
#         "engine": engine,
#         "agents_used": [{"id": a, "label": AGENT_LABELS[a]} for a in tracer.agents_used],
#         "cards": extra.get("cards"),
#         "cart": view,
#         "pending": state.get("pending"),
#         "order": extra.get("order"),
#         "kitchen": extra.get("kitchen"),
#         "tracking": extra.get("tracking"),
#         "copilot": extra.get("copilot"),
#         "owner_data": extra.get("owner_data"),
#         "menu_changed": extra.get("menu_changed"),
#         "order_meta": state.get("order_meta"),
#         "prefs": state.get("prefs", {}),
#         "trace": trace,
#     }
















































"""Multi-agent orchestrator.

One customer message goes through:
  Supervisor (understand + route)  ->  specialist agent(s)  ->  composed reply

Specialists (each action is a recorded, inspectable step):
  menu          Smart Menu & Nutrition Agent
  order         Intelligent Order Agent
  kitchen       Kitchen Coordination Agent
  intelligence  Restaurant Intelligence Agent (staff only)

Safety rule: agents only DECIDE what to do. Prices, totals, availability, order
confirmation and saving are done by backend functions (services/*), never by
text generation. An order is only reported as placed after create_order()
returned an order id.
"""
import logging
import re

from sqlalchemy.orm import Session

from collections import Counter

from agents import llm_planner
from agents.planning import make_plan
from agents.menu_agent import get_dish_popularity, get_recommendation_reasons, recommend_menu_items, semantic_info
from agents.state import load_session, normalize_session_id, save_session
from agents.tracer import Tracer
from models import MenuItem, Order, UnmetDemand
from services.kitchen_service import get_kitchen_load, prep_minutes_for
from services import menu_actions
from services.feedback_service import recovery_message, submit_feedback
from services.order_service import OrderError, create_order, price_lines, set_status
from services.tracking_service import get_tracking

log = logging.getLogger("tasteflow.agents")

AGENT_LABELS = {
    "supervisor": "Supervisor Agent",
    "menu": "Smart Menu & Nutrition Agent",
    "order": "Intelligent Order Agent",
    "kitchen": "Kitchen Coordination Agent",
    "intelligence": "Restaurant Intelligence Agent",
    "tracking": "Order Tracking Agent",
    "feedback": "Feedback & Service Recovery Agent",
    "inventory": "Inventory Agent",
}
ROUTES = {
    "recommend": "menu", "show_item": "menu",
    "add_item": "order", "remove_item": "order", "set_quantity": "order",
    "show_cart": "order", "clear_cart": "order", "checkout": "order",
    "provide_name": "order", "confirm_yes": "order", "decline": "order",
    "modify_order": "order", "cancel_order": "order", "order_status": "tracking",
    "set_order_type": "order", "add_note": "order", "reorder": "order",
    "give_feedback": "feedback", "feedback_summary": "feedback", "inventory": "inventory",
    "kitchen_status": "kitchen", "analytics": "intelligence", "menu_qa": "menu", "owner_price": "menu", "owner_archive": "menu",
    "owner_availability": "inventory", "owner_stock": "inventory", "owner_query": "intelligence",
}
CAPABILITIES = ("I can recommend dishes (try: “vegetarian under ₹300, not too spicy”), manage your cart, "
                "set dine-in or takeaway, place your order after you confirm it, track how many minutes are left, "
                "reorder, and take your feedback.")


def inr(n) -> str:
    return f"₹{int(n):,}" if float(n).is_integer() else f"₹{n:,.2f}"


# ---------------------------------------------------------------- helpers
def _menu_snapshot(db: Session) -> list[dict]:
    return [{"id": m.id, "name": m.name, "price": m.price, "category": m.category,
             "available": m.available, "spice_level": m.spice_level, "image": m.image,
             "dietary_tags": m.dietary_tags or [], "ingredients": m.ingredients or [], "description": m.description or ""}
            for m in db.query(MenuItem).filter(MenuItem.archived.is_(False)).order_by(MenuItem.id).all()]


def _vocab(menu: list[dict]) -> set[str]:
    words: set[str] = set()
    for m in menu:
        for ing in m["ingredients"]:
            ing = ing.lower().strip()
            words.add(ing)
            words.update(w for w in re.findall(r"[a-z]+", ing) if len(w) > 2)
    return words


def describe_prefs(p: dict) -> str:
    parts = []
    if p.get("diet"): parts.append(p["diet"])
    if p.get("category"): parts.append(p["category"].lower())
    if p.get("budget") is not None: parts.append(f"under {inr(p['budget'])}")
    if p.get("max_spice_level"): parts.append(f"spice up to {p['max_spice_level']}")
    if p.get("spice_level"): parts.append(f"{p['spice_level']} spice")
    if p.get("protein_focus"): parts.append("protein-rich")
    if p.get("descriptors"): parts.append(", ".join(p["descriptors"]))
    if p.get("include_ingredients"): parts.append("with " + ", ".join(p["include_ingredients"]))
    if p.get("free_terms"): parts.append("matching " + ", ".join(p["free_terms"]))
    if p.get("exclude_ingredients"): parts.append("no " + ", no ".join(p["exclude_ingredients"]))
    return " · ".join(parts) or "no filters"


def cart_view(db: Session, state: dict) -> dict:
    """Priced cart from the DB. Dishes that vanished or sold out are dropped and reported."""
    keep, removed = [], []
    for line in state["cart"]:
        item = db.get(MenuItem, line["menu_item_id"])
        if item is None or not item.available:
            removed.append(item.name if item else f"item {line['menu_item_id']}")
        else:
            keep.append(line)
    state["cart"] = keep
    if not keep:
        return {"lines": [], "total_items": 0, "total_amount": 0, "removed": removed}
    priced = price_lines(db, [(l["menu_item_id"], l["quantity"]) for l in keep])
    return {**priced, "removed": removed}


def cart_text(view: dict) -> str:
    if not view["lines"]:
        return "Your cart is empty."
    rows = "; ".join(f"{l['quantity']} × {l['name']} ({inr(l['subtotal'])})" for l in view["lines"])
    return f"{rows}. Total {inr(view['total_amount'])}."


def _card(item: MenuItem, reasons: list[str]) -> dict:
    return {"id": item.id, "name": item.name, "price": item.price, "category": item.category,
            "spice_level": item.spice_level, "dietary_tags": item.dietary_tags or [],
            "image": item.image, "reasons": reasons}


def _add_to_cart(state: dict, item_id: int, qty: int) -> None:
    for line in state["cart"]:
        if line["menu_item_id"] == item_id:
            line["quantity"] = min(line["quantity"] + qty, 50)
            return
    state["cart"].append({"menu_item_id": item_id, "quantity": min(qty, 50)})


# ---------------------------------------------------------------- Menu agent
def _menu_search(ctx, prefs: dict, exclude_ids: set[int], prefer_fast: bool, explicit: set[str] = frozenset(), limit: int = 4):
    db, tr = ctx["db"], ctx["tracer"]
    args = dict(budget=prefs.get("budget"), diet=prefs.get("diet"), category=prefs.get("category"),
                spice_level=prefs.get("spice_level"), max_spice_level=prefs.get("max_spice_level"),
                exclude_ingredients=prefs.get("exclude_ingredients") or None,
                protein_focus=bool(prefs.get("protein_focus")), prefer_fast=prefer_fast,
                exclude_ids=exclude_ids or None, limit=limit, descriptors=prefs.get("descriptors") or None,
                include_ingredients=prefs.get("include_ingredients") or None, free_terms=prefs.get("free_terms") or None)
    with tr.step("menu", "search_menu", {k: v for k, v in args.items() if v}) as s:
        items = recommend_menu_items(db, **args)
        s["output"] = {"matches": [i.name for i in items]}
    relaxed: list[str] = []
    if not items:
        # Try progressively looser searches (never the diet: that is not negotiable).
        for label, drop in (("taste description", "descriptors"), ("search words", "free_terms"), ("protein focus", "protein_focus"), ("spice limit", "max_spice_level"),
                            ("spice level", "spice_level"), ("budget", "budget")):
            if not args.get(drop) or drop in explicit:
                continue  # never relax something the guest just asked for
            args[drop] = False if drop == "protein_focus" else None
            relaxed.append(label)
            with tr.step("menu", "relax_search", {"dropped": relaxed}) as s:
                items = recommend_menu_items(db, **args)
                s["output"] = {"matches": [i.name for i in items]}
            if items:
                break
    return items, relaxed, args


def _recommend(ctx, parsed: dict) -> dict:
    db, state, tr = ctx["db"], ctx["state"], ctx["tracer"]
    prefs = state["prefs"]
    delta = dict(parsed.get("prefs") or {})
    req = {k: delta.pop(k) for k in ("list_all", "prefer_fast") if k in delta}
    state["pending"] = None  # a new search replaces any older "add it?" offer
    if parsed.get("candidate_ids"):               # the guest named something that matches several dishes: list them
        items = [m for m in (db.get(MenuItem, i) for i in parsed["candidate_ids"]) if m and not m.archived]
        with tr.step("menu", "lookup_matching_dishes", {"ids": parsed["candidate_ids"]}) as s:
            s["output"] = {"matches": [i.name for i in items]}
        shown = [i for i in items if i.available and (i.stock_quantity is None or i.stock_quantity > 0)]
        if not shown:
            return {"reply": "Those dishes are unavailable right now. Can I suggest something else?", "cards": None}
        state["last_shown"] = [i.id for i in shown]
        cards = [_card(i, ["Matches what you asked for"]) for i in shown]
        return {"reply": "Here's what matches: " + "; ".join(f"{n+1}) {i.name} {inr(i.price)}" for n, i in enumerate(shown)) + ". Say “add the first one”, or tell me a name.", "cards": cards}

    if parsed.get("relative_spice") and state["cart"] and ("max_spice_level" in delta):
        note = ("I can't change the spice of a single dish yet, so here are milder alternatives. ")
    else:
        note = ""
    # Standing preferences (diet, budget, spice, exclusions) persist. Request-scoped ones
    # (category, protein focus) apply only to the request that stated them, unless the
    # guest is refining the previous result ("another", "cheaper", "less spicy").
    refinement = bool(parsed.get("wants_other") or parsed.get("cheaper")
                      or (delta and set(delta) <= {"max_spice_level"}))
    if not refinement:
        for key in ("category", "protein_focus", "spice_level", "descriptors", "include_ingredients", "free_terms"):
            if key not in delta:
                prefs.pop(key, None)
    explicit = set(delta) - {"descriptors", "free_terms"}   # descriptive words may be relaxed; hard filters may not
    if "spice_level" in delta: prefs.pop("max_spice_level", None)
    if "max_spice_level" in delta: prefs.pop("spice_level", None)
    prefs.update(delta)
    if parsed.get("exclusions") or parsed.get("exclude_terms"):
        prefs["exclude_ingredients"] = sorted(set(prefs.get("exclude_ingredients", [])) | set(parsed.get("exclusions") or []) | set(parsed.get("exclude_terms") or []))
    if parsed.get("cheaper"):
        shown = [i for i in state["last_shown"]]
        ceiling = None
        if shown:
            prices = [db.get(MenuItem, i).price for i in shown if db.get(MenuItem, i)]
            ceiling = (max(prices) - 1) if prices else None
        elif prefs.get("budget"):
            ceiling = int(prefs["budget"] * 0.8)
        if ceiling:
            prefs["budget"] = ceiling

    with tr.step("kitchen", "check_workload", {"purpose": "kitchen-aware ranking"}) as s:
        load = get_kitchen_load(db)
        s["output"] = {"level": load["level"], "wait_min": load["estimated_wait_minutes"]}
    prefer_fast = load["level"] == "busy" or bool(req.get("prefer_fast"))

    exclude = set(state["last_shown"]) if parsed.get("wants_other") else set()
    items, relaxed, used = _menu_search(ctx, prefs, exclude, prefer_fast, explicit, 8 if req.get("list_all") else 4)

    if (relaxed or not items) and not (parsed.get("fallback_search") and not items):
        with tr.step("intelligence", "log_unmet_demand", {"filters": prefs, "relaxed": relaxed}) as s:
            db.add(UnmetDemand(session_id=ctx["session_id"], query_text=ctx["message"][:500], filters=dict(prefs)))
            s["output"] = {"logged": True}

    popularity = get_dish_popularity(db)
    cards = []
    for it in items:
        reasons = get_recommendation_reasons(
            it, used.get("budget"), used.get("diet"), used.get("category"), used.get("spice_level"),
            popularity, max_spice_level=used.get("max_spice_level"),
            protein_focus=bool(used.get("protein_focus")), prefer_fast=prefer_fast,
            prep_minutes=prep_minutes_for(it))
        _, matched = semantic_info(it, used.get("descriptors"), used.get("free_terms"))
        if matched:
            reasons.insert(0, "Matches “" + "; ".join(matched[:2]) + "”")
        cards.append(_card(it, reasons))

    if not items and parsed.get("fallback_search"):
        return _unknown(ctx, parsed)
    if not items:
        state["last_shown"] = []
        return {"reply": note + f"I couldn't find any available dish for {describe_prefs(prefs)}. "
                "I've noted this request so the restaurant can see what guests are looking for. "
                "You can say “reset my preferences” or relax a filter.", "cards": None}

    state["last_shown"] = [c["id"] for c in cards]
    lead = f"Here {'is' if len(cards)==1 else 'are'} {len(cards)} option{'s' if len(cards)>1 else ''} for {describe_prefs({**{k: v for k, v in used.items() if v}, 'exclude_ingredients': prefs.get('exclude_ingredients')})}"
    if relaxed:
        lead = f"Nothing matched all your filters, so I relaxed {', '.join(relaxed)}. " + lead
    spoken = "; ".join(f"{i+1}) {c['name']} {inr(c['price'])}" for i, c in enumerate(cards))
    extras = []
    if prefs.get("protein_focus") and any(i.protein_g is None for i in items):
        extras.append("Protein is judged from the ingredient list because exact protein values aren't recorded yet.")
    if prefer_fast:
        extras.append(f"The kitchen is busy (about {load['estimated_wait_minutes']} min wait), so I favoured quicker dishes.")
    if parsed.get("allergy") or prefs.get("exclude_ingredients"):
        extras.append("Note: I don't have verified allergen data. I only filtered by listed ingredients, so please confirm allergies with our staff.")
    if len(cards) == 1:
        state["pending"] = {"type": "offer_item", "item_id": cards[0]["id"], "quantity": 1}
        tail = " Would you like me to add it to your cart?"
    else:
        tail = " Say “add the first one”, or tell me a name."
    return {"reply": note + lead + f": {spoken}." + tail + (" " + " ".join(extras) if extras else ""), "cards": cards}


def _suggest_addon(ctx) -> str:
    """Menu agent proposes ONE relevant add-on based on the real cart and menu."""
    db, state, tr = ctx["db"], ctx["state"], ctx["tracer"]
    view = cart_view(db, state)
    categories = {l["category"] for l in view["lines"]}
    if not view["lines"] or "Drinks" in categories or state.get("pending"):
        return ""
    prefs = state["prefs"]
    remaining = None
    if prefs.get("budget") is not None:
        remaining = prefs["budget"] - view["total_amount"]
        if remaining <= 0:
            return ""
    in_cart = {l["menu_item_id"] for l in state["cart"]}
    from services.command_service import best_companion
    with tr.step("menu", "market_basket_lookup", {"cart": sorted(in_cart)}) as s:
        combo = best_companion(db, in_cart, in_cart, remaining, prefs.get("diet"))
        s["output"] = ({"companion": combo["item"].name, "confidence_pct": combo["confidence_pct"], "lift": combo["lift"]} if combo else {"companion": None, "reason": "not enough order history or no strong pair"})
    if combo:
        d = combo["item"]
        state["pending"] = {"type": "offer_item", "item_id": d.id, "quantity": 1, "addon": True}
        return (f" {combo['confidence_pct']}% of guests who ordered {combo['if_name']} also ordered {d.name} "
                f"({combo['orders_together']} of {combo['of_orders']} orders). Add {d.name} ({inr(d.price)})?")
    with tr.step("menu", "suggest_addon", {"cart_categories": sorted(categories), "remaining_budget": remaining}) as s:
        drinks = recommend_menu_items(db, budget=remaining, diet=prefs.get("diet") if prefs.get("diet") == "vegan" else None,
                                      category="Drinks", exclude_ids=in_cart, limit=1)
        s["output"] = {"suggestion": drinks[0].name if drinks else None}
    if not drinks:
        return ""
    d = drinks[0]
    state["pending"] = {"type": "offer_item", "item_id": d.id, "quantity": 1, "addon": True}
    return f" Your order has no drink yet — would you like to add {d.name} ({inr(d.price)})?"


# ---------------------------------------------------------------- Order agent
def _resolve_targets(ctx, parsed) -> tuple[list[int], str | None]:
    state, db = ctx["state"], ctx["db"]
    pending = state.get("pending") or {}
    if parsed.get("item_ids"):
        return parsed["item_ids"][:1], None
    if parsed.get("ambiguous_ids"):
        ids = [i for i in parsed["ambiguous_ids"] if db.get(MenuItem, i)]
        state["last_shown"] = ids
        return [], "Which one would you like? " + ", ".join(f"{n+1}) {db.get(MenuItem, x).name} ({inr(db.get(MenuItem, x).price)})" for n, x in enumerate(ids)) + "."
    shown = state["last_shown"]
    if parsed.get("ordinal"):
        i = parsed["ordinal"] - 1
        return ([shown[i]], None) if 0 <= i < len(shown) else ([], "I don't see that option number. Could you tell me the dish name?")
    if parsed.get("wants_all") and shown:
        return shown, None
    if pending.get("type") == "offer_item":
        return [pending["item_id"]], None
    if len(shown) == 1:
        return shown, None
    if len(shown) > 1:
        names = ", ".join(f"{i+1}) {db.get(MenuItem, x).name}" for i, x in enumerate(shown))
        return [], f"Which one would you like? {names}."
    return [], "Which dish would you like to add? Tell me a name, or ask me for recommendations."


def _order_add(ctx, parsed) -> dict:
    db, state, tr = ctx["db"], ctx["state"], ctx["tracer"]
    qty = parsed.get("quantity") or (state["pending"] or {}).get("quantity") or 1
    ids, ask = _resolve_targets(ctx, parsed)
    if ask:
        if "Which one" in ask:  # remember how many they wanted for the next message
            state["pending"] = {"type": "choose_item", "quantity": qty}
        return {"reply": ask}
    added, problems = [], []
    for item_id in ids:
        with tr.step("order", "add_to_cart", {"menu_item_id": item_id, "quantity": qty}) as s:
            try:
                # Validate the WHOLE prospective cart (availability + max items) before saving.
                prospective = [dict(l) for l in state["cart"]]
                _add_to_cart({"cart": prospective}, item_id, qty)
                priced = price_lines(db, [(l["menu_item_id"], l["quantity"]) for l in prospective])
                state["cart"] = prospective
                name = next(l["name"] for l in priced["lines"] if l["menu_item_id"] == item_id)
                added.append(f"{qty} × {name}")
                s["output"] = {"added": added[-1], "cart_total": priced["total_amount"]}
            except OrderError as exc:
                problems.append(exc.message if exc.status_code != 422 else
                                f"{exc.message}, so I didn't add that.")
                s["output"] = {"rejected": exc.message}
    state["pending"] = None
    view = cart_view(db, state)
    reply = ("Added " + " and ".join(added) + ". " if added else "") + (" ".join(problems) + " " if problems else "")
    reply += cart_text(view) if not view["lines"] else "Your cart: " + cart_text(view)
    if added and not ctx.get("multi"):
        reply += _suggest_addon(ctx)
    return {"reply": reply.strip()}


def _order_remove(ctx, parsed) -> dict:
    state, db, tr = ctx["state"], ctx["db"], ctx["tracer"]
    cart = state["cart"]
    if not cart:
        return {"reply": "Your cart is already empty."}
    target = None
    ids = parsed.get("item_ids") or []
    if not ids and parsed.get("ambiguous_ids"):
        inc = [i for i in parsed["ambiguous_ids"] if any(l["menu_item_id"] == i for l in cart)]
        ids = inc if len(inc) == 1 else []
    if ids:
        target = next((l for l in cart if l["menu_item_id"] in ids), None)
        if target is None and parsed.get("item_ids"):
            m = db.get(MenuItem, ids[0])
            return {"reply": f"{m.name if m else 'That dish'} isn't in your cart. " + cart_text(cart_view(db, state))}
    elif parsed.get("ordinal") and 0 < parsed["ordinal"] <= len(cart):
        target = cart[parsed["ordinal"] - 1]
    elif parsed.get("last") or len(cart) == 1:
        target = cart[-1]
    if target is None:
        return {"reply": "Which item should I remove? " + cart_text(cart_view(db, state))}
    name = db.get(MenuItem, target["menu_item_id"]).name
    with tr.step("order", "remove_from_cart", {"menu_item_id": target["menu_item_id"]}) as s:
        cart.remove(target)
        s["output"] = {"removed": name}
    state["pending"] = None
    return {"reply": f"Removed {name}. " + cart_text(cart_view(db, state))}


def _order_set_qty(ctx, parsed) -> dict:
    state, db, tr = ctx["state"], ctx["db"], ctx["tracer"]
    if not state["cart"]:
        return {"reply": "Your cart is empty, so there's nothing to change yet."}
    target = next((l for l in state["cart"] if l["menu_item_id"] in (parsed.get("item_ids") or [])), state["cart"][-1])
    with tr.step("order", "set_quantity", {"menu_item_id": target["menu_item_id"], "quantity": parsed["quantity"]}) as s:
        target["quantity"] = parsed["quantity"]
        s["output"] = {"quantity": parsed["quantity"]}
    name = db.get(MenuItem, target["menu_item_id"]).name
    return {"reply": f"Updated {name} to {parsed['quantity']}. " + cart_text(cart_view(db, state))}


def _checkout(ctx) -> dict:
    db, state, tr = ctx["db"], ctx["state"], ctx["tracer"]
    view = cart_view(db, state)
    if not view["lines"]:
        extra = f" ({', '.join(view['removed'])} became unavailable and was removed.)" if view["removed"] else ""
        return {"reply": "Your cart is empty. Tell me what you'd like and I'll add it." + extra}
    if not state.get("customer_name"):
        state["pending"] = {"type": "ask_name"}
        return {"reply": "Happy to place that. What name should I put the order under?"}
    with tr.step("kitchen", "estimate_ready_time", {"cart_items": view["total_items"]}) as s:
        load = get_kitchen_load(db, [(l["menu_item_id"], l["quantity"]) for l in view["lines"]])
        s["output"] = {"estimated_ready_minutes": load["estimated_ready_minutes"], "level": load["level"]}
    state["pending"] = {"type": "confirm_order"}
    meta = state.get("order_meta") or {}
    where = "Dine-in" + (f", table {meta['table_number']}" if meta.get("table_number") else "") if meta.get("order_type") == "dine_in" else "Takeaway"
    where += f" · note: {meta['notes']}" if meta.get("notes") else ""
    removed = f" Note: {', '.join(view['removed'])} became unavailable and was removed. " if view["removed"] else " "
    return {"reply": f"Please confirm your order for {state['customer_name']}: {cart_text(view)}{removed}"
                     f"{where}. Estimated ready in about {load['estimated_ready_minutes']} minutes (an estimate). "
                     "Shall I place it? (yes / no)", "kitchen": load}


def _provide_name(ctx, parsed) -> dict:
    raw = re.sub(r"^(my name is|i am|i'm|it's|its|this is|name is|mera naam|naam)\s+", "", parsed["text"]).strip(" .!")
    if not re.fullmatch(r"[a-zA-Z][a-zA-Z .'-]{1,59}", raw):
        return {"reply": "Sorry, I didn't catch a valid name. Please type just your name (letters only)."}
    ctx["state"]["customer_name"] = raw.title()
    ctx["state"]["pending"] = None
    return _checkout(ctx)


def _place_order(ctx) -> dict:
    db, state, tr = ctx["db"], ctx["state"], ctx["tracer"]
    view = cart_view(db, state)
    if not view["lines"]:
        state["pending"] = None
        return {"reply": "Your cart is empty, so I haven't placed anything."}
    with tr.step("order", "place_order", {"customer": state["customer_name"], "lines": len(view["lines"])}) as s:
        try:
            meta = state.get("order_meta") or {}
            order = create_order(db, state["customer_name"], [(l["menu_item_id"], l["quantity"]) for l in view["lines"]],
                                 source="chat", session_id=ctx["session_id"], order_type=meta.get("order_type", "takeaway"),
                                 table_number=meta.get("table_number"), notes=meta.get("notes"))
        except OrderError as exc:
            state["pending"] = None
            s["output"] = {"rejected": exc.message}
            return {"reply": f"I couldn't place the order: {exc.message}. Nothing was saved; your cart is unchanged."}
        s["output"] = {"order_id": order.id, "total": order.total_amount, "tracking_code": order.tracking_code, "eta_minutes": order.eta_minutes}
    with tr.step("kitchen", "queue_order", {"order_id": order.id}) as s:
        load = get_kitchen_load(db)
        s["output"] = {"estimated_wait_minutes": load["estimated_wait_minutes"]}
    state["last_order_lines"] = [{"menu_item_id": l["menu_item_id"], "quantity": l["quantity"]} for l in view["lines"]]
    state["cart"], state["pending"], state["last_order_id"] = [], None, order.id
    state["order_meta"] = {**(state.get("order_meta") or {}), "notes": None}
    return {"reply": f"Order #{order.id} is placed for {state['customer_name']}. Total {inr(order.total_amount)} (calculated by our system). "
                     f"Estimated ready in about {order.eta_minutes} minutes (an estimate). Track it live with code {order.tracking_code}.",
            "order": {"id": order.id, "total_amount": order.total_amount, "status": order.status,
                      "tracking_code": order.tracking_code, "eta_minutes": order.eta_minutes}, "kitchen": load}


def _decline(ctx) -> dict:
    p = (ctx["state"].get("pending") or {}).get("type")
    ctx["state"]["pending"] = None
    if p == "confirm_cancel":
        return {"reply": "Okay, I've left your order as it is."}
    if p == "owner_confirm":
        return {"reply": "Okay, no changes were made."}
    if p == "offer_item":
        return {"reply": "No problem. What else can I help you with?"}
    return {"reply": "Okay, I haven't placed any order. Your cart is saved — say “place my order” when you're ready, or tell me what to change."}


def _cancel_order(ctx) -> dict:
    db, state = ctx["db"], ctx["state"]
    oid = state.get("last_order_id")
    order = db.get(Order, oid) if oid else None
    if order is None:
        return {"reply": "I don't see an order placed in this chat. Your cart can be emptied by saying “clear my cart”."}
    if order.status != "pending":
        return {"reply": f"Order #{order.id} is already {order.status}, so it can no longer be cancelled here. Please speak to our staff."}
    state["pending"] = {"type": "confirm_cancel", "order_id": order.id}
    return {"reply": f"Do you want to cancel order #{order.id} ({inr(order.total_amount)})? (yes / no)"}


def _confirm_yes(ctx, parsed) -> dict:
    state, db = ctx["state"], ctx["db"]
    p = state.get("pending") or {}
    if p.get("type") == "owner_confirm":
        state["pending"] = None
        if ctx["role"] != "owner":
            return {"reply": "Only the owner can confirm menu changes."}
        with ctx["tracer"].step("menu" if p["action"]["kind"] in ("price", "archive") else "inventory", "apply_menu_change", p["action"]) as s:
            msg = menu_actions.apply(db, p["action"])
            s["output"] = {"result": msg}
        return {"reply": msg, "menu_changed": True}
    if p.get("type") == "confirm_order":
        return _place_order(ctx)
    if p.get("type") == "offer_item":
        return _order_add(ctx, {"item_ids": [p["item_id"]], "quantity": p.get("quantity", 1)})
    if p.get("type") == "confirm_cancel":
        order = db.get(Order, p["order_id"])
        state["pending"] = None
        if order and order.status == "pending":
            with ctx["tracer"].step("order", "cancel_order", {"order_id": order.id}) as s:
                set_status(db, order, "cancelled")
                s["output"] = {"status": "cancelled", "stock_restored": True}
            return {"reply": f"Order #{order.id} has been cancelled."}
        return {"reply": "That order can no longer be cancelled."}
    return {"reply": "Sure! " + CAPABILITIES}


# ---------------------------------------------------------------- Kitchen / Intelligence
def _kitchen_status(ctx) -> dict:
    with ctx["tracer"].step("kitchen", "check_workload") as s:
        load = get_kitchen_load(ctx["db"])
        s["output"] = {"level": load["level"], "wait_min": load["estimated_wait_minutes"]}
    word = {"light": "quiet", "moderate": "moderately busy", "busy": "busy"}[load["level"]]
    return {"reply": f"The kitchen is {word} right now: {load['active_orders']} active order{'s' if load['active_orders'] != 1 else ''}, about "
                     f"{load['estimated_wait_minutes']} minutes before a new order starts" + (f"; {load['late_orders']} running late" if load.get("late_orders") else "") + ". This is an estimate.", "kitchen": load}


def _order_status(ctx) -> dict:
    """Order Tracking Agent: real minutes-left from timestamps and the promised ETA."""
    db, state = ctx["db"], ctx["state"]
    order = db.get(Order, state["last_order_id"]) if state.get("last_order_id") else None
    if order is None:
        return {"reply": "I don't see an order placed in this chat yet."}
    with ctx["tracer"].step("tracking", "lookup_tracking", {"order_id": order.id}) as s:
        t = get_tracking(db, order)
        s["output"] = {"status": t["status"], "state": t["state"], "remaining_seconds": t["remaining_seconds"], "orders_ahead": t["orders_ahead"]}
    return {"reply": f"Order #{order.id}: {t['message']}", "tracking": t,
            "order": {"id": order.id, "status": order.status, "total_amount": order.total_amount,
                      "tracking_code": order.tracking_code, "eta_minutes": order.eta_minutes}}


def _set_order_type(ctx, parsed) -> dict:
    meta = ctx["state"].setdefault("order_meta", {"order_type": "takeaway", "table_number": None, "notes": None})
    with ctx["tracer"].step("order", "set_order_type", {"order_type": parsed["order_type"], "table": parsed.get("table_number")}) as s:
        meta["order_type"] = parsed["order_type"]
        meta["table_number"] = parsed.get("table_number") if parsed["order_type"] == "dine_in" else None
        s["output"] = dict(meta)
    if parsed["order_type"] == "dine_in":
        tail = f"Dine-in at table {meta['table_number']}." if meta["table_number"] else "Dine-in. Tell me your table number (e.g. “table 4”) so we can bring it over."
    else:
        tail = "Takeaway — we'll have it packed for pickup."
    return {"reply": tail + " Say “place my order” when you're ready."}


def _add_note(ctx, parsed) -> dict:
    note = parsed["note"][:200]
    with ctx["tracer"].step("order", "add_note", {"note": note}) as s:
        ctx["state"].setdefault("order_meta", {})["notes"] = note
        s["output"] = {"saved": True}
    return {"reply": f"Noted for the kitchen: “{note}”. This is passed on as written; the kitchen decides what's possible."}


def _reorder(ctx) -> dict:
    state, tr = ctx["state"], ctx["tracer"]
    lines = state.get("last_order_lines") or []
    if not lines:
        return {"reply": "I don't have a previous order from this chat to repeat. Tell me what you'd like."}
    added, problems = [], []
    for line in lines:
        with tr.step("order", "add_to_cart", {"menu_item_id": line["menu_item_id"], "quantity": line["quantity"], "reorder": True}) as s:
            try:
                prospective = [dict(l) for l in state["cart"]]
                _add_to_cart({"cart": prospective}, line["menu_item_id"], line["quantity"])
                priced = price_lines(ctx["db"], [(l["menu_item_id"], l["quantity"]) for l in prospective])
                state["cart"] = prospective
                name = next(l["name"] for l in priced["lines"] if l["menu_item_id"] == line["menu_item_id"])
                added.append(f"{line['quantity']} × {name}")
                s["output"] = {"added": added[-1]}
            except OrderError as exc:
                problems.append(exc.message)
                s["output"] = {"rejected": exc.message}
    state["pending"] = None
    view = cart_view(ctx["db"], state)
    reply = ("Added your previous order. " if added else "") + (" ".join(problems) + " " if problems else "")
    return {"reply": (reply + cart_text(view) + " Say “place my order” to confirm.").strip()}


def _give_feedback(ctx, parsed) -> dict:
    db, state = ctx["db"], ctx["state"]
    order = db.get(Order, state["last_order_id"]) if state.get("last_order_id") else None
    if order is None:
        return {"reply": "I can take feedback once you've placed an order in this chat."}
    with ctx["tracer"].step("feedback", "save_feedback", {"order_id": order.id, "rating": parsed["rating"]}) as s:
        try:
            row = submit_feedback(db, order, parsed["rating"], parsed.get("comment"))
        except OrderError as exc:
            s["output"] = {"rejected": exc.message}
            return {"reply": exc.message}
        s["output"] = {"sentiment": row.sentiment, "topics": row.topics, "flagged_for_follow_up": not row.resolved}
    return {"reply": recovery_message(parsed["rating"])}


def _feedback_summary(ctx) -> dict:
    if ctx["role"] != "owner":
        return {"reply": "Guest feedback summaries are available to restaurant staff only. You can rate your own order by saying, for example, “rate 5 stars, loved it”."}
    from services.ops_service import feedback_summary
    with ctx["tracer"].step("feedback", "summarise_feedback") as s:
        fb = feedback_summary(ctx["db"])
        s["output"] = {"count": fb["count"], "average": fb["average"], "follow_up": fb["needs_follow_up"]}
    if not fb["count"]:
        return {"reply": "No guest feedback has been recorded yet."}
    top = fb["top_complaints"][0] if fb["top_complaints"] else None
    return {"reply": f"{fb['count']} rating(s), average {fb['average']}/5; {fb['needs_follow_up']} need follow-up." +
                     (f" Top complaint: {top['topic']} ({top['count']}×)." if top else ""), "feedback": fb}


def _inventory(ctx, parsed: dict | None = None) -> dict:
    if ctx["role"] != "owner":
        return {"reply": "Inventory details are available to restaurant staff only. I can tell you if a specific dish is available."}
    from agents.inventory_agent import run as inventory_run          # ingredient-level inventory (same data as the Inventory page)
    return inventory_run(ctx, parsed or {})


def _inventory_legacy(ctx) -> dict:                                  # old per-dish counter view, kept for reference
    from services.ops_service import inventory_summary
    with ctx["tracer"].step("inventory", "check_stock_levels") as s:
        inv = inventory_summary(ctx["db"])
        s["output"] = {"low": len(inv["low_stock"]), "sold_out": len(inv["sold_out"]), "tracked": inv["tracked"]}
    if not inv["tracked"]:
        return {"reply": "Stock tracking isn't switched on for any dish yet. Set a stock quantity on a dish (owner panel) and I'll warn you when it runs low.", "inventory": inv}
    parts = [f"{len(inv['sold_out'])} sold out" if inv["sold_out"] else None, f"{len(inv['low_stock'])} running low" if inv["low_stock"] else None]
    names = ", ".join(f"{m['name']} ({m['stock']})" for m in (inv["sold_out"] + inv["low_stock"])[:5])
    return {"reply": f"Tracking stock for {inv['tracked']} dish{'es' if inv['tracked'] != 1 else ''}. " + (" and ".join(p for p in parts if p) + f": {names}." if any(parts) else "Nothing is running low."), "inventory": inv}


def _analytics(ctx, parsed: dict | None = None) -> dict:
    question = (parsed or {}).get("text") or ctx["message"]
    if ctx["role"] != "owner":
        return {"reply": "Business analytics is available to restaurant staff only. I can help with the menu, your order, or kitchen wait times."}
    from services.copilot_service import answer as copilot_answer
    with ctx["tracer"].step("intelligence", "answer_business_question", {"question": question}) as s:
        ans = copilot_answer(ctx["db"], question)
        s["output"] = {"intent": ans["intent"], "period": ans["period"], "basis": ans["basis"]}
    if ans["intent"] != "help":
        return {"reply": ans["answer"], "copilot": ans}
    from services.insights_service import build_insights
    with ctx["tracer"].step("intelligence", "build_insights", {"source": "SQL over orders and unmet_demand"}) as s:
        data = build_insights(ctx["db"])
        s["output"] = {"sufficient_data": data["data_sufficiency"]["sufficient"], "insights": len(data["insights"])}
    lines = [i["text"] for i in data["insights"][:4]] or ["There is not enough data yet for insights."]
    return {"reply": " ".join(lines), "insights": data}


def _show_item(ctx, parsed) -> dict:
    db, state = ctx["db"], ctx["state"]
    item = db.get(MenuItem, parsed["item_ids"][0])
    if not item.available:
        return {"reply": f"{item.name} is currently unavailable."}
    state["last_shown"] = [item.id]
    state["pending"] = {"type": "offer_item", "item_id": item.id, "quantity": 1}
    ing = ", ".join(item.ingredients or [])
    return {"reply": f"{item.name} — {inr(item.price)}, {item.spice_level} spice. {item.description} Ingredients: {ing}. Add it to your cart?",
            "cards": [_card(item, ["You asked about this dish"])]}


# ---------------------------------------------------------------- entry point
# ---------------------------------------------------------------- menu questions (answered from real data)
ALLERGENS = ("peanut", "nut", "gluten", "dairy", "egg", "soy", "shellfish")


def _live_items(db: Session, ids: list[int]) -> list[MenuItem]:
    out = []
    for i in ids:
        m = db.get(MenuItem, i)
        if m is not None and not m.archived:
            out.append(m)
    return out


def _orderable(m: MenuItem) -> bool:
    return bool(m.available) and (m.stock_quantity is None or m.stock_quantity > 0)


def _offer(state: dict, items: list[MenuItem]) -> str:
    state["last_shown"] = [i.id for i in items]
    if len(items) == 1 and _orderable(items[0]):
        state["pending"] = {"type": "offer_item", "item_id": items[0].id, "quantity": 1}
        return " Would you like me to add it to your cart?"
    return ""


def _qa_answer(ctx, kind: str, items: list[MenuItem], parsed: dict, text: str) -> dict:
    db, state = ctx["db"], ctx["state"]
    if kind in {"price", "spice", "ingredients", "diet", "availability", "describe", "compare"} and not items:
        return {"reply": "Which dish do you mean? Tell me its name, or say “show menu”."}
    cards_items = list(items)
    if kind == "price":
        reply = " ".join(f"{i.name} costs {inr(i.price)}." for i in items)
    elif kind == "spice":
        reply = " ".join(f"{i.name} is {i.spice_level} spice." for i in items)
    elif kind in ("ingredients", "describe"):
        reply = " ".join(f"{i.name} ({i.category}, {inr(i.price)}, {i.spice_level} spice): {i.description} Ingredients: {', '.join(i.ingredients or []) or 'not listed'}." for i in items[:2])
    elif kind == "nutrition":
        if not items:
            reply = "I don't have calorie or nutrition values recorded for the menu yet, so I won't guess. I can show a dish's listed ingredients, or find protein-rich dishes by their ingredients."
        else:
            reply = " ".join((f"{i.name}: {i.protein_g} g protein, {i.calories} kcal ({i.nutrition_source or 'recorded'})." if (i.calories is not None or i.protein_g is not None)
                              else f"I don't have nutrition values recorded for {i.name}. Its listed ingredients are {', '.join(i.ingredients or [])}.") for i in items[:2])
    elif kind == "allergy":
        asked = [a for a in ALLERGENS if re.search(rf"\b{a}s?\b", text)]
        if not items:
            reply = "I don't have verified allergen data for the menu, so I can't confirm any dish is safe. I can show a dish's listed ingredients; please tell our staff about any allergy."
        else:
            parts = []
            for i in items[:2]:
                ing = [x.lower() for x in (i.ingredients or [])]
                hit = [a for a in asked if any(a in x for x in ing)]
                parts.append(f"{i.name} lists {', '.join(hit)} among its ingredients." if asked and hit else f"No listed ingredient of {i.name} mentions {', '.join(asked)}." if asked else f"{i.name} lists: {', '.join(ing) or 'no ingredients'}.")
            reply = " ".join(parts) + " Note: I don't have verified allergen data and cross-contact can't be ruled out, so please confirm any allergy with our staff."
    elif kind == "diet":
        asked = "non-vegetarian" if "non-vegetarian" in text else "vegan" if "vegan" in text else "vegetarian"
        lines = []
        for i in items:
            tags = [t.lower() for t in (i.dietary_tags or [])]
            lines.append(f"Yes, {i.name} is tagged {asked}." if asked in tags else f"Yes, {i.name} is vegan, so it is vegetarian too." if asked == "vegetarian" and "vegan" in tags
                         else f"{i.name} is not tagged {asked} (tags: {', '.join(tags) or 'none'}).")
        reply = " ".join(lines)
    elif kind == "availability":
        lines = []
        for i in items:
            if _orderable(i):
                lines.append(f"Yes, {i.name} is available ({inr(i.price)})." + (f" Only {i.stock_quantity} left." if i.stock_quantity is not None and i.stock_quantity <= 5 else ""))
            else:
                alt = recommend_menu_items(db, category=i.category, limit=2, exclude_ids={i.id})
                lines.append(f"Sorry, {i.name} is currently unavailable." + (f" Similar: {', '.join(a.name for a in alt)}." if alt else ""))
        reply = " ".join(lines)
    elif kind == "compare":
        lines = [f"{i.name}: {inr(i.price)}, {i.spice_level} spice, {', '.join(i.dietary_tags or []) or 'no tags'}" for i in items]
        cheaper = min(items, key=lambda i: i.price)
        diff = max(i.price for i in items) - cheaper.price
        reply = "; ".join(lines) + (f". {cheaper.name} is cheaper by {inr(diff)}." if diff else ". They cost the same.") + " I can't say which tastes better, but I can tell you what's in them."
    elif kind == "superlative":
        pr = parsed.get("prefs") or {}
        pool = recommend_menu_items(db, diet=pr.get("diet"), category=pr.get("category"), limit=60)
        if not pool:
            return {"reply": "I couldn't find any available dish for that."}
        pool.sort(key=lambda m: m.price, reverse=parsed.get("which") == "priciest")
        cards_items = pool[:3]
        word = "most expensive" if parsed.get("which") == "priciest" else "cheapest"
        reply = f"The {word}{' ' + pr['diet'] if pr.get('diet') else ''} {pr['category'].lower() if pr.get('category') else 'dishes'}: " + "; ".join(f"{m.name} {inr(m.price)}" for m in cards_items) + "."
    elif kind == "popular":
        pop = get_dish_popularity(db)
        pool = recommend_menu_items(db, limit=60)
        pool.sort(key=lambda m: (-pop.get(m.id, 0), m.id))
        if not any(pop.get(m.id, 0) for m in pool[:3]):
            seen, picks = set(), []
            for m in pool:
                if m.category not in seen:
                    seen.add(m.category); picks.append(m)
            cards_items, lead = picks[:4], "I don't have enough order history to rank dishes yet, so here's a taste of each section"
        else:
            cards_items, lead = [m for m in pool if pop.get(m.id, 0)][:4], "Guest favourites right now"
        reply = f"{lead}: " + "; ".join(f"{m.name} {inr(m.price)}" for m in cards_items) + "."
    else:  # overview
        pool = recommend_menu_items(db, limit=100)
        counts = Counter(m.category for m in pool)
        pop = get_dish_popularity(db)
        pool.sort(key=lambda m: (-pop.get(m.id, 0), m.id))
        cards_items = pool[:4]
        reply = f"We have {len(pool)} dishes available: " + ", ".join(f"{c} ({n})" for c, n in counts.most_common()) + ". Ask for any section, e.g. “show desserts”."
    tail = ""
    if kind in ("price", "spice", "ingredients", "diet", "describe", "nutrition", "allergy", "availability") and items:
        tail = _offer(state, items[:3] if len(items) > 1 else items)
    elif cards_items:
        state["last_shown"] = [m.id for m in cards_items]
    cards = [_card(i, ["Asked about"]) for i in cards_items[:4]] if cards_items else None
    return {"reply": reply + tail, "cards": cards}


def _menu_qa(ctx, parsed: dict) -> dict:
    db, tr = ctx["db"], ctx["tracer"]
    items = _live_items(db, parsed.get("item_ids") or [])
    with tr.step("menu", "answer_menu_question", {"kind": parsed.get("kind"), "dishes": [i.name for i in items]}) as s:
        out = _qa_answer(ctx, parsed.get("kind", "describe"), items, parsed, parsed.get("text", ""))
        s["output"] = {"answered_from": "menu database"}
    return out


def _chitchat(ctx, parsed: dict) -> dict:
    k = parsed.get("kind")
    cart = ctx["state"].get("cart")
    if k == "thanks":
        return {"reply": "You're welcome! Anything else I can get you?"}
    if k == "bye":
        return {"reply": "Goodbye! Come back soon." + (" Your cart stays saved in this chat." if cart else "")}
    if k == "greet":
        return {"reply": "Hello! Welcome to TasteFlow Bistro. " + CAPABILITIES}
    if k == "identity":
        return {"reply": "I'm TasteFlow's AI host: a computer program, not a person. " + CAPABILITIES}
    if k == "howareyou":
        return {"reply": "I'm doing well, thanks for asking! What can I get you?"}
    if k == "free" and parsed.get("reply"):
        return {"reply": parsed["reply"]}
    return {"reply": CAPABILITIES}


def _unknown(ctx, parsed: dict | None = None) -> dict:
    state, role = ctx["state"], ctx["role"]
    if role == "owner":
        ex = "“revenue this week vs last week”, “set paneer tikka price to 299”, “show alerts”"
    elif state.get("cart"):
        ex = "“show my cart”, “place my order”, “what's in the paneer tikka?”"
    elif state.get("last_order_id"):
        ex = "“how long will my order take?”, “order the same again”, “rate 5 stars”"
    else:
        ex = "“vegetarian under ₹300”, “price of cold coffee?”, “add 2 pizza and place my order”"
    with ctx["tracer"].step("supervisor", "unrecognised_message", {"note": "no rule or dish matched"}) as s:
        s["output"] = {"asked_to_rephrase": True}
    return {"reply": "Sorry, I couldn't tell what you meant. I can help with the menu, your order and the kitchen. Try something like " + ex + "."}


def _clarify(ctx, parsed: dict) -> dict:
    return {"reply": parsed.get("question") or "Could you tell me a bit more?"}


# ---------------------------------------------------------------- owner assistant: menu changes (with confirmation) and tools
def _owner_gate(ctx) -> dict | None:
    if ctx["role"] == "owner":
        return None
    return {"reply": "That's an owner-only action. Staff can sign in from the “Staff login” link to manage the menu and see business controls."}


def _owner_prepare(ctx, parsed: dict, kind: str, agent: str) -> dict:
    gate = _owner_gate(ctx)
    if gate:
        return gate
    db, state, tr = ctx["db"], ctx["state"], ctx["tracer"]
    ids = parsed.get("item_ids") or []
    if parsed.get("ambiguous") or (not ids and parsed.get("ambiguous_ids")):
        names = [db.get(MenuItem, i).name for i in (parsed.get("ambiguous_ids") or ids) if db.get(MenuItem, i)]
        return {"reply": f"Which dish do you mean: {', '.join(names)}? Please use the full dish name."}
    item = db.get(MenuItem, ids[0]) if ids else None
    if item is None:
        return {"reply": "Which dish do you mean? Please give its name."}
    params = {k: parsed[k] for k in ("price", "delta_pct", "delta_abs", "available", "stock", "delta") if parsed.get(k) is not None or k in ("available", "delta") and k in parsed}
    with tr.step(agent, "prepare_menu_change", {"kind": kind, "dish": item.name, **params}) as s:
        action, summary = menu_actions.prepare(item, kind, **params)
        s["output"] = {"ready_to_confirm": action is not None, "summary": summary}
    if action is None:
        return {"reply": summary}
    state["pending"] = {"type": "owner_confirm", "action": action, "summary": summary}
    return {"reply": summary + " Shall I apply it? (yes / no)"}


def _owner_query(ctx, parsed: dict) -> dict:
    gate = _owner_gate(ctx)
    if gate:
        return gate
    from services import command_service as cs
    db, kind = ctx["db"], parsed["kind"]
    with ctx["tracer"].step("intelligence", f"owner_{kind}", {"kind": kind}) as s:
        if kind == "alerts":
            data = cs.alerts(db)
            reply = "All clear: nothing needs attention right now." if not data else "Needs attention: " + " ".join(f"{n+1}) {a['title']}: {a['detail']}" for n, a in enumerate(data[:5]))
        elif kind == "briefing":
            data = cs.briefing(db); reply = data["speech"]
        elif kind == "forecast":
            data = cs.forecast(db)
            if not data.get("hours"):
                reply = data.get("reason", "No forecast available yet.")
            else:
                nxt = [h for h in data["hours"][:6] if h["expected_orders"] > 0]
                reply = ("" if data["available"] else "Low-data estimate (indicative only): ") + f"Peak around {data['peak']['label']} with ~{data['peak']['expected_orders']} orders (plan {data['peak']['recommended_stations']} station(s)). " + \
                        "Next hours: " + (", ".join(f"{h['label']} ~{h['expected_orders']} orders / {h['recommended_stations']} station(s)" for h in nxt) or "quiet")
        elif kind == "simulate":
            data = cs.simulate_rush(db, parsed.get("orders") or 30, parsed.get("minutes") or 10, parsed.get("stations"))
            reply = data["verdict"] + f" Average wait {data['avg_wait_min']} min, 90% finished within {data['p90_total_min']} min, longest wait {data['max_wait_min']} min. (A scenario, not a prediction.)"
        elif kind == "combos":
            data = cs.combos(db)
            reply = f"Needs 30+ orders (have {data['orders']})." if not data["sufficient"] else "Frequently bought together: " + "; ".join(f"{c['if_name']} → {c['then_name']} ({c['confidence_pct']}%)" for c in data["combos"][:3])
        elif kind == "menu_engineering":
            data = cs.menu_engineering(db)
            dogs = [i["name"] for i in data["items"] if i["quadrant"] == "dog"][:5]
            puz = [i["name"] for i in data["items"] if i["quadrant"] == "puzzle"][:5]
            reply = "Not enough sales yet for a reliable analysis." if not data["sufficient"] else f"Consider reworking or removing: {', '.join(dogs) or 'none'}. Worth promoting: {', '.join(puz) or 'none'}. (Based on {data['basis']}.)"
        else:
            data = cs.floor(db)
            c = data["counts"]; serve = [f"T{t['table']}" for t in data["tables"] if t["state"] == "serve"]
            reply = f"{c.get('free', 0)} tables free, {c.get('ordered', 0)} ordered, {c.get('cooking', 0)} cooking, {c.get('dining', 0)} dining." + (f" Serve now: {', '.join(serve)}." if serve else "")
        s["output"] = {"kind": kind}
    return {"reply": reply, "owner_data": {kind: data}}


# Intents the Inventory Agent may take over for the owner when the wording is about stock.
_INV_REROUTE = {"unknown", "recommend", "analytics", "show_item", "menu_qa", "owner_query", "general", "yes_no_context",
                "feedback_summary", "kitchen_status", "clarify", "chitchat", "inventory", "add_item"}


def _route_inventory(intents: list, normalized: str, menu: list[dict]) -> list:
    from agents.inventory_agent import classify
    from agents.understanding import build_context, resolve_dishes
    ctx, vocab, out = None, None, []
    for p in intents:
        if p["intent"] not in _INV_REROUTE or (p["intent"] == "inventory" and p.get("kind")):
            out.append(p)
            continue
        text = p.get("text") or normalized
        if ctx is None:
            ctx, vocab = build_context(menu), _vocab(menu)
        ids = resolve_dishes(text, ctx)["ids"]
        named = any(ctx.by_id[i]["name"].lower() in text for i in ids)      # only a full dish name counts as "a dish was named"
        found = classify(text, vocab, has_dish=named)
        if found and p["intent"] == "add_item" and found["kind"] not in ("shopping", "ingredient"):
            found = None                                                   # an order for food stays an order; only "what should we order/buy?" or "do we have enough X?" moves
        if found:
            out.append({"intent": "inventory", "kind": found["kind"], "text": text, "item_ids": ids[:1], "servings": found.get("servings")})
        else:
            out.append(p)
    return out


def _dispatch(ctx, parsed: dict) -> dict:
    db, state = ctx["db"], ctx["state"]
    intent = parsed["intent"]
    handlers = {
        "recommend": lambda: _recommend(ctx, parsed), "show_item": lambda: _show_item(ctx, parsed),
        "add_item": lambda: _order_add(ctx, parsed), "remove_item": lambda: _order_remove(ctx, parsed),
        "set_quantity": lambda: _order_set_qty(ctx, parsed),
        "show_cart": lambda: {"reply": cart_text(cart_view(db, state))},
        "clear_cart": lambda: (state.update(cart=[], pending=None) or {"reply": "I've emptied your cart."}),
        "checkout": lambda: _checkout(ctx), "provide_name": lambda: _provide_name(ctx, parsed),
        "confirm_yes": lambda: _confirm_yes(ctx, parsed), "decline": lambda: _decline(ctx),
        "modify_order": lambda: (state.update(pending=None) or {"reply": "Of course — nothing has been placed. " + cart_text(cart_view(db, state)) + " Tell me what to add, remove or change."}),
        "cancel_order": lambda: _cancel_order(ctx), "order_status": lambda: _order_status(ctx),
        "set_order_type": lambda: _set_order_type(ctx, parsed), "add_note": lambda: _add_note(ctx, parsed),
        "reorder": lambda: _reorder(ctx), "give_feedback": lambda: _give_feedback(ctx, parsed),
        "feedback_summary": lambda: _feedback_summary(ctx), "inventory": lambda: _inventory(ctx, parsed),
        "kitchen_status": lambda: _kitchen_status(ctx), "analytics": lambda: _analytics(ctx, parsed),
        "menu_qa": lambda: _menu_qa(ctx, parsed), "chitchat": lambda: _chitchat(ctx, parsed), "clarify": lambda: _clarify(ctx, parsed),
        "owner_price": lambda: _owner_prepare(ctx, parsed, "price", "menu"), "owner_archive": lambda: _owner_prepare(ctx, parsed, "archive", "menu"),
        "owner_availability": lambda: _owner_prepare(ctx, parsed, "availability", "inventory"), "owner_stock": lambda: _owner_prepare(ctx, parsed, "stock", "inventory"),
        "owner_query": lambda: _owner_query(ctx, parsed),
        "reset_prefs": lambda: (state.update(prefs={}, last_shown=[], pending=None) or {"reply": "Done — I've cleared your preferences. What are you in the mood for?"}),
        "greet": lambda: {"reply": "Welcome to TasteFlow Bistro! " + CAPABILITIES},
        "help": lambda: {"reply": CAPABILITIES},
        "empty": lambda: {"reply": "I didn't catch that. " + CAPABILITIES},
        "yes_no_context": lambda: {"reply": "Sure! " + CAPABILITIES},
    }
    return handlers.get(intent, lambda: _unknown(ctx, parsed))()


def handle_message(db: Session, session_id: str | None, message: str, role: str = "customer") -> dict:
    session_id = normalize_session_id(session_id)
    tracer = Tracer(session_id, message)
    row, state = load_session(db, session_id)
    ctx = {"db": db, "state": state, "tracer": tracer, "session_id": session_id, "role": role, "message": message}
    extra: dict = {}
    intent, engine = None, "rules"
    try:
        menu = _menu_snapshot(db)
        with tracer.step("supervisor", "understand_message", {"message": message, "smart_mode": llm_planner.enabled()}) as s:
            plan, engine, note = make_plan(message, state, menu, role)
            intents = plan.intents
            if role == "owner":
                intents = plan.intents = _route_inventory(intents, plan.normalized, menu)
            intent = intents[0]["intent"]
            s["output"] = {"engine": engine, "intents": [i["intent"] for i in intents], "normalized": plan.normalized if engine == "rules" else None,
                           "route": ROUTES.get(intent, "supervisor"), "pending": (state.get("pending") or {}).get("type"), "llm": note}
        state["turns"] += 1
        ctx["multi"] = len(intents) > 1
        replies: list[str] = []
        for parsed in intents:
            if (state.get("pending") or {}).get("type") == "offer_item" and parsed["intent"] not in ("confirm_yes", "decline", "add_item", "menu_qa", "recommend", "show_item", "yes_no_context"):
                state["pending"] = None          # an unanswered "add it?" must not hijack an unrelated request
            outcome = _dispatch(ctx, parsed)
            replies.append(outcome["reply"])
            for k in ("cards", "order", "kitchen", "tracking", "copilot", "menu_changed", "owner_data"):
                if outcome.get(k):
                    extra[k] = outcome[k]
            if (state.get("pending") or {}).get("type") in ("ask_name", "confirm_order", "owner_confirm", "choose_item", "confirm_cancel"):
                break
        if intents[-1]["intent"] != "add_item" and (state.get("pending") or {}).get("type") == "choose_item":
            state["pending"] = None  # a stale "which one?" must not hijack later messages
        reply = " ".join(replies)
        view = cart_view(db, state)
        save_session(db, row, state)
        trace = tracer.finish(db, intent, reply)
        db.commit()
    except Exception:  # noqa: BLE001
        log.exception("agent run failed")
        db.rollback()
        reply = "Sorry — something went wrong on our side. Nothing was changed; please try again."
        trace = tracer.finish(db, intent, reply, status="error")
        db.commit()
        view = {"lines": [], "total_items": 0, "total_amount": 0}
        extra = {}

    return {
        "session_id": session_id,
        "reply": reply,
        "intent": intent,
        "engine": engine,
        "agents_used": [{"id": a, "label": AGENT_LABELS[a]} for a in tracer.agents_used],
        "cards": extra.get("cards"),
        "cart": view,
        "pending": state.get("pending"),
        "order": extra.get("order"),
        "kitchen": extra.get("kitchen"),
        "tracking": extra.get("tracking"),
        "copilot": extra.get("copilot"),
        "owner_data": extra.get("owner_data"),
        "menu_changed": extra.get("menu_changed"),
        "order_meta": state.get("order_meta"),
        "prefs": state.get("prefs", {}),
        "trace": trace,
    }