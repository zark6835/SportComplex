"""Фінансовий облік і звітність (ФВ-6.4 - ФВ-6.6)."""
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Booking, Payment, PayMethod, ServiceKind, TrainingSession, Visit, Zone,
)
from app.services.errors import DomainError

SERVICE_LABELS = {
    ServiceKind.MEMBERSHIP: "Абонементи",
    ServiceKind.SINGLE_VISIT: "Разові відвідування",
    ServiceKind.BOOKING: "Бронювання зон",
    ServiceKind.TRAINING: "Тренування",
    ServiceKind.RENTAL: "Прокат інвентарю",
}
METHOD_LABELS = {PayMethod.CASH: "Готівка", PayMethod.CARD: "Картка", PayMethod.ONLINE: "Онлайн"}


def register_payment(db: Session, amount: float, service: ServiceKind, method: PayMethod,
                     client_id: int | None = None, description: str = "",
                     user_id: int | None = None) -> Payment:
    if amount <= 0:
        raise DomainError("Сума платежу має бути додатною")
    p = Payment(amount=round(amount, 2), service=service, method=method, client_id=client_id,
                description=description, created_by=user_id)
    db.add(p)
    return p


def reverse_payment(db: Session, payment: Payment, comment: str) -> None:
    """Сторнування платежу керівником; видаляти платежі заборонено."""
    if payment.reversed:
        raise DomainError("Платіж уже сторновано")
    if len(comment.strip()) < 5:
        raise DomainError("Для сторнування потрібен коментар (не менше 5 символів)")
    payment.reversed = True
    payment.reversal_comment = comment.strip()


def _payments(db: Session, date_from: date, date_to: date) -> list[Payment]:
    lo = datetime.combine(date_from, time.min)
    hi = datetime.combine(date_to + timedelta(days=1), time.min)
    return list(db.scalars(select(Payment).where(Payment.created_at >= lo, Payment.created_at < hi,
                                                 Payment.reversed.is_(False))))


def revenue_report(db: Session, date_from: date, date_to: date | None = None) -> dict:
    """Звіт про виручку за день або період з розподілом за послугами і способами оплати."""
    date_to = date_to or date_from
    payments = _payments(db, date_from, date_to)
    by_service: dict[str, float] = defaultdict(float)
    by_method: dict[str, float] = defaultdict(float)
    by_day: dict[date, float] = defaultdict(float)
    for p in payments:
        by_service[SERVICE_LABELS[p.service]] += float(p.amount)
        by_method[METHOD_LABELS[p.method]] += float(p.amount)
        by_day[p.created_at.date()] += float(p.amount)
    total = round(sum(float(p.amount) for p in payments), 2)
    return {
        "date_from": date_from, "date_to": date_to, "count": len(payments), "total": total,
        "by_service": dict(sorted(by_service.items(), key=lambda kv: -kv[1])),
        "by_method": dict(by_method),
        "by_day": dict(sorted(by_day.items())),
    }


def popular_services(db: Session, date_from: date, date_to: date) -> list[dict]:
    """Звіт про найпопулярніші послуги (варіант завдання: «детальний звіт
    про найбільш популярні послуги»): кількість використань і виручка."""
    lo = datetime.combine(date_from, time.min)
    hi = datetime.combine(date_to + timedelta(days=1), time.min)
    usage: Counter[str] = Counter()
    for v in db.scalars(select(Visit).where(Visit.ts >= lo, Visit.ts < hi)):
        usage[f"Відвідування: {v.zone.name}"] += 1
    for b in db.scalars(select(Booking).where(Booking.status == "active",
                                              Booking.start >= lo, Booking.start < hi)):
        usage[f"Бронювання: {b.zone.name}"] += 1
    for s in db.scalars(select(TrainingSession).where(TrainingSession.status != "cancelled",
                                                      TrainingSession.start >= lo,
                                                      TrainingSession.start < hi)):
        usage[f"Тренування: {s.title}"] += len(s.enrollments)
    total = sum(usage.values()) or 1
    return [{"service": k, "count": c, "share": round(100 * c / total, 1)}
            for k, c in usage.most_common()]


def zone_load(db: Session, date_from: date, date_to: date) -> list[dict]:
    """Завантаженість зон: частка заброньованих годин від годин роботи."""
    days = (date_to - date_from).days + 1
    lo = datetime.combine(date_from, time.min)
    hi = datetime.combine(date_to + timedelta(days=1), time.min)
    rows = []
    for z in db.scalars(select(Zone).order_by(Zone.id)):
        busy = 0.0
        for b in db.scalars(select(Booking).where(Booking.zone_id == z.id, Booking.status == "active",
                                                  Booking.start >= lo, Booking.start < hi)):
            busy += (b.end - b.start).total_seconds() / 3600
        for s in db.scalars(select(TrainingSession).where(
                TrainingSession.zone_id == z.id, TrainingSession.status != "cancelled",
                TrainingSession.start >= lo, TrainingSession.start < hi)):
            busy += (s.end - s.start).total_seconds() / 3600
        capacity_hours = (z.close_hour - z.open_hour) * days
        rows.append({"zone": z.name, "busy_hours": round(busy, 1),
                     "load": round(100 * busy / capacity_hours, 1) if capacity_hours else 0})
    return rows
