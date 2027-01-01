#!/usr/bin/env python3
"""Code mẫu cho đối tác: đọc phiếu đăng ký phát sóng, tình trạng duyệt; ghi AssetForm ID / AssetForm Status,
sửa Code chương trình.

Chỉ cần Windows + Python 3.8+, không phải cài thêm thư viện. Xem hướng dẫn: docs/doi-tac-api.md

Không dùng API key hay mật khẩu. Máy tự giữ một khóa trong kho khóa của Windows (không cho xuất ra);
MOD đăng ký "mã máy" trên web (mục Máy đối tác), sau đó mọi lời gọi được ký bằng khóa đó.

Dùng từ dòng lệnh:
    python dkps_partner.py                    # mở app giao diện
    python dkps_partner.py code               # in mã máy để gửi cho MOD
    python dkps_partner.py list --cho-cap-id  # phiếu thư ký đã bấm "Cấp ID Etere", đang chờ cấp
    python dkps_partner.py get 12
    python dkps_partner.py set 12 --asset-id ET-000123
    python dkps_partner.py set 12 --code 02_TTDK_01012027
    python dkps_partner.py sync               # chạy thử, chưa ghi
    python dkps_partner.py sync --write       # cấp thật (sau khi đã viết create_in_etere)
    python dkps_partner.py watch --write      # chạy liên tục, tự cấp ID cho phiếu đang chờ
    python dkps_partner.py stats              # thống kê phiếu và tình trạng duyệt

Địa chỉ app đăng ký phát sóng lấy từ biến môi trường DKPS_URL (không đặt thì dùng DEFAULT_URL).
"""
import argparse
import base64
import collections
import contextlib
import ctypes
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_URL = "http://127.0.0.1:8004"   # ĐỔI thành địa chỉ máy chạy app đăng ký phát sóng
KEY_NAME = "dkps-ttphtl-partner-device"  # tên khóa trong kho khóa Windows của tài khoản đang đăng nhập


class DkpsError(Exception):
    def __init__(self, status, message):
        super().__init__(f"HTTP {status}: {message}" if status else message)
        self.status = status


# ---- Khóa của máy (Windows CNG). Khóa bí mật do Windows giữ, chương trình chỉ nhờ ký --------------
_NTE_BAD_KEYSET = 0x80090016  # chưa có khóa


def _ncrypt():
    if sys.platform != "win32":
        raise DkpsError(0, "Khóa máy chỉ dùng được trên Windows")
    lib = ctypes.WinDLL("ncrypt")
    handle, ref, text, dword = ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_wchar_p, ctypes.c_uint32
    size = ctypes.POINTER(ctypes.c_uint32)
    for name, args in {
        "NCryptOpenStorageProvider": [ref, text, dword],
        "NCryptOpenKey": [handle, ref, text, dword, dword],
        "NCryptCreatePersistedKey": [handle, ref, text, text, dword, dword],
        "NCryptSetProperty": [handle, text, ctypes.c_void_p, dword, dword],
        "NCryptFinalizeKey": [handle, dword],
        "NCryptExportKey": [handle, handle, text, ctypes.c_void_p, ctypes.c_void_p, dword, size, dword],
        "NCryptSignHash": [handle, ctypes.c_void_p, ctypes.c_char_p, dword, ctypes.c_void_p, dword, size, dword],
        "NCryptDeleteKey": [handle, dword],
        "NCryptFreeObject": [handle],
    }.items():
        fn = getattr(lib, name)
        fn.argtypes, fn.restype = args, ctypes.c_uint32
    return lib


def _check(status, doing):
    if status:
        raise DkpsError(0, f"Windows không {doing} được (mã lỗi 0x{status:08X})")


@contextlib.contextmanager
def _device_key(create=False):
    """Mở khóa của máy; create=True thì tạo nếu chưa có. Trả về (lib, khóa) hoặc (lib, None)."""
    lib = _ncrypt()
    provider, key = ctypes.c_void_p(), ctypes.c_void_p()
    _check(lib.NCryptOpenStorageProvider(ctypes.byref(provider), "Microsoft Software Key Storage Provider", 0), "mở kho khóa")
    try:
        status = lib.NCryptOpenKey(provider, ctypes.byref(key), KEY_NAME, 0, 0)
        if status == _NTE_BAD_KEYSET:
            if create:
                _check(lib.NCryptCreatePersistedKey(provider, ctypes.byref(key), "ECDSA_P256", KEY_NAME, 0, 0), "tạo khóa")
                no_export = ctypes.c_uint32(0)  # không cho xuất khóa bí mật
                _check(lib.NCryptSetProperty(key, "Export Policy", ctypes.byref(no_export), 4, 0), "khóa quyền xuất")
                _check(lib.NCryptFinalizeKey(key, 0), "lưu khóa")
        else:
            _check(status, "mở khóa")
        yield lib, key if key.value else None
    finally:
        if key.value:
            lib.NCryptFreeObject(key)
        lib.NCryptFreeObject(provider)


def delete_key():
    """Xóa hẳn khóa của máy (mã máy cũ không dùng được nữa, phải đăng ký lại)."""
    lib = _ncrypt()
    provider, key = ctypes.c_void_p(), ctypes.c_void_p()
    _check(lib.NCryptOpenStorageProvider(ctypes.byref(provider), "Microsoft Software Key Storage Provider", 0), "mở kho khóa")
    try:
        if lib.NCryptOpenKey(provider, ctypes.byref(key), KEY_NAME, 0, 0) == 0:
            _check(lib.NCryptDeleteKey(key, 0), "xóa khóa")  # hàm này tự giải phóng key
    finally:
        lib.NCryptFreeObject(provider)


def _public_key(create=False):
    """64 byte khóa công khai (X||Y), hoặc None nếu máy chưa tạo khóa."""
    with _device_key(create) as (lib, key):
        if key is None:
            return None
        blob, length = ctypes.create_string_buffer(72), ctypes.c_uint32()
        _check(lib.NCryptExportKey(key, None, "ECCPUBLICBLOB", None, blob, 72, ctypes.byref(length), 0), "đọc khóa công khai")
        return blob.raw[8:72]


def _sign(digest):
    with _device_key() as (lib, key):
        if key is None:
            raise DkpsError(0, "Máy này chưa có mã. Mở app, bấm 'Sao chép mã máy' và gửi cho MOD để đăng ký.")
        signature, length = ctypes.create_string_buffer(64), ctypes.c_uint32()
        _check(lib.NCryptSignHash(key, None, digest, len(digest), signature, 64, ctypes.byref(length), 0), "ký")
        return signature.raw[: length.value]


def _b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def device_id(create=False):
    """Ký hiệu ngắn của máy (trùng với cột 'Ký hiệu' trên web), hoặc None nếu chưa tạo khóa."""
    public = _public_key(create)
    return None if public is None else hashlib.sha256(public).hexdigest()[:16]


def machine_code():
    """Mã để MOD đăng ký máy này. Gửi công khai được: không dùng nó để giả làm máy này được."""
    return "DKPS1-" + _b64url(_public_key(create=True))


def signed_headers(method, url, data):
    """3 header chữ ký cho một lời gọi (mỗi lần gửi phải ký lại)."""
    device = device_id()
    if device is None:
        raise DkpsError(0, "Máy này chưa có mã. Mở app, bấm 'Sao chép mã máy' và gửi cho MOD để đăng ký.")
    parts = urllib.parse.urlsplit(url)
    target = parts.path + (f"?{parts.query}" if parts.query else "")
    timestamp = str(int(time.time()))
    message = "\n".join(["DKPS1", method, target, timestamp, hashlib.sha256(data or b"").hexdigest()])
    return {
        "X-Device-Id": device,
        "X-Timestamp": timestamp,
        "X-Signature": _b64url(_sign(hashlib.sha256(message.encode("utf-8")).digest())),
    }


class DkpsClient:
    def __init__(self, base_url=None, timeout=30, retries=3):
        base_url = base_url or os.environ.get("DKPS_URL") or DEFAULT_URL
        if urllib.parse.urlparse(base_url).scheme not in ("http", "https"):
            raise DkpsError(0, "DKPS_URL phải bắt đầu bằng http:// hoặc https://")
        self.base = base_url.rstrip("/") + "/api/partner/v1"
        self.timeout = timeout
        self.retries = retries

    def _request(self, method, path, query=None, body=None):
        url = self.base + path
        query = {k: v for k, v in (query or {}).items() if v not in (None, "")}
        if query:
            url += "?" + urllib.parse.urlencode(query)
        headers = {"Accept": "application/json", "User-Agent": "dkps-partner/1.0"}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"

        for attempt in range(1, self.retries + 1):
            try:
                signed = {**headers, **signed_headers(method, url, data)}  # ký lại mỗi lần
                req = urllib.request.Request(url, data=data, headers=signed, method=method)
                with urllib.request.urlopen(req, timeout=self.timeout) as res:
                    return json.loads(res.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                text = e.read().decode("utf-8", "replace")
                try:
                    message = json.loads(text).get("detail", text)
                except (ValueError, AttributeError):
                    message = text[:200]
                # 5xx / 429 là lỗi tạm thời; các lỗi 4xx thì thử lại vô ích
                if e.code not in (429, 500, 502, 503, 504) or attempt == self.retries:
                    raise DkpsError(e.code, message) from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt == self.retries:
                    raise DkpsError(0, f"Không kết nối được: {e}") from None
            time.sleep(2 ** attempt)  # ghi lại cùng giá trị không gây tác dụng phụ nên thử lại an toàn

    def _all(self, path, key, query):
        """Lấy hết các trang rồi mới trả (ghi trong lúc lật trang sẽ làm lệch trang)."""
        result, page = [], 1
        while True:
            r = self._request("GET", path, {**query, "page": page, "pageSize": 200})
            result += r[key]
            if not r[key] or page * r["pageSize"] >= r["total"]:
                return result
            page += 1

    # ---- đọc ----
    def tickets(self, waiting=None, missing=False, kenh=None, date_from=None, date_to=None):
        """Phiếu phát sóng. waiting=True: assetFormStatus đang True; missing=True: chưa có AssetForm ID."""
        return self._all("/tickets", "tickets", {
            "assetFormStatus": None if waiting is None else int(waiting),
            "missing": 1 if missing else None, "kenh": kenh, "from": date_from, "to": date_to,
        })

    def id_requests(self):
        """Phiếu thư ký đã bấm "Cấp ID Etere", đang chờ cấp AssetForm ID."""
        return self.tickets(waiting=True)

    def ticket(self, so_phieu):
        return self._request("GET", f"/tickets/{int(so_phieu)}")["ticket"]

    def files(self, review_state=None, video_format=None, unit=None, date_from=None, date_to=None):
        """Mọi file đã upload kèm tình trạng duyệt (date_from/date_to tính theo ngày upload)."""
        return self._all("/files", "files", {
            "reviewState": review_state, "videoFormat": video_format, "unit": unit,
            "from": date_from, "to": date_to,
        })

    # ---- ghi: chỉ 3 trường ----
    def write(self, so_phieu, asset_id=None, status=None, code=None):
        """Chỉ gửi trường khác None. Ghi asset_id khác rỗng thì máy chủ tự đặt assetFormStatus = False."""
        body = {}
        if asset_id is not None:
            body["assetFormId"] = asset_id
        if status is not None:
            body["assetFormStatus"] = bool(status)
        if code is not None:   # tối đa 32 ký tự, không để trống, trùng phiếu khác thì máy chủ báo 409
            body["codeChuongTrinh"] = code
        return self._request("PATCH", f"/tickets/{int(so_phieu)}/assetform", body=body)

    def issue(self, so_phieu, asset_id):
        """Trả AssetForm ID về và chuyển AssetForm Status thành False."""
        return self.write(so_phieu, asset_id=asset_id, status=False)


def create_in_etere(ticket):
    """ĐỐI TÁC VIẾT PHẦN NÀY: tạo (hoặc tìm) asset trong Etere cho phiếu, trả về AssetForm ID.

    ticket["tenChuongTrinh"], ticket["codeChuongTrinh"], ticket["theLoai"] chắc chắn có. ticket["file"] có thể là None (phiếu chưa nạp file);
    có file thì đối chiếu bằng ticket["file"]["fileName"] hoặc ticket["file"]["md5"].

    Trả về chuỗi AssetForm ID, hoặc None nếu chưa cấp được (lần hỏi sau sẽ thử lại).
    Lưu ý: nếu ghi về thất bại, phiếu vẫn chờ và sẽ được đưa vào lại: hãy tìm trước khi tạo để không tạo trùng.
    """
    return None


def sync(client, write):
    """Một lượt: cấp ID cho mọi phiếu đang chờ. Trả về số phiếu đang chờ."""
    asking = client.id_requests()
    for t in asking:
        asset_id = create_in_etere(t)
        if not asset_id:
            print(f"  phiếu {t['soPhieu']}: chưa cấp được ({t['tenChuongTrinh']})")
            continue
        if write:
            client.issue(t["soPhieu"], asset_id)
        print(f"  phiếu {t['soPhieu']}: {'đã cấp' if write else 'sẽ cấp (chạy thử)'} {asset_id}")
    return len(asking)


def stats(client, date_from=None, date_to=None):
    """Thống kê mẫu: phiếu theo kênh / thể loại, file theo đơn vị và tình trạng duyệt."""
    tickets = client.tickets(date_from=date_from, date_to=date_to)  # lọc theo ngày phát sóng
    files = client.files(date_from=date_from, date_to=date_to)      # lọc theo ngày upload
    count = lambda rows, key: dict(collections.Counter(key(r) for r in rows).most_common())
    return {
        "tickets": {
            "total": len(tickets),
            "waitingForId": sum(t["assetFormStatus"] for t in tickets),
            "withoutId": sum(not t["assetFormId"] for t in tickets),
            "byChannel": count(tickets, lambda t: t["kenh"]),
            "byGenre": count(tickets, lambda t: t["theLoai"]),
        },
        "files": {
            "total": len(files),
            "byReviewState": count(files, lambda f: f["reviewState"]),
            "byFormat": count(files, lambda f: f["videoFormat"]),
            "byUnit": count(files, lambda f: f["unit"]),
        },
    }


def main():
    # Windows console mặc định không in được tiếng Việt
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    if len(sys.argv) == 1:  # không có lệnh: mở giao diện nếu máy chạy được
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from importlib.machinery import SourceFileLoader

            gui = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dkps_partner_gui.pyw")
            SourceFileLoader("dkps_partner_gui", gui).load_module().main()
            return
        except (ImportError, OSError):
            pass

    ap = argparse.ArgumentParser(description="Đọc phiếu phát sóng, cấp AssetForm ID")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("code", help="in mã máy để gửi cho MOD đăng ký")
    p = sub.add_parser("list", help="liệt kê phiếu")
    p.add_argument("--cho-cap-id", action="store_true", help="chỉ phiếu đang chờ cấp AssetForm ID")
    p.add_argument("--missing", action="store_true", help="chỉ phiếu chưa có AssetForm ID")
    p.add_argument("--kenh", help="vd HTV7")
    p.add_argument("--from", dest="date_from", help="ngày phát sóng từ, YYYY-MM-DD")
    p.add_argument("--to", dest="date_to", help="ngày phát sóng đến, YYYY-MM-DD")
    p.add_argument("--json", action="store_true", help="in đầy đủ dạng JSON")
    p = sub.add_parser("get", help="xem một phiếu")
    p.add_argument("so_phieu", type=int)
    p = sub.add_parser("set", help="ghi AssetForm ID / Status / Code chương trình cho một phiếu")
    p.add_argument("so_phieu", type=int)
    p.add_argument("--asset-id")
    p.add_argument("--status", choices=["true", "false"])
    p.add_argument("--code", help="Code chương trình mới (tối đa 32 ký tự)")
    for name, text in (("sync", "cấp ID cho các phiếu đang chờ (một lượt)"), ("watch", "chạy liên tục")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--write", action="store_true", help="ghi thật; không có thì chỉ chạy thử")
        if name == "watch":
            p.add_argument("--every", type=int, default=20, help="số giây giữa 2 lần hỏi (tối thiểu 10)")
    p = sub.add_parser("stats", help="thống kê phiếu và tình trạng duyệt")
    p.add_argument("--from", dest="date_from", help="YYYY-MM-DD")
    p.add_argument("--to", dest="date_to", help="YYYY-MM-DD")
    args = ap.parse_args()
    dump = lambda data: print(json.dumps(data, ensure_ascii=False, indent=2))

    try:
        if args.cmd == "code":
            print(machine_code())
            print(f"Ký hiệu máy: {device_id()}", file=sys.stderr)
            return
        client = DkpsClient()
        if args.cmd == "list":
            tickets = client.tickets(True if args.cho_cap_id else None, args.missing, args.kenh,
                                     args.date_from, args.date_to)
            if args.json:
                dump(tickets)
            else:
                for t in tickets:
                    asset = t["assetFormId"] or ("(chờ cấp)" if t["assetFormStatus"] else "-")
                    print(f"{t['soPhieu']:<6} {t['ngayPhatSong']} {t['kenh']:<7} {asset:<14} {t['theLoai']:<4}"
                          f" {t.get('codeChuongTrinh', ''):<32} {t['tenChuongTrinh']}")
                print(f"Tổng: {len(tickets)} phiếu")
        elif args.cmd == "get":
            dump(client.ticket(args.so_phieu))
        elif args.cmd == "set":
            if args.asset_id is None and args.status is None and args.code is None:
                ap.error("cần --asset-id, --status và/hoặc --code")
            status = None if args.status is None else args.status == "true"
            dump(client.write(args.so_phieu, args.asset_id, status, args.code))
        elif args.cmd == "sync":
            print(f"{sync(client, args.write)} phiếu đang chờ cấp AssetForm ID")
        elif args.cmd == "watch":
            every = max(args.every, 10)
            print(f"Đang chờ phiếu cần cấp ID, hỏi mỗi {every} giây. Ctrl+C để dừng.", flush=True)
            with contextlib.suppress(KeyboardInterrupt):
                while True:
                    try:
                        sync(client, args.write)
                    except DkpsError as e:
                        if e.status == 401:  # chưa đăng ký hoặc sai giờ máy: hỏi tiếp cũng vô ích
                            raise
                        print(f"Lỗi, sẽ thử lại: {e}", file=sys.stderr, flush=True)
                    time.sleep(every)
        else:
            dump(stats(client, args.date_from, args.date_to))
    except DkpsError as e:
        print(f"Lỗi: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
