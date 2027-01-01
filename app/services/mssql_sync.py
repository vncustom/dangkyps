"""Dong bo CSDL voi SQL Server (ban chinh), SQLite local lam ban du phong.

App van doc/ghi SQLite. Module nay giu hai noi giong nhau:
  - Khoi dong: day cac thay doi con ton len SQL Server, roi NAP du lieu tu SQL Server ve SQLite.
    SQL Server loi -> chay tiep bang SQLite local, luong nen thu ket noi lai.
  - Dang chay: moi thay doi trong SQLite duoc trigger ghi vao bang _outbox, luong nen day len SQL Server.
    SQL Server rot giua chung -> thay doi nam cho trong _outbox, co ket noi thi day tiep.

Chi MOT may chay app duoc ghi vao mot database (so phieu / File ID do SQLite cap).
"""
import logging
import sqlite3
import threading
import uuid
from datetime import datetime

from app import config

log = logging.getLogger("uvicorn.error")

_KEY = "NVARCHAR({}) COLLATE Latin1_General_100_BIN2"   # khoa: phan biet hoa thuong giong SQLite
_TEXT, _INT, _BIG, _REAL = "NVARCHAR(MAX)", "INT", "BIGINT", "FLOAT"


def _cols(spec: str, sql_type: str) -> dict:
    return {name: sql_type for name in spec.split()}


# bang -> (cot khoa chinh, {cot: kieu SQL Server}). Them cot o app/db.py thi phai them o day (co test kiem tra).
# Bang uploads (upload dang do) khong dong bo.
TABLES = {
    "users": (("username",), {
        "username": _KEY.format(150),
        **_cols("full_name ds_ban ds_phong ds_to ds_vai_tro job_title email phone pw_hash", _TEXT),
        **_cols("must_change_pw active", _INT)}),
    "user_roles": (("username", "role"), {"username": _KEY.format(150), "role": _KEY.format(50)}),
    "files": (("file_id",), {
        "file_id": _INT,
        **_cols("file_name md5 duration_tc codec unit storage_path proxy_path proxy_base thumb_path"
                " uploaded_by uploaded_at tech_checked_by tech_checked_at status status_msg qc_result qc_json video_format video_deleted_at video_deleted_by",
                _TEXT),
        **_cols("size_bytes proxy_size", _BIG),
        **_cols("duration_sec fps", _REAL),
        **_cols("width height", _INT)}),
    "reviews": (("file_id", "reviewer_kind"), {
        "file_id": _INT, "reviewer_kind": _KEY.format(30),
        **_cols("reviewer result comment reviewed_at", _TEXT)}),
    "tickets": (("so_phieu",), {
        "so_phieu": _INT, "file_id": _INT, "assetform_status": _INT,
        **_cols("assetform_id kenh ten_chuong_trinh ngay_phat_song the_loai nguon_cung_cap ghi_chu"
                " created_by created_at code_chuong_trinh", _TEXT)}),
    "partner_devices": (("id",), {
        "id": _KEY.format(16),
        **_cols("name public_key registered_by registered_at last_seen_at last_ip", _TEXT)}),
    "settings": (("key",), {"key": _KEY.format(100), "value": _TEXT}),
}
_SEQUENCES = ("files", "tickets")   # bo dem AUTOINCREMENT can giu khi chuyen may
# Cot them sau: dong cu tren SQL Server con NULL, khi nap ve thay bang gia tri nay (SQLite khai bao NOT NULL)
_PULL_DEFAULTS = {("files", "video_format"): "'4K'", ("tickets", "assetform_status"): "0",
                  ("tickets", "code_chuong_trinh"): "''",
                  ("files", "video_deleted_at"): "''", ("files", "video_deleted_by"): "''"}

_lock = threading.Lock()
_stop = threading.Event()
_thread: threading.Thread | None = None
_status = {"ok": None, "error": "", "last_sync": ""}


def enabled() -> bool:
    return bool(config.MSSQL_SERVER)


# ---- SQL Server -----------------------------------------------------------

def _odbc_value(value: str) -> str:
    return "{" + value.replace("}", "}}") + "}"


def connection_string() -> str:
    parts = [f"DRIVER={_odbc_value(config.MSSQL_DRIVER)}",
             f"SERVER={config.MSSQL_SERVER}",
             f"DATABASE={_odbc_value(config.MSSQL_DATABASE)}",
             "Encrypt=yes",
             f"TrustServerCertificate={'yes' if config.MSSQL_TRUST_CERT else 'no'}"]
    if config.MSSQL_USER:
        parts += [f"UID={_odbc_value(config.MSSQL_USER)}", f"PWD={_odbc_value(config.MSSQL_PASSWORD)}"]
    else:
        parts.append("Trusted_Connection=yes")
    return ";".join(parts) + ";"


def connect_remote():
    config.check_sql_allowed()
    import pyodbc   # import tre: thieu thu vien thi app van chay bang SQLite
    conn = pyodbc.connect(connection_string(), timeout=config.MSSQL_TIMEOUT)
    conn.timeout = 30
    return conn


def schema_statements():
    """Cau lenh T-SQL tao bang (va bo sung cot moi) - chay lai nhieu lan duoc."""
    for table, (keys, cols) in TABLES.items():
        body = ", ".join(f"[{c}] {t} {'NOT NULL' if c in keys else 'NULL'}" for c, t in cols.items())
        pk = ", ".join(f"[{k}]" for k in keys)
        yield (f"IF OBJECT_ID(N'dbo.{table}', N'U') IS NULL "
               f"CREATE TABLE dbo.[{table}] ({body}, CONSTRAINT [pk_{table}] PRIMARY KEY ({pk}))")
        for column, sql_type in cols.items():
            if column not in keys:
                yield (f"IF COL_LENGTH(N'dbo.{table}', N'{column}') IS NULL "
                       f"ALTER TABLE dbo.[{table}] ADD [{column}] {sql_type} NULL")
    yield ("IF OBJECT_ID(N'dbo.sync_meta', N'U') IS NULL "
           "CREATE TABLE dbo.[sync_meta] ([name] NVARCHAR(50) NOT NULL PRIMARY KEY, [value] NVARCHAR(200) NOT NULL)")


def ensure_remote_schema(remote) -> None:
    cur = remote.cursor()
    for statement in schema_statements():
        cur.execute(statement)
    remote.commit()


def _meta_get(remote, name: str) -> str | None:
    cur = remote.cursor()
    cur.execute("SELECT [value] FROM [sync_meta] WHERE [name] = ?", (name,))
    row = cur.fetchone()
    return row[0] if row else None


def _meta_set(remote, name: str, value: str) -> None:
    cur = remote.cursor()
    cur.execute("DELETE FROM [sync_meta] WHERE [name] = ?", (name,))
    cur.execute("INSERT INTO [sync_meta]([name], [value]) VALUES (?, ?)", (name, value))


# ---- SQLite ---------------------------------------------------------------

def _open_local() -> sqlite3.Connection:
    conn = sqlite3.connect(str(config.DB_PATH), timeout=30, isolation_level=None)  # tu quan ly transaction
    conn.row_factory = sqlite3.Row
    return conn


def install_local(conn: sqlite3.Connection) -> None:
    """Tao bang _outbox va trigger ghi lai moi thay doi can day len SQL Server."""
    conn.execute("CREATE TABLE IF NOT EXISTS _outbox (seq INTEGER PRIMARY KEY AUTOINCREMENT,"
                 " tbl TEXT NOT NULL, k1 NOT NULL, k2 NOT NULL DEFAULT '')")
    conn.execute("CREATE TABLE IF NOT EXISTS _sync_state (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
    for table, (keys, _) in TABLES.items():
        def record(prefix: str) -> str:
            values = [f"{prefix}.[{k}]" for k in keys] + ["''"] * (2 - len(keys))
            return f"INSERT INTO _outbox(tbl, k1, k2) VALUES ('{table}', {', '.join(values)});"
        for suffix, event, body in (("ins", "INSERT", record("NEW")),
                                    ("upd", "UPDATE", record("OLD") + record("NEW")),
                                    ("del", "DELETE", record("OLD"))):
            conn.execute(f"CREATE TRIGGER IF NOT EXISTS trg_sync_{table}_{suffix} "
                         f"AFTER {event} ON [{table}] BEGIN {body} END")


def _state_get(local: sqlite3.Connection) -> str | None:
    row = local.execute("SELECT value FROM _sync_state WHERE name = 'dataset_id'").fetchone()
    return row[0] if row else None


def _state_set(local: sqlite3.Connection, dataset_id: str) -> None:
    local.execute("INSERT OR REPLACE INTO _sync_state(name, value) VALUES ('dataset_id', ?)", (dataset_id,))


def pending_count() -> int:
    local = _open_local()
    try:
        return local.execute("SELECT COUNT(*) FROM (SELECT DISTINCT tbl, k1, k2 FROM _outbox)").fetchone()[0]
    except sqlite3.OperationalError:
        return 0
    finally:
        local.close()


def _column_list(table: str) -> str:
    return ", ".join(f"[{c}]" for c in TABLES[table][1])


def _select_list(table: str) -> str:
    """Nhu _column_list nhung dung khi doc tu SQL Server: NULL o cot them sau -> gia tri mac dinh."""
    return ", ".join(f"COALESCE([{c}], {_PULL_DEFAULTS[table, c]})" if (table, c) in _PULL_DEFAULTS else f"[{c}]"
                     for c in TABLES[table][1])


def _insert_sql(table: str) -> str:
    marks = ", ".join("?" * len(TABLES[table][1]))
    return f"INSERT INTO [{table}] ({_column_list(table)}) VALUES ({marks})"


def _sequence(local: sqlite3.Connection, table: str) -> int:
    row = local.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (table,)).fetchone()
    return row[0] if row else 0


# ---- day len / nap ve -----------------------------------------------------

def _push(local: sqlite3.Connection, remote) -> int:
    """Ghi trang thai hien tai cua cac dong da doi len SQL Server (chua commit).

    Tra ve seq lon nhat da xu ly (0 = khong co gi). Chay lai nhieu lan cho cung ket qua.
    """
    changes = local.execute("SELECT seq, tbl, k1, k2 FROM _outbox ORDER BY seq").fetchall()
    if not changes:
        return 0
    cur = remote.cursor()
    for table, k1, k2 in dict.fromkeys((c["tbl"], c["k1"], c["k2"]) for c in changes):
        keys = TABLES[table][0]
        values = (k1, k2)[:len(keys)]
        where = " AND ".join(f"[{k}] = ?" for k in keys)
        row = local.execute(f"SELECT {_column_list(table)} FROM [{table}] WHERE {where}", values).fetchone()
        cur.execute(f"DELETE FROM [{table}] WHERE {where}", values)
        if row is not None:     # khong con dong do = da bi xoa
            cur.execute(_insert_sql(table), tuple(row))
    for table in _SEQUENCES:
        _meta_set(remote, f"seq_{table}", str(_sequence(local, table)))
    return changes[-1]["seq"]


def _done(local: sqlite3.Connection, last_seq: int) -> None:
    local.execute("DELETE FROM _outbox WHERE seq <= ?", (last_seq,))


def _pull(local: sqlite3.Connection, remote, dataset_id: str, discard_pending: bool) -> bool:
    """Thay du lieu SQLite bang du lieu tren SQL Server. False = co thay doi moi chua day, bo qua lan nay."""
    cur = remote.cursor()
    data = {}
    for table in TABLES:
        cur.execute(f"SELECT {_select_list(table)} FROM [{table}]")
        data[table] = [tuple(r) for r in cur.fetchall()]
    sequences = {t: int(_meta_get(remote, f"seq_{t}") or 0) for t in _SEQUENCES}

    local.execute("BEGIN IMMEDIATE")
    try:
        if not discard_pending and local.execute("SELECT 1 FROM _outbox LIMIT 1").fetchone():
            local.execute("ROLLBACK")
            return False
        for table, rows in data.items():
            local.execute(f"DELETE FROM [{table}]")
            local.executemany(_insert_sql(table), rows)
        for table, seq in sequences.items():
            if seq > _sequence(local, table):
                local.execute("DELETE FROM sqlite_sequence WHERE name = ?", (table,))
                local.execute("INSERT INTO sqlite_sequence(name, seq) VALUES (?, ?)", (table, seq))
        local.execute("DELETE FROM _outbox")    # cac ghi nhan do chinh viec nap nay tao ra
        _state_set(local, dataset_id)
        local.execute("COMMIT")
    except BaseException:
        local.execute("ROLLBACK")
        raise
    return True


def _backup_local(local: sqlite3.Connection) -> None:
    path = config.DATA_DIR / f"dkps-truoc-dong-bo-{datetime.now():%Y%m%d-%H%M%S}.db"
    target = sqlite3.connect(str(path))
    try:
        local.backup(target)
    finally:
        target.close()
    log.warning("SQL Server: da luu ban SQLite cu vao %s", path)


def sync(pull: bool) -> None:
    """Mot lan dong bo. pull=True: sau khi day len thi nap lai du lieu tu SQL Server."""
    with _lock:
        remote = connect_remote()
        try:
            ensure_remote_schema(remote)
            local = _open_local()
            try:
                remote_id = _meta_get(remote, "dataset_id")
                if remote_id is None:       # database moi tinh: day toan bo SQLite len lam du lieu goc
                    remote_id = uuid.uuid4().hex
                    for table, (keys, _) in TABLES.items():
                        k = [f"[{name}]" for name in keys] + ["''"] * (2 - len(keys))
                        local.execute(f"INSERT INTO _outbox(tbl, k1, k2) SELECT '{table}', {', '.join(k)}"
                                      f" FROM [{table}]")
                        remote.cursor().execute(f"DELETE FROM [{table}]")
                    last = _push(local, remote)
                    _meta_set(remote, "dataset_id", remote_id)
                    remote.commit()
                    _done(local, last)
                    _state_set(local, remote_id)
                    log.info("SQL Server: database trong - da chep du lieu tu SQLite len")
                elif _state_get(local) != remote_id:
                    # SQLite nay chua tung dong bo voi database nay: SQL Server la ban chinh
                    _backup_local(local)
                    _pull(local, remote, remote_id, discard_pending=True)
                    log.info("SQL Server: da nap du lieu tu SQL Server ve SQLite")
                else:
                    last = _push(local, remote)
                    remote.commit()
                    _done(local, last)
                    if pull:
                        _pull(local, remote, remote_id, discard_pending=False)
            finally:
                local.close()
        finally:
            remote.close()


# ---- chay nen -------------------------------------------------------------

def _try_sync(pull: bool) -> bool:
    try:
        sync(pull)
    except Exception as exc:  # noqa: BLE001 - loi gi cung khong duoc lam app dung
        if _status["ok"] is not False:
            log.warning("SQL Server khong dung duoc, chay bang SQLite local: %s", exc)
        _status.update(ok=False, error=str(exc)[:500])
        return False
    if _status["ok"] is not True:
        log.info("SQL Server: da ket noi %s / %s", config.MSSQL_SERVER, config.MSSQL_DATABASE)
    _status.update(ok=True, error="", last_sync=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    return True


def _loop(loaded: bool) -> None:
    delay = config.MSSQL_SYNC_SECONDS if loaded else config.MSSQL_RETRY_SECONDS
    while not _stop.wait(delay):
        try:
            if loaded and not pending_count():
                delay = config.MSSQL_SYNC_SECONDS
                continue
            ok = _try_sync(pull=not loaded)
        except Exception:  # noqa: BLE001
            log.exception("Loi luong dong bo SQL Server")
            ok = False
        loaded = loaded or ok
        delay = config.MSSQL_SYNC_SECONDS if ok else config.MSSQL_RETRY_SECONDS


def start() -> None:
    """Goi sau init_db: nap du lieu tu SQL Server (neu duoc) roi bat luong dong bo."""
    global _thread
    if not enabled():
        return
    local = _open_local()
    try:
        install_local(local)
    finally:
        local.close()
    _status.update(ok=None, error="", last_sync="")
    loaded = _try_sync(pull=True)
    _stop.clear()
    _thread = threading.Thread(target=_loop, args=(loaded,), name="mssql-sync", daemon=True)
    _thread.start()


def stop() -> None:
    """Tat app: day not thay doi con ton."""
    global _thread
    if _thread is None:
        return
    _stop.set()
    _thread.join(timeout=10)
    _thread = None
    if _status["ok"] and pending_count():
        _try_sync(pull=False)


def status() -> dict:
    return {"enabled": enabled(), "server": config.MSSQL_SERVER, "database": config.MSSQL_DATABASE,
            "pending": pending_count() if enabled() else 0, **_status}
