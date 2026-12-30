"""Xac thuc may doi tac bang chu ky: moi may giu khoa bi mat ECDSA P-256, may chu chi luu khoa cong khai.

Cung cach voi app VOH. Kiem chu ky bang Windows CNG (bcrypt.dll) nen khong can cai them thu vien.
Phia doi tac: partner/dkps_partner.py (doi cach ky o day thi phai doi ca ben do).
"""
import base64
import ctypes
import hashlib
import re
import struct
import threading
import time

MAX_SKEW_SEC = 300
_ECDSA_P256_PUBLIC_MAGIC = 0x31534345   # 'ECS1'

_seen: dict[str, float] = {}   # phan r cua chu ky da dung -> het han; chong gui lai nguyen mot loi goi
_seen_lock = threading.Lock()


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _bcrypt():
    lib = ctypes.WinDLL("bcrypt")
    handle, ref, ulong = ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint32
    for name, args in {
        "BCryptOpenAlgorithmProvider": [ref, ctypes.c_wchar_p, ctypes.c_wchar_p, ulong],
        "BCryptImportKeyPair": [handle, handle, ctypes.c_wchar_p, ref, ctypes.c_char_p, ulong, ulong],
        "BCryptVerifySignature": [handle, ctypes.c_void_p, ctypes.c_char_p, ulong, ctypes.c_char_p, ulong, ulong],
        "BCryptDestroyKey": [handle],
        "BCryptCloseAlgorithmProvider": [handle, ulong],
    }.items():
        fn = getattr(lib, name)
        fn.argtypes, fn.restype = args, ctypes.c_uint32
    return lib


def _verify_raw(public_xy: bytes, digest: bytes | None, signature: bytes = b"") -> bool:
    """digest = None: chi kiem tra khoa cong khai co hop le (diem nam tren duong cong)."""
    lib = _bcrypt()
    alg, key = ctypes.c_void_p(), ctypes.c_void_p()
    if lib.BCryptOpenAlgorithmProvider(ctypes.byref(alg), "ECDSA_P256", None, 0):
        raise RuntimeError("Windows khong mo duoc ECDSA_P256")
    try:
        blob = struct.pack("<II", _ECDSA_P256_PUBLIC_MAGIC, 32) + public_xy
        if lib.BCryptImportKeyPair(alg, None, "ECCPUBLICBLOB", ctypes.byref(key), blob, len(blob), 0):
            return False
        if digest is None:
            return True
        return lib.BCryptVerifySignature(key, None, digest, len(digest), signature, len(signature), 0) == 0
    finally:
        if key.value:
            lib.BCryptDestroyKey(key)
        lib.BCryptCloseAlgorithmProvider(alg, 0)


def parse_machine_code(code: str) -> tuple[str, str] | None:
    """'Ma may' do app doi tac sinh ra: DKPS1-<86 ky tu>. Tra ve (ky hieu may, khoa cong khai) hoac None."""
    m = re.fullmatch(r"DKPS1-([A-Za-z0-9_-]{86})", re.sub(r"\s", "", code or ""))
    if not m:
        return None
    public = _b64url_decode(m.group(1))
    if len(public) != 64 or not _verify_raw(public, None):
        return None
    return hashlib.sha256(public).hexdigest()[:16], m.group(1)


def signed_message(method: str, target: str, timestamp: str, body: bytes) -> bytes:
    return "\n".join(["DKPS1", method, target, timestamp, hashlib.sha256(body).hexdigest()]).encode("utf-8")


def verify_request(public_key: str, method: str, target: str, timestamp: str, body: bytes, signature: str) -> bool:
    """Chu ky dung dang r||s 64 byte va chua tung duoc dung."""
    try:
        sig = _b64url_decode(signature)
        public = _b64url_decode(public_key)
    except ValueError:
        return False
    if len(sig) != 64:
        return False
    digest = hashlib.sha256(signed_message(method, target, timestamp, body)).digest()
    if not _verify_raw(public, digest, sig):
        return False
    now = time.time()
    with _seen_lock:
        for old in [k for k, until in _seen.items() if until < now]:
            del _seen[old]
        nonce = sig[:32].hex()   # chu ky moi lan ky mot khac; r khong doi du bien tau s
        if nonce in _seen:
            return False
        _seen[nonce] = now + 2 * MAX_SKEW_SEC
    return True
