"""Idempotent, single-transaction seed. Usage: python -m app.seed"""
import os
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from app.dataset import load
from app.models import Base, Dish, DishAllergen, Restaurant

def seed(engine):
    restaurants, dishes = load()
    Base.metadata.create_all(engine)  # Alembic replaces this in Module 1
    with Session(engine) as s, s.begin():
        existing = (s.scalars(select(Restaurant)).all(), s.scalars(select(Dish)).all())  # avoids per-row lookups
        for r in restaurants:
            s.merge(Restaurant(**r.model_dump()))
        s.flush()
        for d in dishes:
            row = d.model_dump(exclude={"allergens"})
            s.merge(Dish(**row, allergens=[DishAllergen(dish_id=d.id, allergen=a) for a in d.allergens]))
    with Session(engine) as s:
        return tuple(s.scalar(select(func.count()).select_from(m)) for m in (Restaurant, Dish, DishAllergen))

if __name__ == "__main__":
    print("restaurants, dishes, allergen rows:", seed(create_engine(os.getenv("DATABASE_URL", "sqlite:///twiggy.db"))))
