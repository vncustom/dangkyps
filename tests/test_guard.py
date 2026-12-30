"""Chot che do test: may test khong duoc noi toi SQL Server / FTP o may khac."""
import socket

import pytest

from app import config
from app.services import mssql_sync
from app.services.storage import FtpStorage, LocalStorage, get_storage

PROD_SQL, PROD_FTP = "10.1.1.211,1433", "10.1.1.104"


def ftp(host):
    return {"storage_type": "ftp", "ftp_host": host, "ftp_port": "2121", "ftp_user": "u", "ftp_pass": "p",
            "ftp_base_dir": "/x"}


@pytest.fixture()
def test_mode(monkeypatch):
    monkeypatch.setattr(config, "TEST_MODE", True)


def test_marker_file_or_env_turns_test_mode_on(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    monkeypatch.delenv("APP_ENV", raising=False)
    assert not config._is_test_mode()
    (tmp_path / ".may-test").write_text(socket.gethostname() + "\r\n", encoding="utf-8-sig")
    assert config._is_test_mode()
    (tmp_path / ".may-test").write_text("MAY-KHAC", encoding="utf-8")   # chep nham sang may khac
    assert not config._is_test_mode()
    monkeypatch.setenv("APP_ENV", "test")
    assert config._is_test_mode()


def test_sql_server_on_another_machine_is_refused(monkeypatch, test_mode):
    for local in ("localhost", "127.0.0.1,1433", ".\\SQLEXPRESS", "tcp:localhost,1433", socket.gethostname()):
        monkeypatch.setattr(config, "MSSQL_SERVER", local)
        config.check_sql_allowed()
    monkeypatch.setattr(config, "MSSQL_SERVER", "")
    config.check_sql_allowed()
    monkeypatch.setattr(config, "MSSQL_SERVER", PROD_SQL)
    for call in (config.check_sql_allowed, mssql_sync.connect_remote):
        with pytest.raises(RuntimeError, match="BAN TEST"):
            call()
    monkeypatch.setattr(config, "TEST_MODE", False)   # server that khong bi anh huong
    config.check_sql_allowed()


def test_ftp_on_another_machine_is_replaced_by_local(test_mode):
    assert isinstance(get_storage(ftp(PROD_FTP)), LocalStorage)
    assert isinstance(get_storage(ftp("127.0.0.1")), FtpStorage)


def test_production_uses_configured_ftp():
    assert isinstance(get_storage(ftp(PROD_FTP)), FtpStorage)


def test_pages_show_test_label(login, monkeypatch):
    admin = login("admin")
    assert "BẢN TEST" not in admin.get("/").text
    monkeypatch.setattr(config, "TEST_MODE", True)
    assert "BẢN TEST" in admin.get("/").text and "BẢN TEST" in admin.get("/login").text
    r = admin.post("/admin/settings", data={"storage_type": "ftp", "ftp_host": PROD_FTP, "action": "test"})
    assert "không kết nối FTP ở máy khác" in r.text and "thành công" not in r.text
