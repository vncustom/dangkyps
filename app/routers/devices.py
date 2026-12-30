"""Dang ky / go may cua doi tac (MOD va admin). API cho chinh app doi tac nam o partner.py."""
import logging
import sqlite3
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.db import get_db, now_str
from app.security import require_roles
from app.services.device_auth import parse_machine_code
from app.web import render

router = APIRouter(prefix="/devices")
log = logging.getLogger("uvicorn.error")
mod = require_roles("mod")   # admin luon duoc phep
MAX_DEVICES = 3


def _page(request: Request, user: dict, conn: sqlite3.Connection, **ctx):
    rows = conn.execute("SELECT * FROM partner_devices ORDER BY registered_at, id").fetchall()
    return render(request, "devices.html", user, devices=[dict(r) for r in rows], max_devices=MAX_DEVICES, **ctx)


@router.get("")
def devices_page(request: Request, msg: str = "", user: dict = Depends(mod),
                 conn: sqlite3.Connection = Depends(get_db)):
    return _page(request, user, conn, msg=msg)


@router.post("")
def register(request: Request, name: str = Form(""), code: str = Form(""), user: dict = Depends(mod),
             conn: sqlite3.Connection = Depends(get_db)):
    name = name.strip()

    def fail(error: str, status: int = 400):
        return _page(request, user, conn, error=error, form_name=name, form_code=code, status_code=status)

    if not name or len(name) > 60:
        return fail("Nhập tên máy (tối đa 60 ký tự)")
    key = parse_machine_code(code)
    if not key:
        return fail("Mã máy không đúng, hãy sao chép lại đầy đủ từ app đối tác")
    device_id, public_key = key
    existing = conn.execute("SELECT name FROM partner_devices WHERE id = ?", (device_id,)).fetchone()
    if existing:
        return fail(f"Máy này đã được đăng ký với tên \"{existing['name']}\"", 409)
    # dem va ghi trong cung mot cau lenh de 2 nguoi bam cung luc cung khong vuot gioi han
    cur = conn.execute(
        "INSERT INTO partner_devices(id, name, public_key, registered_by, registered_at)"
        " SELECT ?, ?, ?, ?, ? WHERE (SELECT COUNT(*) FROM partner_devices) < ?",
        (device_id, name, public_key, user["username"], now_str(), MAX_DEVICES))
    if not cur.rowcount:
        return fail(f"Đã đủ {MAX_DEVICES} máy, hãy gỡ một máy trước", 409)
    log.info("%s dang ky may doi tac %s (%s)", user["username"], device_id, name)
    return RedirectResponse(f"/devices?{urlencode({'msg': f'Đã đăng ký máy {name}'})}", status_code=303)


@router.post("/{device_id}/delete")
def remove(device_id: str, user: dict = Depends(mod), conn: sqlite3.Connection = Depends(get_db)):
    row = conn.execute("SELECT name FROM partner_devices WHERE id = ?", (device_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Không tìm thấy máy")
    conn.execute("DELETE FROM partner_devices WHERE id = ?", (device_id,))
    log.info("%s go may doi tac %s (%s)", user["username"], device_id, row["name"])
    return RedirectResponse(f"/devices?{urlencode({'msg': 'Đã gỡ máy ' + row['name']})}", status_code=303)
