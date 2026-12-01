"""Облік інвентарю та прокату (ФВ-6.1 - ФВ-6.3)."""
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Client, EquipmentItem, ItemCondition, ItemStatus, PayMethod, Rental,
    ServiceKind, SupplyRequest,
)
from app.services.errors import DomainError
from app.services.finance import register_payment


def issue_item(db: Session, item: EquipmentItem, client: Client, hours: int = 2,
               method: PayMethod = PayMethod.CASH, user_id: int | None = None,
               now: datetime | None = None) -> Rental:
    """Видача інвентарю клієнту із заставою та оплатою прокату."""
    now = now or datetime.now()
    if item.status != ItemStatus.AVAILABLE:
        raise DomainError(f"Інвентар {item.inventory_number} недоступний для видачі")
    if item.condition == ItemCondition.BROKEN:
        raise DomainError("Несправний інвентар не можна видавати")
    if not 1 <= hours <= 12:
        raise DomainError("Строк прокату - від 1 до 12 годин")
    open_rentals = db.scalars(select(Rental).where(Rental.client_id == client.id,
                                                   Rental.returned_at.is_(None))).all()
    if any(r.is_overdue for r in open_rentals):
        raise DomainError("У клієнта є прострочене повернення інвентарю")

    rental = Rental(item=item, client=client, issued_at=now,
                    due_at=now + timedelta(hours=hours), deposit=item.deposit)
    item.status = ItemStatus.RENTED
    db.add(rental)
    amount = float(item.rental_price) * hours
    if amount > 0:
        register_payment(db, amount, ServiceKind.RENTAL, method, client_id=client.id,
                         description=f"Прокат {item.name} ({item.inventory_number}), {hours} год",
                         user_id=user_id)
    db.flush()
    return rental


def return_item(db: Session, rental: Rental, condition: ItemCondition,
                now: datetime | None = None) -> dict:
    """Повернення інвентарю з перевіркою стану.

    Застава повертається повністю, якщо річ справна; у разі поломки застава
    утримується, а на ремонт автоматично формується заявка постачальнику.
    """
    now = now or datetime.now()
    if rental.returned_at is not None:
        raise DomainError("Інвентар уже повернено")
    rental.returned_at = now
    rental.condition_on_return = condition
    item = rental.item
    item.condition = condition
    overdue_hours = max(0, int((now - rental.due_at).total_seconds() // 3600))

    if condition == ItemCondition.BROKEN:
        item.status = ItemStatus.REPAIR
        deposit_back = 0.0
        db.add(SupplyRequest(kind="repair", item_name=f"{item.name} ({item.inventory_number})"))
    else:
        item.status = ItemStatus.AVAILABLE
        deposit_back = float(rental.deposit)
    return {"deposit_back": deposit_back, "overdue_hours": overdue_hours}


def overdue_rentals(db: Session, now: datetime | None = None) -> list[Rental]:
    now = now or datetime.now()
    return list(db.scalars(select(Rental).where(Rental.returned_at.is_(None),
                                                Rental.due_at < now).order_by(Rental.due_at)))


def stock_summary(db: Session) -> list[dict]:
    """Залишки за категоріями: усього / доступно / у прокаті / у ремонті."""
    summary: dict[str, dict] = {}
    for item in db.scalars(select(EquipmentItem)):
        row = summary.setdefault(item.name, {"name": item.name, "category": item.category,
                                             "total": 0, "available": 0, "rented": 0, "repair": 0})
        row["total"] += 1
        row[item.status.value] += 1
    return sorted(summary.values(), key=lambda r: (r["category"], r["name"]))
