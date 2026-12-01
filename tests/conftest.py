import os
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("SPORTCOMPLEX_DB", "sqlite://")

from app.database import Base, get_db  # noqa: E402
from app.models import (  # noqa: E402
    Client, EquipmentItem, MembershipMode, MembershipType, Role, Trainer, User, Zone,
)
from app.services.auth import hash_password  # noqa: E402

PASSWORD = "Test12345"


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    session.close()


@pytest.fixture
def world(db):
    """Мінімальний набір даних: зони, типи абонементів, тренер, клієнти, інвентар."""
    gym = Zone(name="Тренажерний зал", kind="gym", capacity=40, open_hour=7, close_hour=23)
    court = Zone(name="Корт №1", kind="court", capacity=4, open_hour=8, close_hour=22, hourly_price=300)
    pool = Zone(name="Басейн", kind="pool", capacity=6, open_hour=7, close_hour=22,
                requires_medical=True, hourly_price=250)
    unl = MembershipType(name="Безлімітний", mode=MembershipMode.UNLIMITED, duration_days=30,
                         price=1200, zones=[gym])
    m8 = MembershipType(name="8 відвідувань", mode=MembershipMode.MONTHLY, duration_days=30,
                        visits_limit=8, price=900, zones=[gym, pool])
    single = MembershipType(name="Разове", mode=MembershipMode.SINGLE, duration_days=1,
                            price=200, zones=[gym])
    trainer = Trainer(full_name="Гордієнко Віталій", specialization="Сила",
                      rate_individual=450, rate_group=350)
    alice = Client(full_name="Коваленко Олена", phone="+380671234567", card_number="SC000001",
                   consent=True)
    bob = Client(full_name="Шевченко Андрій", phone="+380501234567", card_number="SC000002",
                 consent=True, medical_cert_until=date.today() + timedelta(days=60))
    racket = EquipmentItem(inventory_number="INV-0001", name="Ракетка", category="Теніс",
                           deposit=800, rental_price=60)
    db.add_all([gym, court, pool, unl, m8, single, trainer, alice, bob, racket])
    db.commit()
    return dict(gym=gym, court=court, pool=pool, unl=unl, m8=m8, single=single,
                trainer=trainer, alice=alice, bob=bob, racket=racket)


def tomorrow_at(hour: int, minute: int = 0) -> datetime:
    return datetime.combine(date.today() + timedelta(days=1), datetime.min.time()).replace(
        hour=hour, minute=minute)


@pytest.fixture
def client(db, world):
    """HTTP-клієнт FastAPI з підміненою БД і користувачами всіх ролей."""
    from fastapi.testclient import TestClient
    from app.main import app

    world_trainer = world["trainer"]
    for username, role, extra in [("reception", Role.ADMIN, {}), ("manager", Role.MANAGER, {}),
                                  ("trainer", Role.TRAINER, {"trainer_id": world_trainer.id}),
                                  ("alice", Role.CLIENT, {"client_id": world["alice"].id})]:
        db.add(User(username=username, full_name=username, role=role,
                    password_hash=hash_password(PASSWORD), **extra))
    db.commit()

    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def login(c, username):
    return c.post("/login", data={"username": username, "password": PASSWORD},
                  follow_redirects=False)
