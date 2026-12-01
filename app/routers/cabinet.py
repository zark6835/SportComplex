"""Особистий кабінет клієнта: абонементи, історія, онлайн-бронювання."""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import flash, render, require
from app.models import Booking, Enrollment, PayMethod, TrainingSession, User, Zone
from app.services import auth, bookings, trainings
from app.services.errors import DomainError

router = APIRouter()


@router.get("/cabinet")
def cabinet(request: Request, zone_id: int | None = None, day: str | None = None,
            user: User = Depends(require("cabinet")), db: Session = Depends(get_db)):
    c = user.client
    zones = list(db.scalars(select(Zone).where(Zone.hourly_price > 0).order_by(Zone.id)))
    d = date.fromisoformat(day) if day else date.today() + timedelta(days=1)
    zone = db.get(Zone, zone_id) if zone_id else zones[0]
    upcoming = list(db.scalars(select(TrainingSession).where(
        TrainingSession.status == "planned", TrainingSession.start > datetime.now(),
        TrainingSession.is_group.is_(True)).order_by(TrainingSession.start).limit(8)))
    return render(
        request, "cabinet.html", user, client=c, zones=zones, zone=zone, day=d,
        slots=bookings.free_slots(db, zone, d),
        memberships=sorted(c.memberships, key=lambda m: m.end_date, reverse=True),
        visits=sorted(c.visits, key=lambda v: v.ts, reverse=True)[:8],
        my_bookings=list(db.scalars(select(Booking).where(
            Booking.client_id == c.id, Booking.status == "active",
            Booking.end > datetime.now()).order_by(Booking.start))),
        my_sessions={e.session_id for e in db.scalars(select(Enrollment).where(
            Enrollment.client_id == c.id))},
        upcoming=upcoming, today=date.today(),
    )


@router.post("/cabinet/book")
def cabinet_book(request: Request, zone_id: int = Form(...), start: str = Form(...),
                 user: User = Depends(require("cabinet")), db: Session = Depends(get_db)):
    z = db.get(Zone, zone_id)
    st = datetime.fromisoformat(start)
    try:
        b = bookings.create_booking(db, z, user.client, st, st + timedelta(hours=1),
                                    PayMethod.ONLINE, user.id)
        auth.log(db, user.id, "booking_online", f"{z.name} {st:%d.%m %H:%M}")
        db.commit()
        flash(request, f"Заброньовано {z.name} на {b.start:%d.%m.%Y %H:%M}. Оплачено онлайн")
    except DomainError as e:
        db.rollback()
        flash(request, str(e), "error")
    return RedirectResponse(f"/cabinet?zone_id={zone_id}&day={st.date()}", status_code=303)


@router.post("/cabinet/enroll/{session_id}")
def cabinet_enroll(request: Request, session_id: int, user: User = Depends(require("cabinet")),
                   db: Session = Depends(get_db)):
    s = db.get(TrainingSession, session_id)
    try:
        trainings.enroll(db, s, user.client, PayMethod.ONLINE, user.id)
        db.commit()
        flash(request, f"Ви записані на «{s.title}» {s.start:%d.%m %H:%M}")
    except DomainError as e:
        db.rollback()
        flash(request, str(e), "error")
    return RedirectResponse("/cabinet", status_code=303)
