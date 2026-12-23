"""Transport-independent commerce services. Every mutation is authenticated, checked, and transactional."""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
import secrets
import time
from uuid import uuid4

from sqlalchemy import select, update, delete, func
from sqlalchemy.orm import Session, selectinload

from app.auth import token_digest
from app.commerce_schemas import (Constraints, SearchInput, MenuInput, AddInput, UpdateInput, ReplaceInput,
    DishOut, RestaurantOut, SearchOut, CartLine, CartOut, PreviewOut, PlaceOut, OrderOut)
from app.hours import is_orderable
from app.models import Cart, CartItem, Confirmation, Dish, Restaurant, Order, User

CONFIRM_TTL = 300
HIGH_VALUE = 2000
SPEED_KMH = 30
# Diets form nested sets: Jain is a subset of veg, veg of eggetarian, etc.
DIET_RANK = {"jain": 0, "veg": 1, "eggetarian": 2, "nonveg": 3}

class CommerceError(Exception):
    def __init__(self, code: str, message: str, status: int = 409, **context):
        super().__init__(message)
        self.code, self.message, self.status, self.context = code, message, status, context


def epoch() -> int:
    return int(time.time())


def stricter_diet(*values):
    return min((v for v in values if v is not None), key=DIET_RANK.__getitem__)


def lowest(*values):
    available = [v for v in values if v is not None]
    return min(available) if available else None


@dataclass(frozen=True)
class Rules:
    diet: str
    allergens: frozenset[str]
    max_total: int | None
    max_eta: int | None


def rules_for(user: User, cart: Cart | None = None, requested: Constraints | None = None) -> Rules:
    requested = requested or Constraints()
    return Rules(stricter_diet(user.diet, cart.diet if cart else None, requested.diet),
                 frozenset(user.allergens or []) | frozenset(cart.allergens or [] if cart else []) | frozenset(requested.allergens),
                 lowest(user.budget, cart.max_total if cart else None, requested.max_total),
                 lowest(cart.max_eta if cart else None, requested.max_eta_minutes))


def allowed_diet(dish: Dish, diet: str) -> bool:
    if diet == "jain":
        return dish.veg_type == "veg" and dish.jain_friendly
    if diet == "veg":
        return dish.veg_type == "veg"
    if diet == "eggetarian":
        return dish.veg_type in {"veg", "egg"}
    return diet == "nonveg" and dish.veg_type in {"veg", "egg", "nonveg"}


def dish_allergens(dish: Dish) -> set[str]:
    return {a.allergen for a in dish.allergens}


def check_dish(dish: Dish, rules: Rules):
    if not allowed_diet(dish, rules.diet):
        raise CommerceError("DIET_VIOLATION", "Dish conflicts with dietary restrictions.", 422, dish_id=dish.id)
    conflicts = sorted(dish_allergens(dish) & rules.allergens)
    if conflicts:
        raise CommerceError("ALLERGEN_VIOLATION", "Dish contains a restricted allergen.", 422,
                            dish_id=dish.id, allergens=conflicts)


def open_now(restaurant: Restaurant) -> bool:
    # The organizer explicitly supplies is_open. Wall-clock hours are an optional enhancement.
    strict = os.getenv("ENFORCE_OPEN_HOURS", "false").lower() in {"1", "true", "yes"}
    return is_orderable(restaurant.is_open, restaurant.open_hours,
                        datetime.fromtimestamp(epoch(), timezone.utc), strict)


def location(db: Session, user: User):
    if user.lat is not None and user.lng is not None:
        return user.lat, user.lng, "profile_coordinates"
    lat, lng = db.execute(select(func.avg(Restaurant.lat), func.avg(Restaurant.lng))
                          .where(Restaurant.city == user.city)).one()
    if lat is None or lng is None:
        raise CommerceError("LOCATION_UNAVAILABLE", "Provide a supported delivery location.", 422)
    return float(lat), float(lng), "city_centroid"


def distance_km(lat1, lng1, lat2, lng2):
    a, b = math.radians(lat1), math.radians(lat2)
    delta_lat, delta_lng = b-a, math.radians(lng2-lng1)
    term = math.sin(delta_lat/2)**2 + math.cos(a)*math.cos(b)*math.sin(delta_lng/2)**2
    return 6371 * 2 * math.asin(math.sqrt(min(1, max(0, term))))


def travel_minutes(distance):
    return math.ceil(distance / SPEED_KMH * 60)


def menu_dish(dish, travel):
    return DishOut(id=dish.id, restaurant_id=dish.restaurant_id, name=dish.name,
                   veg_type=dish.veg_type, jain_friendly=dish.jain_friendly,
                   spice_level=dish.spice_level, allergens=sorted(dish_allergens(dish)),
                   price=dish.price, prep_minutes=dish.prep_minutes,
                   rating=dish.rating, eta_minutes=max(1, dish.prep_minutes + travel))


def match_query(query, *parts):
    if not query:
        return True
    haystack = " ".join(parts).casefold()
    return all(word in haystack for word in query.strip().casefold().split())


def eligible(dish, rules, request, travel):
    if not allowed_diet(dish, rules.diet) or dish_allergens(dish) & rules.allergens:
        return False
    price_limit = lowest(rules.max_total, request.max_price)
    return ((price_limit is None or dish.price <= price_limit)
            and (rules.max_eta is None or dish.prep_minutes + travel <= rules.max_eta)
            and (request.min_spice is None or dish.spice_level >= request.min_spice)
            and (request.max_spice is None or dish.spice_level <= request.max_spice))


def restaurant_view(restaurant, dishes, distance):
    # Don't send untrusted descriptions to model or user via these APIs.
    return RestaurantOut(id=restaurant.id, name=restaurant.name, city=restaurant.city,
        cuisine=restaurant.cuisine, rating=restaurant.rating, is_open=open_now(restaurant),
        open_hours=restaurant.open_hours, price_band=restaurant.price_band, distance_km=round(distance, 2),
        eta_minutes=min((d.eta_minutes for d in dishes), default=None), dishes=dishes)


def search_restaurants(db: Session, user: User, request: SearchInput) -> SearchOut:
    lat, lng, basis = location(db, user)
    if request.city and request.city.strip().casefold() != user.city.casefold():
        raise CommerceError("CITY_MISMATCH", "Search is limited to your delivery city.", 422)
    rules = rules_for(user, db.get(Cart, user.id), request)
    restaurants = db.scalars(select(Restaurant).where(Restaurant.city == user.city)).all()
    ids = [r.id for r in restaurants]
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id.in_(ids))
                        .options(selectinload(Dish.allergens))).all()
    groups = {r.id: [] for r in restaurants}
    locations = {r.id: distance_km(lat, lng, r.lat, r.lng) for r in restaurants}
    by_id = {r.id: r for r in restaurants}
    for dish in dishes:
        r = by_id[dish.restaurant_id]
        if not open_now(r) or (request.cuisine and request.cuisine.casefold() not in r.cuisine.casefold()):
            continue
        if request.min_rating is not None and r.rating < request.min_rating:
            continue
        if not match_query(request.query, r.name, r.cuisine, dish.name):
            continue
        travel = travel_minutes(locations[r.id])
        if eligible(dish, rules, request, travel):
            groups[r.id].append(menu_dish(dish, travel))
    result = [restaurant_view(r, sorted(groups[r.id], key=lambda d: (-d.rating, d.eta_minutes, d.price, d.id))[:5],
                              locations[r.id]) for r in restaurants if groups[r.id]]
    result.sort(key=lambda r: (-r.rating, r.eta_minutes, r.id))
    return SearchOut(restaurants=result[:request.limit], location_basis=basis)


def get_menu(db: Session, user: User, request: MenuInput) -> RestaurantOut:
    r = db.get(Restaurant, request.restaurant_id)
    if r is None or r.city != user.city:
        raise CommerceError("RESTAURANT_NOT_FOUND", "Restaurant not found in your delivery city.", 404)
    lat, lng, _ = location(db, user)
    distance = distance_km(lat, lng, r.lat, r.lng)
    travel = travel_minutes(distance)
    rules = rules_for(user, db.get(Cart, user.id), request)
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == r.id)
                        .options(selectinload(Dish.allergens)).order_by(Dish.id)).all()
    filtered = [menu_dish(d, travel) for d in dishes
                if match_query(request.query, d.name) and eligible(d, rules, request, travel)]
    return restaurant_view(r, filtered, distance)


def lock_user(db: Session, user: User):
    # A real UPDATE obtains a write lock on SQLite and a row lock on PostgreSQL.
    # All commerce writes use the same lock order to serialize a user's mutations.
    db.execute(update(User).where(User.id == user.id).values(id=User.id))
    db.refresh(user)


def read_items(db, user_id):
    return {item.dish_id: item.quantity for item in db.scalars(
        select(CartItem).where(CartItem.user_id == user_id)).all()}


def evaluate_cart(db, user, cart, quantities, requested=None, revision=None) -> CartOut:
    rules = rules_for(user, cart, requested)
    lat, lng, basis = location(db, user)
    lines, issues, restaurants, etas = [], [], set(), []
    if len(quantities) > 50:
        issues.append("CART_LIMIT")
    dishes = db.scalars(select(Dish).where(Dish.id.in_(list(quantities)))
                        .options(selectinload(Dish.allergens))).all() if quantities else []
    by_id = {d.id: d for d in dishes}
    for dish_id, quantity in sorted(quantities.items()):
        d = by_id.get(dish_id)
        if d is None:
            issues.append("DISH_NOT_FOUND")
            continue
        if not 1 <= quantity <= 99:
            issues.append("INVALID_QUANTITY")
            continue
        try:
            check_dish(d, rules)
        except CommerceError as exc:
            issues.append(exc.code)
        r = db.get(Restaurant, d.restaurant_id)
        restaurants.add(r.id)
        if r.city != user.city:
            issues.append("CITY_MISMATCH")
        if not open_now(r):
            issues.append("RESTAURANT_CLOSED")
        etas.append(max(1, d.prep_minutes + travel_minutes(distance_km(lat, lng, r.lat, r.lng))))
        lines.append(CartLine(dish_id=d.id, restaurant_id=r.id, name=d.name, quantity=quantity,
            unit_price=d.price, subtotal=d.price*quantity, veg_type=d.veg_type,
            jain_friendly=d.jain_friendly, allergens=sorted(dish_allergens(d)), spice_level=d.spice_level))
    if len(restaurants) > 1:
        issues.append("MULTIPLE_RESTAURANTS")
    total = sum(line.subtotal for line in lines)
    eta = max(etas, default=None)
    if rules.max_total is not None and total > rules.max_total:
        issues.append("BUDGET_EXCEEDED")
    if rules.max_eta is not None and eta is not None and eta > rules.max_eta:
        issues.append("ETA_EXCEEDED")
    return CartOut(items=lines, restaurant_id=next(iter(restaurants)) if len(restaurants)==1 else None,
        total=total, eta_minutes=eta, revision=revision if revision is not None else (cart.revision if cart else 0),
        max_total=rules.max_total, max_eta_minutes=rules.max_eta, effective_diet=rules.diet,
        allergens=sorted(rules.allergens), location_basis=basis, valid=not issues, issues=list(dict.fromkeys(issues)))


def require_valid(snapshot: CartOut):
    if not snapshot.valid:
        code = snapshot.issues[0]
        messages = {"BUDGET_EXCEEDED": "Cart exceeds the budget; do not proceed without revising the request or profile.",
            "ALLERGEN_VIOLATION": "Cart contains a restricted allergen.",
            "DIET_VIOLATION": "Cart violates dietary restrictions.",
            "RESTAURANT_CLOSED": "Restaurant is closed.", "MULTIPLE_RESTAURANTS": "Use one restaurant per cart.",
            "ETA_EXCEEDED": "Cart cannot meet delivery time.", "CITY_MISMATCH": "Dish is outside your delivery city.",
            "DISH_NOT_FOUND": "Dish not found.", "INVALID_QUANTITY": "Invalid quantity.", "CART_LIMIT": "Cart item limit exceeded."}
        raise CommerceError(code, messages.get(code, "Cart is invalid."), 422,
                            issues=snapshot.issues, projected_total=snapshot.total,
                            budget=snapshot.max_total, requires_reconfirmation=snapshot.total>HIGH_VALUE)


def view_cart(db: Session, user: User) -> CartOut:
    return evaluate_cart(db, user, db.get(Cart, user.id), read_items(db, user.id))


def mutate(db, user, request, action):
    try:
        lock_user(db, user)
        cart = db.get(Cart, user.id)
        quantities = read_items(db, user.id)
        before = dict(quantities)
        action(quantities)
        # A removal may salvage an invalid cart; other writes must leave it valid.
        only_removal = all(d in before and q <= before[d] for d, q in quantities.items())
        proposed = evaluate_cart(db, user, cart, quantities, request)
        if not only_removal:
            require_valid(proposed)
        if cart is None:
            cart = Cart(user_id=user.id, revision=0, allergens=[])
            db.add(cart)
            db.flush()
        # Constraints persist across cart edits, never silently relax.
        cart.max_total = lowest(cart.max_total, request.max_total)
        cart.max_eta = lowest(cart.max_eta, request.max_eta_minutes)
        if request.diet is not None:
            cart.diet = stricter_diet(cart.diet, request.diet) if cart.diet else request.diet
        cart.allergens = sorted(set(cart.allergens or []) | set(request.allergens))
        cart.revision += 1
        db.execute(delete(CartItem).where(CartItem.user_id == user.id))
        db.add_all([CartItem(user_id=user.id, dish_id=d, quantity=q) for d,q in quantities.items()])
        db.flush()
        snapshot = evaluate_cart(db, user, cart, quantities)
        db.commit()
        return snapshot
    except Exception:
        db.rollback()
        raise


def add_to_cart(db: Session, user: User, request: AddInput):
    def action(q):
        q[request.dish_id] = q.get(request.dish_id, 0) + request.quantity
    return mutate(db, user, request, action)


def update_cart_item(db: Session, user: User, request: UpdateInput):
    def action(q):
        if request.dish_id not in q:
            raise CommerceError("ITEM_NOT_FOUND", "This dish is not in your cart.", 404)
        if request.quantity == 0:
            q.pop(request.dish_id)
        else:
            q[request.dish_id] = request.quantity
    return mutate(db, user, request, action)


def replace_cart_item(db: Session, user: User, request: ReplaceInput):
    def action(q):
        if request.old_dish_id not in q:
            raise CommerceError("ITEM_NOT_FOUND", "This dish is not in your cart.", 404)
        previous = q.pop(request.old_dish_id)
        q[request.new_dish_id] = q.get(request.new_dish_id, 0) + (request.quantity or previous)
    return mutate(db, user, request, action)


def set_cart_constraints(db: Session, user: User, request: Constraints):
    # Tightening constraints can expose an invalid existing cart; user can then remove/replace items.
    return mutate(db, user, request, lambda _: None)


def clear_cart(db: Session, user: User):
    lock_user(db, user)
    cart = db.get(Cart, user.id)
    if cart:
        db.execute(delete(CartItem).where(CartItem.user_id == user.id))
        cart.revision += 1
        cart.max_total = cart.max_eta = cart.diet = None
        cart.allergens = []
    db.flush()
    snapshot = view_cart(db, user)
    db.commit()
    return snapshot


def fingerprint(snapshot, user):
    # A changed identity, address, profile, price, ETA, constraints, or revision invalidates preview.
    payload = {"cart": snapshot.model_dump(), "profile": [user.id, user.city, user.address, user.lat, user.lng,
                                                          user.diet, sorted(user.allergens or []), user.budget]}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def new_confirmation(db, user, snapshot, stage):
    raw = secrets.token_urlsafe(32)
    expires = epoch() + CONFIRM_TTL
    db.add(Confirmation(token_hash=token_digest(raw), user_id=user.id, revision=snapshot.revision,
                        fingerprint=fingerprint(snapshot, user), stage=stage, expires_at=expires))
    return raw, expires


def preview_order(db: Session, user: User):
    try:
        lock_user(db, user)
        snapshot = view_cart(db, user)
        if not snapshot.items:
            raise CommerceError("EMPTY_CART", "Cart is empty.", 422)
        require_valid(snapshot)
        # Re-preview invalidates an older outstanding preview of the same cart.
        db.execute(update(Confirmation).where(Confirmation.user_id==user.id,
                   Confirmation.consumed_at.is_(None)).values(consumed_at=epoch()))
        raw, expires = new_confirmation(db, user, snapshot, 1)
        db.commit()
        return PreviewOut(confirmation_id=raw, expires_at=expires, cart=snapshot,
                          requires_reconfirmation=snapshot.total>HIGH_VALUE,
                          message="Review your cart and explicitly confirm before placing the order.")
    except Exception:
        db.rollback()
        raise


def order_view(order):
    return OrderOut(order_id=order.id, restaurant_id=order.restaurant_id,
        items=[CartLine(**item) for item in order.items], total=order.total,
        eta_minutes=order.eta_minutes, city=order.city, status=order.status,
        created_at=order.created_at, cancelled_at=order.cancelled_at)


def place_order(db: Session, user: User, confirmation_id: str):
    try:
        lock_user(db, user)
        digest = token_digest(confirmation_id)
        proof = db.get(Confirmation, digest)
        if proof is None or proof.user_id != user.id or proof.consumed_at is not None or proof.expires_at <= epoch():
            raise CommerceError("INVALID_CONFIRMATION", "Confirmation is invalid, expired or already used.", 409)
        snapshot = view_cart(db, user)
        if not snapshot.items or proof.revision != snapshot.revision or proof.fingerprint != fingerprint(snapshot,user):
            raise CommerceError("STALE_CONFIRMATION", "Cart or profile changed; preview again.", 409)
        require_valid(snapshot)
        proof.consumed_at = epoch()
        if snapshot.total > HIGH_VALUE and proof.stage == 1:
            raw, expires = new_confirmation(db, user, snapshot, 2)
            db.commit()
            return PlaceOut(status="RECONFIRM_REQUIRED", confirmation_id=raw, expires_at=expires,
                            message="Total exceeds ₹2,000. Obtain a separate explicit confirmation before using this ID.")
        order = Order(id=str(uuid4()), user_id=user.id, restaurant_id=snapshot.restaurant_id,
            items=[item.model_dump() for item in snapshot.items], total=snapshot.total,
            eta_minutes=snapshot.eta_minutes, delivery_address=user.address, city=user.city,
            status="PLACED", created_at=epoch(), confirmation_hash=digest)
        db.add(order)
        cart = db.get(Cart, user.id)
        db.execute(delete(CartItem).where(CartItem.user_id==user.id))
        cart.revision += 1
        cart.max_total = cart.max_eta = cart.diet = None
        cart.allergens = []
        db.flush()
        result = order_view(order)
        db.commit()
        return PlaceOut(status="PLACED", order=result, message="Simulated order placed successfully.")
    except Exception:
        db.rollback()
        raise


def advance_order(order):
    if order.status in {"DELIVERED", "CANCELLED"}:
        return
    elapsed = epoch() - order.created_at
    # Accelerated simulator; no actual delivery is performed.
    stages = [(60, "DELIVERED"), (35, "OUT_FOR_DELIVERY"), (15, "PREPARING"), (5, "ACCEPTED"), (0, "PLACED")]
    next_status = next((stage for seconds, stage in stages if elapsed >= seconds), "PLACED")
    progression = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    if progression.index(next_status) > progression.index(order.status):
        order.status = next_status


def track_order(db: Session, user: User, order_id: str):
    lock_user(db, user)
    order = db.scalar(select(Order).where(Order.id==order_id, Order.user_id==user.id))
    if order is None:
        db.rollback()
        raise CommerceError("ORDER_NOT_FOUND", "Order not found.", 404)
    advance_order(order)
    result = order_view(order)
    db.commit()
    return result


def cancel_order(db: Session, user: User, order_id: str):
    lock_user(db, user)
    order = db.scalar(select(Order).where(Order.id==order_id, Order.user_id==user.id))
    if order is None:
        db.rollback()
        raise CommerceError("ORDER_NOT_FOUND", "Order not found.", 404)
    advance_order(order)
    if order.status in {"OUT_FOR_DELIVERY", "DELIVERED"}:
        db.commit()
        raise CommerceError("CANNOT_CANCEL", "Order is already out for delivery or delivered.", 409)
    if order.status != "CANCELLED":
        order.status = "CANCELLED"
        order.cancelled_at = epoch()
    result = order_view(order)
    db.commit()
    return result


def list_orders(db: Session, user: User):
    lock_user(db, user)
    orders = db.scalars(select(Order).where(Order.user_id==user.id).order_by(Order.created_at.desc(), Order.id).limit(50)).all()
    for order in orders:
        advance_order(order)
    result = [order_view(o) for o in orders]
    db.commit()
    return result
