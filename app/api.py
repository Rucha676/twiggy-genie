"""Accounts, profiles and organizer evaluation credentials."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import (create_user, hash_password, issue_token, verify_password, unauthorized,
                      current_user, require_token, token_digest)
from app.db import get_db
from app.models import AuthToken, User
from app.schemas import Credentials, EvalProfile, ProfileFields, ProfileOut, Signup, TokenOut

router = APIRouter(prefix="/api")


def prevent_token_caching(response: Response):
    response.headers["Cache-Control"] = "no-store"


@router.post("/auth/signup", status_code=201, response_model=TokenOut)
def signup(body: Signup, request: Request, response: Response,
           db: Session = Depends(get_db)):
    user = create_user(ProfileFields(**body.model_dump(exclude={"email", "password"})),
                       email=body.email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.flush()
        token = issue_token(db, user, request.app.state.settings.token_ttl_seconds)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to create account with this email")
    prevent_token_caching(response)
    return TokenOut(token=token)


@router.post("/auth/login", response_model=TokenOut)
def login(body: Credentials, request: Request, response: Response,
          db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email, User.is_eval.is_(False)))
    if not verify_password(user.password_hash if user else None, body.password) or user is None:
        raise unauthorized()
    token = issue_token(db, user, request.app.state.settings.token_ttl_seconds)
    db.commit()
    prevent_token_caching(response)
    return TokenOut(token=token)


@router.post("/auth/logout", status_code=204)
def logout(db: Session = Depends(get_db), user: User = Depends(current_user),
           raw: str = Depends(require_token)):
    db.execute(delete(AuthToken).where(AuthToken.token_hash == token_digest(raw),
                                       AuthToken.user_id == user.id))
    db.commit()
    return Response(status_code=204)


@router.get("/profile", response_model=ProfileOut)
def get_profile(response: Response, user: User = Depends(current_user)):
    response.headers["Cache-Control"] = "no-store"
    return user


@router.put("/profile", response_model=ProfileOut)
def replace_profile(body: ProfileFields, response: Response,
                    db: Session = Depends(get_db), user: User = Depends(current_user)):
    # Evaluation profiles are fixed by the evaluator; an agent cannot weaken them.
    if user.is_eval:
        raise HTTPException(status_code=403, detail="Evaluation profiles cannot be modified")
    for field, value in body.model_dump().items():
        setattr(user, field, value)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return user


@router.post("/eval/token", response_model=TokenOut)
def evaluation_token(body: EvalProfile, request: Request, response: Response,
                     db: Session = Depends(get_db)):
    if not request.app.state.settings.eval_enabled:
        raise HTTPException(status_code=404, detail="Evaluation endpoint disabled")
    user = create_user(ProfileFields(**body.model_dump()), is_eval=True)
    db.add(user)
    db.flush()
    token = issue_token(db, user, request.app.state.settings.eval_token_ttl_seconds)
    db.commit()
    prevent_token_caching(response)
    return TokenOut(token=token)
