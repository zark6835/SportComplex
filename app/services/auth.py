"""Автентифікація та рольовий доступ (ФВ-1.1 - ФВ-1.4, НФВ-1.1, НФВ-1.3)."""
from datetime import datetime, timedelta

import bcrypt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Role, User

MAX_FAILED_ATTEMPTS = 5
LOCK_MINUTES = 15
SESSION_TIMEOUT_MINUTES = 30


class AuthError(Exception):
    pass


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode(), password_hash.encode())


def authenticate(db: Session, username: str, password: str, now: datetime | None = None) -> User:
    """Перевіряє логін і пароль; після 5 невдалих спроб блокує запис на 15 хв."""
    now = now or datetime.now()
    user = db.scalar(select(User).where(User.username == username))
    if user is None or not user.is_active:
        raise AuthError("Невірний логін або пароль")
    if user.locked_until and user.locked_until > now:
        raise AuthError("Обліковий запис тимчасово заблоковано. Спробуйте пізніше")

    if not verify_password(password, user.password_hash):
        user.failed_attempts += 1
        if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_attempts = 0
            log(db, user.id, "account_locked", user.username)
        db.commit()
        raise AuthError("Невірний логін або пароль")

    user.failed_attempts = 0
    user.locked_until = None
    log(db, user.id, "login", user.username)
    db.commit()
    return user


# Матриця прав: які ролі мають доступ до якої функції (табл. 4.1 РГР з ОСА)
PERMISSIONS: dict[str, set[Role]] = {
    "clients": {Role.ADMIN, Role.MANAGER},
    "memberships.sell": {Role.ADMIN, Role.MANAGER},
    "visits.checkin": {Role.ADMIN, Role.MANAGER},
    "schedule.view": {Role.ADMIN, Role.MANAGER, Role.TRAINER, Role.CLIENT},
    "bookings.manage": {Role.ADMIN, Role.MANAGER},
    "bookings.self": {Role.CLIENT},
    "trainings.manage": {Role.MANAGER},
    "trainings.conduct": {Role.TRAINER},
    "inventory": {Role.ADMIN, Role.MANAGER},
    "payments": {Role.ADMIN, Role.MANAGER},
    "payments.reverse": {Role.MANAGER},
    "reports.daily": {Role.ADMIN, Role.MANAGER},
    "reports.analytics": {Role.MANAGER},
    "users.manage": {Role.MANAGER},
    "audit.view": {Role.MANAGER, Role.TECH},
    "cabinet": {Role.CLIENT},
}


def can(user: User, permission: str) -> bool:
    return user.role in PERMISSIONS.get(permission, set())


def log(db: Session, user_id: int | None, action: str, details: str = "") -> None:
    """Запис у журнал дій (НФВ-1.4). Записи журналу лише додаються."""
    db.add(AuditLog(user_id=user_id, action=action, details=details))
