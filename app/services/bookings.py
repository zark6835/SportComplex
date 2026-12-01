"""Розклад і бронювання спортивних зон (ФВ-5.1 - ФВ-5.6).

Ключове правило (ФВ-5.3): бронювання або тренування зберігається лише тоді,
коли його часовий інтервал не перетинається з іншими активними записами
для тієї самої зони або того самого тренера.
"""
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Booking, Client, PayMethod, ServiceKind, TrainingSession, Zone
from app.services.errors import DomainError
from app.services.finance import register_payment


def intervals_overlap(a_start: datetime, a_end: datetime,
                      b_start: datetime, b_end: datetime) -> bool:
    """Півінтервали [start, end) перетинаються, якщо кожен починається до кінця іншого."""
    return a_start < b_end and b_start < a_end


def find_conflicts(db: Session, zone_id: int, start: datetime, end: datetime,
                   trainer_id: int | None = None, exclude_booking: int | None = None,
                   exclude_session: int | None = None) -> list[str]:
    conflicts = []
    bookings = db.scalars(select(Booking).where(
        Booking.zone_id == zone_id, Booking.status == "active",
        Booking.start < end, Booking.end > start))
    for b in bookings:
        if b.id != exclude_booking:
            conflicts.append(f"зону вже заброньовано {b.start:%H:%M}-{b.end:%H:%M} ({b.client.full_name})")

    sess_stmt = select(TrainingSession).where(
        TrainingSession.status != "cancelled",
        TrainingSession.start < end, TrainingSession.end > start)
    for s in db.scalars(sess_stmt):
        if s.id == exclude_session:
            continue
        if s.zone_id == zone_id:
            conflicts.append(f"у зоні тренування «{s.title}» {s.start:%H:%M}-{s.end:%H:%M}")
        elif trainer_id is not None and s.trainer_id == trainer_id:
            conflicts.append(f"тренер зайнятий: «{s.title}» {s.start:%H:%M}-{s.end:%H:%M}")
    return conflicts


def _validate_slot(zone: Zone, start: datetime, end: datetime, now: datetime) -> None:
    if end <= start:
        raise DomainError("Час завершення має бути пізнішим за час початку")
    if start < now - timedelta(minutes=5):
        raise DomainError("Не можна бронювати час у минулому")
    if start.date() != end.date() or start.hour < zone.open_hour or \
            (end.hour, end.minute) > (zone.close_hour, 0):
        raise DomainError(f"Зона «{zone.name}» працює з {zone.open_hour}:00 до {zone.close_hour}:00")


def create_booking(db: Session, zone: Zone, client: Client, start: datetime, end: datetime,
                   method: PayMethod | None = PayMethod.CASH, user_id: int | None = None,
                   now: datetime | None = None) -> Booking:
    now = now or datetime.now()
    _validate_slot(zone, start, end, now)
    if zone.requires_medical and (client.medical_cert_until is None
                                  or client.medical_cert_until < start.date()):
        raise DomainError("Для бронювання басейну потрібна чинна медична довідка")
    conflicts = find_conflicts(db, zone.id, start, end)
    if conflicts:
        raise DomainError("Інтервал зайнятий: " + "; ".join(conflicts))

    booking = Booking(zone=zone, client=client, start=start, end=end)
    db.add(booking)
    hours = (end - start).total_seconds() / 3600
    amount = round(float(zone.hourly_price) * hours, 2)
    if amount > 0 and method is not None:
        register_payment(db, amount, ServiceKind.BOOKING, method, client_id=client.id,
                         description=f"Бронювання «{zone.name}» {start:%d.%m %H:%M}", user_id=user_id)
    db.flush()
    return booking


def cancel_booking(db: Session, booking: Booking) -> None:
    if booking.status != "active":
        raise DomainError("Бронювання вже скасовано")
    booking.status = "cancelled"


def reschedule_booking(db: Session, booking: Booking, start: datetime, end: datetime,
                       now: datetime | None = None) -> None:
    now = now or datetime.now()
    _validate_slot(booking.zone, start, end, now)
    conflicts = find_conflicts(db, booking.zone_id, start, end, exclude_booking=booking.id)
    if conflicts:
        raise DomainError("Інтервал зайнятий: " + "; ".join(conflicts))
    booking.start, booking.end = start, end


def day_schedule(db: Session, day: date) -> dict[int, list[dict]]:
    """Єдиний розклад зон на день: {zone_id: [{start, end, title, kind}]} (ФВ-5.2)."""
    lo, hi = datetime.combine(day, time.min), datetime.combine(day + timedelta(days=1), time.min)
    result: dict[int, list[dict]] = {}
    for b in db.scalars(select(Booking).where(Booking.status == "active",
                                              Booking.start >= lo, Booking.start < hi)):
        result.setdefault(b.zone_id, []).append(
            {"id": b.id, "start": b.start, "end": b.end, "title": b.client.full_name, "kind": "booking"})
    for s in db.scalars(select(TrainingSession).where(TrainingSession.status != "cancelled",
                                                      TrainingSession.start >= lo,
                                                      TrainingSession.start < hi)):
        result.setdefault(s.zone_id, []).append(
            {"id": s.id, "start": s.start, "end": s.end,
             "title": f"{s.title} ({s.trainer.full_name.split()[0]})", "kind": "training"})
    for items in result.values():
        items.sort(key=lambda x: x["start"])
    return result


def free_slots(db: Session, zone: Zone, day: date, duration_min: int = 60,
               now: datetime | None = None) -> list[datetime]:
    """Вільні інтервали заданої тривалості для онлайн-бронювання (ФВ-5.6)."""
    now = now or datetime.now()
    slots = []
    t = datetime.combine(day, time(zone.open_hour))
    close = datetime.combine(day, time(zone.close_hour)) if zone.close_hour < 24 else \
        datetime.combine(day + timedelta(days=1), time.min)
    while t + timedelta(minutes=duration_min) <= close:
        end = t + timedelta(minutes=duration_min)
        if t >= now and not find_conflicts(db, zone.id, t, end):
            slots.append(t)
        t += timedelta(minutes=60)
    return slots
