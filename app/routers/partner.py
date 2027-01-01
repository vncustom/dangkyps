"""API cho app cua doi tac: doc phieu / tinh trang duyet, ghi AssetForm ID, AssetForm Status va Code chuong trinh.

Xac thuc: chu ky cua may da dang ky (services/device_auth.py, routers/devices.py). Khong dung cookie.
Tai lieu cho doi tac: docs/doi-tac-api.md. Doi cau truc tra ve = hong app doi tac, chi them truong.
"""
import json
import logging
import re
import sqlite3
import time
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request

from app import config
from app.db import get_db, now_str
from app.routers.tickets import set_proxy_prefix
from app.services import device_auth, domain, ticket_code

router = APIRouter(prefix="/api/partner/v1")
log = logging.getLogger("uvicorn.error")

MAX_BODY = 10_000
MAX_ASSETFORM_ID = 100
WRITABLE = ("assetFormId", "assetFormStatus", "codeChuongTrinh")   # chi cac truong nay ghi duoc
TICKET_SELECT = """
SELECT t.*, COALESCE(NULLIF(u.full_name, ''), t.created_by) AS creator_name
FROM tickets t LEFT JOIN users u ON u.username = t.created_by
"""


# ---- xac thuc may ---------------------------------------------------------

async def _body(request: Request) -> bytes:
    data = bytearray()
    async for piece in request.stream():
        data += piece
        if len(data) > MAX_BODY:
            raise HTTPException(413, "Dữ liệu gửi lên quá lớn")
    return bytes(data)


def device(request: Request, body: bytes = Depends(_body), conn: sqlite3.Connection = Depends(get_db)) -> dict:
    device_id = request.headers.get("x-device-id", "")
    timestamp = request.headers.get("x-timestamp", "")
    signature = request.headers.get("x-signature", "")
    if not (device_id and timestamp and signature):
        raise HTTPException(401, "Thiếu chữ ký của máy")
    dev = conn.execute("SELECT * FROM partner_devices WHERE id = ?", (device_id,)).fetchone()
    if not dev:
        raise HTTPException(401, "Máy này chưa được đăng ký hoặc đã bị gỡ")
    if not re.fullmatch(r"[0-9]{1,12}", timestamp) or abs(time.time() - int(timestamp)) > device_auth.MAX_SKEW_SEC:
        raise HTTPException(401, "Giờ trên máy lệch quá 5 phút, hãy chỉnh lại đồng hồ Windows")
    target = request.scope.get("raw_path", request.url.path.encode()).decode("latin-1").split("?")[0]
    query = request.scope.get("query_string", b"").decode("latin-1")
    if query:
        target += "?" + query
    if not device_auth.verify_request(dev["public_key"], request.method, target, timestamp, body, signature):
        raise HTTPException(401, "Chữ ký không hợp lệ")

    ip = request.client.host if request.client else ""
    try:
        idle = (datetime.now() - datetime.strptime(dev["last_seen_at"], "%Y-%m-%d %H:%M:%S")).total_seconds()
    except ValueError:
        idle = None
    if ip != dev["last_ip"] or idle is None or idle > 600:   # khong ghi CSDL o moi lan hoi
        conn.execute("UPDATE partner_devices SET last_seen_at = ?, last_ip = ? WHERE id = ?",
                     (now_str(), ip, device_id))
        conn.commit()
    return {"id": device_id, "name": dev["name"], "body": body}


# ---- du lieu tra ve -------------------------------------------------------

def _reviews(conn: sqlite3.Connection, file_ids: list[int]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    if not file_ids:
        return out
    marks = ",".join("?" * len(file_ids))
    for r in conn.execute(
            "SELECT r.*, COALESCE(NULLIF(u.full_name, ''), r.reviewer) AS reviewer_name FROM reviews r"
            f" LEFT JOIN users u ON u.username = r.reviewer WHERE r.file_id IN ({marks})"
            " ORDER BY r.file_id, r.reviewer_kind", file_ids):
        out.setdefault(r["file_id"], []).append({
            "kind": r["reviewer_kind"], "result": r["result"], "reviewer": r["reviewer"],
            "reviewerName": r["reviewer_name"], "comment": r["comment"], "reviewedAt": r["reviewed_at"]})
    return out


def _file_dto(f: dict, reviews: list[dict]) -> dict:
    return {
        "fileId": f["file_id"], "fileName": f["file_name"], "videoFormat": f["video_format"], "md5": f["md5"],
        "sizeBytes": f["size_bytes"], "durationSec": f["duration_sec"], "durationTc": f["duration_tc"],
        "width": f["width"], "height": f["height"], "fps": f["fps"], "codec": f["codec"], "unit": f["unit"],
        "storagePath": f["storage_path"], "uploadedBy": f["uploaded_by"], "uploadedAt": f["uploaded_at"],
        "techCheckedBy": f["tech_checked_by"], "techCheckedAt": f["tech_checked_at"],
        "status": f["status"], "qcResult": f["qc_result"], "reviewState": f["review_state"],
        "videoDeletedAt": f["video_deleted_at"],
        "soPhieu": f["so_phieu"], "reviews": reviews,
    }


def _ticket_dtos(conn: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[dict]:
    file_ids = [r["file_id"] for r in rows if r["file_id"]]
    reviews = _reviews(conn, file_ids)
    files = {}
    if file_ids:
        marks = ",".join("?" * len(file_ids))
        files = {f["file_id"]: f for f in domain.list_files(conn, where=f"f.file_id IN ({marks})",
                                                           params=tuple(file_ids))}
    return [{
        "soPhieu": t["so_phieu"],
        "assetFormId": t["assetform_id"],
        "assetFormStatus": bool(t["assetform_status"]),
        "kenh": t["kenh"],
        "tenChuongTrinh": t["ten_chuong_trinh"],
        "codeChuongTrinh": t["code_chuong_trinh"],
        "ngayPhatSong": t["ngay_phat_song"],
        "theLoai": t["the_loai"],
        "theLoaiMoTa": config.THE_LOAI.get(t["the_loai"], ""),
        "donVi": config.THE_LOAI_DON_VI.get(t["the_loai"], t["the_loai"]),
        "nguonCungCap": t["nguon_cung_cap"],
        "ghiChu": t["ghi_chu"],
        "createdBy": t["created_by"],
        "creatorName": t["creator_name"],
        "createdAt": t["created_at"],
        "file": _file_dto(files[t["file_id"]], reviews.get(t["file_id"], [])) if t["file_id"] in files else None,
    } for t in rows]


def _paging(page: str, page_size: str) -> tuple[int, int]:
    def number(text: str, default: int) -> int:
        return int(text) if re.fullmatch(r"[0-9]{1,9}", text) else default
    return max(number(page, 1), 1), min(max(number(page_size, 100), 1), 200)


def _date(value: str, name: str) -> str:
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, f"{name} phải có dạng YYYY-MM-DD")


# ---- doc ------------------------------------------------------------------

@router.get("/tickets")
def tickets(request: Request, assetFormStatus: str = "", missing: str = "", kenh: str = "",
            page: str = "", pageSize: str = "",
            dev: dict = Depends(device), conn: sqlite3.Connection = Depends(get_db)):
    where, args = [], []
    if assetFormStatus in ("0", "1"):
        where.append("t.assetform_status = ?")
        args.append(int(assetFormStatus))
    if missing == "1":
        where.append("t.assetform_id = ''")
    if kenh:
        where.append("t.kenh = ?")
        args.append(kenh)
    for name, op in (("from", ">="), ("to", "<=")):   # "from" la tu khoa Python nen doc tu query_params
        value = request.query_params.get(name, "")
        if value:
            where.append(f"t.ngay_phat_song {op} ?")
            args.append(_date(value, name))
    clause = f" WHERE {' AND '.join(where)}" if where else ""
    number, size = _paging(page, pageSize)
    total = conn.execute(f"SELECT COUNT(*) FROM tickets t{clause}", args).fetchone()[0]
    rows = conn.execute(f"{TICKET_SELECT}{clause} ORDER BY t.ngay_phat_song, t.so_phieu LIMIT ? OFFSET ?",
                        (*args, size, (number - 1) * size)).fetchall()
    return {"tickets": _ticket_dtos(conn, rows), "total": total, "page": number, "pageSize": size}


def _ticket_row(conn: sqlite3.Connection, so_phieu: int) -> sqlite3.Row:
    row = conn.execute(f"{TICKET_SELECT} WHERE t.so_phieu = ?", (so_phieu,)).fetchone()
    if not row:
        raise HTTPException(404, "Không tìm thấy phiếu")
    return row


@router.get("/tickets/{so_phieu}")
def ticket(so_phieu: int, dev: dict = Depends(device), conn: sqlite3.Connection = Depends(get_db)):
    return {"ticket": _ticket_dtos(conn, [_ticket_row(conn, so_phieu)])[0]}


@router.get("/files")
def files(request: Request, reviewState: str = "", videoFormat: str = "", unit: str = "", page: str = "",
          pageSize: str = "", dev: dict = Depends(device), conn: sqlite3.Connection = Depends(get_db)):
    """Moi file da upload kem tinh trang duyet (ca file chua len phieu, file Khong dat) - de thong ke."""
    if reviewState and reviewState not in ("chua", "dat", "khong_dat"):
        raise HTTPException(400, "reviewState phải là chua, dat hoặc khong_dat")
    where, args = [], []
    if videoFormat:
        where.append("f.video_format = ?")
        args.append(videoFormat.upper())
    if unit:
        where.append("f.unit = ?")
        args.append(unit)
    for name, op in (("from", ">="), ("to", "<=")):
        value = request.query_params.get(name, "")
        if value:
            where.append(f"substr(f.uploaded_at, 1, 10) {op} ?")
            args.append(_date(value, name))
    rows = domain.list_files(conn, where=" AND ".join(where), params=tuple(args))
    if reviewState:
        rows = [f for f in rows if f["review_state"] == reviewState]
    number, size = _paging(page, pageSize)
    shown = rows[(number - 1) * size:number * size]
    reviews = _reviews(conn, [f["file_id"] for f in shown])
    return {"files": [_file_dto(f, reviews.get(f["file_id"], [])) for f in shown],
            "total": len(rows), "page": number, "pageSize": size}


# ---- ghi ------------------------------------------------------------------

@router.patch("/tickets/{so_phieu}/assetform")
def write_assetform(so_phieu: int, dev: dict = Depends(device), conn: sqlite3.Connection = Depends(get_db)):
    try:
        data = json.loads(dev["body"].decode("utf-8"))
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise HTTPException(400, "Body phải là JSON object")
    unknown = [k for k in data if k not in WRITABLE]
    if unknown:
        raise HTTPException(400, f"Trường không được phép: {', '.join(unknown)}")
    if not data:
        raise HTTPException(400, "Gửi assetFormId, assetFormStatus và/hoặc codeChuongTrinh")
    new_id, new_status = data.get("assetFormId"), data.get("assetFormStatus")
    if "assetFormId" in data and (not isinstance(new_id, str) or len(new_id.strip()) > MAX_ASSETFORM_ID
                                  or any(ord(c) < 32 for c in new_id.strip())):
        raise HTTPException(400, f"assetFormId phải là chuỗi tối đa {MAX_ASSETFORM_ID} ký tự")
    if "assetFormStatus" in data and not isinstance(new_status, bool):
        raise HTTPException(400, "assetFormStatus phải là true hoặc false")
    new_code = data.get("codeChuongTrinh")
    if "codeChuongTrinh" in data:
        if not isinstance(new_code, str):
            raise HTTPException(400, "codeChuongTrinh phải là chuỗi")
        new_code = new_code.strip()
        error = ticket_code.format_error(new_code)
        if error:
            raise HTTPException(400, error)

    t = _ticket_row(conn, so_phieu)
    asset_id = new_id.strip() if "assetFormId" in data else t["assetform_id"]
    if asset_id and new_status is True:
        raise HTTPException(400, "Phiếu đã có AssetForm ID thì assetFormStatus phải là false")
    # ghi ID (khac rong) la het cho cap, du doi tac khong gui status
    status = False if asset_id else (new_status if "assetFormStatus" in data else bool(t["assetform_status"]))
    code = new_code if "codeChuongTrinh" in data else t["code_chuong_trinh"]
    if code != t["code_chuong_trinh"]:
        error = ticket_code.duplicate_error(conn, code, so_phieu)
        if error:
            raise HTTPException(409, error)
    changed = (asset_id != t["assetform_id"] or status != bool(t["assetform_status"])
               or code != t["code_chuong_trinh"])
    if changed:
        conn.execute("UPDATE tickets SET assetform_id = ?, assetform_status = ?, code_chuong_trinh = ?"
                     " WHERE so_phieu = ?", (asset_id, int(status), code, so_phieu))
        if t["file_id"] and asset_id != t["assetform_id"]:
            set_proxy_prefix(conn, t["file_id"], asset_id)
        log.info("Doi tac [%s %s] ghi phieu %s: AssetForm ID %r -> %r, Status %s, Code %r -> %r", dev["id"],
                 dev["name"], so_phieu, t["assetform_id"], asset_id, status, t["code_chuong_trinh"], code)
    return {"ok": True, "changed": changed, "soPhieu": so_phieu, "assetFormId": asset_id,
            "assetFormStatus": status, "codeChuongTrinh": code}
