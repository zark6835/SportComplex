"""Рецепція: клієнти, абонементи, відмітка відвідувань."""
from datetime import date

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import flash, render, require
from app.models import (
    Booking, Client, Enrollment, Membership, MembershipType, Payment, PayMethod, Rental, User,
    Visit, Zone,
)
from app.services import auth, clients as client_svc, memberships
from app.services.errors import DomainError

router = APIRouter()


@router.get("/clients")
def client_list(request: Request, q: str = "", user: User = Depends(require("clients")),
                db: Session = Depends(get_db)):
    return render(request, "clients.html", user, clients=client_svc.search_clients(db, q), q=q)


@router.post("/clients")
def client_create(request: Request, full_name: str = Form(...), phone: str = Form(...),
                  email: str = Form(""), birth_date: str = Form(""), consent: bool = Form(False),
                  user: User = Depends(require("clients")), db: Session = Depends(get_db)):
    try:
        c = client_svc.register_client(db, full_name, phone, email,
                                       date.fromisoformat(birth_date) if birth_date else None, consent)
        auth.log(db, user.id, "client_create", f"{c.card_number} {c.full_name}")
        db.commit()
    except DomainError as e:
        db.rollback()
        flash(request, str(e), "error")
        return RedirectResponse("/clients", status_code=303)
    flash(request, f"Клієнта зареєстровано, картка {c.card_number}")
    return RedirectResponse(f"/clients/{c.id}", status_code=303)


@router.get("/clients/{client_id}")
def client_card(request: Request, client_id: int, user: User = Depends(require("clients")),
                db: Session = Depends(get_db)):
    c = db.get(Client, client_id)
    if c is None:
        flash(request, "Клієнта не знайдено", "error")
        return RedirectResponse("/clients", status_code=303)
    ctx = dict(
        client=c,
        memberships=sorted(c.memberships, key=lambda m: m.end_date, reverse=True),
        visits=sorted(c.visits, key=lambda v: v.ts, reverse=True)[:10],
        bookings=list(db.scalars(select(Booking).where(Booking.client_id == c.id)
                                 .order_by(Booking.start.desc()).limit(10))),
        enrollments=list(db.scalars(select(Enrollment).where(Enrollment.client_id == c.id))),
        rentals=list(db.scalars(select(Rental).where(Rental.client_id == c.id)
                                .order_by(Rental.issued_at.desc()).limit(10))),
        payments=list(db.scalars(select(Payment).where(Payment.client_id == c.id)
                                 .order_by(Payment.created_at.desc()).limit(10))),
        types=list(db.scalars(select(MembershipType).order_by(MembershipType.price))),
        zones=list(db.scalars(select(Zone).order_by(Zone.id))),
        today=date.today(),
    )
    return render(request, "client_card.html", user, **ctx)


@router.post("/clients/{client_id}/memberships")
def membership_sell(request: Request, client_id: int, type_id: int = Form(...),
                    method: PayMethod = Form(PayMethod.CASH),
                    user: User = Depends(require("memberships.sell")), db: Session = Depends(get_db)):
    c, t = db.get(Client, client_id), db.get(MembershipType, type_id)
    try:
        m = memberships.sell_membership(db, c, t, method, user_id=user.id)
        auth.log(db, user.id, "membership_sell", f"{c.card_number}: {t.name}, {t.price} грн")
        db.commit()
        flash(request, f"Оформлено «{t.name}» до {m.end_date:%d.%m.%Y}, оплачено {t.price} грн")
    except DomainError as e:
        db.rollback()
        flash(request, str(e), "error")
    return RedirectResponse(f"/clients/{client_id}", status_code=303)


@router.post("/memberships/{membership_id}/freeze")
def membership_freeze(request: Request, membership_id: int, days: int = Form(...),
                      user: User = Depends(require("memberships.sell")), db: Session = Depends(get_db)):
    m = db.get(Membership, membership_id)
    try:
        memberships.freeze_membership(m, days)
        auth.log(db, user.id, "membership_freeze", f"#{m.id} на {days} дн.")
        db.commit()
        flash(request, f"Абонемент заморожено до {m.frozen_until:%d.%m.%Y}")
    except DomainError as e:
        db.rollback()
        flash(request, str(e), "error")
    return RedirectResponse(f"/clients/{m.client_id}", status_code=303)


@router.post("/clients/{client_id}/medical")
def medical_update(request: Request, client_id: int, valid_until: str = Form(...),
                   user: User = Depends(require("clients")), db: Session = Depends(get_db)):
    c = db.get(Client, client_id)
    c.medical_cert_until = date.fromisoformat(valid_until)
    auth.log(db, user.id, "medical_update", f"{c.card_number} до {valid_until}")
    db.commit()
    flash(request, "Дані медичної довідки оновлено")
    return RedirectResponse(f"/clients/{client_id}", status_code=303)


@router.post("/clients/{client_id}/deactivate")
def client_deactivate(request: Request, client_id: int, user: User = Depends(require("clients")),
                      db: Session = Depends(get_db)):
    c = db.get(Client, client_id)
    client_svc.deactivate_client(db, c)
    auth.log(db, user.id, "client_deactivate", c.card_number)
    db.commit()
    flash(request, "Картку клієнта деактивовано; історію операцій збережено")
    return RedirectResponse(f"/clients/{client_id}", status_code=303)


@router.get("/checkin")
def checkin_form(request: Request, q: str = "", user: User = Depends(require("visits.checkin")),
                 db: Session = Depends(get_db)):
    found = client_svc.search_clients(db, q, limit=8) if q else []
    zones = list(db.scalars(select(Zone).order_by(Zone.id)))
    return render(request, "checkin.html", user, q=q, found=found, zones=zones,
                  result=request.session.pop("checkin_result", None))


@router.post("/checkin")
def checkin(request: Request, client_id: int = Form(...), zone_id: int = Form(...),
            user: User = Depends(require("visits.checkin")), db: Session = Depends(get_db)):
    c, z = db.get(Client, client_id), db.get(Zone, zone_id)
    try:
        v = memberships.check_in(db, c, z)
        auth.log(db, user.id, "visit_checkin", f"{c.card_number} -> {z.name}")
        db.commit()
        m = db.get(Membership, v.membership_id)
        left = "без обмежень" if m.visits_left is None else m.visits_left
        request.session["checkin_result"] = {
            "ok": True, "client": c.full_name, "zone": z.name,
            "text": f"Доступ дозволено. Абонемент «{m.type.name}» діє до {m.end_date:%d.%m.%Y}, "
                    f"залишок відвідувань: {left}"}
    except DomainError as e:
        db.commit()   # зберігаємо, наприклад, зміну статусу простроченого абонемента
        request.session["checkin_result"] = {"ok": False, "client": c.full_name, "zone": z.name,
                                             "text": str(e)}
    return RedirectResponse(f"/checkin?q={c.card_number}", status_code=303)
