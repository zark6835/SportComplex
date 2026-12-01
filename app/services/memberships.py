"""Абонементи та відвідування (ФВ-3.1 - ФВ-3.5).

Режими відвідування відповідають варіанту завдання «Робота спорткомплексу»:
необмежений, місячний (з лімітом відвідувань) і разовий.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Client, Membership, MembershipMode, MembershipStatus, MembershipType,
    PayMethod, ServiceKind, Visit, Zone,
)
from app.services.errors import DomainError
from app.services.finance import register_payment


def sell_membership(db: Session, client: Client, mtype: MembershipType, method: PayMethod,
                    user_id: int | None = None, start: date | None = None) -> Membership:
    """Оформлення абонемента разом з реєстрацією платежу (одна транзакція)."""
    if not client.is_active:
        raise DomainError("Картку клієнта деактивовано")
    start = start or date.today()
    days = 1 if mtype.mode == MembershipMode.SINGLE else mtype.duration_days
    visits = 1 if mtype.mode == MembershipMode.SINGLE else mtype.visits_limit

    membership = Membership(client=client, type=mtype, start_date=start,
                            end_date=start + timedelta(days=days - 1), visits_left=visits)
    db.add(membership)
    service = ServiceKind.SINGLE_VISIT if mtype.mode == MembershipMode.SINGLE else ServiceKind.MEMBERSHIP
    register_payment(db, float(mtype.price), service, method, client_id=client.id,
                     description=f"Абонемент «{mtype.name}»", user_id=user_id)
    db.flush()
    return membership


@dataclass
class CheckResult:
    allowed: bool
    reason: str
    membership: Membership | None = None


def check_access(db: Session, client: Client, zone: Zone, today: date | None = None) -> CheckResult:
    """Автоматична перевірка права на відвідування зони (ФВ-3.3).

    Перевіряються: активність картки, медична довідка для басейну,
    наявність чинного абонемента, що включає зону, строк дії й залишок відвідувань.
    """
    today = today or date.today()
    if not client.is_active:
        return CheckResult(False, "Картку клієнта деактивовано")
    if zone.requires_medical and (client.medical_cert_until is None
                                  or client.medical_cert_until < today):
        return CheckResult(False, "Немає чинної медичної довідки для відвідування басейну")

    candidates = [m for m in client.memberships if zone in m.type.zones]
    if not candidates:
        return CheckResult(False, f"Жоден абонемент клієнта не включає зону «{zone.name}»")

    reasons = []
    for m in sorted(candidates, key=lambda m: m.end_date):
        if m.status == MembershipStatus.FROZEN and m.frozen_until and m.frozen_until >= today:
            reasons.append(f"абонемент №{m.id} заморожено до {m.frozen_until:%d.%m.%Y}")
            continue
        if m.end_date < today:
            m.status = MembershipStatus.EXPIRED
            reasons.append(f"строк дії абонемента №{m.id} завершився {m.end_date:%d.%m.%Y}")
            continue
        if m.start_date > today:
            reasons.append(f"абонемент №{m.id} діє з {m.start_date:%d.%m.%Y}")
            continue
        if m.visits_left is not None and m.visits_left <= 0:
            reasons.append(f"за абонементом №{m.id} не залишилось відвідувань")
            continue
        return CheckResult(True, "Доступ дозволено", m)
    return CheckResult(False, "Відмовлено: " + "; ".join(reasons))


def check_in(db: Session, client: Client, zone: Zone, now: datetime | None = None) -> Visit:
    """Відмітка відвідування зі списанням заняття (ФВ-3.4)."""
    now = now or datetime.now()
    result = check_access(db, client, zone, now.date())
    if not result.allowed:
        raise DomainError(result.reason)
    m = result.membership
    if m.visits_left is not None:
        m.visits_left -= 1
    visit = Visit(client=client, membership_id=m.id, zone=zone, ts=now)
    db.add(visit)
    db.flush()
    return visit


def freeze_membership(m: Membership, days: int, max_days: int = 30,
                      today: date | None = None) -> None:
    """Заморожування абонемента з подовженням строку дії (ФВ-3.5)."""
    today = today or date.today()
    if m.type.mode == MembershipMode.SINGLE:
        raise DomainError("Разове відвідування не можна заморозити")
    if not 1 <= days <= max_days:
        raise DomainError(f"Строк заморожування - від 1 до {max_days} днів")
    if m.status != MembershipStatus.ACTIVE:
        raise DomainError("Заморозити можна лише активний абонемент")
    m.status = MembershipStatus.FROZEN
    m.frozen_until = today + timedelta(days=days)
    m.end_date = m.end_date + timedelta(days=days)


def expiring_memberships(db: Session, within_days: int = 3, today: date | None = None):
    """Абонементи, що завершуються найближчими днями (для нагадувань, ФВ-3.6)."""
    today = today or date.today()
    stmt = select(Membership).where(
        Membership.status == MembershipStatus.ACTIVE,
        Membership.end_date >= today,
        Membership.end_date <= today + timedelta(days=within_days),
    )
    return list(db.scalars(stmt))
