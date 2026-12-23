import csv, hashlib, json
from datetime import datetime
import pytest
from sqlalchemy import create_engine
from app.dataset import DATA, load
from app.hours import IST, is_orderable, within_hours
from app.seed import seed

def test_fixtures_unchanged():
    for line in (DATA.parent / "official.sha256").read_text().splitlines():
        digest, name = line.split()
        assert hashlib.sha256((DATA / name).read_bytes()).hexdigest() == digest, name

@pytest.mark.parametrize("name", ["restaurants", "dishes"])
def test_csv_matches_json(name):
    rows = json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))
    with open(DATA / f"{name}.csv", encoding="utf-8-sig", newline="") as f:
        table = list(csv.DictReader(f))
    assert len(rows) == len(table)
    for a, b in zip(rows, table):
        assert a.keys() == b.keys()
        for k, v in a.items():
            assert (";".join(v) if isinstance(v, list) else str(v)) == b[k], (a["id"], k)

def test_ids_preserved_and_counts():
    r, d = load()
    assert [x.id for x in r] == [f"R{i:03d}" for i in range(1, 121)]
    assert [x.id for x in d] == [f"D{i:04d}" for i in range(1, 3001)]

def test_seed_twice_is_identical():
    engine = create_engine("sqlite://")
    first = seed(engine)
    assert first[:2] == (120, 3000) and seed(engine) == first

@pytest.mark.parametrize("hour,expected", [(17, False), (18, True), (1, True), (2, False)])
def test_overnight(hour, expected):
    assert within_hours("18:00-02:00", datetime(2026, 12, 22, hour, tzinfo=IST)) is expected

def test_closed_flag_always_wins():
    noon = datetime(2026, 12, 22, 12, tzinfo=IST)
    assert not is_orderable(False, "10:00-23:00", noon)
