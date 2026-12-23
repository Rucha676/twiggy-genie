from sqlalchemy import CheckConstraint, ForeignKey, JSON, BigInteger, String, Text
from sqlalchemy.ext.mutable import MutableList
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

class Base(DeclarativeBase):
    pass

class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)
    cuisine: Mapped[str] = mapped_column(index=True)
    description: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]

class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (CheckConstraint("spice_level BETWEEN 0 AND 5"), CheckConstraint("price > 0"),
                      CheckConstraint("veg_type IN ('veg','egg','nonveg')"),
                      CheckConstraint("NOT jain_friendly OR veg_type = 'veg'"))
    id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    price: Mapped[int]
    prep_minutes: Mapped[int]
    rating: Mapped[float]
    allergens: Mapped[list["DishAllergen"]] = relationship(cascade="all, delete-orphan")

class DishAllergen(Base):
    __tablename__ = "dish_allergens"
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    allergen: Mapped[str] = mapped_column(primary_key=True)


# Authentication and profiles. UUIDs are generated in the service layer.
class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("diet IN ('veg','jain','eggetarian','nonveg')", name="ck_user_diet"),
        CheckConstraint("budget IS NULL OR budget > 0", name="ck_user_budget"),
        CheckConstraint("lat IS NULL OR lat BETWEEN -90 AND 90", name="ck_user_lat"),
        CheckConstraint("lng IS NULL OR lng BETWEEN -180 AND 180", name="ck_user_lng"),
        CheckConstraint("(lat IS NULL AND lng IS NULL) OR (lat IS NOT NULL AND lng IS NOT NULL)", name="ck_user_coordinate_pair"),
        CheckConstraint("(is_eval AND email IS NULL AND password_hash IS NULL) OR (NOT is_eval AND email IS NOT NULL AND password_hash IS NOT NULL)", name="ck_user_identity"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text)
    is_eval: Mapped[bool] = mapped_column(default=False)
    diet: Mapped[str] = mapped_column(String(16))
    allergens: Mapped[list[str]] = mapped_column(MutableList.as_mutable(JSON), default=list)
    city: Mapped[str] = mapped_column(String(32))
    address: Mapped[str | None] = mapped_column(String(500))
    lat: Mapped[float | None]
    lng: Mapped[float | None]
    budget: Mapped[int | None]
    created_at: Mapped[int] = mapped_column(BigInteger)


class AuthToken(Base):
    __tablename__ = "auth_tokens"
    # Only the SHA-256 digest is stored, never the raw token.
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)


class Cart(Base):
    """One mutable cart per authenticated user; revision binds previews to cart state."""
    __tablename__ = "carts"
    __table_args__ = (CheckConstraint("revision >= 0", name="ck_cart_revision"),
                      CheckConstraint("max_total IS NULL OR max_total > 0", name="ck_cart_budget"),
                      CheckConstraint("max_eta IS NULL OR max_eta > 0", name="ck_cart_eta"),
                      CheckConstraint("diet IS NULL OR diet IN ('veg','jain','eggetarian','nonveg')", name="ck_cart_diet"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[int] = mapped_column(default=0)
    max_total: Mapped[int | None]
    max_eta: Mapped[int | None]
    diet: Mapped[str | None] = mapped_column(String(16))
    allergens: Mapped[list[str]] = mapped_column(MutableList.as_mutable(JSON), default=list)


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_cart_item_quantity"),)
    user_id: Mapped[str] = mapped_column(ForeignKey("carts.user_id", ondelete="CASCADE"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]


class Confirmation(Base):
    """Hash of a random one-use proof of a specific preview, not a proof of human intent."""
    __tablename__ = "confirmations"
    __table_args__ = (CheckConstraint("stage IN (1, 2)", name="ck_confirmation_stage"),)
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    revision: Mapped[int]
    fingerprint: Mapped[str] = mapped_column(String(64))
    stage: Mapped[int]
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)
    consumed_at: Mapped[int | None] = mapped_column(BigInteger)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (CheckConstraint("total > 0", name="ck_order_total"),
                      CheckConstraint("eta_minutes > 0", name="ck_order_eta"),
                      CheckConstraint("status IN ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED','CANCELLED')", name="ck_order_status"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    # Immutable order-line snapshots retain the charged prices and catalogue IDs.
    items: Mapped[list[dict]] = mapped_column(JSON)
    total: Mapped[int]
    eta_minutes: Mapped[int]
    delivery_address: Mapped[str | None] = mapped_column(String(500))
    city: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[int] = mapped_column(BigInteger)
    cancelled_at: Mapped[int | None] = mapped_column(BigInteger)
    confirmation_hash: Mapped[str] = mapped_column(String(64), unique=True)


class ChatSession(Base):
    """One bounded conversation per user; short-lived server-only checkout state."""
    __tablename__ = "chat_sessions"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[str] = mapped_column(String(36), unique=True)
    messages: Mapped[list[dict]] = mapped_column(JSON)
    pending: Mapped[dict | None] = mapped_column(JSON)
    lease: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[int] = mapped_column(BigInteger)
    updated_at: Mapped[int] = mapped_column(BigInteger)
