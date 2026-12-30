"""Don video cu: tim, xoa, tu dong; va log xoay vong."""
import logging
import socket
from datetime import date, timedelta

import pytest

from app import config
from app.db import db_session, set_setting
from app.services import cleanup, logs

OLD = "2010-01-01 08:00:00"   # du cu de cac file cua test khac (moi tao) khong bao gio du dieu kien
DAYS = 3650


def make_file(name, *, uploaded=OLD, bp="dat", btv="dat", status="ready", air=None, on_disk=True):
    """Them mot file (video that tren storage local) va phieu neu co ngay phat song. Tra ve file_id."""
    original, proxy, thumb = f"T/HD/{name}.mxf", f"proxy/{name}_proxy.mp4", f"thumbs/{name}.jpg"
    for path in (original, proxy, thumb) if on_disk else (thumb,):
        target = config.LOCAL_STORAGE_DIR / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x" * 100)
    with db_session() as conn:
        file_id = conn.execute(
            "INSERT INTO files(file_name, md5, size_bytes, unit, uploaded_by, uploaded_at, status,"
            " storage_path, proxy_path, proxy_size, thumb_path, video_format)"
            " VALUES (?,?,100,'Ban CT','tech1',?,?,?,?,100,?,'HD')",
            (f"{name}.mxf", "0" * 32, uploaded, status, original, proxy, thumb)).lastrowid
        for kind, result in (("ban_phu_trach", bp), ("bien_tap_vien", btv)):
            conn.execute("INSERT INTO reviews(file_id, reviewer_kind, result) VALUES (?,?,?)", (file_id, kind, result))
        if air:
            conn.execute("INSERT INTO tickets(assetform_id, kenh, ten_chuong_trinh, ngay_phat_song, the_loai,"
                         " nguon_cung_cap, file_id, created_by, created_at) VALUES ('','HTV7',?,?,'CT','HTV',?,'sec1',?)",
                         (name, air, file_id, OLD))
    return file_id


def row(file_id):
    with db_session() as conn:
        return dict(conn.execute("SELECT * FROM files WHERE file_id = ?", (file_id,)).fetchone())


def exists(path):
    return (config.LOCAL_STORAGE_DIR / path).exists()


@pytest.fixture()
def clean_db():
    """Xoa cac dong do file nay tao ra, tranh anh huong test khac."""
    yield
    with db_session() as conn:
        mine = "SELECT file_id FROM files WHERE uploaded_at < '2015'"
        conn.execute(f"DELETE FROM tickets WHERE file_id IN ({mine})")
        conn.execute(f"DELETE FROM files WHERE file_id IN ({mine})")
        conn.execute("DELETE FROM settings WHERE key LIKE 'cleanup_%'")


def test_search_and_delete_keeps_record(login, clean_db):
    admin = login("admin")
    a = make_file("old_done")
    pending = make_file("old_pending", bp="chua")
    soon = make_file("old_on_air_soon", air=(date.today() + timedelta(days=3)).isoformat())
    busy = make_file("old_busy", status="processing")

    html = admin.get("/admin/videos?date_to=2011-01-01").text
    for name in ("old_done.mxf", "old_pending.mxf", "old_on_air_soon.mxf"):
        assert name in html
    assert f'name="file_id" value="{a}"' in html
    assert f'name="file_id" value="{soon}"' not in html and f'name="file_id" value="{busy}"' not in html
    assert "old_done.mxf" not in admin.get("/admin/videos?date_to=2011-01-01&review=chua").text
    assert "old_done.mxf" not in admin.get("/admin/videos?date_from=2011-01-01").text
    assert "old_on_air_soon.mxf" not in admin.get("/admin/videos?date_to=2011-01-01&ticket=none").text

    r = admin.post("/admin/videos/delete", data={"file_id": [str(a), str(soon), str(busy)]}, follow_redirects=False)
    assert r.status_code == 303
    f = row(a)
    assert (f["storage_path"], f["proxy_path"], f["video_deleted_by"]) == ("", "", "admin") and f["video_deleted_at"]
    assert not exists("T/HD/old_done.mxf") and not exists("proxy/old_done_proxy.mp4")
    assert exists(f["thumb_path"])   # giu thumbnail va ban ghi
    for kept in (soon, busy):
        assert row(kept)["storage_path"] and exists(row(kept)["storage_path"])
    assert "old_done.mxf" in admin.get("/admin/videos?state=deleted").text

    # file da xoa video: khong nap vao phieu, khong doi ket qua duyet, khong phat duoc
    assert admin.get(f"/media/{a}/proxy").status_code == 404
    assert "Video đã được xóa" in admin.get(f"/review/{a}").text
    assert admin.post(f"/review/{a}", data={"kind": "bien_tap_vien", "result": "chua"}).status_code == 400
    admin.post("/admin/videos/delete", data={"file_id": str(pending)})
    assert "old_pending.mxf" not in admin.get("/review").text


def test_missing_file_is_not_marked_unless_allowed(login, clean_db):
    admin = login("admin")
    gone = make_file("old_gone", on_disk=False)
    admin.post("/admin/videos/delete", data={"file_id": str(gone)})
    assert not row(gone)["video_deleted_at"] and row(gone)["storage_path"]
    admin.post("/admin/videos/delete", data={"file_id": str(gone), "allow_missing": "1"})
    assert row(gone)["video_deleted_at"] and not row(gone)["storage_path"]


def test_only_admin(login, clean_db):
    a = make_file("old_guard")
    for name in ("tech1", "sec1"):
        client = login(name)
        assert client.get("/admin/videos").status_code == 403
        assert client.post("/admin/videos/delete", data={"file_id": str(a)}).status_code == 403
        assert client.post("/admin/videos/auto", data={"days": "1", "enabled": "1"}).status_code == 403
    assert exists(row(a)["storage_path"])


def test_auto_cleanup(login, clean_db):
    admin = login("admin")
    done = make_file("auto_done")
    pending = make_file("auto_pending", btv="chua")
    aired = make_file("auto_aired_recently", air=(date.today() - timedelta(days=2)).isoformat())
    fresh = make_file("auto_fresh", uploaded=(date.today() - timedelta(days=40)).isoformat() + " 08:00:00")

    with db_session() as conn:
        assert cleanup.settings(conn)["cleanup_days"] == "30"   # mac dinh 30 ngay, dang tat
    assert cleanup.run_auto() is None

    admin.post("/admin/videos/auto", data={"days": str(DAYS), "enabled": "1"})
    assert cleanup.run_auto() is None and exists(row(done)["storage_path"])   # luot dau tu ngay mai

    with db_session() as conn:
        set_setting(conn, "cleanup_last_run", "2000-01-01 00:00:00")
        set_setting(conn, "cleanup_host", "may-khac")
    assert cleanup.run_auto() is None   # may khac bat thi may nay khong xoa
    with db_session() as conn:
        set_setting(conn, "cleanup_host", socket.gethostname())

    assert cleanup.run_auto() == 1
    assert row(done)["video_deleted_by"] == cleanup.AUTO_USER
    for kept in (pending, aired, fresh):   # chua duyet, moi phat song, chua du ngay
        assert exists(row(kept)["storage_path"]), kept
    assert cleanup.run_auto() is None   # moi ngay mot lan

    admin.post("/admin/videos/auto", data={"days": str(DAYS), "enabled": "1", "unreviewed": "1"})
    with db_session() as conn:
        set_setting(conn, "cleanup_last_run", "2000-01-01 00:00:00")
    assert cleanup.run_auto() == 1 and row(pending)["video_deleted_at"]

    admin.post("/admin/videos/auto", data={"days": "", "unreviewed": ""})   # de trong = 30, bo tick = tat
    with db_session() as conn:
        s = cleanup.settings(conn)
    assert (s["cleanup_days"], s["cleanup_enabled"]) == ("30", "0")
    assert admin.post("/admin/videos/auto", data={"days": "0"}).status_code == 400


def test_log_file_is_bounded(tmp_path, monkeypatch):
    path = tmp_path / "app.log"
    monkeypatch.setattr(config, "LOG_FILE", str(path))
    monkeypatch.setattr(config, "LOG_MAX_MB", 0.001)   # ~1 KB
    monkeypatch.setattr(config, "LOG_BACKUPS", 2)
    loggers = [logging.getLogger(n) for n in ("uvicorn", "uvicorn.access")]
    old = [(lg.handlers, lg.level) for lg in loggers]
    try:
        logs.setup()
        for lg in loggers:
            lg.setLevel(logging.INFO)
        for i in range(200):
            logging.getLogger("uvicorn.error").info("dong log %s", i)
            logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', "10.0.0.1:1", "GET", "/files", "1.1", 200)
        assert sorted(p.name for p in tmp_path.iterdir()) == ["app.log", "app.log.1", "app.log.2"]
        usage = logs.usage()
        assert usage["size"] <= usage["max"] + 600
        text = path.read_text(encoding="utf-8")
        assert '"GET /files HTTP/1.1" 200' in text and text[:4] == str(date.today().year)
    finally:
        loggers[0].handlers[0].close()
        for lg, (handlers, level) in zip(loggers, old):
            lg.handlers = handlers
            lg.setLevel(level)
