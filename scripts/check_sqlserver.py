"""Kiem tra ket noi SQL Server theo cau hinh trong .env (chi doc, khong ghi gi).

Dung:  .venv\\Scripts\\python.exe scripts\\check_sqlserver.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config  # noqa: E402
from app.services import mssql_sync  # noqa: E402

HINTS = {   # thu tu quan trong: thieu database cung bao 28000
    "(4060)": "Khong mo duoc database: hay chay scripts\\sqlserver_setup.sql (hoac sua MSSQL_DATABASE).",
    "IM002": "Chua cai ODBC Driver. Cai 'ODBC Driver 18 for SQL Server' hoac sua MSSQL_DRIVER trong .env.",
    "08001": "Khong toi duoc SQL Server: kiem tra service dang chay, TCP/IP da bat, cong 1433, firewall.",
    "HYT00": "Het thoi gian cho: kiem tra IP/cong va firewall.",
    "28000": "Sai user/mat khau, hoac SQL Server chua bat 'SQL Server and Windows Authentication mode'.",
}


def main() -> int:
    if not mssql_sync.enabled():
        print("Chua cau hinh: them MSSQL_SERVER vao file .env")
        return 1
    print(f"Server   : {config.MSSQL_SERVER}")
    print(f"Database : {config.MSSQL_DATABASE}")
    print(f"User     : {config.MSSQL_USER or '(tai khoan Windows)'}")
    print(f"Driver   : {config.MSSQL_DRIVER}")
    if config.MSSQL_USER and not config.MSSQL_PASSWORD:
        print("[loi] MSSQL_PASSWORD trong .env dang de trong.")
        return 1
    try:
        conn = mssql_sync.connect_remote()
    except ImportError:
        print("[loi] Chua cai thu vien pyodbc:  .venv\\Scripts\\python.exe -m pip install -r requirements.txt")
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"[loi] {exc}")
        for code, hint in HINTS.items():
            if code in str(exc):
                print(f"Goi y: {hint}")
                break
        return 1
    cur = conn.cursor()
    cur.execute("SELECT CAST(SERVERPROPERTY('ProductVersion') AS NVARCHAR(50)), DB_NAME()")
    version, database = cur.fetchone()
    print(f"[OK] Ket noi duoc. Phien ban {version}, database {database}")
    cur.execute("SELECT OBJECT_ID(N'dbo.sync_meta', N'U')")
    if cur.fetchone()[0] is None:
        print("     Database con trong: lan chay app dau tien se tao bang va chep du lieu SQLite cua MAY DO len.")
    else:
        for table in mssql_sync.TABLES:
            cur.execute(f"SELECT COUNT(*) FROM [{table}]")
            print(f"     {table:<12}{cur.fetchone()[0]} dong")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
