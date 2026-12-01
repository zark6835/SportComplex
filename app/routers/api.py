"""REST API (JSON). Документація генерується автоматично: /docs (Swagger UI)."""
import os
from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require
from app.models import Client, User, Zone
from app.services import bookings, clients as client_svc, finance

router = APIRouter(prefix="/api", tags=["API"])
CLINIC_TOKEN = os.getenv("CLINIC_API_TOKEN", "clinic-demo-token")


class ClientOut(BaseModel):
    id: int
    full_name: str
    phone: str
    card_number: str
    medical_cert_until: date | None
    is_active: bool

    model_config = {"from_attributes": True}


class MedicalCertificate(BaseModel):
    """Результат медичного обстеження від клініки-партнера."""
    phone: str
    valid_until: date
    approved: bool = True


@router.get("/clients", response_model=list[ClientOut], summary="Пошук клієнтів")
def api_clients(q: str = "", user: User = Depends(require("clients")), db: Session = Depends(get_db)):
    return client_svc.search_clients(db, q, limit=20)


@router.get("/zones/{zone_id}/free-slots", summary="Вільні інтервали зони на день")
def api_free_slots(zone_id: int, day: date, user: User = Depends(require("schedule.view")),
                   db: Session = Depends(get_db)):
    zone = db.get(Zone, zone_id)
    if zone is None:
        raise HTTPException(404, "Зону не знайдено")
    return {"zone": zone.name, "day": day,
            "slots": [s.strftime("%H:%M") for s in bookings.free_slots(db, zone, day)]}


@router.get("/reports/revenue", summary="Звіт про виручку за період")
def api_revenue(date_from: date, date_to: date | None = None,
                user: User = Depends(require("reports.analytics")), db: Session = Depends(get_db)):
    return finance.revenue_report(db, date_from, date_to)


@router.post("/clinic/certificates", summary="Прийом результату обстеження від клініки-партнера")
def api_medical(cert: MedicalCertificate, x_clinic_token: str = Header(...),
                db: Session = Depends(get_db)):
    """Інтеграція з медичною клінікою: результати обстеження автоматично
    надходять до спорткомплексу і відкривають доступ до басейну."""
    if x_clinic_token != CLINIC_TOKEN:
        raise HTTPException(401, "Невірний токен клініки")
    phone = client_svc.normalize_phone(cert.phone)
    c = db.scalar(select(Client).where(Client.phone == phone))
    if c is None:
        raise HTTPException(404, "Клієнта не знайдено")
    c.medical_cert_until = cert.valid_until if cert.approved else None
    db.commit()
    return {"client": c.card_number, "medical_cert_until": c.medical_cert_until}
