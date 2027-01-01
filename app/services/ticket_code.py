"""Code chuong trinh cua phieu: bat buoc, toi da CODE_CHUONG_TRINH_MAX ky tu, khong trung (khong phan biet hoa thuong)."""
import sqlite3

from app import config


def format_error(code: str) -> str:
    """Loi ve noi dung code (da strip), "" neu hop le."""
    if not code:
        return "Chưa nhập Code chương trình"
    if len(code) > config.CODE_CHUONG_TRINH_MAX:
        return f"Code chương trình tối đa {config.CODE_CHUONG_TRINH_MAX} ký tự"
    if any(ord(c) < 32 for c in code):
        return "Code chương trình không được chứa ký tự điều khiển"
    return ""


def duplicate_error(conn: sqlite3.Connection, code: str, so_phieu: int = 0) -> str:
    """so_phieu = phieu dang sua (0 = phieu moi), khong tinh la trung voi chinh no."""
    row = conn.execute("SELECT so_phieu FROM tickets WHERE code_chuong_trinh = ? COLLATE NOCASE AND so_phieu <> ?",
                       (code, so_phieu)).fetchone()
    return f"Code chương trình '{code}' đã dùng ở phiếu {row[0]}" if row else ""
