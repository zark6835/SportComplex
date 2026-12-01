"""Модульні тести: інвентар, прокат, платежі та звіти (ФВ-6)."""
from datetime import date, datetime, timedelta

import pytest

from app.models import ItemCondition, ItemStatus, PayMethod, ServiceKind, SupplyRequest
from app.services import finance, inventory, memberships
from app.services.errors import DomainError


def test_issue_and_return_item_in_good_condition(db, world):
    r = inventory.issue_item(db, world["racket"], world["alice"], hours=2)
    assert world["racket"].status == ItemStatus.RENTED
    res = inventory.return_item(db, r, ItemCondition.GOOD)
    assert world["racket"].status == ItemStatus.AVAILABLE
    assert res["deposit_back"] == 800


def test_rented_item_cannot_be_issued_twice(db, world):
    inventory.issue_item(db, world["racket"], world["alice"])
    with pytest.raises(DomainError, match="недоступний"):
        inventory.issue_item(db, world["racket"], world["bob"])


def test_broken_item_goes_to_repair_and_keeps_deposit(db, world):
    r = inventory.issue_item(db, world["racket"], world["alice"])
    res = inventory.return_item(db, r, ItemCondition.BROKEN)
    assert world["racket"].status == ItemStatus.REPAIR
    assert res["deposit_back"] == 0
    assert db.query(SupplyRequest).filter_by(kind="repair").count() == 1


def test_overdue_rental_detected(db, world):
    past = datetime.now() - timedelta(hours=5)
    inventory.issue_item(db, world["racket"], world["alice"], hours=1, now=past)
    assert len(inventory.overdue_rentals(db)) == 1


def test_payment_must_be_positive():
    with pytest.raises(DomainError):
        finance.register_payment(None, 0, ServiceKind.RENTAL, PayMethod.CASH)


def test_reverse_requires_comment_and_excludes_from_report(db, world):
    memberships.sell_membership(db, world["alice"], world["unl"], PayMethod.CASH)
    p = memberships.sell_membership(db, world["bob"], world["m8"], PayMethod.CARD)
    db.commit()
    payment = db.query(finance.Payment).filter_by(client_id=world["bob"].id).one()
    with pytest.raises(DomainError):
        finance.reverse_payment(db, payment, "")
    finance.reverse_payment(db, payment, "Помилкове оформлення")
    report = finance.revenue_report(db, date.today())
    assert report["total"] == 1200 and report["count"] == 1


def test_revenue_report_groups_by_service_and_method(db, world):
    memberships.sell_membership(db, world["alice"], world["unl"], PayMethod.CASH)
    memberships.sell_membership(db, world["bob"], world["single"], PayMethod.CARD)
    inventory.issue_item(db, world["racket"], world["bob"], hours=2, method=PayMethod.CARD)
    db.commit()
    rep = finance.revenue_report(db, date.today())
    assert rep["total"] == 1200 + 200 + 120
    assert rep["by_service"] == {"Абонементи": 1200, "Разові відвідування": 200, "Прокат інвентарю": 120}
    assert rep["by_method"] == {"Готівка": 1200, "Картка": 320}


def test_popular_services_ranked_by_usage(db, world):
    memberships.sell_membership(db, world["alice"], world["unl"], PayMethod.CASH)
    for _ in range(3):
        memberships.check_in(db, world["alice"], world["gym"])
    db.commit()
    top = finance.popular_services(db, date.today(), date.today())
    assert top[0]["service"] == "Відвідування: Тренажерний зал" and top[0]["count"] == 3
