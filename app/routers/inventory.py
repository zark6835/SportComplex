"""Інвентар, прокат і заявки постачальникам."""
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import flash, render, require
from app.models import (
    Client, EquipmentItem, ItemCondition, PayMethod, Rental, SupplyRequest, User,
)
from app.services import auth, inventory
from app.services.errors import DomainError

router = APIRouter()


@router.get("/inventory")
def inventory_page(request: Request, user: User = Depends(require("inventory")),
                   db: Session = Depends(get_db)):
    return render(
        request, "inventory.html", user,
        items=list(db.scalars(select(EquipmentItem).order_by(EquipmentItem.inventory_number))),
        summary=inventory.stock_summary(db),
        active=list(db.scalars(select(Rental).where(Rental.returned_at.is_(None))
                               .order_by(Rental.due_at))),
        overdue_ids={r.id for r in inventory.overdue_rentals(db)},
        requests=list(db.scalars(select(SupplyRequest).order_by(SupplyRequest.created_at.desc()))),
        clients=list(db.scalars(select(Client).where(Client.is_active.is_(True))
                                .order_by(Client.full_name))),
    )


@router.post("/inventory/issue")
def issue(request: Request, item_id: int = Form(...), client_id: int = Form(...),
          hours: int = Form(2), method: PayMethod = Form(PayMethod.CASH),
          user: User = Depends(require("inventory")), db: Session = Depends(get_db)):
    item, client = db.get(EquipmentItem, item_id), db.get(Client, client_id)
    try:
        r = inventory.issue_item(db, item, client, hours, method, user.id)
        auth.log(db, user.id, "rental_issue", f"{item.inventory_number} -> {client.card_number}")
        db.commit()
        flash(request, f"Видано {item.name} ({item.inventory_number}) до {r.due_at:%H:%M}; "
                       f"застава {float(r.deposit):.0f} грн")
    except DomainError as e:
        db.rollback()
        flash(request, str(e), "error")
    return RedirectResponse("/inventory", status_code=303)


@router.post("/inventory/return/{rental_id}")
def return_(request: Request, rental_id: int, condition: ItemCondition = Form(...),
            user: User = Depends(require("inventory")), db: Session = Depends(get_db)):
    r = db.get(Rental, rental_id)
    try:
        res = inventory.return_item(db, r, condition)
        auth.log(db, user.id, "rental_return", f"{r.item.inventory_number}: {condition.value}")
        db.commit()
        msg = f"Повернено {r.item.name}. Повернути заставу: {res['deposit_back']:.0f} грн"
        if res["overdue_hours"]:
            msg += f"; прострочення {res['overdue_hours']} год"
        if condition == ItemCondition.BROKEN:
            msg += "; створено заявку на ремонт"
        flash(request, msg, "warn" if condition == ItemCondition.BROKEN else "ok")
    except DomainError as e:
        db.rollback()
        flash(request, str(e), "error")
    return RedirectResponse("/inventory", status_code=303)


@router.post("/inventory/supply")
def supply(request: Request, kind: str = Form(...), item_name: str = Form(...),
           quantity: int = Form(1), supplier: str = Form(""),
           user: User = Depends(require("inventory")), db: Session = Depends(get_db)):
    db.add(SupplyRequest(kind=kind, item_name=item_name, quantity=quantity, supplier=supplier))
    auth.log(db, user.id, "supply_request", f"{kind}: {item_name} x{quantity}")
    db.commit()
    flash(request, "Заявку постачальнику створено")
    return RedirectResponse("/inventory", status_code=303)
