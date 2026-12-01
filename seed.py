"""Заповнення бази демонстраційними даними за останні 30 днів.

Запуск:  python seed.py   (база sportcomplex.db створюється заново)
Усі демо-облікові записи мають пароль Sport2026!
"""
import random
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select, update

from app.database import Base, SessionLocal, engine, init_db
from app.models import (
    Client, EquipmentItem, ItemCondition, MembershipMode, MembershipType, Payment, PayMethod,
    Role, Trainer, TrainingSession, User, Zone,
)
from app.services import auth, bookings, clients, inventory, memberships, trainings
from app.services.errors import DomainError

random.seed(43)
PASSWORD = "Sport2026!"
TODAY = date.today()

NAMES = [
    "Коваленко Олена", "Шевченко Андрій", "Бондаренко Ірина", "Ткаченко Максим", "Кравченко Софія",
    "Олійник Дмитро", "Мельник Анна", "Поліщук Артем", "Лисенко Катерина", "Савченко Богдан",
    "Руденко Вікторія", "Марченко Олег", "Петренко Юлія", "Іваненко Назар", "Гончаренко Марія",
    "Мороз Тарас", "Ковальчук Аліна", "Захарченко Ігор", "Павленко Дарина", "Литвиненко Роман",
    "Клименко Оксана", "Остапенко Владислав", "Сидоренко Христина", "Дорошенко Євген",
    "Романенко Тетяна", "Яковенко Микита", "Федоренко Людмила", "Карпенко Сергій",
    "Гриценко Валерія", "Нестеренко Павло",
]


def backdate_payments(db, since_id: int, ts: datetime) -> None:
    db.execute(update(Payment).where(Payment.id > since_id).values(created_at=ts))


def last_payment_id(db) -> int:
    return db.scalar(select(func.max(Payment.id))) or 0


def main():
    Base.metadata.drop_all(engine)
    init_db()
    db = SessionLocal()

    # --- зони ---------------------------------------------------------------
    z = {}
    for key, name, kind, cap, o, c, med, price in [
        ("gym", "Тренажерний зал", "gym", 40, 7, 23, False, 0),
        ("studio", "Зал групових програм", "studio", 15, 8, 22, False, 500),
        ("court1", "Тенісний корт №1", "court", 4, 8, 22, False, 350),
        ("court2", "Тенісний корт №2", "court", 4, 8, 22, False, 300),
        ("pool1", "Басейн, доріжка 1", "pool", 6, 7, 22, True, 250),
        ("pool2", "Басейн, доріжка 2", "pool", 6, 7, 22, True, 250),
        ("sauna", "Сауна", "sauna", 8, 10, 22, False, 600),
        ("massage", "Масажний кабінет", "massage", 1, 10, 20, False, 0),
    ]:
        z[key] = Zone(name=name, kind=kind, capacity=cap, open_hour=o, close_hour=c,
                      requires_medical=med, hourly_price=price)
        db.add(z[key])

    # --- типи абонементів ----------------------------------------------------
    t = {}
    for key, name, mode, days, visits, price, zones in [
        ("gym_unl", "Безлімітний «Тренажерний зал» (1 міс.)", MembershipMode.UNLIMITED, 30, None, 1200, ["gym", "studio"]),
        ("full_unl", "Безлімітний «Все включено» (3 міс.)", MembershipMode.UNLIMITED, 90, None, 4500,
         ["gym", "studio", "pool1", "pool2", "sauna"]),
        ("gym12", "Місячний «Зал 12 відвідувань»", MembershipMode.MONTHLY, 30, 12, 900, ["gym", "studio"]),
        ("pool8", "Місячний «Басейн 8 відвідувань»", MembershipMode.MONTHLY, 30, 8, 1100, ["pool1", "pool2"]),
        ("single_gym", "Разове «Тренажерний зал»", MembershipMode.SINGLE, 1, 1, 200, ["gym"]),
        ("single_pool", "Разове «Басейн»", MembershipMode.SINGLE, 1, 1, 250, ["pool1", "pool2"]),
        ("single_sauna", "Разове «Сауна»", MembershipMode.SINGLE, 1, 1, 300, ["sauna"]),
    ]:
        t[key] = MembershipType(name=name, mode=mode, duration_days=days, visits_limit=visits,
                                price=price, zones=[z[k] for k in zones])
        db.add(t[key])

    # --- тренери і персонал ---------------------------------------------------
    tr = [Trainer(full_name="Гордієнко Віталій Петрович", specialization="Силовий тренінг",
                  phone="+380671112233", rate_individual=450, rate_group=350),
          Trainer(full_name="Соловйова Наталія Ігорівна", specialization="Аквафітнес, плавання",
                  phone="+380502223344", rate_individual=420, rate_group=320),
          Trainer(full_name="Бойко Олександр Миколайович", specialization="Теніс",
                  phone="+380933334455", rate_individual=500, rate_group=380)]
    db.add_all(tr)
    db.flush()

    pwd = auth.hash_password(PASSWORD)
    db.add_all([
        User(username="manager", full_name="Левченко Ігор Васильович", role=Role.MANAGER, password_hash=pwd),
        User(username="reception", full_name="Кузьменко Ольга Сергіївна", role=Role.ADMIN, password_hash=pwd),
        User(username="tech", full_name="Демченко Артур Ігорович", role=Role.TECH, password_hash=pwd),
        User(username="gordienko", full_name=tr[0].full_name, role=Role.TRAINER, trainer_id=tr[0].id, password_hash=pwd),
        User(username="solovyova", full_name=tr[1].full_name, role=Role.TRAINER, trainer_id=tr[1].id, password_hash=pwd),
        User(username="boyko", full_name=tr[2].full_name, role=Role.TRAINER, trainer_id=tr[2].id, password_hash=pwd),
    ])

    # --- інвентар -------------------------------------------------------------
    items = []
    n = 1
    for name, cat, count, deposit, price in [
        ("Тенісна ракетка Wilson", "Теніс", 6, 800, 60), ("Тенісні м'ячі (комплект 3 шт.)", "Теніс", 8, 100, 20),
        ("Килимок для йоги", "Фітнес", 10, 200, 15), ("Окуляри для плавання", "Басейн", 8, 150, 20),
        ("Шапочка для плавання", "Басейн", 8, 80, 10), ("Рушник", "Загальне", 15, 100, 25),
    ]:
        for _ in range(count):
            it = EquipmentItem(inventory_number=f"INV-{n:04d}", name=name, category=cat,
                               deposit=deposit, rental_price=price)
            items.append(it)
            db.add(it)
            n += 1
    items[3].condition = ItemCondition.WORN

    # --- клієнти ---------------------------------------------------------------
    cl = []
    for i, name in enumerate(NAMES):
        first = name.split()[1]
        c = clients.register_client(
            db, name, f"+38067{1000000 + i * 37129:07d}", f"client{i + 1}@example.com",
            date(1975 + i % 30, 1 + i % 12, 1 + (i * 7) % 28), consent=True)
        c.created_at = datetime.combine(TODAY - timedelta(days=60 - i), time(10))
        if i % 3 != 2:
            c.medical_cert_until = TODAY + timedelta(days=90 + i * 3)
        cl.append(c)
    db.flush()
    db.add(User(username="kovalenko", full_name=cl[0].full_name, role=Role.CLIENT,
                client_id=cl[0].id, password_hash=pwd))
    db.flush()

    # --- історія за 30 днів --------------------------------------------------
    start_day = TODAY - timedelta(days=29)
    plan = [("full_unl", 6), ("gym_unl", 7), ("gym12", 8), ("pool8", 5)]
    pool = [k for k, cnt in plan for _ in range(cnt)]
    for i, key in enumerate(pool):
        c = cl[i % len(cl)]
        if key in ("pool8", "full_unl") and c.medical_cert_until is None:
            c.medical_cert_until = TODAY + timedelta(days=120)
        sold = start_day + timedelta(days=random.randint(0, 12))
        pid = last_payment_id(db)
        memberships.sell_membership(db, c, t[key], random.choice([PayMethod.CASH, PayMethod.CARD]),
                                    start=sold)
        backdate_payments(db, pid, datetime.combine(sold, time(random.randint(8, 20), random.randint(0, 59))))
    db.flush()

    trainer_plan = [
        (tr[0], z["studio"], "Функціональний тренінг", True, 12, 150, [1, 3], 19),
        (tr[0], z["gym"], "Персональне тренування", False, 1, 500, [2, 4], 17),
        (tr[1], z["pool1"], "Аквафітнес", True, 6, 180, [2, 5], 18),
        (tr[2], z["court1"], "Теніс для початківців", True, 4, 250, [6], 11),
        (tr[2], z["court2"], "Індивідуальний урок тенісу", False, 1, 600, [1, 3], 9),
    ]

    for d_off in range(30):
        day = start_day + timedelta(days=d_off)
        is_today = day == TODAY
        # тренування
        for trainer, zone, title, group, cap, price, weekdays, hour in trainer_plan:
            if day.weekday() not in weekdays:
                continue
            st = datetime.combine(day, time(hour))
            try:
                s = trainings.schedule_session(db, trainer, zone, title, st, st + timedelta(hours=1),
                                               group, cap, price, now=st - timedelta(days=3))
            except DomainError:
                continue
            k = random.randint(max(1, cap // 2), cap) if group else 1
            for c in random.sample([c for c in cl if not zone.requires_medical or c.medical_cert_until], k):
                pid = last_payment_id(db)
                try:
                    trainings.enroll(db, s, c, random.choice([PayMethod.CASH, PayMethod.CARD, PayMethod.ONLINE]))
                except DomainError:
                    continue
                backdate_payments(db, pid, st - timedelta(hours=random.randint(2, 30)))
            if st + timedelta(hours=1) <= datetime.now():
                attended = {e.client_id for e in s.enrollments if random.random() < 0.85}
                trainings.confirm_session(db, s, trainer, attended, now=st + timedelta(hours=1))

        # бронювання кортів, басейну, сауни
        for _ in range(random.randint(5, 9) if not is_today else 6):
            zone = random.choice([z["court1"], z["court2"], z["court1"], z["pool1"], z["pool2"],
                                  z["sauna"], z["studio"]])
            hour = random.randint(zone.open_hour, zone.close_hour - 2)
            st = datetime.combine(day, time(hour))
            c = random.choice([c for c in cl if c.medical_cert_until or not zone.requires_medical])
            pid = last_payment_id(db)
            try:
                bookings.create_booking(db, zone, c, st, st + timedelta(hours=random.choice([1, 1, 2])),
                                        random.choice([PayMethod.CASH, PayMethod.CARD, PayMethod.ONLINE]),
                                        now=st - timedelta(days=1))
            except DomainError:
                continue
            backdate_payments(db, pid, st - timedelta(hours=random.randint(3, 48)))

        # відвідування за абонементами і разові
        visit_hours = range(7, 21) if not is_today else range(7, max(8, datetime.now().hour))
        for c in random.sample(cl, random.randint(10, 18) if not is_today else 9):
            active = [m for m in c.memberships if m.start_date <= day <= m.end_date]
            ts = datetime.combine(day, time(random.choice(list(visit_hours)), random.randint(0, 59)))
            if not active:
                if random.random() < 0.35:
                    key = random.choice(["single_gym", "single_gym", "single_pool", "single_sauna"])
                    if key == "single_pool" and not c.medical_cert_until:
                        key = "single_gym"
                    pid = last_payment_id(db)
                    memberships.sell_membership(db, c, t[key], PayMethod.CASH, start=day)
                    backdate_payments(db, pid, ts - timedelta(minutes=2))
                    active = [c.memberships[-1]]
                else:
                    continue
            zone = random.choice(active[0].type.zones)
            try:
                memberships.check_in(db, c, zone, now=ts)
            except DomainError:
                pass

        # прокат
        for _ in range(random.randint(2, 5) if not is_today else 4):
            free = [i for i in items if i.status.value == "available" and i.condition != ItemCondition.BROKEN]
            it = random.choice(free)
            c = random.choice(cl)
            ts = datetime.combine(day, time(random.randint(9, 19), random.randint(0, 59)))
            if is_today and ts > datetime.now():
                ts = datetime.now() - timedelta(hours=random.randint(1, 3))
            pid = last_payment_id(db)
            try:
                r = inventory.issue_item(db, it, c, random.choice([1, 2, 2, 3]), PayMethod.CASH, now=ts)
            except DomainError:
                continue
            backdate_payments(db, pid, ts)
            if not is_today:
                cond = ItemCondition.BROKEN if random.random() < 0.04 else ItemCondition.GOOD
                inventory.return_item(db, r, cond, now=r.due_at - timedelta(minutes=random.randint(0, 40)))
        db.flush()

    # майбутні тренування на тиждень уперед
    for d_off in range(1, 8):
        day = TODAY + timedelta(days=d_off)
        for trainer, zone, title, group, cap, price, weekdays, hour in trainer_plan:
            if day.weekday() in weekdays:
                st = datetime.combine(day, time(hour))
                try:
                    s = trainings.schedule_session(db, trainer, zone, title, st, st + timedelta(hours=1),
                                                   group, cap, price)
                    for c in random.sample(cl[1:], random.randint(0, cap // 2) if group else 0):
                        trainings.enroll(db, s, c, PayMethod.ONLINE)
                except DomainError:
                    pass
    # бронювання на найближчі дні (онлайн та через рецепцію)
    for d_off in range(0, 4):
        day = TODAY + timedelta(days=d_off)
        for _ in range(14):
            zone = random.choice([z["court1"], z["court2"], z["pool1"], z["pool2"], z["sauna"], z["studio"]])
            st = datetime.combine(day, time(random.randint(zone.open_hour, zone.close_hour - 2)))
            if st < datetime.now():
                continue
            c = random.choice([c for c in cl if c.medical_cert_until or not zone.requires_medical])
            try:
                bookings.create_booking(db, zone, c, st, st + timedelta(hours=random.choice([1, 1, 2])),
                                        random.choice([PayMethod.CARD, PayMethod.ONLINE]))
            except DomainError:
                pass

    # одне прострочене повернення для демонстрації
    it = next(i for i in items if i.status.value == "available" and i.name.startswith("Тенісна"))
    inventory.issue_item(db, it, cl[5], 1, PayMethod.CASH, now=datetime.now() - timedelta(hours=3))

    db.commit()
    print("Демо-дані створено:",
          db.scalar(select(func.count(Client.id))), "клієнтів,",
          db.scalar(select(func.count(Payment.id))), "платежів,",
          db.scalar(select(func.count(TrainingSession.id))), "занять")
    db.close()


if __name__ == "__main__":
    main()
