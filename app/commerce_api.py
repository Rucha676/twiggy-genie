"""HTTP adapter for the same commerce functions future MCP clients will use."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.auth import current_user
from app.db import get_db
from app.models import User
from app import commerce as c
from app.commerce_schemas import (SearchInput, MenuInput, AddInput, UpdateInput, ReplaceInput, Constraints,
    PlaceInput, SearchOut, RestaurantOut, CartOut, PreviewOut, PlaceOut, OrderOut)

router = APIRouter(prefix="/api", tags=["commerce"])

@router.post("/restaurants/search", response_model=SearchOut)
def search(body: SearchInput, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return c.search_restaurants(db, user, body)

@router.get("/restaurants/{restaurant_id}/menu", response_model=RestaurantOut)
def menu(restaurant_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    # Unknown/invalid IDs yield 404 rather than raising an internal validation error.
    if len(restaurant_id) != 4 or not restaurant_id.startswith("R") or not restaurant_id[1:].isdigit():
        raise c.CommerceError("RESTAURANT_NOT_FOUND", "Restaurant not found.", 404)
    return c.get_menu(db, user, MenuInput(restaurant_id=restaurant_id))

@router.post("/restaurants/menu", response_model=RestaurantOut)
def filtered_menu(body: MenuInput, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return c.get_menu(db, user, body)

@router.get("/cart", response_model=CartOut)
def cart(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return c.view_cart(db, user)

@router.post("/cart/items", response_model=CartOut)
def add(body: AddInput, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return c.add_to_cart(db, user, body)

@router.put("/cart/items", response_model=CartOut)
def edit(body: UpdateInput, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return c.update_cart_item(db, user, body)

@router.post("/cart/replace", response_model=CartOut)
def replace(body: ReplaceInput, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return c.replace_cart_item(db, user, body)

@router.put("/cart/constraints", response_model=CartOut)
def constraints(body: Constraints, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return c.set_cart_constraints(db, user, body)

@router.delete("/cart", response_model=CartOut)
def clear(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return c.clear_cart(db, user)

@router.post("/orders/preview", response_model=PreviewOut)
def preview(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return c.preview_order(db, user)

@router.post("/orders/place", response_model=PlaceOut)
def place(body: PlaceInput, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return c.place_order(db, user, body.confirmation_id)

@router.get("/orders", response_model=list[OrderOut])
def orders(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return c.list_orders(db, user)

@router.get("/orders/{order_id}", response_model=OrderOut)
def track(order_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return c.track_order(db, user, order_id)

@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def cancel(order_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return c.cancel_order(db, user, order_id)
