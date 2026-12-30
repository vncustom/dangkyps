"""File bi ket / xu ly loi: xu ly lai, xoa; don file tam."""
import os
import time

import pytest

from app import config
from app.db import db_session
from app.services import upload
from app.services.storage import LocalStorage

from tests.test_workflow import upload as upload_file, wait_ready


def row(file_id):
    with db_session() as conn:
        r = conn.execute("SELECT * FROM files WHERE file_id = ?", (file_id,)).fetchone()
        return dict(r) if r else None


def wait_done(file_id, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        if row(file_id)["status"] != "processing" and file_id not in upload.active_ids():
            return row(file_id)
        time.sleep(0.2)
    raise AssertionError("xử lý file quá lâu")


def add_stuck(name, *, with_tmp=True, status="processing"):
    with db_session() as conn:
        file_id = conn.execute(
            "INSERT INTO files(file_name, md5, size_bytes, unit, uploaded_by, uploaded_at, status, video_format)"
            " VALUES (?,?,3,'Ban Chương trình','tech1','2026-01-01 00:00:00',?,'4K')",
            (name, "0" * 32, status)).lastrowid
    if with_tmp:
        upload.file_tmp(file_id).write_bytes(b"abc")
    return file_id


def age(path, days):
    old = time.time() - days * 86400
    os.utime(path, (old, old))


@pytest.fixture()
def named_sample(sample_videos, tmp_path):
    path = tmp_path / "xu_ly_lai.mp4"
    path.write_bytes(sample_videos["h264"].read_bytes())
    return path


def test_failed_file_can_be_reprocessed(login, named_sample, monkeypatch):
    tech = login("tech1")
    real_put = LocalStorage.put

    def put_original_fails(self, local, remote):
        if remote.endswith("xu_ly_lai.mp4") and not remote.startswith("proxy/"):
            real_put(self, local, remote)   # da day duoc mot phan len storage roi moi loi
            raise OSError("mat ket noi FTP")
        real_put(self, local, remote)

    monkeypatch.setattr(LocalStorage, "put", put_original_fails)
    file_id = upload_file(tech, named_sample)["file_id"]
    f = wait_done(file_id)
    assert f["status"] == "error" and "FTP" in f["status_msg"]
    assert f["storage_path"].endswith("/4K/xu_ly_lai.mp4")   # da ghi duong dan de don / ghi de
    assert upload.file_tmp(file_id).exists()
    assert f'action="/files/{file_id}/reprocess"' in tech.get("/files").text

    monkeypatch.setattr(LocalStorage, "put", real_put)
    assert tech.post(f"/files/{file_id}/reprocess").status_code == 303
    wait_ready(file_id)
    done = wait_done(file_id)
    assert done["storage_path"] == f["storage_path"]   # ghi de dung cho cu, khong tao ban thu hai
    assert (config.LOCAL_STORAGE_DIR / done["storage_path"]).read_bytes() == named_sample.read_bytes()
    assert not upload.file_tmp(file_id).exists()
    assert tech.post(f"/files/{file_id}/reprocess").status_code == 400
    tech.post(f"/files/{file_id}/delete")
    assert row(file_id) is None


def test_interrupted_and_stuck_files(login):
    tech = login("tech1")
    mine = add_stuck("ket_co_ban_tam.mp4")
    elsewhere = add_stuck("ket_khong_ban_tam.mp4", with_tmp=False)

    assert upload.recover_interrupted() >= 1
    assert row(mine)["status"] == "error" and row(mine)["status_msg"] == upload.INTERRUPTED
    assert row(elsewhere)["status"] == "processing"   # khong dung den: co the may khac dang xu ly

    html = tech.get("/files").text
    assert "Bị kẹt" in html and "location.reload" not in html   # file ket khong lam trang tu tai lai mai
    assert f'action="/files/{elsewhere}/delete"' in html
    assert tech.post(f"/files/{elsewhere}/reprocess").status_code == 400   # khong con ban tam

    # ban tam khong khop MD5 thi khong dua len storage
    assert tech.post(f"/files/{mine}/reprocess").status_code == 303
    f = wait_done(mine)
    assert f["status"] == "error" and "MD5" in f["status_msg"] and not f["storage_path"]

    for file_id in (mine, elsewhere):
        assert tech.post(f"/files/{file_id}/delete").status_code == 303
        assert row(file_id) is None
    assert not upload.file_tmp(mine).exists()


def test_running_file_is_protected(login):
    tech = login("tech1")
    file_id = add_stuck("dang_chay.mp4")
    assert upload.claim(file_id)
    try:
        html = tech.get("/files").text
        assert f'action="/files/{file_id}/delete"' not in html and f'action="/files/{file_id}/reprocess"' not in html
        assert tech.post(f"/files/{file_id}/delete").status_code == 400
        assert tech.post(f"/files/{file_id}/reprocess").status_code == 400
    finally:
        upload._active.discard(file_id)
    tech.post(f"/files/{file_id}/delete")


def test_purge_temp_files(login):
    admin = login("admin")
    failed = add_stuck("loi.mp4", status="error")
    orphan = config.TMP_DIR / "file_987654.part"
    proxy_left = config.TMP_DIR / "987654_proxy.mp4"
    old_upload = config.TMP_DIR / ("a" * 32 + ".part")
    running = config.TMP_DIR / ("b" * 32 + ".part")
    unknown = config.TMP_DIR / "ghi-chu.txt"
    for path in (orphan, proxy_left, old_upload, running, unknown):
        path.write_bytes(b"123")
        age(path, 2)
    with db_session() as conn:
        conn.execute("INSERT INTO uploads(upload_id, file_name, size_bytes, username, created_at)"
                     " VALUES (?, 'x.mp4', 3, 'tech1', '2026-01-01')", ("b" * 32,))

    def purge():
        with db_session() as conn:
            upload.purge_tmp(conn, upload.ORPHAN_KEEP_SECONDS, config.TMP_KEEP_DAYS * 86400)

    html = admin.get("/admin/videos").text
    assert orphan.name in html and "Bản tạm của file lỗi" in html and unknown.name not in html
    purge()
    assert not (orphan.exists() or proxy_left.exists() or old_upload.exists())
    assert running.exists() and unknown.exists() and upload.file_tmp(failed).exists()

    age(upload.file_tmp(failed), 8)   # qua 7 ngay
    purge()
    assert not upload.file_tmp(failed).exists()

    # nut xoa tay: giu file moi tao; ban tam cua file loi chi xoa khi tick
    fresh = config.TMP_DIR / "file_987655.part"
    fresh.write_bytes(b"1")
    upload.file_tmp(failed).write_bytes(b"abc")
    age(upload.file_tmp(failed), 1)
    admin.post("/admin/videos/tmp", data={})
    assert fresh.exists() and upload.file_tmp(failed).exists()
    admin.post("/admin/videos/tmp", data={"failed": "1"})
    assert not upload.file_tmp(failed).exists()
    assert login("tech1").post("/admin/videos/tmp", data={}).status_code == 403

    for path in (running, unknown, fresh):
        path.unlink()
    with db_session() as conn:
        conn.execute("DELETE FROM uploads WHERE upload_id = ?", ("b" * 32,))
        conn.execute("DELETE FROM files WHERE file_id = ?", (failed,))
