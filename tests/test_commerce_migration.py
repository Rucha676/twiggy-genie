from pathlib import Path
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, func
from sqlalchemy.orm import Session
from app.config import Settings
from app.db import make_engine
from app.main import create_app
from app.models import Restaurant, Dish, User
from app.seed import seed

ROOT=Path(__file__).resolve().parents[1]

def test_upgrade_module1_preserves_data_and_auth(tmp_path,monkeypatch):
    url=f"sqlite:///{tmp_path/'existing.db'}"
    monkeypatch.setenv("DATABASE_URL",url)
    config=Config(str(ROOT/"alembic.ini"))
    command.upgrade(config,"a63004dc6d19")
    engine=make_engine(url)
    try:
        assert "carts" not in inspect(engine).get_table_names()
        assert seed(engine,create_tables=False)==(120,3000,3133)
        with TestClient(create_app(Settings(database_url=url),engine=engine)) as client:
            token=client.post("/api/eval/token",json={"diet":"veg","city":"Bengaluru"}).json()["token"]
            headers={"Authorization":"Bearer "+token}
            original=client.get("/api/profile",headers=headers).json()
            command.upgrade(config,"head")
            command.check(config)
            assert client.get("/ready").json()=={"status":"ready"}
            assert client.get("/api/profile",headers=headers).json()==original
            assert client.post("/api/cart/items",headers=headers,json={"dish_id":"D0001"}).status_code==200
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(Restaurant))==120
            assert db.scalar(select(func.count()).select_from(Dish))==3000
            assert db.scalar(select(func.count()).select_from(User))==1
    finally:
        engine.dispose()
