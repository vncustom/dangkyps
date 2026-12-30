"""Dong bo SQL Server: kiem tra bang mot "SQL Server gia" la file SQLite (cau lenh doc/ghi giong nhau)."""
import sqlite3

import pytest

from app import config
from app.db import SCHEMA, connect, init_db
from app.services import mssql_sync as sync_mod


def _fake_schema(path):
    conn = sqlite3.connect(path)
    for table, (keys, cols) in sync_mod.TABLES.items():
        conn.execute(f"CREATE TABLE IF NOT EXISTS [{table}] ({', '.join(f'[{c}]' for c in cols)},"
                     f" PRIMARY KEY ({', '.join(f'[{k}]' for k in keys)}))")
    conn.execute("CREATE TABLE IF NOT EXISTS sync_meta (name TEXT PRIMARY KEY, value TEXT)")
    conn.commit()
    conn.close()


class Env:
    def __init__(self, tmp_path, monkeypatch):
        self.tmp_path, self.monkeypatch = tmp_path, monkeypatch
        self.remote_path = tmp_path / "remote.db"
        self.down = False
        _fake_schema(self.remote_path)
        monkeypatch.setattr(sync_mod, "connect_remote", self._connect)
        monkeypatch.setattr(sync_mod, "ensure_remote_schema", lambda remote: None)

    def _connect(self):
        if self.down:
            raise ConnectionError("SQL Server tat")
        return sqlite3.connect(self.remote_path)

    def machine(self, name):
        """Chuyen sang SQLite cua mot may."""
        folder = self.tmp_path / name
        self.monkeypatch.setattr(config, "DB_PATH", folder / "dkps.db")
        self.monkeypatch.setattr(config, "DATA_DIR", folder)
        self.monkeypatch.setattr(config, "TMP_DIR", folder / "tmp")
        init_db()
        local = sync_mod._open_local()
        sync_mod.install_local(local)
        local.close()

    def run(self, sql, args=()):
        conn = connect()
        cur = conn.execute(sql, args)
        rows = [tuple(r) for r in cur.fetchall()]
        conn.commit()
        conn.close()
        return rows

    def remote(self, sql, args=()):
        conn = sqlite3.connect(self.remote_path)
        rows = conn.execute(sql, args).fetchall()
        conn.close()
        return rows


@pytest.fixture()
def env(tmp_path, monkeypatch):
    e = Env(tmp_path, monkeypatch)
    e.machine("may1")
    return e


def add_user(env, name, full_name=""):
    env.run("INSERT INTO users(username, full_name, pw_hash) VALUES (?, ?, 'x')", (name, full_name))


def add_file(env):
    env.run("INSERT INTO files(file_name, md5, size_bytes, uploaded_by, uploaded_at)"
            " VALUES ('a.mp4', 'M', 5000000000, 'u1', 'now')")
    file_id = env.run("SELECT MAX(file_id) FROM files")[0][0]
    env.run("INSERT INTO reviews(file_id, reviewer_kind) VALUES (?, 'bien_tap_vien')", (file_id,))
    return file_id


def test_table_spec_matches_sqlite_schema():
    mem = sqlite3.connect(":memory:")
    mem.executescript(SCHEMA)
    for table, (keys, cols) in sync_mod.TABLES.items():
        info = mem.execute(f"PRAGMA table_info({table})").fetchall()
        assert {r[1] for r in info} == set(cols), table
        assert {r[1] for r in info if r[5]} == set(keys), table


def test_first_sync_copies_local_data_then_pushes_changes(env):
    add_user(env, "u1", "Người Một")
    sync_mod.sync(pull=True)
    assert env.remote("SELECT username, full_name FROM users") == [("u1", "Người Một")]

    file_id = add_file(env)
    env.run("UPDATE users SET full_name = 'Đổi tên' WHERE username = 'u1'")
    env.run("INSERT INTO settings(key, value) VALUES ('ftp_host', '1.2.3.4')")
    assert sync_mod.pending_count() > 0
    sync_mod.sync(pull=False)
    assert sync_mod.pending_count() == 0
    assert env.remote("SELECT full_name FROM users") == [("Đổi tên",)]
    assert env.remote("SELECT size_bytes FROM files") == [(5000000000,)]
    assert env.remote("SELECT [value] FROM settings") == [("1.2.3.4",)]

    env.run("DELETE FROM files WHERE file_id = ?", (file_id,))   # reviews bi xoa theo (cascade)
    sync_mod.sync(pull=False)
    assert env.remote("SELECT * FROM files") == [] and env.remote("SELECT * FROM reviews") == []


def test_changes_made_while_server_down_are_pushed_later(env):
    add_user(env, "u1")
    sync_mod.sync(pull=True)
    env.down = True
    add_user(env, "u2")
    with pytest.raises(ConnectionError):
        sync_mod.sync(pull=False)
    assert sync_mod.pending_count() == 1
    env.down = False
    sync_mod.sync(pull=True)
    assert env.remote("SELECT username FROM users ORDER BY username") == [("u1",), ("u2",)]
    assert env.run("SELECT COUNT(*) FROM users") == [(2,)]


def test_startup_loads_from_server(env):
    add_user(env, "u1")
    sync_mod.sync(pull=True)
    conn = sqlite3.connect(env.remote_path)
    conn.execute("UPDATE users SET full_name = 'sửa trên SQL Server'")
    conn.commit()
    conn.close()
    sync_mod.sync(pull=True)
    assert env.run("SELECT full_name FROM users") == [("sửa trên SQL Server",)]
    assert sync_mod.pending_count() == 0


def test_new_machine_takes_server_data_and_keeps_counters(env):
    add_user(env, "u1")
    first = add_file(env)
    second = add_file(env)
    env.run("DELETE FROM files WHERE file_id = ?", (second,))
    sync_mod.sync(pull=True)

    env.machine("may2")
    add_user(env, "tao_khi_mat_ket_noi")    # may chua tung dong bo: khong duoc ghi de SQL Server
    sync_mod.sync(pull=True)
    assert env.run("SELECT username FROM users") == [("u1",)]
    assert env.remote("SELECT username FROM users") == [("u1",)]
    assert list((env.tmp_path / "may2").glob("dkps-truoc-dong-bo-*.db"))
    assert add_file(env) > second > first   # khong dung lai File ID da cap


def test_app_keeps_running_when_server_unreachable(env, monkeypatch):
    monkeypatch.setattr(config, "MSSQL_SERVER", "10.0.0.1,1433")
    env.down = True
    sync_mod.start()
    try:
        status = sync_mod.status()
        assert status["ok"] is False and "SQL Server tat" in status["error"]
        add_user(env, "u1")
        assert env.run("SELECT username FROM users") == [("u1",)]
        assert sync_mod.status()["pending"] == 1
    finally:
        sync_mod.stop()


def test_pull_fills_video_format_of_old_rows(env):
    """Dong files co tu truoc tren SQL Server chua co video_format (NULL) -> nap ve la 4K."""
    add_user(env, "u1")
    add_file(env)
    sync_mod.sync(pull=True)
    conn = sqlite3.connect(env.remote_path)
    conn.execute("UPDATE files SET video_format = NULL")
    conn.commit()
    conn.close()
    env.machine("may2")
    sync_mod.sync(pull=True)
    assert env.run("SELECT video_format FROM files") == [("4K",)]
