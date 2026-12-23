"""Idempotent, single-transaction seed. Usage: python -m app.seed"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.dataset import load
from app.config import Settings
from app.db import make_engine
from app.models import Base, Dish, DishAllergen, Restaurant

def seed(engine, *, create_tables=True):
    restaurants, dishes = load()
    if create_tables:
        Base.metadata.create_all(engine)  # isolated Module 0 tests only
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
    engine = make_engine(Settings.from_env().database_url)
    try:
        print("restaurants, dishes, allergen rows:", seed(engine, create_tables=False))
    finally:
        engine.dispose()
