"""Модульні тести: бронювання, тренування, оплата тренерів (ФВ-4, ФВ-5)."""
from datetime import date, datetime, timedelta

import pytest

from app.services import bookings, trainings
from app.services.errors import DomainError
from tests.conftest import tomorrow_at


@pytest.mark.parametrize("a, b, expected", [
    ((10, 11), (11, 12), False),   # суміжні інтервали не перетинаються
    ((10, 12), (11, 13), True),
    ((10, 13), (11, 12), True),    # вкладений інтервал
    ((12, 13), (10, 11), False),
])
def test_intervals_overlap(a, b, expected):
    d = datetime(2026, 12, 2)
    h = lambda x: d.replace(hour=x)
    assert bookings.intervals_overlap(h(a[0]), h(a[1]), h(b[0]), h(b[1])) is expected


def test_double_booking_is_impossible(db, world):
    """Ключова вимога ФВ-5.3: два бронювання однієї зони на той самий час."""
    bookings.create_booking(db, world["court"], world["alice"], tomorrow_at(18), tomorrow_at(19))
    with pytest.raises(DomainError, match="зайнятий"):
        bookings.create_booking(db, world["court"], world["bob"], tomorrow_at(18, 30), tomorrow_at(19, 30))
    # сусідній інтервал дозволено
    bookings.create_booking(db, world["court"], world["bob"], tomorrow_at(19), tomorrow_at(20))


def test_booking_outside_working_hours_or_in_past(db, world):
    with pytest.raises(DomainError, match="працює"):
        bookings.create_booking(db, world["court"], world["alice"], tomorrow_at(22), tomorrow_at(23))
    yesterday = datetime.now() - timedelta(days=1)
    with pytest.raises(DomainError, match="минулому"):
        bookings.create_booking(db, world["court"], world["alice"], yesterday, yesterday + timedelta(hours=1))


def test_cancelled_booking_frees_slot(db, world):
    b = bookings.create_booking(db, world["court"], world["alice"], tomorrow_at(10), tomorrow_at(11))
    bookings.cancel_booking(db, b)
    bookings.create_booking(db, world["court"], world["bob"], tomorrow_at(10), tomorrow_at(11))


def test_booking_conflicts_with_training(db, world):
    trainings.schedule_session(db, world["trainer"], world["court"], "Теніс", tomorrow_at(9), tomorrow_at(10))
    with pytest.raises(DomainError, match="тренування"):
        bookings.create_booking(db, world["court"], world["alice"], tomorrow_at(9), tomorrow_at(10))


def test_trainer_cannot_be_in_two_places(db, world):
    trainings.schedule_session(db, world["trainer"], world["gym"], "Сила", tomorrow_at(17), tomorrow_at(18))
    with pytest.raises(DomainError, match="тренер зайнятий"):
        trainings.schedule_session(db, world["trainer"], world["court"], "Теніс",
                                   tomorrow_at(17, 30), tomorrow_at(18, 30))


def test_free_slots_exclude_busy_hours(db, world):
    bookings.create_booking(db, world["court"], world["alice"], tomorrow_at(12), tomorrow_at(14))
    slots = [s.hour for s in bookings.free_slots(db, world["court"], tomorrow_at(0).date())]
    assert 12 not in slots and 13 not in slots and 11 in slots and 14 in slots


def test_group_size_limited_by_capacity(db, world):
    with pytest.raises(DomainError, match="Місткість"):
        trainings.schedule_session(db, world["trainer"], world["court"], "Теніс", tomorrow_at(9),
                                   tomorrow_at(10), max_participants=10)
    s = trainings.schedule_session(db, world["trainer"], world["court"], "Теніс", tomorrow_at(9),
                                   tomorrow_at(10), max_participants=1)
    trainings.enroll(db, s, world["alice"])
    with pytest.raises(DomainError, match="місця"):
        trainings.enroll(db, s, world["bob"])


def test_payroll_counts_only_confirmed_sessions(db, world):
    t = world["trainer"]
    start = datetime.now().replace(hour=8, minute=0, second=0, microsecond=0) - timedelta(days=1)
    group = trainings.schedule_session(db, t, world["gym"], "Група", start, start + timedelta(hours=1),
                                       now=start - timedelta(days=1))
    indiv = trainings.schedule_session(db, t, world["gym"], "Інд.", start + timedelta(hours=2),
                                       start + timedelta(hours=3, minutes=30), is_group=False,
                                       now=start - timedelta(days=1))
    trainings.schedule_session(db, t, world["gym"], "Не підтверджене", start + timedelta(hours=5),
                               start + timedelta(hours=6), now=start - timedelta(days=1))
    trainings.enroll(db, group, world["alice"])
    trainings.confirm_session(db, group, t, {world["alice"].id})
    trainings.confirm_session(db, indiv, t, set())
    report = trainings.trainer_payroll(db, t, start.date(), date.today())
    assert report["sessions"] == 2
    assert report["total"] == 350 * 1 + 450 * 1.5
