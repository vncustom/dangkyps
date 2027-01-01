"""Buoc 3: thu ky tao phieu DKPS va nap file da kiem duyet vao phieu."""
import sqlite3
from datetime import date, datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import RedirectResponse

from app import config
from app.db import get_db, now_str
from app.security import require_roles
from app.services import domain, proxy, ticket_code
from app.web import render

router = APIRouter()
thu_ky = require_roles("thu_ky")
admin_only = require_roles()   # doi file cua phieu: chi admin (MOD cung khong)

TICKET_SELECT = """
SELECT t.*, f.file_name, f.video_format, f.md5, f.duration_tc, f.size_bytes, f.thumb_path, f.status AS file_status
FROM tickets t LEFT JOIN files f ON f.file_id = t.file_id
"""


REQUEST_ETERE = "request_etere"   # gia tri nut "Cap ID Etere"


def _validate(conn: sqlite3.Connection, so_phieu: int, code: str, kenh: str, ten: str, ngay: str,
              the_loai: str, nguon: str, action: str = "") -> list[str]:
    """AssetForm ID khong bat buoc: co the de trong roi bam "Cap ID Etere" cho doi tac cap."""
    errors = []
    if action == REQUEST_ETERE and not (ten.strip() and code.strip() and the_loai in config.THE_LOAI):
        errors.append("Nhập Tên chương trình, Code chương trình và Thể loại trước khi bấm Cấp ID Etere")
    if kenh not in config.KENH_SONG:
        errors.append("Kênh sóng không hợp lệ")
    if not ten.strip():
        errors.append("Chưa nhập tên chương trình")
    code = code.strip()
    code_error = ticket_code.format_error(code) or ticket_code.duplicate_error(conn, code, so_phieu)
    if code_error:
        errors.append(code_error)
    try:
        datetime.strptime(ngay, "%Y-%m-%d")
    except ValueError:
        errors.append("Ngày phát sóng không hợp lệ")
    if the_loai not in config.THE_LOAI:
        errors.append("Chưa chọn thể loại")
    if nguon not in config.NGUON_CUNG_CAP:
        errors.append("Chưa chọn nguồn cung cấp")
    return errors


def _form_ctx() -> dict:
    return dict(kenh_list=config.KENH_SONG, the_loai=config.THE_LOAI, nguon_list=config.NGUON_CUNG_CAP,
                code_max=config.CODE_CHUONG_TRINH_MAX)


def _get_ticket(conn: sqlite3.Connection, so_phieu: int) -> dict:
    row = conn.execute(TICKET_SELECT + " WHERE t.so_phieu = ?", (so_phieu,)).fetchone()
    if not row:
        raise HTTPException(404, "Không tìm thấy phiếu")
    return dict(row)


def set_proxy_prefix(conn: sqlite3.Connection, file_id: int, assetform_id: str | None) -> None:
    """Doi ten file proxy tren storage theo AssetForm ID cua phieu (None = tra ve ten goc)."""
    try:
        proxy.set_prefix(conn, file_id, assetform_id)
    except Exception as exc:
        raise HTTPException(502, f"Không đổi được tên file proxy trên storage: {exc}")


@router.get("/tickets")
def ticket_list(request: Request, q: str = "", user: dict = Depends(thu_ky),
                conn: sqlite3.Connection = Depends(get_db)):
    sql, args = TICKET_SELECT, []
    if q.strip():
        like = f"%{q.strip()}%"
        sql += (" WHERE CAST(t.so_phieu AS TEXT) LIKE ? OR t.assetform_id LIKE ?"
                " OR t.ten_chuong_trinh LIKE ? OR f.file_name LIKE ? OR t.code_chuong_trinh LIKE ?")
        args = [like] * 5
    rows = conn.execute(sql + " ORDER BY t.so_phieu DESC LIMIT 500", args).fetchall()
    return render(request, "ticket_list.html", user, tickets=[dict(r) for r in rows], q=q)


@router.get("/tickets/new")
def ticket_new(request: Request, user: dict = Depends(thu_ky)):
    return render(request, "ticket_form.html", user, t=None, today=date.today().isoformat(),
                  errors=[], **_form_ctx())


@router.post("/tickets/new")
def ticket_create(request: Request, assetform_id: str = Form(""), kenh: str = Form(""),
                  ten_chuong_trinh: str = Form(""), ngay_phat_song: str = Form(""),
                  the_loai: str = Form(""), nguon_cung_cap: str = Form(""), ghi_chu: str = Form(""),
                  action: str = Form(""), code_chuong_trinh: str = Form(""),
                  user: dict = Depends(thu_ky), conn: sqlite3.Connection = Depends(get_db)):
    errors = _validate(conn, 0, code_chuong_trinh, kenh, ten_chuong_trinh, ngay_phat_song, the_loai,
                       nguon_cung_cap, action)
    if errors:
        t = dict(assetform_id=assetform_id, kenh=kenh, ten_chuong_trinh=ten_chuong_trinh,
                 ngay_phat_song=ngay_phat_song, the_loai=the_loai, nguon_cung_cap=nguon_cung_cap,
                 ghi_chu=ghi_chu, code_chuong_trinh=code_chuong_trinh)
        return render(request, "ticket_form.html", user, status_code=400, t=t,
                      today=date.today().isoformat(), errors=errors, **_form_ctx())
    new_id = assetform_id.strip()
    cur = conn.execute(
        "INSERT INTO tickets(assetform_id, kenh, ten_chuong_trinh, ngay_phat_song, the_loai,"
        " nguon_cung_cap, ghi_chu, created_by, created_at, assetform_status, code_chuong_trinh)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (new_id, kenh, ten_chuong_trinh.strip(), ngay_phat_song, the_loai,
         nguon_cung_cap, ghi_chu.strip(), user["username"], now_str(),
         int(action == REQUEST_ETERE and not new_id), code_chuong_trinh.strip()))
    return RedirectResponse(f"/tickets/{cur.lastrowid}", status_code=303)


@router.get("/api/tickets/assetform-status")
def assetform_status(so: list[int] = Query([]), user: dict = Depends(thu_ky),
                     conn: sqlite3.Connection = Depends(get_db)):
    """Trang phieu hoi lai dinh ky de tu hien AssetForm ID khi doi tac cap (static/js/assetform.js)."""
    so = so[:500]
    rows = conn.execute(
        f"SELECT so_phieu, assetform_id, assetform_status, code_chuong_trinh FROM tickets WHERE so_phieu IN ({','.join('?' * len(so))})",
        so) if so else []
    return {str(r["so_phieu"]): {"assetFormId": r["assetform_id"], "codeChuongTrinh": r["code_chuong_trinh"],
                                 "waiting": bool(r["assetform_status"]) and not r["assetform_id"]} for r in rows}


@router.get("/tickets/{so_phieu}")
def ticket_detail(so_phieu: int, request: Request, user: dict = Depends(thu_ky),
                  conn: sqlite3.Connection = Depends(get_db)):
    t = _get_ticket(conn, so_phieu)
    approved = []
    if not t["file_id"]:
        approved = [f for f in domain.list_files(conn, where="f.status = 'ready'")
                    if f["review_state"] == "dat" and not f["so_phieu"] and not f["video_deleted_at"]]
    return render(request, "ticket_form.html", user, t=t, errors=[], approved=approved,
                  file=domain.get_file(conn, t["file_id"]) if t["file_id"] else None,
                  today=date.today().isoformat(), **_form_ctx())


@router.post("/tickets/{so_phieu}/edit")
def ticket_edit(so_phieu: int, request: Request, assetform_id: str = Form(""), kenh: str = Form(""),
                ten_chuong_trinh: str = Form(""), ngay_phat_song: str = Form(""),
                the_loai: str = Form(""), nguon_cung_cap: str = Form(""), ghi_chu: str = Form(""),
                action: str = Form(""), assetform_id_loaded: str = Form(""),
                code_chuong_trinh: str = Form(""), code_chuong_trinh_loaded: str = Form(""),
                user: dict = Depends(thu_ky), conn: sqlite3.Connection = Depends(get_db)):
    t = _get_ticket(conn, so_phieu)
    # thu ky khong sua o AssetForm ID thi giu gia tri trong CSDL: doi tac co the vua cap ID sau khi mo trang
    # (FastAPI doi chuoi rong thanh gia tri mac dinh, nen "luc mo trang chua co ID" = "")
    untouched = assetform_id.strip() == assetform_id_loaded.strip()
    new_id = t["assetform_id"] if untouched else assetform_id.strip()
    # tuong tu voi Code chuong trinh: doi tac co quyen sua tu app cua ho
    code_untouched = code_chuong_trinh.strip() == code_chuong_trinh_loaded.strip()
    new_code = t["code_chuong_trinh"] if code_untouched else code_chuong_trinh.strip()
    errors = _validate(conn, so_phieu, new_code, kenh, ten_chuong_trinh, ngay_phat_song, the_loai,
                       nguon_cung_cap, action)
    if errors:
        loaded_id, loaded_code = t["assetform_id"], t["code_chuong_trinh"]
        t.update(assetform_id=new_id, kenh=kenh, ten_chuong_trinh=ten_chuong_trinh,
                 ngay_phat_song=ngay_phat_song, the_loai=the_loai, nguon_cung_cap=nguon_cung_cap,
                 ghi_chu=ghi_chu, code_chuong_trinh=new_code)
        return render(request, "ticket_form.html", user, status_code=400, t=t, errors=errors,
                      loaded_id=loaded_id, loaded_code=loaded_code, approved=[], file=domain.get_file(conn, t["file_id"]) if t["file_id"] else None,
                      today=date.today().isoformat(), **_form_ctx())
    # da co ID thi khong con cho cap; bam nut khi chua co ID thi chuyen sang cho cap
    status = 0 if new_id else int(action == REQUEST_ETERE or bool(t["assetform_status"]))
    conn.execute(
        "UPDATE tickets SET assetform_id=?, assetform_status=?, kenh=?, ten_chuong_trinh=?, ngay_phat_song=?,"
        " the_loai=?, nguon_cung_cap=?, ghi_chu=?, code_chuong_trinh=? WHERE so_phieu=?",
        (new_id, status, kenh, ten_chuong_trinh.strip(), ngay_phat_song, the_loai,
         nguon_cung_cap, ghi_chu.strip(), new_code, so_phieu))
    # doi ten proxy sau khi ghi phieu: CSDL tu choi (trung code) thi file tren storage chua bi doi ten
    if t["file_id"] and new_id != t["assetform_id"]:
        set_proxy_prefix(conn, t["file_id"], new_id)
    return RedirectResponse(f"/tickets/{so_phieu}", status_code=303)


@router.post("/tickets/{so_phieu}/attach")
def ticket_attach(so_phieu: int, file_id: int = Form(...), user: dict = Depends(thu_ky),
                  conn: sqlite3.Connection = Depends(get_db)):
    t = _get_ticket(conn, so_phieu)
    if t["file_id"]:
        raise HTTPException(400, "Phiếu đã có file, chỉ admin mới bỏ ra để nạp file khác được")
    f = domain.get_file(conn, file_id)
    if not f or f["status"] != "ready":
        raise HTTPException(404, "Không tìm thấy file")
    if f["video_deleted_at"]:
        raise HTTPException(400, "Video của file này đã bị xóa khỏi storage")
    if f["review_state"] != "dat":
        raise HTTPException(400, "File chưa được kiểm duyệt Đạt")
    if f["so_phieu"]:
        raise HTTPException(400, f"File đã gắn vào phiếu {f['so_phieu']}")
    set_proxy_prefix(conn, file_id, t["assetform_id"])
    conn.execute("UPDATE tickets SET file_id = ? WHERE so_phieu = ?", (file_id, so_phieu))
    return RedirectResponse(f"/tickets/{so_phieu}", status_code=303)


@router.post("/tickets/{so_phieu}/detach")
def ticket_detach(so_phieu: int, user: dict = Depends(admin_only),
                  conn: sqlite3.Connection = Depends(get_db)):
    t = _get_ticket(conn, so_phieu)
    if t["file_id"]:
        set_proxy_prefix(conn, t["file_id"], None)
    conn.execute("UPDATE tickets SET file_id = NULL WHERE so_phieu = ?", (so_phieu,))
    return RedirectResponse(f"/tickets/{so_phieu}", status_code=303)
