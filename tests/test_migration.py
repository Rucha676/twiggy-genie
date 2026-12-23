from pathlib import Path
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from app.config import Settings
from app.db import make_engine
from app.main import create_app
from app.seed import seed

ROOT = Path(__file__).resolve().parents[1]


def test_migrate_seed_and_ready(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'migrated.db'}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    config = Config(str(ROOT / "alembic.ini"))
    command.upgrade(config, "head")
    engine = make_engine(db_url)
    try:
        assert {"restaurants", "dishes", "dish_allergens", "users", "auth_tokens", "alembic_version"} <= set(inspect(engine).get_table_names())
        assert seed(engine, create_tables=False) == (120, 3000, 3133)
        command.check(config)
        with TestClient(create_app(Settings(database_url=db_url), engine=engine)) as client:
            assert client.get("/ready").json() == {"status": "ready"}
            assert client.post("/api/eval/token", json={"diet": "veg", "city": "Pune", "allergens": ["peanuts"]}).status_code == 200
    finally:
        engine.dispose()
