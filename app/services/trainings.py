"""Організація роботи тренерів (ФВ-4.1 - ФВ-4.4, ФВ-5.4)."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Client, Enrollment, PayMethod, ServiceKind, Trainer, TrainingSession, Zone,
)
from app.services.bookings import _validate_slot, find_conflicts
from app.services.errors import DomainError
from app.services.finance import register_payment


def schedule_session(db: Session, trainer: Trainer, zone: Zone, title: str, start: datetime,
                     end: datetime, is_group: bool = True, max_participants: int | None = None,
                     price: float = 0, now: datetime | None = None) -> TrainingSession:
    now = now or datetime.now()
    _validate_slot(zone, start, end, now)
    if not is_group:
        max_participants = 1
    elif max_participants is None:
        max_participants = zone.capacity
    if max_participants > zone.capacity:
        raise DomainError(f"Місткість зони «{zone.name}» - {zone.capacity} осіб")
    conflicts = find_conflicts(db, zone.id, start, end, trainer_id=trainer.id)
    if conflicts:
        raise DomainError("Неможливо запланувати: " + "; ".join(conflicts))
    s = TrainingSession(trainer=trainer, zone=zone, title=title, start=start, end=end,
                        is_group=is_group, max_participants=max_participants, price=price)
    db.add(s)
    db.flush()
    return s


def enroll(db: Session, session: TrainingSession, client: Client,
           method: PayMethod | None = PayMethod.CASH, user_id: int | None = None) -> Enrollment:
    if session.status != "planned":
        raise DomainError("Запис можливий лише на заплановане заняття")
    if any(e.client_id == client.id for e in session.enrollments):
        raise DomainError("Клієнт уже записаний на це заняття")
    if len(session.enrollments) >= session.max_participants:
        raise DomainError("Усі місця на занятті зайняті")
    if session.zone.requires_medical and (client.medical_cert_until is None
                                          or client.medical_cert_until < session.start.date()):
        raise DomainError("Для занять у басейні потрібна чинна медична довідка")
    e = Enrollment(session=session, client=client)
    db.add(e)
    if float(session.price) > 0 and method is not None:
        register_payment(db, float(session.price), ServiceKind.TRAINING, method,
                         client_id=client.id, description=f"Тренування «{session.title}»",
                         user_id=user_id)
    db.flush()
    return e


def confirm_session(db: Session, session: TrainingSession, trainer: Trainer,
                    attended_client_ids: set[int], now: datetime | None = None) -> None:
    """Підтвердження проведення заняття тренером і відмітка відвідуваності."""
    now = now or datetime.now()
    if session.trainer_id != trainer.id:
        raise DomainError("Підтвердити заняття може лише тренер, який його проводив")
    if session.status != "planned":
        raise DomainError("Заняття вже підтверджено або скасовано")
    if session.start > now:
        raise DomainError("Не можна підтвердити заняття, яке ще не почалося")
    for e in session.enrollments:
        e.attended = e.client_id in attended_client_ids
    session.status = "done"


def trainer_payroll(db: Session, trainer: Trainer, date_from: date, date_to: date) -> dict:
    """Розрахунок оплати тренеру за період на основі підтверджених занять."""
    lo = datetime.combine(date_from, time.min)
    hi = datetime.combine(date_to + timedelta(days=1), time.min)
    sessions = list(db.scalars(select(TrainingSession).where(
        TrainingSession.trainer_id == trainer.id, TrainingSession.status == "done",
        TrainingSession.start >= lo, TrainingSession.start < hi).order_by(TrainingSession.start)))
    total = Decimal("0")
    rows = []
    for s in sessions:
        hours = Decimal(str((s.end - s.start).total_seconds() / 3600))
        rate = Decimal(str(s.trainer.rate_group if s.is_group else s.trainer.rate_individual))
        amount = (rate * hours).quantize(Decimal("0.01"))
        total += amount
        rows.append({"session": s, "hours": float(hours), "rate": float(rate),
                     "attended": sum(e.attended for e in s.enrollments), "amount": float(amount)})
    return {"trainer": trainer, "rows": rows, "sessions": len(rows), "total": float(total)}
