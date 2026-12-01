"""Точка входу веб-застосунку SportComplex.

Запуск:  uvicorn app.main:app --reload
"""
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.database import init_db
from app.deps import LoginRequired, render
from app.routers import api, auth, cabinet, clients, finance, inventory, schedule

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


try:  # локальні файли Swagger UI (робота без доступу до CDN)
    from swagger_ui_bundle import swagger_ui_path
except ImportError:
    swagger_ui_path = None

app = FastAPI(title="SportComplex API", version="1.0", lifespan=lifespan,
              docs_url=None if swagger_ui_path else "/docs",
              description="Інформаційна система управління спортивним комплексом")
app.add_middleware(SessionMiddleware, secret_key=os.getenv("SECRET_KEY", "dev-secret-change-me"),
                   session_cookie="sc_session", same_site="lax", https_only=False)
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")

if swagger_ui_path:
    app.openapi_version = "3.0.3"   # Swagger UI 4.x відображає специфікацію OpenAPI 3.0
    from fastapi.openapi.docs import get_swagger_ui_html

    app.mount("/swagger", StaticFiles(directory=swagger_ui_path), name="swagger")

    @app.get("/docs", include_in_schema=False)
    def swagger_docs():
        return get_swagger_ui_html(openapi_url=app.openapi_url, title="SportComplex API",
                                   swagger_js_url="/swagger/swagger-ui-bundle.js",
                                   swagger_css_url="/swagger/swagger-ui.css",
                                   swagger_favicon_url="/swagger/favicon-32x32.png")

for r in (auth, clients, schedule, inventory, finance, cabinet, api):
    app.include_router(r.router, include_in_schema=r is api)  # у Swagger лише REST API


@app.exception_handler(LoginRequired)
def login_required(request: Request, exc: LoginRequired):
    if request.url.path.startswith("/api"):
        return HTMLResponse('{"detail":"Not authenticated"}', status_code=401,
                            media_type="application/json")
    return RedirectResponse("/login", status_code=303)


@app.exception_handler(StarletteHTTPException)
def http_error(request: Request, exc: StarletteHTTPException):
    if request.url.path.startswith("/api"):
        return HTMLResponse(f'{{"detail":"{exc.detail}"}}', status_code=exc.status_code,
                            media_type="application/json")
    resp = render(request, "error.html", None, code=exc.status_code, detail=exc.detail)
    resp.status_code = exc.status_code
    return resp
