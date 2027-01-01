"""Cap ID Etere, dang ky may doi tac va API doi tac (goi qua chinh thu vien partner/dkps_partner.py)."""
import importlib.util
import json
import sys
import uuid

import pytest

from app import config
from app.db import db_session
from tests.conftest import make_client
from tests.test_workflow import new_ticket, upload, wait_ready

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="khoa may dung Windows CNG")

BASE = "/api/partner/v1"


def _load_partner(key_name):
    spec = importlib.util.spec_from_file_location("dkps_partner_" + key_name[-8:],
                                                  config.BASE_DIR / "partner" / "dkps_partner.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.KEY_NAME = key_name   # khoa rieng cho test, xoa sau khi chay
    return module


@pytest.fixture(scope="module")
def machines():
    """4 'may doi tac', moi may mot khoa that trong kho khoa Windows."""
    mods = [_load_partner(f"dkps-test-{uuid.uuid4().hex}") for _ in range(4)]
    yield mods
    for m in mods:
        m.delete_key()


@pytest.fixture()
def clean_devices():
    with db_session() as conn:
        conn.execute("DELETE FROM partner_devices")


@pytest.fixture()
def mod_client():
    with db_session() as conn:
        conn.execute("INSERT OR IGNORE INTO user_roles(username, role) VALUES ('nobody', 'mod')")
    yield make_client("nobody")
    with db_session() as conn:
        conn.execute("DELETE FROM user_roles WHERE username = 'nobody' AND role = 'mod'")


def upload_named(tech, sample, tmp_path, name):
    path = tmp_path / name
    path.write_bytes(sample.read_bytes())
    fid = upload(tech, path)["file_id"]
    wait_ready(fid)
    return fid


def call(module, method, path, body=None, headers=None):
    """Goi API bang TestClient, ky nhu app doi tac."""
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    url = "http://testserver" + BASE + path
    signed = headers or module.signed_headers(method, url, data)
    return make_client().request(method, url, content=data, headers=signed)


def register(client, module, name="May Etere"):
    return client.post("/devices", data={"name": name, "code": module.machine_code()})


def ticket_row(so):
    with db_session() as conn:
        return dict(conn.execute("SELECT * FROM tickets WHERE so_phieu = ?", (so,)).fetchone())


def so_of(response):
    assert response.status_code == 303, response.text
    return int(response.headers["location"].rsplit("/", 1)[1])


def edit(sec, so, **over):
    data = dict(assetform_id="", assetform_id_loaded="", kenh="HTV7", ten_chuong_trinh="Phim A",
                ngay_phat_song="2026-10-14", the_loai="CT", nguon_cung_cap="HTV", ghi_chu="")
    data.update(over)
    return sec.post(f"/tickets/{so}/edit", data=data)


# ---- nut Cap ID Etere -----------------------------------------------------

def test_request_etere_button(login):
    sec = login("sec1")
    so = so_of(new_ticket(sec, assetform_id=""))   # AssetForm ID khong con bat buoc
    assert ticket_row(so)["assetform_status"] == 0

    # thieu ten chuong trinh / the loai thi khong cap duoc
    for bad in (dict(ten_chuong_trinh="  "), dict(the_loai="")):
        r = edit(sec, so, action="request_etere", **bad)
        assert r.status_code == 400 and "trước khi bấm Cấp ID Etere" in r.text
        r = new_ticket(sec, assetform_id="", action="request_etere", **bad)
        assert r.status_code == 400 and "trước khi bấm Cấp ID Etere" in r.text
    assert ticket_row(so)["assetform_status"] == 0

    assert edit(sec, so, action="request_etere").status_code == 303
    assert ticket_row(so)["assetform_status"] == 1
    html = sec.get(f"/tickets/{so}").text
    assert 'id="assetform-status" value="True"' in html and "Chờ cấp ID" in sec.get("/tickets").text
    assert edit(sec, so, ghi_chu="x").status_code == 303   # sua phieu dang cho van giu trang thai cho
    assert ticket_row(so)["assetform_status"] == 1
    assert edit(sec, so, assetform_id="TAY1").status_code == 303   # nhap tay ID thi het cho
    assert (ticket_row(so)["assetform_id"], ticket_row(so)["assetform_status"]) == ("TAY1", 0)

    # bam ngay tren phieu moi; da co ID thi nut khong co tac dung
    assert ticket_row(so_of(new_ticket(sec, assetform_id="", action="request_etere")))["assetform_status"] == 1
    assert ticket_row(so_of(new_ticket(sec, assetform_id="Z1", action="request_etere")))["assetform_status"] == 0


def test_typed_id_survives_validation_error(login):
    sec = login("sec1")
    so = so_of(new_ticket(sec, assetform_id=""))
    r = edit(sec, so, assetform_id="TAY2", ten_chuong_trinh="")
    assert r.status_code == 400
    assert 'value="TAY2"' in r.text and 'name="assetform_id_loaded" value=""' in r.text


# ---- dang ky may ----------------------------------------------------------

def test_mod_registers_at_most_three_machines(login, machines, mod_client, clean_devices):
    assert "Máy đối tác" in mod_client.get("/").text
    for i, m in enumerate(machines[:3]):
        assert register(mod_client, m, f"May {i}").status_code == 303
    r = register(mod_client, machines[3])
    assert r.status_code == 409 and "Đã đủ 3 máy" in r.text
    assert register(mod_client, machines[0]).status_code == 409   # trung may
    assert machines[0].device_id() in mod_client.get("/devices").text

    assert mod_client.post(f"/devices/{machines[0].device_id()}/delete").status_code == 303
    assert call(machines[0], "GET", "/tickets").status_code == 401
    assert register(mod_client, machines[3]).status_code == 303
    assert login("admin").get("/devices").status_code == 200


def test_register_rejects_bad_code_and_other_roles(login, machines, clean_devices):
    admin = login("admin")
    for code in ("", "DKPS1-abc", "DKPS1-" + "A" * 86, machines[0].machine_code()[:-1]):
        assert admin.post("/devices", data={"name": "x", "code": code}).status_code == 400, code
    for user in ("sec1", "tech1", "btv1", "bpA"):
        c = login(user)
        assert c.get("/devices").status_code == 403
        assert register(c, machines[0]).status_code == 403
    assert make_client().get("/devices").status_code == 303


# ---- API doi tac ----------------------------------------------------------

def test_signature_required(login, machines, clean_devices):
    m = machines[0]
    assert make_client().get(BASE + "/tickets").status_code == 401
    assert call(m, "GET", "/tickets").status_code == 401   # chua dang ky
    register(login("admin"), m)
    headers = m.signed_headers("GET", "http://testserver" + BASE + "/tickets", None)
    assert call(m, "GET", "/tickets", headers=headers).status_code == 200
    assert call(m, "GET", "/tickets", headers=headers).status_code == 401   # gui lai nguyen loi goi
    other = m.signed_headers("GET", "http://testserver" + BASE + "/tickets", None)
    assert call(m, "GET", "/tickets?missing=1", headers=other).status_code == 401   # doi query
    stale = {**m.signed_headers("GET", "http://testserver" + BASE + "/tickets", None), "X-Timestamp": "1000"}
    assert "lệch" in call(m, "GET", "/tickets", headers=stale).json()["detail"]
    assert login("sec1").get(BASE + "/tickets").status_code == 401   # cookie dang nhap web khong dung duoc


def test_partner_issues_id(login, machines, sample_videos, clean_devices, tmp_path):
    m = machines[0]
    register(login("admin"), m)
    sec, tech = login("sec1"), login("tech1")
    so = so_of(new_ticket(sec, assetform_id="", action="request_etere", ten_chuong_trinh="Phóng sự Tết"))
    fid = upload_named(tech, sample_videos["h264"], tmp_path, "partner_a.mp4")
    with db_session() as conn:   # gan file + proxy gia de kiem tra doi ten theo ID moi
        conn.execute("UPDATE tickets SET file_id = ? WHERE so_phieu = ?", (fid, so))

    waiting = call(m, "GET", "/tickets?assetFormStatus=1&kenh=HTV7").json()
    mine = next(t for t in waiting["tickets"] if t["soPhieu"] == so)
    assert mine["assetFormStatus"] is True and mine["assetFormId"] == ""
    assert mine["tenChuongTrinh"] == "Phóng sự Tết" and mine["file"]["reviewState"] == "chua"
    assert mine["file"]["videoFormat"] == "4K"
    assert [v["result"] for v in mine["file"]["reviews"]] == ["chua", "chua"]

    path = f"/tickets/{so}/assetform"
    for body in ({"tenChuongTrinh": "hack"}, {"assetFormId": "A", "kenh": "HTV9"}, {}, [],
                 {"assetFormId": 5}, {"assetFormId": "x" * 101}, {"assetFormId": "a\nb"},
                 {"assetFormStatus": "false"}, {"assetFormId": "A", "assetFormStatus": True}):
        assert call(m, "PATCH", path, body).status_code == 400, body
    assert ticket_row(so)["assetform_id"] == "" and ticket_row(so)["ten_chuong_trinh"] == "Phóng sự Tết"

    r = call(m, "PATCH", path, {"assetFormId": "ET-000123", "assetFormStatus": False})
    assert r.json() == {"ok": True, "changed": True, "soPhieu": so, "assetFormId": "ET-000123",
                        "assetFormStatus": False, "codeChuongTrinh": mine["codeChuongTrinh"]}
    assert (ticket_row(so)["assetform_id"], ticket_row(so)["assetform_status"]) == ("ET-000123", 0)
    assert call(m, "PATCH", path, {"assetFormId": "ET-000123"}).json()["changed"] is False
    assert so not in [t["soPhieu"] for t in call(m, "GET", "/tickets?assetFormStatus=1").json()["tickets"]]
    assert call(m, "GET", f"/tickets/{so}").json()["ticket"]["assetFormId"] == "ET-000123"
    assert call(m, "PATCH", "/tickets/999999/assetform", {"assetFormId": "x"}).status_code == 404

    # thu ky mo trang truoc khi doi tac cap ID, bam Cap nhat sau do: ID khong bi xoa
    assert edit(sec, so, assetform_id="", assetform_id_loaded="", ghi_chu="sau").status_code == 303
    assert (ticket_row(so)["assetform_id"], ticket_row(so)["assetform_status"]) == ("ET-000123", 0)
    # thu ky chu dong xoa ID dang hien thi thi van xoa duoc
    assert edit(sec, so, assetform_id="", assetform_id_loaded="ET-000123").status_code == 303
    assert ticket_row(so)["assetform_id"] == ""


def test_partner_edits_code(login, machines, clean_devices):
    m = machines[0]
    register(login("admin"), m)
    sec = login("sec1")
    so = so_of(new_ticket(sec, code_chuong_trinh="DT_CU_1"))
    so_of(new_ticket(sec, code_chuong_trinh="DT_DA_CO"))
    path = f"/tickets/{so}/assetform"
    assert call(m, "GET", f"/tickets/{so}").json()["ticket"]["codeChuongTrinh"] == "DT_CU_1"
    for bad in ("", "  ", "x" * 33, "a\nb", 5, None):
        assert call(m, "PATCH", path, {"codeChuongTrinh": bad}).status_code == 400, bad
    r = call(m, "PATCH", path, {"codeChuongTrinh": "dt_da_co"})
    assert r.status_code == 409 and "đã dùng ở phiếu" in r.json()["detail"]
    assert ticket_row(so)["code_chuong_trinh"] == "DT_CU_1"

    r = call(m, "PATCH", path, {"codeChuongTrinh": " DT_MOI "})
    assert r.json()["changed"] is True and r.json()["codeChuongTrinh"] == "DT_MOI"
    assert ticket_row(so)["code_chuong_trinh"] == "DT_MOI"
    assert ticket_row(so)["assetform_id"] == "458959"   # sua code khong dung den AssetForm ID
    assert call(m, "PATCH", path, {"codeChuongTrinh": "DT_MOI"}).json()["changed"] is False

    # thu ky mo trang truoc khi doi tac sua, bam Cap nhat: code moi khong bi ghi de
    assert edit(sec, so, code_chuong_trinh="DT_CU_1", code_chuong_trinh_loaded="DT_CU_1").status_code == 303
    assert ticket_row(so)["code_chuong_trinh"] == "DT_MOI"
    # thu ky chu dong go code khac thi lay code cua thu ky
    assert edit(sec, so, code_chuong_trinh="DT_TK", code_chuong_trinh_loaded="DT_MOI").status_code == 303
    assert ticket_row(so)["code_chuong_trinh"] == "DT_TK"
    # thu vien doi tac
    assert "code" in m.DkpsClient.write.__code__.co_varnames


def test_partner_statistics(login, machines, sample_videos, clean_devices, tmp_path):
    m = machines[0]
    register(login("admin"), m)
    tech = login("tech1")
    fid = upload_named(tech, sample_videos["h264"], tmp_path, "partner_b.mp4")
    r = login("bpA").post(f"/review/{fid}", data={"kind": "ban_phu_trach", "result": "khong_dat", "comment": "loi tieng"})
    assert r.status_code in (200, 303), r.text

    data = call(m, "GET", "/files?reviewState=khong_dat&videoFormat=4k").json()
    f = next(x for x in data["files"] if x["fileId"] == fid)
    assert f["soPhieu"] is None
    assert [(v["kind"], v["result"], v["comment"]) for v in f["reviews"]] == [
        ("ban_phu_trach", "khong_dat", "loi tieng"), ("bien_tap_vien", "chua", "")]
    assert not any("password" in k.lower() for k in f)
    assert call(m, "GET", "/files?reviewState=xyz").status_code == 400
    assert call(m, "GET", "/tickets?from=13-2026").status_code == 400
    assert call(m, "GET", "/tickets?from=2030-01-01").json()["total"] == 0
    assert len(call(m, "GET", "/tickets?pageSize=1&page=2").json()["tickets"]) <= 1


def test_page_polls_assetform_status(login):
    sec = login("sec1")
    so = so_of(new_ticket(sec, assetform_id="", action="request_etere"))
    url = f"/api/tickets/assetform-status?so={so}&so=999999"
    code = ticket_row(so)["code_chuong_trinh"]
    assert sec.get(url).json() == {str(so): {"assetFormId": "", "codeChuongTrinh": code, "waiting": True}}
    assert f'data-waiting="{so}"' in sec.get(f"/tickets/{so}").text
    assert f'data-waiting="{so}"' in sec.get("/tickets").text

    with db_session() as conn:
        conn.execute("UPDATE tickets SET assetform_id = 'ET-9', assetform_status = 0 WHERE so_phieu = ?", (so,))
    assert sec.get(url).json()[str(so)] == {"assetFormId": "ET-9", "codeChuongTrinh": code, "waiting": False}
    assert f'data-waiting="{so}"' not in sec.get(f"/tickets/{so}").text
    assert sec.get("/api/tickets/assetform-status").json() == {}
    assert make_client().get(url).status_code == 401
    assert login("tech1").get(url).status_code == 403
