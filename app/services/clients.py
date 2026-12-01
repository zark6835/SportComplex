"""Керування клієнтами (ФВ-2.1 - ФВ-2.4)."""
import re
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Client
from app.services.errors import DomainError

PHONE_RE = re.compile(r"^\+380\d{9}$")


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    if digits.startswith("0") and len(digits) == 10:
        digits = "38" + digits
    return "+" + digits


def next_card_number(db: Session) -> str:
    last = db.scalar(select(func.max(Client.id))) or 0
    return f"SC{last + 1:06d}"


def register_client(db: Session, full_name: str, phone: str, email: str | None = None,
                    birth_date: date | None = None, consent: bool = False) -> Client:
    full_name = full_name.strip()
    if len(full_name.split()) < 2:
        raise DomainError("Вкажіть прізвище та ім'я клієнта")
    phone = normalize_phone(phone)
    if not PHONE_RE.match(phone):
        raise DomainError("Телефон має бути у форматі +380XXXXXXXXX")
    if not consent:
        raise DomainError("Потрібна згода клієнта на обробку персональних даних")
    if db.scalar(select(Client).where(Client.phone == phone)):
        raise DomainError("Клієнт з таким телефоном уже зареєстрований")

    client = Client(full_name=full_name, phone=phone, email=email or None,
                    birth_date=birth_date, consent=True, card_number=next_card_number(db))
    db.add(client)
    db.flush()
    return client


def search_clients(db: Session, query: str, limit: int = 50) -> list[Client]:
    """Пошук за ПІБ, телефоном або номером клубної картки."""
    q = query.strip()
    stmt = select(Client).order_by(Client.full_name).limit(limit)
    if q:
        like = f"%{q.lower()}%"
        digits = re.sub(r"\D", "", q)
        conds = [func.lower(Client.full_name).like(like), func.lower(Client.card_number).like(like)]
        if len(digits) >= 3:
            conds.append(Client.phone.like(f"%{digits}%"))
        stmt = stmt.where(or_(*conds))
    return list(db.scalars(stmt))


def deactivate_client(db: Session, client: Client) -> None:
    """Деактивація картки без видалення історії операцій."""
    client.is_active = False
