"""ORM-моделі інформаційної системи SportComplex.

Сутності відповідають інформаційним об'єктам, визначеним у РГР з ОСА (п. 1.4):
Client, Membership, SportZone, Booking, Trainer, TrainingSession,
TrainingEnrollment, InventoryItem, Rental, Payment, SupplyRequest, User.
"""
from __future__ import annotations

import enum
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Boolean, Column, Date, DateTime, Enum, ForeignKey, Integer, Numeric,
    String, Table, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Role(str, enum.Enum):
    ADMIN = "admin"          # адміністратор рецепції
    MANAGER = "manager"      # керівник спорткомплексу
    TRAINER = "trainer"      # тренер
    CLIENT = "client"        # клієнт (особистий кабінет)
    TECH = "tech"            # технічний адміністратор


class MembershipMode(str, enum.Enum):
    UNLIMITED = "unlimited"  # необмежений: строк дії без ліміту відвідувань
    MONTHLY = "monthly"      # місячний: фіксована кількість відвідувань
    SINGLE = "single"        # разовий: одне відвідування


class MembershipStatus(str, enum.Enum):
    ACTIVE = "active"
    FROZEN = "frozen"
    EXPIRED = "expired"


class ServiceKind(str, enum.Enum):
    MEMBERSHIP = "membership"
    SINGLE_VISIT = "single_visit"
    BOOKING = "booking"
    TRAINING = "training"
    RENTAL = "rental"


class PayMethod(str, enum.Enum):
    CASH = "cash"
    CARD = "card"
    ONLINE = "online"


class ItemStatus(str, enum.Enum):
    AVAILABLE = "available"
    RENTED = "rented"
    REPAIR = "repair"


class ItemCondition(str, enum.Enum):
    GOOD = "good"
    WORN = "worn"
    BROKEN = "broken"


membership_type_zones = Table(
    "membership_type_zones",
    Base.metadata,
    Column("type_id", ForeignKey("membership_types.id"), primary_key=True),
    Column("zone_id", ForeignKey("zones.id"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    full_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[Role] = mapped_column(Enum(Role))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    client_id: Mapped[Optional[int]] = mapped_column(ForeignKey("clients.id"), nullable=True)
    trainer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("trainers.id"), nullable=True)

    client: Mapped[Optional["Client"]] = relationship()
    trainer: Mapped[Optional["Trainer"]] = relationship()


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120), index=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True)
    email: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    birth_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    card_number: Mapped[str] = mapped_column(String(12), unique=True)
    medical_cert_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    consent: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    memberships: Mapped[list["Membership"]] = relationship(back_populates="client")
    visits: Mapped[list["Visit"]] = relationship(back_populates="client")


class Zone(Base):
    __tablename__ = "zones"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    kind: Mapped[str] = mapped_column(String(30))          # gym / court / pool / sauna / massage
    capacity: Mapped[int] = mapped_column(Integer, default=1)
    open_hour: Mapped[int] = mapped_column(Integer, default=7)
    close_hour: Mapped[int] = mapped_column(Integer, default=23)
    requires_medical: Mapped[bool] = mapped_column(Boolean, default=False)
    hourly_price: Mapped[float] = mapped_column(Numeric(10, 2), default=0)


class MembershipType(Base):
    __tablename__ = "membership_types"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    mode: Mapped[MembershipMode] = mapped_column(Enum(MembershipMode))
    duration_days: Mapped[int] = mapped_column(Integer, default=30)
    visits_limit: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    price: Mapped[float] = mapped_column(Numeric(10, 2))

    zones: Mapped[list[Zone]] = relationship(secondary=membership_type_zones)


class Membership(Base):
    __tablename__ = "memberships"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"))
    type_id: Mapped[int] = mapped_column(ForeignKey("membership_types.id"))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    visits_left: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[MembershipStatus] = mapped_column(
        Enum(MembershipStatus), default=MembershipStatus.ACTIVE)
    frozen_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    client: Mapped[Client] = relationship(back_populates="memberships")
    type: Mapped[MembershipType] = relationship()


class Visit(Base):
    __tablename__ = "visits"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"))
    membership_id: Mapped[Optional[int]] = mapped_column(ForeignKey("memberships.id"), nullable=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"))
    ts: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    client: Mapped[Client] = relationship(back_populates="visits")
    zone: Mapped[Zone] = relationship()


class Trainer(Base):
    __tablename__ = "trainers"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    specialization: Mapped[str] = mapped_column(String(80))
    phone: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    rate_individual: Mapped[float] = mapped_column(Numeric(10, 2))
    rate_group: Mapped[float] = mapped_column(Numeric(10, 2))


class Booking(Base):
    """Бронювання спортивної зони клієнтом (корт, доріжка басейну тощо)."""
    __tablename__ = "bookings"

    id: Mapped[int] = mapped_column(primary_key=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"))
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"))
    start: Mapped[datetime] = mapped_column(DateTime, index=True)
    end: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="active")   # active / cancelled
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    zone: Mapped[Zone] = relationship()
    client: Mapped[Client] = relationship()


class TrainingSession(Base):
    __tablename__ = "training_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    trainer_id: Mapped[int] = mapped_column(ForeignKey("trainers.id"))
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id"))
    title: Mapped[str] = mapped_column(String(80))
    is_group: Mapped[bool] = mapped_column(Boolean, default=True)
    start: Mapped[datetime] = mapped_column(DateTime, index=True)
    end: Mapped[datetime] = mapped_column(DateTime)
    max_participants: Mapped[int] = mapped_column(Integer, default=10)
    price: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    status: Mapped[str] = mapped_column(String(20), default="planned")  # planned / done / cancelled

    trainer: Mapped[Trainer] = relationship()
    zone: Mapped[Zone] = relationship()
    enrollments: Mapped[list["Enrollment"]] = relationship(
        back_populates="session", cascade="all, delete-orphan")


class Enrollment(Base):
    __tablename__ = "enrollments"
    __table_args__ = (UniqueConstraint("session_id", "client_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("training_sessions.id"))
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"))
    attended: Mapped[bool] = mapped_column(Boolean, default=False)

    session: Mapped[TrainingSession] = relationship(back_populates="enrollments")
    client: Mapped[Client] = relationship()


class EquipmentItem(Base):
    __tablename__ = "equipment"

    id: Mapped[int] = mapped_column(primary_key=True)
    inventory_number: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(40))
    condition: Mapped[ItemCondition] = mapped_column(Enum(ItemCondition), default=ItemCondition.GOOD)
    status: Mapped[ItemStatus] = mapped_column(Enum(ItemStatus), default=ItemStatus.AVAILABLE)
    deposit: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    rental_price: Mapped[float] = mapped_column(Numeric(10, 2), default=0)


class Rental(Base):
    __tablename__ = "rentals"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("equipment.id"))
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"))
    issued_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    due_at: Mapped[datetime] = mapped_column(DateTime)
    returned_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    deposit: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    condition_on_return: Mapped[Optional[ItemCondition]] = mapped_column(
        Enum(ItemCondition), nullable=True)

    item: Mapped[EquipmentItem] = relationship()
    client: Mapped[Client] = relationship()

    @property
    def is_overdue(self) -> bool:
        return self.returned_at is None and datetime.now() > self.due_at


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[Optional[int]] = mapped_column(ForeignKey("clients.id"), nullable=True)
    amount: Mapped[float] = mapped_column(Numeric(10, 2))
    service: Mapped[ServiceKind] = mapped_column(Enum(ServiceKind))
    method: Mapped[PayMethod] = mapped_column(Enum(PayMethod), default=PayMethod.CASH)
    description: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    reversed: Mapped[bool] = mapped_column(Boolean, default=False)
    reversal_comment: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    client: Mapped[Optional[Client]] = relationship()


class SupplyRequest(Base):
    __tablename__ = "supply_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))            # purchase / repair
    item_name: Mapped[str] = mapped_column(String(80))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    supplier: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(20), default="new")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(50))
    details: Mapped[str] = mapped_column(Text, default="")
    ts: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
