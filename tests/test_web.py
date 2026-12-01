"""Інтеграційні тести веб-застосунку: автентифікація, ролі, наскрізні сценарії."""
from datetime import date, timedelta

from app.models import Payment, User
from tests.conftest import PASSWORD, login


def test_login_success_and_wrong_password(client):
    r = client.post("/login", data={"username": "reception", "password": "wrong"})
    assert "Невірний логін або пароль" in r.text
    r = login(client, "reception")
    assert r.status_code == 303 and r.headers["location"] == "/"


def test_account_locked_after_five_failed_attempts(client, db):
    for _ in range(5):
        client.post("/login", data={"username": "manager", "password": "bad"})
    r = client.post("/login", data={"username": "manager", "password": PASSWORD})
    assert "заблоковано" in r.text
    assert db.query(User).filter_by(username="manager").one().locked_until is not None


def test_password_stored_as_bcrypt_hash(db, client):
    u = db.query(User).filter_by(username="reception").one()
    assert u.password_hash.startswith("$2") and PASSWORD not in u.password_hash


def test_unauthenticated_redirected_to_login(client):
    r = client.get("/clients", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_role_permissions_enforced_on_server(client):
    login(client, "trainer")
    assert client.get("/clients").status_code == 403
    assert client.get("/reports").status_code == 403
    assert client.get("/trainings").status_code == 200
    client.get("/logout")
    login(client, "reception")
    assert client.get("/users").status_code == 403
    assert client.get("/inventory").status_code == 200


def test_client_sees_only_own_cabinet(client):
    login(client, "alice")
    r = client.get("/cabinet")
    assert r.status_code == 200 and "SC000001" in r.text and "SC000002" not in r.text
    assert client.get("/clients/2").status_code == 403


def test_reception_flow_register_sell_checkin(client, db, world):
    login(client, "reception")
    r = client.post("/clients", data={"full_name": "Мороз Тарас", "phone": "0931112233",
                                      "consent": "true"})
    assert "Клієнта зареєстровано" in r.text
    cid = int(str(r.url).rstrip("/").split("/")[-1])
    client.post(f"/clients/{cid}/memberships", data={"type_id": world["m8"].id, "method": "cash"})
    r = client.post("/checkin", data={"client_id": cid, "zone_id": world["gym"].id})
    assert "Доступ дозволено" in r.text and "залишок відвідувань: 7" in r.text
    assert db.query(Payment).filter_by(client_id=cid).count() == 1


def test_online_booking_from_cabinet(client, world):
    login(client, "alice")
    day = date.today() + timedelta(days=1)
    r = client.post("/cabinet/book", data={"zone_id": world["court"].id, "start": f"{day}T10:00"})
    assert "Заброньовано" in r.text
    r = client.post("/cabinet/book", data={"zone_id": world["court"].id, "start": f"{day}T10:00"})
    assert "Інтервал зайнятий" in r.text


def test_clinic_api_updates_medical_certificate(client, world):
    valid = (date.today() + timedelta(days=180)).isoformat()
    r = client.post("/api/clinic/certificates", json={"phone": "0671234567", "valid_until": valid},
                    headers={"X-Clinic-Token": "wrong"})
    assert r.status_code == 401
    r = client.post("/api/clinic/certificates", json={"phone": "0671234567", "valid_until": valid},
                    headers={"X-Clinic-Token": "clinic-demo-token"})
    assert r.status_code == 200 and r.json()["medical_cert_until"] == valid


def test_xlsx_export(client, world):
    login(client, "manager")
    r = client.get("/reports/export.xlsx")
    assert r.status_code == 200 and r.content[:2] == b"PK"
