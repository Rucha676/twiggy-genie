from sqlalchemy import CheckConstraint, ForeignKey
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
