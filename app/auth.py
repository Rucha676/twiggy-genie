"""Authentication services reusable by REST and MCP. Identity is token-derived."""
import hashlib
import secrets
import time
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import AuthToken, User
from app.schemas import ProfileFields

_hasher = PasswordHasher()
_dummy_hash = _hasher.hash(secrets.token_urlsafe(32))
_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(encoded: str | None, submitted: str) -> bool:
    try:
        valid = _hasher.verify(encoded or _dummy_hash, submitted)
        return bool(encoded and valid)
    except (VerificationError, InvalidHashError):
        return False


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_user(profile: ProfileFields, *, email: str | None = None,
                password_hash: str | None = None, is_eval: bool = False) -> User:
    return User(id=str(uuid4()), email=email, password_hash=password_hash,
                is_eval=is_eval, created_at=int(time.time()), **profile.model_dump())


def issue_token(db: Session, user: User, ttl: int) -> str:
    raw = secrets.token_urlsafe(32)
    now = int(time.time())
    db.add(AuthToken(token_hash=token_digest(raw), user_id=user.id,
                     created_at=now, expires_at=now + ttl))
    return raw


def unauthorized() -> HTTPException:
    return HTTPException(status_code=401, detail="Invalid or expired credentials",
                         headers={"WWW-Authenticate": "Bearer"})


def authenticate_token(db: Session, raw: str) -> User:
    if not raw or len(raw) > 256:
        raise unauthorized()
    user = db.scalar(select(User).join(AuthToken, AuthToken.user_id == User.id)
                     .where(AuthToken.token_hash == token_digest(raw),
                            AuthToken.expires_at > int(time.time())))
    if user is None:
        raise unauthorized()
    return user


def require_token(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> str:
    if credentials is None or credentials.scheme.casefold() != "bearer":
        raise unauthorized()
    return credentials.credentials


def current_user(db: Session = Depends(get_db), raw: str = Depends(require_token)) -> User:
    return authenticate_token(db, raw)
