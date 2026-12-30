"""Don video cu tren storage (thu cong va tu dong).

Chi xoa file video (goc + proxy). Giu lai: ban ghi file, thumbnail, ket qua duyet va phieu.
Khong bao gio xoa video cua phieu co ngay phat song tu hom nay tro di, hoac file dang xu ly.
"""
import logging
import socket
import sqlite3
import threading
from datetime import date, timedelta

from app import config
from app.db import db_session, get_settings, now_str, set_setting
from app.services import domain, mssql_sync, upload
from app.services.storage import get_storage

AUTO_USER = "tự động"
DEFAULTS = {"cleanup_enabled": "0", "cleanup_days": "30", "cleanup_unreviewed": "0",
            "cleanup_host": "", "cleanup_last_run": "", "cleanup_last_result": ""}
MAX_DAYS = 3650
CHECK_SECONDS = 600

log = logging.getLogger("uvicorn.error")
_lock = threading.Lock()   # xoa thu cong va tu dong khong chay chong len nhau
_stop = threading.Event()
_thread: threading.Thread | None = None


def settings(conn: sqlite3.Connection) -> dict:
    values = get_settings(conn)
    return {key: values.get(key, default) for key, default in DEFAULTS.items()}


def video_size(f: dict) -> int:
    return (f["size_bytes"] if f["storage_path"] else 0) + (f["proxy_size"] if f["proxy_path"] else 0)


def describe(f: dict, today: date | None = None) -> dict:
    """Them cac truong dung cho viec don: co video khong, dung luong, so ngay tuoi, ly do khong duoc xoa."""
    today = today or date.today()
    has_video = bool(f["storage_path"] or f["proxy_path"])
    air = f["ngay_phat_song"] or ""
    # tuoi tinh tu moc muon nhat: ngay upload hoac ngay phat song
    ref = max(f["uploaded_at"][:10], air)
    try:
        age = (today - date.fromisoformat(ref)).days
    except ValueError:
        age = 0
    blocked = ""
    if f["status"] == "processing":
        blocked = "Đang xử lý"
    elif f["status"] == "error":
        blocked = "Xử lý lỗi"   # xu ly lai hoac xoa o trang Upload
    elif air >= today.isoformat():
        blocked = "Chờ phát sóng"
    elif not has_video:
        blocked = "Không còn video"
    return {**f, "has_video": has_video, "video_size": video_size(f), "age_days": age, "blocked": blocked}


def search(conn: sqlite3.Connection, *, date_from: str = "", date_to: str = "", older: int | None = None,
           review: str = "", ticket: str = "", video_format: str = "", unit: str = "", q: str = "",
           state: str = "present") -> list[dict]:
    """File khop tieu chi, cu nhat truoc. state: present (con video) | deleted (da xoa) | all."""
    where, args = [], []
    if date_from:
        where.append("substr(f.uploaded_at, 1, 10) >= ?")
        args.append(date_from)
    if date_to:
        where.append("substr(f.uploaded_at, 1, 10) <= ?")
        args.append(date_to)
    if video_format:
        where.append("f.video_format = ?")
        args.append(video_format)
    if q.strip():
        where.append("(f.file_name LIKE ? OR CAST(f.file_id AS TEXT) = ?)")
        args += [f"%{q.strip()}%", q.strip()]
    rows = domain.list_files(conn, unit=unit or None, where=" AND ".join(where), params=tuple(args))
    out = []
    for f in map(describe, rows):
        if state == "present" and not f["has_video"] or state == "deleted" and not f["video_deleted_at"]:
            continue
        if review and f["review_state"] != review:
            continue
        if ticket == "none" and f["so_phieu"] or ticket == "has" and not f["so_phieu"]:
            continue
        if older is not None and f["age_days"] <= older:
            continue
        out.append(f)
    return out[::-1]


def auto_candidates(conn: sqlite3.Connection, days: int, include_unreviewed: bool) -> list[dict]:
    return [f for f in search(conn, older=days)
            if not f["blocked"] and (include_unreviewed or f["review_state"] != "chua")]


def delete_videos(conn: sqlite3.Connection, file_ids: list[int], username: str,
                  allow_missing: bool = False) -> tuple[list[dict], list[tuple[int, str]]]:
    """Xoa video cua tung file, commit sau moi buoc. Tra ve (da xoa, [(file_id, ly do khong xoa)]).

    allow_missing: file khong thay tren storage (da xoa tay) thi van danh dau da xoa. Mac dinh bao loi,
    vi cung co the do cau hinh storage sai.
    """
    done, failed = [], []
    with _lock:
        storage = get_storage(get_settings(conn))
        for file_id in file_ids:
            row = domain.get_file(conn, file_id)
            if not row:
                failed.append((file_id, "Không tìm thấy file"))
                continue
            f = describe(row)   # kiem tra lai ngay truoc khi xoa: phieu co the vua doi
            if f["blocked"]:
                failed.append((file_id, f["blocked"]))
                continue
            try:
                for column in ("storage_path", "proxy_path"):
                    path = f[column]
                    if not path:
                        continue
                    if not domain.path_shared(conn, path, file_id):
                        if storage.exists(path):
                            storage.delete(path)
                            if storage.exists(path):
                                raise RuntimeError("Storage không cho xóa (kiểm tra quyền FTP)")
                        elif not allow_missing:
                            raise RuntimeError(f"Không thấy {path} trên storage")
                    conn.execute(f"UPDATE files SET {column} = '' WHERE file_id = ?", (file_id,))
                    conn.commit()
            except Exception as exc:  # noqa: BLE001 - mot file loi khong chan cac file khac
                log.warning("Don video: khong xoa duoc file %s: %s", file_id, exc)
                failed.append((file_id, str(exc)[:200]))
                continue
            conn.execute("UPDATE files SET proxy_base = '', proxy_size = 0, video_deleted_at = ?,"
                         " video_deleted_by = ? WHERE file_id = ?", (now_str(), username, file_id))
            conn.commit()
            log.info("Don video: %s xoa video file %s (%s)", username, file_id, f["file_name"])
            done.append(f)
    return done, failed


# ---- tu dong ----------------------------------------------------------------

def run_auto() -> int | None:
    """Don tu dong, toi da mot lan moi ngay. None = khong chay lan nay; so = so file da xoa video."""
    with db_session() as conn:
        s = settings(conn)
        if s["cleanup_enabled"] != "1" or s["cleanup_last_run"][:10] >= date.today().isoformat():
            return None
        # chi may da bat tinh nang moi chay: may test dung chung database se khong tu xoa
        if s["cleanup_host"] != socket.gethostname():
            return None
        db = mssql_sync.status()
        if db["enabled"] and db["ok"] is False:   # du lieu local co the cu
            return None
        ids = [f["file_id"] for f in auto_candidates(conn, int(s["cleanup_days"]), s["cleanup_unreviewed"] == "1")]
        done, failed = delete_videos(conn, ids, AUTO_USER)
        size = sum(f["video_size"] for f in done) / 1024 ** 3
        set_setting(conn, "cleanup_last_run", now_str())
        set_setting(conn, "cleanup_last_result",
                    f"Đã xóa video của {len(done)} file ({size:,.2f} GB), không xóa được {len(failed)}")
        return len(done)


def next_run(s: dict) -> str:
    """Ngay som nhat luot tu dong tiep theo co the chay (dd/mm/yyyy)."""
    today = date.today()
    day = today + timedelta(days=1) if s["cleanup_last_run"][:10] >= today.isoformat() else today
    return day.strftime("%d/%m/%Y")


def purge_temp() -> None:
    """File tam tren server: tu don ke ca khi tu don video dang tat."""
    with db_session() as conn:
        upload.purge_tmp(conn, upload.ORPHAN_KEEP_SECONDS, config.TMP_KEEP_DAYS * 86400)


def _loop() -> None:
    while not _stop.wait(CHECK_SECONDS):
        for job in (run_auto, purge_temp):
            try:
                job()
            except Exception:  # noqa: BLE001
                log.exception("Don tu dong bi loi (%s)", job.__name__)


def start() -> None:
    global _thread
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="video-cleanup", daemon=True)
    _thread.start()


def stop() -> None:
    _stop.set()
