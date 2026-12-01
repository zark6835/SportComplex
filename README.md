# SportComplex

Інформаційна система управління спортивним комплексом (РГР з ТСПС, КПІ, група КН-43).

## Відкрити в браузері (GitHub Codespaces)

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/zark6835/SportComplex?quickstart=1)

1. Натисніть кнопку вище (або **Code → Codespaces → Create codespace on main**).
2. Зачекайте 1-2 хв: залежності встановлюються, база заповнюється демо-даними, сервер стартує автоматично.
3. Застосунок відкриється в новій вкладці (або вкладка **Ports → 8000 → Open in Browser**).
4. Увійдіть, наприклад, як `reception` / `Sport2026!`.

## Запуск локально

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python seed.py                    # демо-дані за останні 30 днів
uvicorn app.main:app --reload     # http://127.0.0.1:8000, документація API: /docs
python -m pytest -v               # тести
```

Демо-облікові записи (пароль `Sport2026!`): `manager`, `reception`, `gordienko`, `boyko`, `solovyova` (тренери), `kovalenko` (клієнт), `tech`.

## Команда

| Учасник | Гілка | Частина |
|---|---|---|
| Міхно Давід | `feature/core-schedule-api` | архітектура, модель даних, автентифікація і ролі, розклад і бронювання, REST API, демо-дані |
| Барабаш Дар'я | `feature/ui-clients-trainings` | інтерфейс (шаблони, CSS), клієнти й абонементи, особистий кабінет, тренування, інтеграційні тести |
| Байбарза Мирослав | `feature/inventory-finance` | інвентар і прокат, платежі, звіти, аналітика, експорт XLSX, тести фінансів |

## Структура

```
app/
  main.py          точка входу FastAPI, middleware сесій, обробка помилок
  database.py      підключення до БД (SQLAlchemy)
  models.py        ORM-моделі (13 таблиць)
  deps.py          поточний користувач, перевірка прав, шаблони
  services/        бізнес-логіка: auth, clients, memberships, bookings, trainings, inventory, finance
  routers/         HTTP-маршрути: auth, clients, schedule, inventory, finance, cabinet, api
  templates/       Jinja2-шаблони сторінок
  static/          стилі
tests/             pytest: модульні та інтеграційні тести
seed.py            генератор демо-даних
```
