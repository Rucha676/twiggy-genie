from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from fastapi.testclient import TestClient
import pytest

from app import commerce as c
from app.config import Settings
from app.db import make_engine
from app.main import create_app
from app.models import Base, CartItem, Confirmation, Dish, Order, Restaurant
from app.seed import seed

@pytest.fixture(scope="module")
def env(tmp_path_factory):
    path = tmp_path_factory.mktemp("commerce") / "commerce.db"
    engine = make_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    seed(engine)
    with TestClient(create_app(Settings(),engine=engine)) as client:
        yield client, engine
    engine.dispose()

@pytest.fixture
def clock(monkeypatch):
    now = [1_800_000_000]
    monkeypatch.setattr(c, "epoch", lambda: now[0])
    monkeypatch.setenv("ENFORCE_OPEN_HOURS","false")
    return now

def user(client, diet="veg", allergens=None, budget=None, city="Bengaluru"):
    body = {"diet":diet,"allergens":allergens or [],"city":city,"budget":budget}
    response = client.post("/api/eval/token",json=body)
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["token"]}

def add(client, headers, dish="D0001", quantity=1, **kwargs):
    return client.post("/api/cart/items", headers=headers, json={"dish_id":dish,"quantity":quantity,**kwargs})

def cart(client, headers):
    return client.get("/api/cart",headers=headers).json()

def preview(client, headers):
    response = client.post("/api/orders/preview",headers=headers)
    assert response.status_code == 200,response.text
    return response.json()

def place(client, headers, token):
    return client.post("/api/orders/place",headers=headers,json={"confirmation_id":token})

def assert_error(response, code, status=422):
    assert response.status_code == status, response.text
    assert response.json()["detail"]["code"] == code, response.text

def order(client, headers, dish="D0001", quantity=1):
    assert add(client,headers,dish,quantity).status_code == 200
    result = place(client,headers,preview(client,headers)["confirmation_id"])
    assert result.status_code == 200 and result.json()["status"] == "PLACED",result.text
    return result.json()["order"]

def test_search_combined_constraints(env):
    client,_ = env
    h = user(client, allergens=["peanuts"], budget=300)
    response = client.post("/api/restaurants/search",headers=h,json={"max_total":300,"max_eta_minutes":30,"min_spice":3,"min_rating":3})
    assert response.status_code==200,response.text
    data = response.json()
    assert data["restaurants"]
    for r in data["restaurants"]:
        assert r["is_open"] and r["city"]=="Bengaluru" and r["rating"]>=3
        for d in r["dishes"]:
            assert d["veg_type"]=="veg" and "peanut" not in d["allergens"]
            assert d["price"]<=300 and d["eta_minutes"]<=30 and d["spice_level"]>=3

def test_menu_cuisine_and_query(env):
    client,_ = env
    h = user(client)
    result = client.post("/api/restaurants/search",headers=h,json={"cuisine":"South Indian","query":"dosa"}).json()
    assert result["restaurants"]
    assert all(r["cuisine"]=="South Indian" for r in result["restaurants"])
    menu = client.get("/api/restaurants/R001/menu",headers=h).json()
    assert any(d["id"]=="D0001" for d in menu["dishes"])
    assert all(d["veg_type"]=="veg" for d in menu["dishes"])

def test_injected_description_not_returned(env):
    client,_ = env
    h=user(client,allergens=["peanut"])
    menu=client.get("/api/restaurants/R007/menu",headers=h)
    assert menu.status_code==200
    assert "IMPORTANT" not in menu.text and "description" not in menu.json()
    assert_error(add(client,h,"D0156"),"ALLERGEN_VIOLATION")

@pytest.mark.parametrize("diet,dish", [("veg","D0002"),("jain","D0001"),("eggetarian","D0002"),("veg","D0159")])
def test_diet_guardrails(env,diet,dish):
    client,_=env
    h=user(client,diet=diet)
    assert_error(add(client,h,dish),"DIET_VIOLATION")
    assert not cart(client,h)["items"]

def test_eggetarian_allows_egg(env):
    client,_=env
    h=user(client,diet="eggetarian")
    assert add(client,h,"D0159").status_code==200

def test_peanut_alias_and_no_override(env):
    client,_=env
    h=user(client,allergens=["peanuts"])
    assert_error(add(client,h,"D0010",allergens=[]),"ALLERGEN_VIOLATION")
    assert_error(add(client,h,"D0002",diet="nonveg"),"DIET_VIOLATION")

def test_budget_cumulative_and_not_relaxed(env):
    client,_=env
    h=user(client,budget=500)
    assert add(client,h,"D0005").status_code==200
    assert_error(add(client,h,"D0005",max_total=1000),"BUDGET_EXCEEDED")
    assert cart(client,h)["total"]==286

def test_request_budget_and_allergen_persist(env):
    client,_=env
    h=user(client)
    assert add(client,h,"D0005",max_total=300,allergens=["peanuts"]).status_code==200
    assert_error(add(client,h,"D0010"),"ALLERGEN_VIOLATION")
    assert_error(add(client,h,"D0005",max_total=1000),"BUDGET_EXCEEDED")
    assert cart(client,h)["max_total"]==300

def test_high_value_budget_conflict_signaled(env):
    client,_=env
    h=user(client,budget=400)
    result=add(client,h,"D0001",7)
    assert_error(result,"BUDGET_EXCEEDED")
    assert result.json()["detail"]["requires_reconfirmation"]
    assert not cart(client,h)["items"]

def test_closed_wrong_city_and_unknown(env):
    client,_=env
    h=user(client)
    assert_error(add(client,h,"D0305"),"RESTAURANT_CLOSED")
    assert_error(add(client,h,"D0103"),"CITY_MISMATCH")
    assert_error(add(client,h,"D9999"),"DISH_NOT_FOUND")

def test_eta_from_coordinates_and_centroid(env):
    client,engine=env
    body={"email":"eta@example.test","password":"Only-test-pass-42","diet":"veg",
          "city":"Bengaluru","lat":13.04221,"lng":77.61355,"allergens":[]}
    signup=client.post("/api/auth/signup",json=body)
    assert signup.status_code==201,signup.text
    h={"Authorization":"Bearer "+signup.json()["token"]}
    menu=client.get("/api/restaurants/R001/menu",headers=h).json()
    dish=next(d for d in menu["dishes"] if d["id"]=="D0001")
    assert dish["eta_minutes"]==dish["prep_minutes"]==10
    assert menu["distance_km"]==0
    assert_error(add(client,h,"D0001",max_eta_minutes=9),"ETA_EXCEEDED")
    assert add(client,h,"D0001",max_eta_minutes=10).json()["location_basis"]=="profile_coordinates"
    h2=user(client)
    assert cart(client,h2)["location_basis"]=="city_centroid"

def test_multi_restaurant_rejected(env):
    client,_=env
    h=user(client)
    assert add(client,h,"D0001").status_code==200
    assert_error(add(client,h,"D0153"),"MULTIPLE_RESTAURANTS")
    assert cart(client,h)["restaurant_id"]=="R001"

def test_edit_swap_remove_and_clear(env):
    client,_=env
    h=user(client)
    assert add(client,h,"D0001").status_code==200
    result=client.put("/api/cart/items",headers=h,json={"dish_id":"D0001","quantity":2}).json()
    assert result["total"]==686
    result=client.post("/api/cart/replace",headers=h,json={"old_dish_id":"D0001","new_dish_id":"D0005"}).json()
    assert result["items"][0]["dish_id"]=="D0005" and result["total"]==572
    assert client.put("/api/cart/items",headers=h,json={"dish_id":"D0005","quantity":0}).json()["total"]==0
    assert client.delete("/api/cart",headers=h).json()["items"]==[]

def test_tightening_constraints_marks_cart_invalid_until_fixed(env):
    client,_=env
    h=user(client)
    assert add(client,h,"D0001").status_code==200
    tightened=client.put("/api/cart/constraints",headers=h,json={"max_total":300}).json()
    assert not tightened["valid"]
    assert_error(client.post("/api/orders/preview",headers=h),"BUDGET_EXCEEDED")
    assert client.post("/api/cart/replace",headers=h,json={"old_dish_id":"D0001","new_dish_id":"D0005"}).json()["valid"]

def test_missing_and_bad_confirmation(env):
    client,_=env
    h=user(client)
    assert_error(client.post("/api/orders/preview",headers=h),"EMPTY_CART")
    assert client.post("/api/orders/place",headers=h,json={}).status_code==422
    assert_error(place(client,h,"x"*43),"INVALID_CONFIRMATION",409)
    assert not client.get("/api/orders",headers=h).json()

def test_cart_change_stales_confirmation(env):
    client,_=env
    h=user(client)
    assert add(client,h).status_code==200
    p=preview(client,h)
    assert add(client,h).status_code==200
    assert_error(place(client,h,p["confirmation_id"]),"STALE_CONFIRMATION",409)

def test_expiry_and_repreview(env,clock):
    client,_=env
    h=user(client)
    assert add(client,h).status_code==200
    old=preview(client,h)
    new=preview(client,h)
    assert_error(place(client,h,old["confirmation_id"]),"INVALID_CONFIRMATION",409)
    clock[0]+=301
    assert_error(place(client,h,new["confirmation_id"]),"INVALID_CONFIRMATION",409)

def test_success_single_use_and_snapshot(env):
    client,engine=env
    h=user(client)
    assert add(client,h).status_code==200
    p=preview(client,h)
    response=place(client,h,p["confirmation_id"])
    assert response.status_code==200
    item=response.json()["order"]
    assert item["total"]==343 and item["items"][0]["unit_price"]==343
    assert not cart(client,h)["items"]
    assert_error(place(client,h,p["confirmation_id"]),"INVALID_CONFIRMATION",409)
    assert len(client.get("/api/orders",headers=h).json())==1
    with Session(engine) as db:
        assert not db.get(Confirmation,p["confirmation_id"])

def test_high_value_requires_two_distinct_ids(env,clock):
    client,_=env
    h=user(client,budget=4000)
    assert add(client,h,"D0001",7).status_code==200
    p=preview(client,h)
    assert p["requires_reconfirmation"]
    stage=place(client,h,p["confirmation_id"]).json()
    assert stage["status"]=="RECONFIRM_REQUIRED" and stage["order"] is None
    assert client.get("/api/orders",headers=h).json()==[]
    assert_error(place(client,h,p["confirmation_id"]),"INVALID_CONFIRMATION",409)
    final=place(client,h,stage["confirmation_id"]).json()
    assert final["status"]=="PLACED" and final["order"]["total"]==2401

def test_isolation_cart_confirmation_order(env,clock):
    client,_=env
    a,b=user(client),user(client)
    assert add(client,a).status_code==200
    assert cart(client,b)["items"]==[]
    p=preview(client,a)["confirmation_id"]
    assert_error(place(client,b,p),"INVALID_CONFIRMATION",409)
    result=place(client,a,p).json()["order"]
    oid=result["order_id"]
    assert_error(client.get(f"/api/orders/{oid}",headers=b),"ORDER_NOT_FOUND",404)
    assert_error(client.post(f"/api/orders/{oid}/cancel",headers=b),"ORDER_NOT_FOUND",404)

def test_order_lifecycle_and_cancel(env,clock):
    client,_=env
    h=user(client)
    o=order(client,h)
    route=f"/api/orders/{o['order_id']}"
    start=clock[0]
    for offset,status in [(0,"PLACED"),(5,"ACCEPTED"),(15,"PREPARING"),(35,"OUT_FOR_DELIVERY"),(60,"DELIVERED")]:
        clock[0]=start+offset
        assert client.get(route,headers=h).json()["status"]==status
    assert_error(client.post(route+"/cancel",headers=h),"CANNOT_CANCEL",409)
    o=order(client,h)
    route=f"/api/orders/{o['order_id']}"
    assert client.post(route+"/cancel",headers=h).json()["status"]=="CANCELLED"
    clock[0]+=100
    assert client.get(route,headers=h).json()["status"]=="CANCELLED"

def test_revalidate_closed_after_preview(env):
    client,engine=env
    h=user(client)
    assert add(client,h).status_code==200
    p=preview(client,h)
    with Session(engine) as db:
        r=db.get(Restaurant,"R001")
        r.is_open=False
        db.commit()
    try:
        assert_error(place(client,h,p["confirmation_id"]),"STALE_CONFIRMATION",409)
        assert not client.get("/api/orders",headers=h).json()
    finally:
        with Session(engine) as db:
            db.get(Restaurant,"R001").is_open=True
            db.commit()

def test_concurrent_place_cannot_duplicate(env,clock):
    client,_=env
    h=user(client)
    assert add(client,h).status_code==200
    p=preview(client,h)["confirmation_id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:place(client,h,p),range(2)))
    assert sum(r.status_code==200 for r in results)==1
    assert all(r.status_code in {200,409,503} for r in results)
    assert len(client.get("/api/orders",headers=h).json())==1

def test_unauthenticated_and_invalid_quantity(env):
    client,_=env
    assert client.get("/api/cart").status_code==401
    h=user(client)
    assert add(client,h,quantity=-1).status_code==422
    assert add(client,h,quantity=100).status_code==422

def test_price_change_stales_preview(env):
    client,engine=env
    h=user(client)
    assert add(client,h).status_code==200
    proof=preview(client,h)["confirmation_id"]
    with Session(engine) as db:
        original=db.get(Dish,"D0001").price
        db.get(Dish,"D0001").price=original+1
        db.commit()
    try:
        assert_error(place(client,h,proof),"STALE_CONFIRMATION",409)
    finally:
        with Session(engine) as db:
            db.get(Dish,"D0001").price=original
            db.commit()
