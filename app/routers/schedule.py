"""Розклад, бронювання та тренування."""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import current_user, flash, render, require
from app.models import (
    Booking, Client, PayMethod, Role, Trainer, TrainingSession, User, Zone,
)
from app.services import auth, bookings, trainings
from app.services.errors import DomainError

router = APIRouter()


def _parse_day(day: str | None) -> date:
    try:
        return date.fromisoformat(day) if day else date.today()
    except ValueError:
        return date.today()


@router.get("/schedule")
def schedule(request: Request, day: str | None = None, user: User = Depends(require("schedule.view")),
             db: Session = Depends(get_db)):
    d = _parse_day(day)
    zones = list(db.scalars(select(Zone).order_by(Zone.id)))
    grid = bookings.day_schedule(db, d)
    hours = list(range(min(z.open_hour for z in zones), max(z.close_hour for z in zones)))
    cells = {}
    for z in zones:
        for h in hours:
            slot_start = datetime.combine(d, datetime.min.time()) + timedelta(hours=h)
            slot_end = slot_start + timedelta(hours=1)
            busy = next((e for e in grid.get(z.id, [])
                         if bookings.intervals_overlap(e["start"], e["end"], slot_start, slot_end)), None)
            closed = h < z.open_hour or h >= z.close_hour
            first = busy is not None and (busy["start"] >= slot_start or h == hours[0])
            cells[(z.id, h)] = {"busy": busy, "closed": closed, "first": first}
    clients = list(db.scalars(select(Client).where(Client.is_active.is_(True)).order_by(Client.full_name)))
    return render(request, "schedule.html", user, day=d, zones=zones, hours=hours, cells=cells,
                  grid=grid, clients=clients, prev=d - timedelta(days=1), next=d + timedelta(days=1))


@router.post("/bookings")
def booking_create(request: Request, zone_id: int = Form(...), client_id: int = Form(...),
                   day: str = Form(...), start: str = Form(...), duration: int = Form(60),
                   method: PayMethod = Form(PayMethod.CASH),
                   user: User = Depends(require("bookings.manage")), db: Session = Depends(get_db)):
    z, c = db.get(Zone, zone_id), db.get(Client, client_id)
    st = datetime.fromisoformat(f"{day}T{start}")
    try:
        b = bookings.create_booking(db, z, c, st, st + timedelta(minutes=duration), method, user.id)
        auth.log(db, user.id, "booking_create", f"{z.name} {st:%d.%m %H:%M} {c.card_number}")
        db.commit()
        flash(request, f"Заброньовано: {z.name}, {b.start:%d.%m.%Y %H:%M}-{b.end:%H:%M}, {c.full_name}")
    except DomainError as e:
        db.rollback()
        flash(request, str(e), "error")
    return RedirectResponse(f"/schedule?day={day}", status_code=303)


@router.post("/bookings/{booking_id}/cancel")
def booking_cancel(request: Request, booking_id: int, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    b = db.get(Booking, booking_id)
    own = user.role == Role.CLIENT and b.client_id == user.client_id
    if not (own or auth.can(user, "bookings.manage")):
        flash(request, "Недостатньо прав", "error")
        return RedirectResponse("/", status_code=303)
    try:
        bookings.cancel_booking(db, b)
        auth.log(db, user.id, "booking_cancel", f"#{b.id}")
        db.commit()
        flash(request, "Бронювання скасовано")
    except DomainError as e:
        flash(request, str(e), "error")
    return RedirectResponse("/cabinet" if own else f"/schedule?day={b.start.date()}", status_code=303)


@router.get("/trainings")
def training_list(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not (auth.can(user, "trainings.manage") or auth.can(user, "trainings.conduct")
            or user.role == Role.ADMIN):
        flash(request, "Недостатньо прав", "error")
        return RedirectResponse("/", status_code=303)
    stmt = select(TrainingSession).where(
        TrainingSession.start >= datetime.combine(date.today() - timedelta(days=7), datetime.min.time())
    ).order_by(TrainingSession.start)
    if user.role == Role.TRAINER:
        stmt = stmt.where(TrainingSession.trainer_id == user.trainer_id)
    return render(request, "trainings.html", user, sessions=list(db.scalars(stmt)),
                  trainers=list(db.scalars(select(Trainer))),
                  zones=list(db.scalars(select(Zone).order_by(Zone.id))),
                  clients=list(db.scalars(select(Client).where(Client.is_active.is_(True))
                                          .order_by(Client.full_name))),
                  now=datetime.now(), today=date.today())


@router.post("/trainings")
def training_create(request: Request, trainer_id: int = Form(...), zone_id: int = Form(...),
                    title: str = Form(...), day: str = Form(...), start: str = Form(...),
                    duration: int = Form(60), is_group: bool = Form(False),
                    max_participants: int = Form(10), price: float = Form(0),
                    user: User = Depends(require("trainings.manage")), db: Session = Depends(get_db)):
    st = datetime.fromisoformat(f"{day}T{start}")
    try:
        s = trainings.schedule_session(db, db.get(Trainer, trainer_id), db.get(Zone, zone_id), title,
                                       st, st + timedelta(minutes=duration), is_group,
                                       max_participants, price)
        auth.log(db, user.id, "training_create", f"{s.title} {st:%d.%m %H:%M}")
        db.commit()
        flash(request, f"Заняття «{s.title}» заплановано на {st:%d.%m.%Y %H:%M}")
    except DomainError as e:
        db.rollback()
        flash(request, str(e), "error")
    return RedirectResponse("/trainings", status_code=303)


@router.post("/trainings/{session_id}/enroll")
def training_enroll(request: Request, session_id: int, client_id: int = Form(...),
                    method: PayMethod = Form(PayMethod.CASH),
                    user: User = Depends(require("bookings.manage")), db: Session = Depends(get_db)):
    s, c = db.get(TrainingSession, session_id), db.get(Client, client_id)
    try:
        trainings.enroll(db, s, c, method, user.id)
        db.commit()
        flash(request, f"{c.full_name} записано на «{s.title}»")
    except DomainError as e:
        db.rollback()
        flash(request, str(e), "error")
    return RedirectResponse("/trainings", status_code=303)


@router.post("/trainings/{session_id}/confirm")
async def training_confirm(request: Request, session_id: int,
                           user: User = Depends(require("trainings.conduct")),
                           db: Session = Depends(get_db)):
    form = await request.form()
    attended = {int(v) for v in form.getlist("attended")}
    s = db.get(TrainingSession, session_id)
    try:
        trainings.confirm_session(db, s, user.trainer, attended)
        auth.log(db, user.id, "training_confirm", f"#{s.id}, присутні: {len(attended)}")
        db.commit()
        flash(request, f"Проведення заняття «{s.title}» підтверджено")
    except DomainError as e:
        db.rollback()
        flash(request, str(e), "error")
    return RedirectResponse("/trainings", status_code=303)


@router.get("/payroll")
def payroll(request: Request, date_from: str | None = None, date_to: str | None = None,
            user: User = Depends(current_user), db: Session = Depends(get_db)):
    today = date.today()
    d_from = date.fromisoformat(date_from) if date_from else today - timedelta(days=29)
    d_to = date.fromisoformat(date_to) if date_to else today
    if user.role == Role.TRAINER:
        trainers_ = [user.trainer]
    elif auth.can(user, "reports.analytics"):
        trainers_ = list(db.scalars(select(Trainer)))
    else:
        flash(request, "Недостатньо прав", "error")
        return RedirectResponse("/", status_code=303)
    reports = [trainings.trainer_payroll(db, t, d_from, d_to) for t in trainers_]
    return render(request, "payroll.html", user, reports=reports, date_from=d_from, date_to=d_to)
