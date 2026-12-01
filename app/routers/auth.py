from datetime import date, datetime

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import current_user, render
from app.models import (
    Client, Membership, MembershipStatus, Payment, Rental, Role, TrainingSession, User, Visit,
)
from app.services import auth, finance, inventory, memberships

router = APIRouter()


@router.get("/login")
def login_form(request: Request):
    return render(request, "login.html", None)


@router.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...),
          db: Session = Depends(get_db)):
    try:
        user = auth.authenticate(db, username.strip(), password)
    except auth.AuthError as e:
        return render(request, "login.html", None, error=str(e), username=username)
    request.session.clear()
    request.session["uid"] = user.id
    request.session["last_seen"] = datetime.now().isoformat()
    return RedirectResponse("/cabinet" if user.role == Role.CLIENT else "/", status_code=303)


@router.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@router.get("/")
def dashboard(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role == Role.CLIENT:
        return RedirectResponse("/cabinet", status_code=303)
    if user.role == Role.TRAINER:
        return RedirectResponse("/trainings", status_code=303)
    if user.role == Role.TECH:
        return RedirectResponse("/audit", status_code=303)
    today = date.today()
    report = finance.revenue_report(db, today)
    stats = {
        "clients": db.scalar(select(func.count(Client.id)).where(Client.is_active.is_(True))),
        "active_memberships": db.scalar(select(func.count(Membership.id)).where(
            Membership.status == MembershipStatus.ACTIVE, Membership.end_date >= today)),
        "visits_today": db.scalar(select(func.count(Visit.id)).where(
            func.date(Visit.ts) == today.isoformat())),
        "trainings_today": db.scalar(select(func.count(TrainingSession.id)).where(
            func.date(TrainingSession.start) == today.isoformat(),
            TrainingSession.status != "cancelled")),
        "open_rentals": db.scalar(select(func.count(Rental.id)).where(Rental.returned_at.is_(None))),
        "revenue_today": report["total"],
    }
    recent_visits = list(db.scalars(select(Visit).order_by(Visit.ts.desc()).limit(6)))
    return render(request, "dashboard.html", user, stats=stats, report=report,
                  overdue=inventory.overdue_rentals(db),
                  expiring=memberships.expiring_memberships(db), recent_visits=recent_visits)
