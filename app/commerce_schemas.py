"""Typed shared inputs and outputs for REST and the upcoming MCP transport."""
from typing import Literal
from pydantic import Field, field_validator
from app.schemas import Input, Diet, normalize_allergens

class Constraints(Input):
    diet: Diet | None = None
    allergens: list[str] = Field(default_factory=list, max_length=30)
    max_total: int | None = Field(default=None, strict=True, gt=0, le=1_000_000)
    max_eta_minutes: int | None = Field(default=None, strict=True, gt=0, le=1440)

    @field_validator("allergens")
    @classmethod
    def normalize(cls, values):
        return normalize_allergens(values)

class SearchInput(Constraints):
    query: str | None = Field(default=None, max_length=150)
    cuisine: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=32)
    max_price: int | None = Field(default=None, strict=True, gt=0, le=1_000_000)
    min_rating: float | None = Field(default=None, ge=0, le=5, allow_inf_nan=False)
    min_spice: int | None = Field(default=None, strict=True, ge=0, le=5)
    max_spice: int | None = Field(default=None, strict=True, ge=0, le=5)
    limit: int = Field(default=10, strict=True, ge=1, le=30)

class MenuInput(Constraints):
    restaurant_id: str = Field(pattern=r"^R\d{3}$")
    query: str | None = Field(default=None, max_length=150)
    max_price: int | None = Field(default=None, strict=True, gt=0, le=1_000_000)
    min_spice: int | None = Field(default=None, strict=True, ge=0, le=5)
    max_spice: int | None = Field(default=None, strict=True, ge=0, le=5)

class AddInput(Constraints):
    dish_id: str = Field(pattern=r"^D\d{4}$")
    quantity: int = Field(default=1, strict=True, ge=1, le=99)

class UpdateInput(Constraints):
    dish_id: str = Field(pattern=r"^D\d{4}$")
    quantity: int = Field(strict=True, ge=0, le=99)

class ReplaceInput(Constraints):
    old_dish_id: str = Field(pattern=r"^D\d{4}$")
    new_dish_id: str = Field(pattern=r"^D\d{4}$")
    quantity: int | None = Field(default=None, strict=True, ge=1, le=99)

class PlaceInput(Input):
    confirmation_id: str = Field(min_length=20, max_length=128)

class OrderInput(Input):
    order_id: str = Field(min_length=1, max_length=36)

class DishOut(Input):
    id: str
    restaurant_id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int

class RestaurantOut(Input):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str
    price_band: int
    distance_km: float
    eta_minutes: int | None
    dishes: list[DishOut]

class SearchOut(Input):
    restaurants: list[RestaurantOut]
    location_basis: Literal["profile_coordinates", "city_centroid"]

class CartLine(Input):
    dish_id: str
    restaurant_id: str
    name: str
    quantity: int
    unit_price: int
    subtotal: int
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    spice_level: int

class CartOut(Input):
    items: list[CartLine]
    restaurant_id: str | None
    total: int
    eta_minutes: int | None
    revision: int
    max_total: int | None
    max_eta_minutes: int | None
    effective_diet: Diet
    allergens: list[str]
    location_basis: Literal["profile_coordinates", "city_centroid"]
    valid: bool
    issues: list[str]

class PreviewOut(Input):
    confirmation_id: str
    expires_at: int
    cart: CartOut
    requires_reconfirmation: bool
    message: str

OrderStatus = Literal["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED","CANCELLED"]

class OrderOut(Input):
    order_id: str
    restaurant_id: str
    items: list[CartLine]
    total: int
    eta_minutes: int
    city: str
    status: OrderStatus
    created_at: int
    cancelled_at: int | None

class PlaceOut(Input):
    status: Literal["PLACED", "RECONFIRM_REQUIRED"]
    order: OrderOut | None = None
    confirmation_id: str | None = None
    expires_at: int | None = None
    message: str
