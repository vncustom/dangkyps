"""Quan tri: tim va xoa video cu, cau hinh tu dong don, file tam, xem dung luong."""
import shutil
import socket
import sqlite3
from datetime import date, datetime
from urllib.parse import parse_qsl, urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from app import config
from app.db import get_db, now_str, set_setting
from app.security import require_roles
from app.services import cleanup, logs, upload
from app.web import render

router = APIRouter(prefix="/admin/videos")
admin_only = require_roles()   # chi admin
FILTERS = ("date_from", "date_to", "older", "review", "ticket", "video_format", "unit", "q", "state", "view")
PAGE_LIMIT = 500
TMP_MIN_AGE = 3600   # nut xoa tay: chi dong den file tam khong doi trong 1 gio


def _day(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).strftime("%d/%m/%Y")


def _temp_files(conn: sqlite3.Connection) -> list[dict]:
    keep = {"orphan": upload.ORPHAN_KEEP_SECONDS, "failed": config.TMP_KEEP_DAYS * 86400}
    return [{**t, "at": _day(t["mtime"]), "expires": _day(t["mtime"] + keep[t["state"]]) if t["state"] in keep else ""}
            for t in upload.scan_tmp(conn)]


def _date(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return ""


@router.get("")
def videos_page(request: Request, date_from: str = "", date_to: str = "", older: str = "", review: str = "",
                ticket: str = "", video_format: str = "", unit: str = "", q: str = "", state: str = "present",
                view: str = "", msg: str = "", error: str = "",
                user: dict = Depends(admin_only), conn: sqlite3.Connection = Depends(get_db)):
    s = cleanup.settings(conn)
    auto = cleanup.auto_candidates(conn, int(s["cleanup_days"]), s["cleanup_unreviewed"] == "1")
    if view == "auto":
        files = auto
    else:
        files = cleanup.search(conn, date_from=_date(date_from), date_to=_date(date_to),
                               older=int(older) if older.isdigit() else None, review=review, ticket=ticket,
                               video_format=video_format, unit=unit, q=q, state=state)
    stored = cleanup.search(conn)
    params = {k: v for k, v in request.query_params.items() if k in FILTERS and v}
    return render(request, "admin_videos.html", user, files=files[:PAGE_LIMIT], matched=len(files),
                  matched_size=sum(f["video_size"] for f in files), stored=len(stored),
                  stored_size=sum(f["video_size"] for f in stored), s=s, auto_count=len(auto),
                  auto_size=sum(f["video_size"] for f in auto), next_run=cleanup.next_run(s),
                  other_host=s["cleanup_host"] if s["cleanup_host"] != socket.gethostname() else "",
                  disk=shutil.disk_usage(config.DATA_DIR), log_usage=logs.usage(), units=config.UNITS,
                  formats=list(config.VIDEO_FORMATS), f_=params, view=view, state=state,
                  temps=_temp_files(conn), keep_days=config.TMP_KEEP_DAYS,
                  back=urlencode(params), msg=msg, error=error)


def _back(back: str, **extra) -> RedirectResponse:
    params = [(k, v) for k, v in parse_qsl(back) if k in FILTERS] + [(k, v) for k, v in extra.items() if v]
    return RedirectResponse(f"/admin/videos?{urlencode(params)}", status_code=303)


@router.post("/delete")
def delete_selected(file_id: list[int] = Form([]), allow_missing: str = Form(""), back: str = Form(""),
                    user: dict = Depends(admin_only), conn: sqlite3.Connection = Depends(get_db)):
    if not file_id:
        return _back(back, error="Chưa chọn file nào")
    done, failed = cleanup.delete_videos(conn, file_id[:PAGE_LIMIT], user["username"], bool(allow_missing))
    size = sum(f["video_size"] for f in done) / 1024 ** 3
    error = "; ".join(f"File {i}: {reason}" for i, reason in failed[:5])
    if len(failed) > 5:
        error += f"; và {len(failed) - 5} file khác (xem log)"
    return _back(back, msg=f"Đã xóa video của {len(done)} file, giải phóng {size:,.2f} GB" if done else "",
                 error=error)


@router.post("/tmp")
def clear_temp(failed: str = Form(""), user: dict = Depends(admin_only),
               conn: sqlite3.Connection = Depends(get_db)):
    count, size = upload.purge_tmp(conn, TMP_MIN_AGE, TMP_MIN_AGE if failed else None)
    return _back("", msg=f"Đã xóa {count} file tạm, giải phóng {size / 1024 ** 3:,.2f} GB" if count
                 else "Không có file tạm nào xóa được (file mới tạo dưới 1 giờ được giữ lại)")


@router.post("/auto")
def save_auto(days: str = Form(""), enabled: str = Form(""), unreviewed: str = Form(""),
              user: dict = Depends(admin_only), conn: sqlite3.Connection = Depends(get_db)):
    days = days.strip() or cleanup.DEFAULTS["cleanup_days"]
    if not days.isdigit() or not 1 <= int(days) <= cleanup.MAX_DAYS:
        raise HTTPException(400, f"Số ngày phải từ 1 đến {cleanup.MAX_DAYS}")
    set_setting(conn, "cleanup_days", str(int(days)))
    set_setting(conn, "cleanup_unreviewed", "1" if unreviewed else "0")
    set_setting(conn, "cleanup_enabled", "1" if enabled else "0")
    if enabled:   # may nay chiu trach nhiem don; luot dau tu ngay mai de con kip xem lai
        set_setting(conn, "cleanup_host", socket.gethostname())
        set_setting(conn, "cleanup_last_run", now_str())
    return _back("", msg="Đã lưu cài đặt tự dọn video")
