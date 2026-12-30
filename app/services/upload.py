"""Upload nguyen file mot lan: nhan stream ghi vao file tam, tinh MD5 tren duong di; sau do xu ly nen.

File tam trong data/tmp: <upload_id>.part khi dang nhan, file_<file_id>.part tu luc co File ID den khi
xu ly xong (xu ly loi thi giu lai de "Xu ly lai").
"""
import hashlib
import logging
import re
import sqlite3
import threading
import time
import unicodedata
import uuid
from pathlib import Path

from starlette.concurrency import run_in_threadpool

from app import config
from app.db import db_session, get_settings, now_str
from app.services import domain, media
from app.services import proxy as proxy_svc
from app.services.storage import get_storage

_md5_states: dict[str, tuple["hashlib._Hash", int]] = {}   # upload_id -> (md5 cua file da nhan, so byte)
RECV_BUFFER = 4 * 1024 * 1024
_lock = threading.Lock()
_path_lock = threading.Lock()   # chon ten file tren storage + ghi vao CSDL phai tuan tu
_active: set[int] = set()        # File ID dang duoc tien trinh nay xu ly
log = logging.getLogger("uvicorn.error")

ORPHAN_KEEP_SECONDS = 24 * 3600   # file tam khong con ai dung: tu xoa sau 1 ngay
INTERRUPTED = "App khởi động lại khi đang xử lý. Bấm Xử lý lại."
_TMP_UPLOAD = re.compile(r"([0-9a-f]{32})\.part")
_TMP_FILE = re.compile(r"file_(\d+)\.part")
_TMP_WORK = re.compile(r"(\d+)_(?:thumb\.jpg|proxy\.mp4)")


def safe_name(name: str) -> str:
    name = Path(name.replace("\\", "/")).name
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip() or "file.mp4"


def folder_name(unit: str) -> str:
    """Ten don vi -> ten folder ASCII, viet lien, bo dau tieng Viet va dau '-' (vd BanChuyendeKhoagiao)."""
    s = unicodedata.normalize("NFD", unit.replace("đ", "d").replace("Đ", "D"))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^A-Za-z0-9]", "", s) or "Khac"


def storage_path(unit: str, video_format: str, file_name: str, file_id: int, storage) -> str:
    """Duong dan tren storage: <TenDonViLienKhongDau>/<HD|4K>/<ten file>. Trung ten trong folder thi them _<file_id>."""
    folder = f"{folder_name(unit)}/{video_format}"
    name = safe_name(file_name)
    remote = f"{folder}/{name}"
    if storage.exists(remote):
        stem, dot, ext = name.rpartition(".")
        remote = f"{folder}/{stem}_{file_id}.{ext}" if dot else f"{folder}/{name}_{file_id}"
    return remote


def tmp_path(upload_id: str) -> Path:
    return config.TMP_DIR / f"{upload_id}.part"


def file_tmp(file_id: int) -> Path:
    return config.TMP_DIR / f"file_{file_id}.part"


def active_ids() -> set[int]:
    with _lock:
        return set(_active)


def claim(file_id: int) -> bool:
    """Danh dau file dang xu ly. False = da co luong khac xu ly (bam hai lan)."""
    with _lock:
        if file_id in _active:
            return False
        _active.add(file_id)
        return True


class Md5Mismatch(Exception):
    """MD5 server nhan duoc khac MD5 tinh tu file goc luc Check."""


def init_upload(conn: sqlite3.Connection, username: str, file_name: str, size: int, unit: str,
                md5: str, qc_result: str = "", qc_json: str = "",
                video_format: str = config.DEFAULT_VIDEO_FORMAT) -> str:
    """md5 la MD5 tinh tu file goc luc Check file (iCheck) tren may ky thuat."""
    upload_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO uploads(upload_id, file_name, size_bytes, unit, received, username, created_at,"
        " md5, qc_result, qc_json, video_format) VALUES (?,?,?,?,0,?,?,?,?,?,?)",
        (upload_id, safe_name(file_name), size, unit, username, now_str(),
         md5.upper(), qc_result, qc_json, video_format))
    tmp_path(upload_id).write_bytes(b"")
    with _lock:
        _md5_states[upload_id] = (hashlib.md5(), 0)
    return upload_id


def _rebuild_md5(upload_id: str, upto: int) -> "hashlib._Hash":
    h = hashlib.md5()
    remaining = upto
    with open(tmp_path(upload_id), "rb") as f:
        while remaining > 0:
            data = f.read(min(8 * 1024 * 1024, remaining))
            if not data:
                break
            h.update(data)
            remaining -= len(data)
    return h


def _write(f, h, data: bytes) -> None:
    f.write(data)
    h.update(data)


def _discard(conn: sqlite3.Connection, upload_id: str) -> None:
    tmp_path(upload_id).unlink(missing_ok=True)
    with _lock:
        _md5_states.pop(upload_id, None)
    conn.execute("DELETE FROM uploads WHERE upload_id = ?", (upload_id,))
    conn.commit()


async def receive(conn: sqlite3.Connection, upload_id: str, stream) -> int:
    """Nhan nguyen file tu stream (body request) vao file tam, vua ghi vua tinh MD5.
    Loi giua chung (dut ket noi, sai dung luong...) -> xoa file tam va upload; client phai Init lai."""
    row = conn.execute("SELECT * FROM uploads WHERE upload_id = ?", (upload_id,)).fetchone()
    if not row:
        raise KeyError("upload không tồn tại")
    if row["received"]:
        raise ValueError("Upload này đã nhận file rồi")
    expected = row["size_bytes"]
    h, total, buf = hashlib.md5(), 0, bytearray()
    try:
        with open(tmp_path(upload_id), "wb") as f:
            async for piece in stream:
                total += len(piece)
                if total > expected:
                    raise ValueError("Dữ liệu vượt quá dung lượng khai báo")
                buf += piece
                if len(buf) >= RECV_BUFFER:
                    await run_in_threadpool(_write, f, h, bytes(buf))
                    buf.clear()
            if buf:
                await run_in_threadpool(_write, f, h, bytes(buf))
        if total != expected:
            raise ValueError(f"Chưa nhận đủ file ({total}/{expected} byte)")
    except BaseException:
        _discard(conn, upload_id)
        raise
    conn.execute("UPDATE uploads SET received = ? WHERE upload_id = ?", (total, upload_id))
    conn.commit()
    with _lock:
        _md5_states[upload_id] = (h, total)
    return total


def cleanup_incomplete() -> int:
    """Luc khoi dong: moi upload dang do deu da dut (khong tiep tuc duoc) -> xoa file tam va dong trong bang uploads."""
    with db_session() as conn:
        ids = [r[0] for r in conn.execute("SELECT upload_id FROM uploads")]
        for upload_id in ids:
            tmp_path(upload_id).unlink(missing_ok=True)
        conn.execute("DELETE FROM uploads")
    return len(ids)


def finish_upload(conn: sqlite3.Connection, upload_id: str, username: str) -> dict:
    row = conn.execute("SELECT * FROM uploads WHERE upload_id = ?", (upload_id,)).fetchone()
    if not row:
        raise KeyError("upload không tồn tại")
    if row["received"] != row["size_bytes"]:
        raise ValueError(f"Chưa nhận đủ file ({row['received']}/{row['size_bytes']} byte)")
    with _lock:
        state = _md5_states.pop(upload_id, None)
    h = state[0] if state and state[1] == row["size_bytes"] else _rebuild_md5(upload_id, row["size_bytes"])
    received_md5 = h.hexdigest().upper()
    path = tmp_path(upload_id)
    if received_md5 != row["md5"]:
        # file bi loi khi truyen, hoac bi thay doi tren may ky thuat sau khi Check
        path.unlink(missing_ok=True)
        conn.execute("DELETE FROM uploads WHERE upload_id = ?", (upload_id,))
        raise Md5Mismatch(
            f"MD5 không khớp: lúc Check {row['md5']}, server nhận được {received_md5}. "
            "File bị lỗi khi truyền hoặc đã bị thay đổi sau khi Check - hãy Check và Upload lại.")
    md5 = row["md5"]
    try:
        info = media.probe(path)
        if row["video_format"] == "HD" and "mxf" not in info["container"]:
            raise RuntimeError("File HD phải là file MXF thật (đuôi .mxf nhưng nội dung không phải MXF)")
    except Exception:
        path.unlink(missing_ok=True)
        conn.execute("DELETE FROM uploads WHERE upload_id = ?", (upload_id,))
        raise
    duplicate = conn.execute(
        "SELECT file_id FROM files WHERE md5 = ? LIMIT 1", (md5,)).fetchone()
    now = now_str()
    cur = conn.execute(
        "INSERT INTO files(file_name, md5, size_bytes, duration_sec, duration_tc, fps, width, height,"
        " codec, unit, uploaded_by, uploaded_at, tech_checked_by, tech_checked_at, status,"
        " qc_result, qc_json, video_format)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'processing', ?, ?, ?)",
        (row["file_name"], md5, row["size_bytes"], info["duration_sec"], info["duration_tc"],
         info["fps"], info["width"], info["height"], info["codec"], row["unit"],
         username, now, username, now, row["qc_result"], row["qc_json"], row["video_format"]))
    file_id = cur.lastrowid
    conn.execute("DELETE FROM uploads WHERE upload_id = ?", (upload_id,))
    conn.execute("INSERT INTO reviews(file_id, reviewer_kind) VALUES (?, 'ban_phu_trach')", (file_id,))
    conn.execute("INSERT INTO reviews(file_id, reviewer_kind) VALUES (?, 'bien_tap_vien')", (file_id,))
    path = path.replace(file_tmp(file_id))
    claim(file_id)
    return {"file_id": file_id, "md5": md5, "duplicate_of": duplicate["file_id"] if duplicate else None,
            "_tmp": str(path), "_name": row["file_name"]}


def start_processing(file_id: int, tmp_file: str, file_name: str, verify: bool = False) -> None:
    threading.Thread(target=process_file, args=(file_id, Path(tmp_file), file_name, verify), daemon=True).start()


def _update(file_id: int, **cols) -> None:
    with db_session() as conn:
        conn.execute(f"UPDATE files SET {', '.join(f'{k} = ?' for k in cols)} WHERE file_id = ?",
                     (*cols.values(), file_id))


def _file_md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        while data := f.read(8 * 1024 * 1024):
            h.update(data)
    return h.hexdigest().upper()


def process_file(file_id: int, tmp_file: Path, file_name: str, verify: bool = False) -> None:
    """Thumbnail (thumbs/) -> proxy (proxy/, neu bat) -> day file goc len folder don vi -> xoa file tam.

    Duong dan tren storage duoc ghi vao CSDL ngay khi co, nen lan xu ly lai ghi de dung cho cu va
    nut Xoa don duoc phan do dang. verify=True (xu ly lai): kiem tra MD5 cua ban tam truoc.
    """
    claim(file_id)
    tmp_thumb = config.TMP_DIR / f"{file_id}_thumb.jpg"
    tmp_proxy = config.TMP_DIR / f"{file_id}{proxy_svc.SUFFIX}"
    try:
        with db_session() as conn:
            settings = get_settings(conn)
            row = dict(conn.execute("SELECT * FROM files WHERE file_id = ?", (file_id,)).fetchone())
            old_proxy = row["proxy_path"] if row["proxy_path"] and not domain.path_shared(
                conn, row["proxy_path"], file_id) else ""
        if verify and _file_md5(tmp_file) != row["md5"]:
            raise RuntimeError("Bản tạm trên server không khớp MD5. Hãy Xóa file rồi Upload lại.")
        unit, video_format = row["unit"], row["video_format"]
        storage = get_storage(settings)
        try:
            media.make_thumbnail(tmp_file, tmp_thumb)
            thumb_remote = f"{config.THUMB_FOLDER}/{file_id}.jpg"
            storage.put(tmp_thumb, thumb_remote)
            _update(file_id, thumb_path=thumb_remote)
        except Exception:
            log.exception("File %s: khong tao duoc thumbnail", file_id)   # khong chan viec xu ly file
        # trinh duyet khong phat duoc MXF nen file HD luon phai co proxy de kiem duyet
        if settings.get("create_proxy") == "1" or video_format == "HD":
            media.make_proxy(tmp_file, tmp_proxy)
            if old_proxy:
                storage.put(tmp_proxy, old_proxy)
                _update(file_id, proxy_size=tmp_proxy.stat().st_size)
            else:
                stored = proxy_svc.store_new(storage, tmp_proxy, file_name, file_id)
                _update(file_id, proxy_path=stored["path"], proxy_base=stored["base"], proxy_size=stored["size"])
        for name in config.VIDEO_FORMATS:   # moi don vi luon co du hai folder con HD va 4K
            storage.makedirs(f"{folder_name(unit)}/{name}")
        with _path_lock:
            with db_session() as conn:
                remote = row["storage_path"]
                if not remote or domain.path_shared(conn, remote, file_id):
                    remote = storage_path(unit, video_format, file_name, file_id, storage)
                    if domain.path_shared(conn, remote, file_id):   # file khac da nhan ten nay nhung chua day xong
                        stem, dot, ext = remote.rpartition(".")
                        remote = f"{stem}_{file_id}{dot}{ext}"
            _update(file_id, storage_path=remote)
        storage.put(tmp_file, remote)
        _update(file_id, status="ready", status_msg="")
        tmp_file.unlink(missing_ok=True)
    except Exception as exc:  # giu file tam de co the xu ly lai
        log.exception("File %s: loi xu ly", file_id)
        _update(file_id, status="error", status_msg=str(exc)[:500])
    finally:
        tmp_thumb.unlink(missing_ok=True)
        tmp_proxy.unlink(missing_ok=True)
        with _lock:
            _active.discard(file_id)


# ---- file bi gian doan va file tam --------------------------------------------

def recover_interrupted() -> int:
    """Luc khoi dong: file "dang xu ly" ma may nay con giu ban tam la bi dut giua chung -> chuyen sang loi.

    Khong dung den file khong co ban tam o day (co the may khac dung chung database dang xu ly).
    """
    with db_session() as conn:
        ids = [r[0] for r in conn.execute("SELECT file_id FROM files WHERE status = 'processing'")
               if file_tmp(r[0]).exists()]
        conn.executemany("UPDATE files SET status = 'error', status_msg = ? WHERE file_id = ?",
                         [(INTERRUPTED, i) for i in ids])
    return len(ids)


def scan_tmp(conn: sqlite3.Connection) -> list[dict]:
    """File tam tren server. state: busy (dang dung) | failed (ban tam cua file loi) | orphan (khong con dung)."""
    uploads = {r[0] for r in conn.execute("SELECT upload_id FROM uploads")}
    statuses = {r[0]: r[1] for r in conn.execute("SELECT file_id, status FROM files")}
    active = active_ids()
    out = []
    for path in sorted(config.TMP_DIR.glob("*")):
        file_id = None
        if m := _TMP_UPLOAD.fullmatch(path.name):
            state = "busy" if m[1] in uploads else "orphan"
        elif m := _TMP_FILE.fullmatch(path.name):
            file_id = int(m[1])
            state = ("busy" if file_id in active else
                     "failed" if statuses.get(file_id) in ("error", "processing") else "orphan")
        elif m := _TMP_WORK.fullmatch(path.name):
            file_id = int(m[1])
            state = "busy" if file_id in active else "orphan"
        else:
            continue   # file la: khong dung den
        try:
            st = path.stat()
        except OSError:
            continue
        out.append({"path": path, "name": path.name, "size": st.st_size, "mtime": st.st_mtime,
                    "state": state, "file_id": file_id})
    return out


def purge_tmp(conn: sqlite3.Connection, orphan_age: float, failed_age: float | None) -> tuple[int, int]:
    """Xoa file tam cu hon han dinh (giay). failed_age=None: giu ban tam cua file loi. Tra ve (so file, byte)."""
    limits = {"orphan": orphan_age, "failed": failed_age}
    count = size = 0
    for t in scan_tmp(conn):
        limit = limits.get(t["state"])
        if limit is None or time.time() - t["mtime"] < limit:
            continue
        try:
            t["path"].unlink()
        except OSError as exc:
            log.warning("Don file tam: khong xoa duoc %s: %s", t["name"], exc)
            continue
        count, size = count + 1, size + t["size"]
    if count:
        log.info("Don file tam: xoa %s file (%.2f GB)", count, size / 1024 ** 3)
    return count, size
