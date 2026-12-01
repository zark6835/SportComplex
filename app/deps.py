"""Спільні залежності веб-шару: поточний користувач, перевірка прав, шаблони."""
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import Depends, HTTPException, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.services.auth import SESSION_TIMEOUT_MINUTES, can

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.globals["can"] = can


class LoginRequired(Exception):
    pass


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    uid = request.session.get("uid")
    last = request.session.get("last_seen")
    if uid is None:
        raise LoginRequired()
    if last and datetime.now() - datetime.fromisoformat(last) > timedelta(minutes=SESSION_TIMEOUT_MINUTES):
        request.session.clear()
        raise LoginRequired()   # ФВ-1.4: завершення сеансу після 30 хв бездіяльності
    user = db.get(User, uid)
    if user is None or not user.is_active:
        request.session.clear()
        raise LoginRequired()
    request.session["last_seen"] = datetime.now().isoformat()
    return user


def require(permission: str):
    """Фабрика залежностей: перевірка прав виконується на сервері під час кожного запиту."""
    def checker(user: User = Depends(current_user)) -> User:
        if not can(user, permission):
            raise HTTPException(status_code=403, detail="Недостатньо прав для цієї дії")
        return user
    return checker


def flash(request: Request, message: str, kind: str = "ok") -> None:
    request.session.setdefault("flash", []).append({"text": message, "kind": kind})


def render(request: Request, name: str, user: User | None, **ctx):
    messages = request.session.pop("flash", []) if "session" in request.scope else []
    return templates.TemplateResponse(request, name, {"user": user, "messages": messages, **ctx})
