"""Платежі, звіти й аналітика, керування персоналом, журнал дій."""
import io
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse, StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import flash, render, require
from app.models import AuditLog, Payment, Role, Trainer, User
from app.services import auth, finance

router = APIRouter()


def _period(date_from: str | None, date_to: str | None, user: User) -> tuple[date, date]:
    today = date.today()
    d_from = date.fromisoformat(date_from) if date_from else today
    d_to = date.fromisoformat(date_to) if date_to else d_from
    if not auth.can(user, "reports.analytics"):
        d_from = d_to = today   # адміністратор бачить лише денний звіт за сьогодні
    return d_from, d_to


@router.get("/payments")
def payments(request: Request, day: str | None = None, user: User = Depends(require("payments")),
             db: Session = Depends(get_db)):
    d = date.fromisoformat(day) if day and auth.can(user, "reports.analytics") else date.today()
    lo = datetime.combine(d, time.min)
    rows = list(db.scalars(select(Payment).where(Payment.created_at >= lo,
                                                 Payment.created_at < lo + timedelta(days=1))
                           .order_by(Payment.created_at.desc())))
    return render(request, "payments.html", user, rows=rows, day=d,
                  labels=finance.SERVICE_LABELS, methods=finance.METHOD_LABELS)


@router.post("/payments/{payment_id}/reverse")
def reverse(request: Request, payment_id: int, comment: str = Form(...),
            user: User = Depends(require("payments.reverse")), db: Session = Depends(get_db)):
    p = db.get(Payment, payment_id)
    try:
        finance.reverse_payment(db, p, comment)
        auth.log(db, user.id, "payment_reverse", f"#{p.id} {p.amount} грн: {comment}")
        db.commit()
        flash(request, f"Платіж #{p.id} сторновано")
    except finance.DomainError as e:
        flash(request, str(e), "error")
    return RedirectResponse(f"/payments?day={p.created_at.date()}", status_code=303)


@router.get("/reports")
def reports(request: Request, date_from: str | None = None, date_to: str | None = None,
            user: User = Depends(require("reports.daily")), db: Session = Depends(get_db)):
    d_from, d_to = _period(date_from, date_to, user)
    ctx = {"report": finance.revenue_report(db, d_from, d_to), "date_from": d_from, "date_to": d_to}
    if auth.can(user, "reports.analytics"):
        ctx["popular"] = finance.popular_services(db, d_from, d_to)
        ctx["load"] = finance.zone_load(db, d_from, d_to)
    return render(request, "reports.html", user, **ctx)


@router.get("/reports/export.xlsx")
def export_xlsx(date_from: str | None = None, date_to: str | None = None,
                user: User = Depends(require("reports.daily")), db: Session = Depends(get_db)):
    d_from, d_to = _period(date_from, date_to, user)
    rep = finance.revenue_report(db, d_from, d_to)
    wb = Workbook()
    ws = wb.active
    ws.title = "Виручка"
    ws.append([f"Звіт про виручку SportComplex за {d_from:%d.%m.%Y} - {d_to:%d.%m.%Y}"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([])
    ws.append(["Вид послуги", "Сума, грн"])
    for k, v in rep["by_service"].items():
        ws.append([k, round(v, 2)])
    ws.append(["Разом", rep["total"]])
    ws.append([])
    ws.append(["Дата", "Сума, грн"])
    for d, v in rep["by_day"].items():
        ws.append([d.strftime("%d.%m.%Y"), round(v, 2)])
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 14
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    name = f"revenue_{d_from:%Y%m%d}_{d_to:%Y%m%d}.xlsx"
    return StreamingResponse(buf, headers={"Content-Disposition": f"attachment; filename={name}"},
                             media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/users")
def users(request: Request, user: User = Depends(require("users.manage")), db: Session = Depends(get_db)):
    return render(request, "users.html", user,
                  users=list(db.scalars(select(User).where(User.role != Role.CLIENT).order_by(User.role))),
                  trainers=list(db.scalars(select(Trainer))), roles=Role)


@router.post("/users")
def user_create(request: Request, username: str = Form(...), full_name: str = Form(...),
                password: str = Form(...), role: Role = Form(...), trainer_id: str = Form(""),
                user: User = Depends(require("users.manage")), db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.username == username)):
        flash(request, "Логін уже зайнятий", "error")
    elif len(password) < 8:
        flash(request, "Пароль має містити щонайменше 8 символів", "error")
    else:
        db.add(User(username=username, full_name=full_name, role=role,
                    password_hash=auth.hash_password(password),
                    trainer_id=int(trainer_id) if trainer_id else None))
        auth.log(db, user.id, "user_create", f"{username} ({role.value})")
        db.commit()
        flash(request, f"Обліковий запис {username} створено")
    return RedirectResponse("/users", status_code=303)


@router.post("/users/{user_id}/toggle")
def user_toggle(request: Request, user_id: int, user: User = Depends(require("users.manage")),
                db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if u.id == user.id:
        flash(request, "Не можна заблокувати власний обліковий запис", "error")
    else:
        u.is_active = not u.is_active
        auth.log(db, user.id, "user_toggle", f"{u.username}: {'active' if u.is_active else 'blocked'}")
        db.commit()
    return RedirectResponse("/users", status_code=303)


@router.get("/audit")
def audit(request: Request, user: User = Depends(require("audit.view")), db: Session = Depends(get_db)):
    rows = list(db.scalars(select(AuditLog).order_by(AuditLog.ts.desc()).limit(100)))
    names = {u.id: u.username for u in db.scalars(select(User))}
    return render(request, "audit.html", user, rows=rows, names=names)
