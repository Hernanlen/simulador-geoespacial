"""Cuentas con sesión en cookie HttpOnly. En la base solo se guarda el hash del token."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text

from .config import settings
from .db import engine

router = APIRouter(prefix="/api/auth", tags=["cuentas"])
COOKIE, DAYS = "geo_session", 14
_ph = PasswordHasher()
# Se verifica contra este hash cuando el correo no existe, para que ambos casos tarden igual.
_DUMMY = _ph.hash(secrets.token_hex(16))


class User(BaseModel):
    id: int
    email: str
    name: str


class Credentials(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(min_length=8, max_length=200)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if v.count("@") != 1 or "." not in v.split("@")[1] or " " in v:
            raise ValueError("Correo no válido")
        return v


class Registration(Credentials):
    name: str = Field(min_length=1, max_length=80)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _open_session(user_id: int, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    with engine.begin() as cx:
        cx.execute(text("DELETE FROM sessions WHERE expires_at < now()"))
        cx.execute(text("INSERT INTO sessions VALUES (:t, :u, :e)"),
                   {"t": _digest(token), "u": user_id, "e": datetime.now(timezone.utc) + timedelta(days=DAYS)})
    response.set_cookie(COOKIE, token, max_age=DAYS * 86400, httponly=True, samesite="lax", secure=settings.cookie_secure)


def optional_user(geo_session: Annotated[str | None, Cookie()] = None) -> User | None:
    if not geo_session:
        return None
    with engine.connect() as cx:
        row = cx.execute(text("SELECT u.id, u.email, u.name FROM sessions s JOIN users u ON u.id = s.user_id "
                              "WHERE s.token_hash = :t AND s.expires_at > now()"), {"t": _digest(geo_session)}).first()
    return User(**row._mapping) if row else None


def current_user(user: Annotated[User | None, Depends(optional_user)]) -> User:
    if not user:
        raise HTTPException(401, "Inicia sesión para continuar")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


@router.post("/register", status_code=201)
def register(body: Registration, response: Response) -> User:
    with engine.begin() as cx:
        row = cx.execute(text("INSERT INTO users (email, name, password_hash) VALUES (:e, :n, :p) "
                              "ON CONFLICT (email) DO NOTHING RETURNING id, email, name"),
                         {"e": body.email, "n": body.name.strip(), "p": _ph.hash(body.password)}).first()
    if not row:
        raise HTTPException(409, "Ya existe una cuenta con ese correo")
    _open_session(row.id, response)
    return User(**row._mapping)


@router.post("/login")
def login(body: Credentials, response: Response) -> User:
    with engine.connect() as cx:
        row = cx.execute(text("SELECT id, email, name, password_hash FROM users WHERE email = :e"), {"e": body.email}).first()
    try:
        _ph.verify(row.password_hash if row else _DUMMY, body.password)
    except VerificationError:
        row = None
    if not row:
        raise HTTPException(401, "Correo o contraseña incorrectos")
    _open_session(row.id, response)
    return User(id=row.id, email=row.email, name=row.name)


@router.post("/logout", status_code=204)
def logout(response: Response, geo_session: Annotated[str | None, Cookie()] = None) -> None:
    if geo_session:
        with engine.begin() as cx:
            cx.execute(text("DELETE FROM sessions WHERE token_hash = :t"), {"t": _digest(geo_session)})
    response.delete_cookie(COOKIE)


@router.get("/me")
def me(user: Annotated[User | None, Depends(optional_user)]) -> User | None:
    return user
