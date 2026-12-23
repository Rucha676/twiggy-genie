import time
import hashlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import Settings, normalize_database_url
from app.db import make_engine
from app.main import create_app, LocalRateLimiter
from app.models import AuthToken, Base, User

PROFILE = {"diet": "veg", "allergens": ["peanuts"], "city": "Pune", "budget": 500}
ACCOUNT = {"email": "rucha@example.test", "password": "Test-only-password-42", **PROFILE}


@pytest.fixture
def env(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'auth.db'}")
    Base.metadata.create_all(engine)
    with TestClient(create_app(Settings(), engine=engine)) as client:
        yield client, engine
    engine.dispose()


def headers(token):
    return {"Authorization": f"Bearer {token}"}


def eval_token(client, profile=PROFILE):
    result = client.post("/api/eval/token", json=profile)
    assert result.status_code == 200, result.text
    assert set(result.json()) == {"token"}
    return result.json()["token"]


def signup(client):
    response = client.post("/api/auth/signup", json=ACCOUNT)
    assert response.status_code == 201, response.text
    return response.json()["token"]


def test_eval_exact_contract_and_alias(env):
    client, _ = env
    token = eval_token(client)
    response = client.get("/api/profile", headers=headers(token))
    assert response.status_code == 200
    body = response.json()
    assert body["allergens"] == ["peanut"]
    assert body["city"] == "Pune" and body["budget"] == 500
    assert body["is_eval"] and body["email"] is None
    assert "password_hash" not in body and "token_hash" not in body


def test_fresh_evaluation_users_are_isolated(env):
    client, _ = env
    t1, t2 = eval_token(client), eval_token(client, {**PROFILE, "city": "Mumbai"})
    u1 = client.get("/api/profile", headers=headers(t1)).json()
    u2 = client.get("/api/profile", headers=headers(t2)).json()
    assert t1 != t2 and u1["id"] != u2["id"]
    assert (u1["city"], u2["city"]) == ("Pune", "Mumbai")


def test_eval_profiles_immutable(env):
    client, _ = env
    token = eval_token(client)
    assert client.put("/api/profile", headers=headers(token), json={
        **PROFILE, "diet": "nonveg", "allergens": []
    }).status_code == 403


@pytest.mark.parametrize("bad", [
    {"diet": "vegan"}, {"allergens": ["unsupported"]}, {"allergens": None},
    {"budget": 0}, {"budget": "500"}, {"city": "London"}, {"user_id": "someone-else"},
])
def test_invalid_eval_inputs(env, bad):
    client, _ = env
    result = client.post("/api/eval/token", json={**PROFILE, **bad})
    assert result.status_code == 422


def test_budget_optional_and_diet_eggetarian(env):
    client, _ = env
    token = eval_token(client, {"diet": "eggetarian", "city": "Delhi"})
    profile = client.get("/api/profile", headers=headers(token)).json()
    assert profile["diet"] == "eggetarian" and profile["budget"] is None


def test_signup_login_and_hashes(env):
    client, engine = env
    token = signup(client)
    with Session(engine) as db:
        user = db.scalar(select(User))
        stored = db.scalar(select(AuthToken))
        assert user.password_hash.startswith("$argon2id$")
        assert user.password_hash != ACCOUNT["password"]
        assert stored.token_hash == hashlib.sha256(token.encode()).hexdigest()
        assert stored.token_hash != token
    response = client.post("/api/auth/login", json={"email": "RUCHA@EXAMPLE.TEST",
                                                      "password": ACCOUNT["password"]})
    assert response.status_code == 200
    assert response.json()["token"] != token
    assert response.headers["Cache-Control"] == "no-store"


def test_duplicate_signup(env):
    client, _ = env
    signup(client)
    assert client.post("/api/auth/signup", json=ACCOUNT).status_code == 409


@pytest.mark.parametrize("email,password", [
    ("absent@example.test", "Wrong-password1"), ("rucha@example.test", "Wrong-password1"),
])
def test_invalid_login(env, email, password):
    client, _ = env
    signup(client)
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 401


def test_profile_edit_own_user_only(env):
    client, _ = env
    first = signup(client)
    second = eval_token(client)
    before = client.get("/api/profile", headers=headers(second)).json()
    changed = client.put("/api/profile", headers=headers(first), json={
        **PROFILE, "budget": 1000, "diet": "jain"
    })
    assert changed.status_code == 200 and changed.json()["budget"] == 1000
    assert client.get("/api/profile", headers=headers(second)).json() == before
    bad = client.put("/api/profile", headers=headers(first), json={**PROFILE, "id": before["id"]})
    assert bad.status_code == 422


def test_coordinate_pair(env):
    client, _ = env
    token = signup(client)
    response = client.put("/api/profile", headers=headers(token), json={**PROFILE, "lat": 18.5})
    assert response.status_code == 422


@pytest.mark.parametrize("authorization", [None, "Basic abc", "Bearer invented-token"])
def test_unauthorized(env, authorization):
    client, _ = env
    response = client.get("/api/profile", headers={"Authorization": authorization} if authorization else {})
    assert response.status_code == 401


def test_logout_revokes_only_current_token(env):
    client, _ = env
    token = signup(client)
    response = client.post("/api/auth/login", json={k: ACCOUNT[k] for k in ("email", "password")})
    other = response.json()["token"]
    assert client.post("/api/auth/logout", headers=headers(token)).status_code == 204
    assert client.get("/api/profile", headers=headers(token)).status_code == 401
    assert client.get("/api/profile", headers=headers(other)).status_code == 200


def test_expired_token_rejected(env):
    client, engine = env
    token = eval_token(client)
    with Session(engine) as db:
        db.execute(update(AuthToken).values(expires_at=int(time.time()) - 1))
        db.commit()
    assert client.get("/api/profile", headers=headers(token)).status_code == 401


def test_validation_error_does_not_echo_password(env):
    client, _ = env
    result = client.post("/api/auth/signup", json={**ACCOUNT, "password": "secret"})
    assert result.status_code == 422
    assert '"secret"' not in result.text


def test_health_and_readiness_without_seed(env):
    client, _ = env
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").status_code == 503


def test_local_rate_limiter():
    limiter = LocalRateLimiter()
    assert limiter.allowed("client", "/api/auth/login", 1)
    assert not limiter.allowed("client", "/api/auth/login", 1)
    assert limiter.allowed("another", "/api/auth/login", 1)


def test_postgres_url_normalization():
    assert normalize_database_url("postgresql://x/y?sslmode=require") == "postgresql+psycopg://x/y?sslmode=require"
