"""Idempotent, single-transaction catalogue seed with bounded batched upserts."""
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from app.dataset import load
from app.config import Settings
from app.db import make_engine
from app.models import Base, Dish, DishAllergen, Restaurant

BATCH_SIZE = 80


def batches(rows):
    for start in range(0, len(rows), BATCH_SIZE):
        yield rows[start:start + BATCH_SIZE]


def upsert(connection, model, rows, insert):
    table = model.__table__
    for batch in batches(rows):
        statement = insert(table).values(batch)
        connection.execute(statement.on_conflict_do_update(
            index_elements=[table.c.id],
            set_={column.name: statement.excluded[column.name]
                  for column in table.columns if column.name != "id"},
        ))


def seed(engine, *, create_tables=True, progress=None):
    restaurants, dishes = load()
    if create_tables:
        Base.metadata.create_all(engine)
    insert = {"sqlite": sqlite_insert, "postgresql": pg_insert}[engine.dialect.name]
    with engine.begin() as connection:
        if progress:
            progress("Upserting restaurants...")
        upsert(connection, Restaurant, [r.model_dump() for r in restaurants], insert)
        if progress:
            progress("Upserting dishes...")
        upsert(connection, Dish, [d.model_dump(exclude={"allergens"}) for d in dishes], insert)
        if progress:
            progress("Synchronizing allergen records...")
        # Replace allergens for these official dish IDs only; preserve unrelated rows.
        # The transaction means readers never see a partially seeded catalogue.
        for batch in batches([d.id for d in dishes]):
            connection.execute(delete(DishAllergen).where(DishAllergen.dish_id.in_(batch)))
        allergen_rows = [{"dish_id": d.id, "allergen": a} for d in dishes for a in d.allergens]
        for batch in batches(allergen_rows):
            connection.execute(insert(DishAllergen.__table__).values(batch))
        counts = tuple(connection.scalar(select(func.count()).select_from(m))
                       for m in (Restaurant, Dish, DishAllergen))
    return counts


if __name__ == "__main__":
    engine = make_engine(Settings.from_env().database_url)
    try:
        print("Connecting to database and validating official dataset...", flush=True)
        print("restaurants, dishes, allergen rows:",
              seed(engine, create_tables=False, progress=lambda msg: print(msg, flush=True)),
              flush=True)
    finally:
        engine.dispose()
