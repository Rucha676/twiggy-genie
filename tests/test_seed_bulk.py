from sqlalchemy import event, select
from app.dataset import load
from app.db import make_engine
from app.models import DishAllergen, Dish, Restaurant
from app.seed import seed


def test_bulk_seed_restores_exact_catalogue_in_bounded_round_trips():
    engine = make_engine("sqlite://")
    first = seed(engine)
    restaurants, dishes = load()
    expected_allergens = {(d.id, a) for d in dishes for a in d.allergens}
    first_dish = dishes[0]
    with engine.begin() as conn:
        conn.execute(Dish.__table__.update().where(Dish.id == first_dish.id).values(price=1))
        conn.execute(DishAllergen.__table__.insert().values(dish_id=first_dish.id, allergen="stale"))
    calls = []
    @event.listens_for(engine, "before_cursor_execute")
    def count(*args):
        calls.append(1)
    assert seed(engine, create_tables=False) == first
    assert len(calls) < 150
    with engine.connect() as conn:
        assert set(conn.execute(select(DishAllergen.dish_id, DishAllergen.allergen)).all()) == expected_allergens
        assert conn.scalar(select(Dish.price).where(Dish.id == first_dish.id)) == first_dish.price
        assert conn.scalar(select(Restaurant.name).where(Restaurant.id == restaurants[0].id)) == restaurants[0].name
