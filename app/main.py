import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app import config
from app.db import db_session, init_db
from app.routers import admin, auth, devices, files, maintenance, media_stream, partner, review, tickets
from app.routers import print as print_router
from app.services import cleanup, logs, mssql_sync, upload
from app.security import LoginRequired, resolve_sso_user
from app.services.importer import ensure_admins, import_users_csv
from app.web import render
from htv_sso_fastapi import init_sso


@asynccontextmanager
async def lifespan(_: FastAPI):
    logs.setup()
    config.check_sql_allowed()   # dung ngay, truoc khi dung den du lieu
    if config.TEST_MODE:
        logging.getLogger("uvicorn.error").warning("BAN TEST: khong noi SQL Server / FTP o may khac")
    init_db()
    mssql_sync.start()  # nap du lieu tu SQL Server truoc; loi thi dung SQLite local
    with db_session() as conn:  # lan chay dau: tu nap user tu CSV
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is None and config.USERS_CSV.exists():
            import_users_csv(conn)
        ensure_admins(conn)  # moi lan khoi dong: dam bao cac tai khoan trong ADMIN_USERS co quyen admin
    upload.recover_interrupted()  # file dang xu ly do thi chuyen sang loi de Xu ly lai
    upload.cleanup_incomplete()  # don file tam cua cac upload bi dut
    cleanup.start()     # tu don video cu (neu admin da bat)
    yield
    cleanup.stop()
    mssql_sync.stop()


class NoCacheStaticFiles(StaticFiles):
    """Luon hoi lai server (ETag/304) nen sua JS/CSS la trinh duyet nhan ban moi ngay."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


app = FastAPI(title="Đăng ký Phát sóng TTPHTL", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=config.SECRET_KEY, same_site="lax",
                   max_age=12 * 3600, session_cookie="dkps_session")
init_sso(app, secret_key=config.HTV_SSO_SECRET, sso_server_url=config.HTV_SSO_SERVER_URL,
         resolve_user=resolve_sso_user, app_public_url=config.HTV_SSO_APP_URL,
         verify_slo=config.HTV_SSO_VERIFY_SLO)
app.mount("/static", NoCacheStaticFiles(directory=str(config.BASE_DIR / "app" / "static")), name="static")

for module in (auth, files, review, tickets, print_router, media_stream, devices, partner, admin, maintenance):
    app.include_router(module.router)


@app.exception_handler(LoginRequired)
async def login_required_handler(request: Request, exc: LoginRequired):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "Chưa đăng nhập"}, status_code=401)
    return RedirectResponse("/password" if exc.change_password else "/login", status_code=303)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    if request.url.path.startswith("/api/") or request.url.path.startswith("/media/"):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return render(request, "error.html", status_code=exc.status_code,
                  code=exc.status_code, message=exc.detail)
