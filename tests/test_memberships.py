"""Модульні тести: клієнти, абонементи, перевірка доступу (ФВ-2, ФВ-3)."""
from datetime import date, datetime, timedelta

import pytest

from app.models import MembershipStatus, Payment, PayMethod, ServiceKind
from app.services import clients, memberships
from app.services.errors import DomainError


def test_register_client_normalizes_phone_and_issues_card(db, world):
    c = clients.register_client(db, "Мельник Анна", "067 555 11 22", consent=True)
    assert c.phone == "+380675551122"
    assert c.card_number.startswith("SC")


def test_register_client_requires_consent_and_unique_phone(db, world):
    with pytest.raises(DomainError, match="згода"):
        clients.register_client(db, "Мельник Анна", "+380675551122", consent=False)
    with pytest.raises(DomainError, match="уже зареєстрований"):
        clients.register_client(db, "Інша Особа", "+380671234567", consent=True)


def test_search_by_name_phone_and_card(db, world):
    assert [c.card_number for c in clients.search_clients(db, "коваленко")] == ["SC000001"]
    assert [c.card_number for c in clients.search_clients(db, "50123")] == ["SC000002"]
    assert [c.card_number for c in clients.search_clients(db, "SC000002")] == ["SC000002"]


def test_sell_membership_registers_payment(db, world):
    m = memberships.sell_membership(db, world["alice"], world["m8"], PayMethod.CARD)
    p = db.query(Payment).one()
    assert m.visits_left == 8
    assert m.end_date == date.today() + timedelta(days=29)
    assert float(p.amount) == 900 and p.service == ServiceKind.MEMBERSHIP


def test_check_in_decrements_visits(db, world):
    m = memberships.sell_membership(db, world["alice"], world["m8"], PayMethod.CASH)
    memberships.check_in(db, world["alice"], world["gym"])
    assert m.visits_left == 7


def test_unlimited_membership_does_not_count_visits(db, world):
    m = memberships.sell_membership(db, world["alice"], world["unl"], PayMethod.CASH)
    for _ in range(5):
        memberships.check_in(db, world["alice"], world["gym"])
    assert m.visits_left is None


def test_single_visit_can_be_used_once(db, world):
    memberships.sell_membership(db, world["alice"], world["single"], PayMethod.CASH)
    memberships.check_in(db, world["alice"], world["gym"])
    with pytest.raises(DomainError, match="не залишилось"):
        memberships.check_in(db, world["alice"], world["gym"])


def test_access_denied_for_zone_not_in_membership(db, world):
    memberships.sell_membership(db, world["alice"], world["unl"], PayMethod.CASH)
    result = memberships.check_access(db, world["alice"], world["court"])
    assert not result.allowed and "не включає" in result.reason


def test_expired_membership_is_rejected_and_marked(db, world):
    m = memberships.sell_membership(db, world["alice"], world["unl"], PayMethod.CASH,
                                    start=date.today() - timedelta(days=40))
    result = memberships.check_access(db, world["alice"], world["gym"])
    assert not result.allowed and "завершився" in result.reason
    assert m.status == MembershipStatus.EXPIRED


def test_pool_requires_medical_certificate(db, world):
    memberships.sell_membership(db, world["alice"], world["m8"], PayMethod.CASH)
    memberships.sell_membership(db, world["bob"], world["m8"], PayMethod.CASH)
    assert not memberships.check_access(db, world["alice"], world["pool"]).allowed
    assert memberships.check_access(db, world["bob"], world["pool"]).allowed


def test_freeze_extends_end_date_and_blocks_access(db, world):
    m = memberships.sell_membership(db, world["alice"], world["unl"], PayMethod.CASH)
    old_end = m.end_date
    memberships.freeze_membership(m, 10)
    assert m.end_date == old_end + timedelta(days=10)
    assert not memberships.check_access(db, world["alice"], world["gym"]).allowed


def test_single_visit_cannot_be_frozen(db, world):
    m = memberships.sell_membership(db, world["alice"], world["single"], PayMethod.CASH)
    with pytest.raises(DomainError):
        memberships.freeze_membership(m, 5)
