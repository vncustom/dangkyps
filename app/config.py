"""Cau hinh ung dung: doc .env (neu co) va bien moi truong."""
import os
import re
import socket
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env_file() -> None:
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


_load_env_file()


# ---- che do test (may phat trien) -------------------------------------------
# Bat khi co APP_ENV=test, HOAC co file .may-test ghi ten may o thu muc app. File nay khong nam trong git
# va giu chot ke ca khi .env bi thay bang .env cua server that. Chep nham sang may khac thi khong bat.
def _is_test_mode() -> bool:
    if os.environ.get("APP_ENV", "").strip().lower() == "test":
        return True
    try:
        name = (BASE_DIR / ".may-test").read_text(encoding="utf-8-sig").strip()
    except OSError:
        return False
    return name.lower() in ("", socket.gethostname().lower())


TEST_MODE = _is_test_mode()


def is_local_host(server: str) -> bool:
    """Dia chi SQL Server / FTP nam tren chinh may nay."""
    host = server.strip().lower().removeprefix("tcp:")
    if host in ("::1", "[::1]"):
        return True
    return re.split(r"[\\,]", host)[0] in ("", ".", "localhost", "127.0.0.1", "(local)", "(localdb)",
                                            socket.gethostname().lower())


def check_sql_allowed() -> None:
    """Ban test tu choi noi SQL Server o may khac (tranh ghi vao du lieu that)."""
    if TEST_MODE and MSSQL_SERVER and not is_local_host(MSSQL_SERVER):
        raise RuntimeError(
            f"BAN TEST: tu choi noi SQL Server '{MSSQL_SERVER}'. May test chi duoc dung SQL Server tren chinh "
            "may nay - hay sua MSSQL_SERVER trong .env (de trong = chi dung SQLite).")


def _path(name: str, default: str) -> Path:
    p = Path(os.environ.get(name, default))
    return p if p.is_absolute() else BASE_DIR / p


SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")
DB_PATH = _path("DB_PATH", "data/dkps.db")
DATA_DIR = DB_PATH.parent
TMP_DIR = DATA_DIR / "tmp"
LOCAL_STORAGE_DIR = DATA_DIR / "storage"

# Log ra file co xoay vong (run.bat che do auto dat LOG_FILE=logs\app.log). Rong = chi in ra cua so.
TMP_KEEP_DAYS = int(os.environ.get("TMP_KEEP_DAYS", "7"))   # giu ban tam cua file xu ly loi de "Xu ly lai"
LOG_FILE = str(_path("LOG_FILE", "")) if os.environ.get("LOG_FILE") else ""
LOG_MAX_MB = float(os.environ.get("LOG_MAX_MB", "10"))     # dung luong moi file
LOG_BACKUPS = int(os.environ.get("LOG_BACKUPS", "5"))     # so file cu giu lai (app.log.1 ... .5)
# SQL Server (ban chinh, dong bo voi SQLite) - xem docs/sql server.md. De trong MSSQL_SERVER = chi dung SQLite.
MSSQL_SERVER = os.environ.get("MSSQL_SERVER", "")               # vd 10.1.1.211,1433
MSSQL_DATABASE = os.environ.get("MSSQL_DATABASE", "DangKyPhatSong")
MSSQL_USER = os.environ.get("MSSQL_USER", "web_htv")            # de trong = dang nhap bang tai khoan Windows
MSSQL_PASSWORD = os.environ.get("MSSQL_PASSWORD", "")           # chi dat trong .env, khong ghi vao ma nguon
MSSQL_DRIVER = os.environ.get("MSSQL_DRIVER", "ODBC Driver 18 for SQL Server")
MSSQL_TRUST_CERT = os.environ.get("MSSQL_TRUST_CERT", "1") == "1"   # chung chi tu ky cua SQL Server
MSSQL_TIMEOUT = int(os.environ.get("MSSQL_TIMEOUT", "5"))           # giay cho khi ket noi
MSSQL_SYNC_SECONDS = float(os.environ.get("MSSQL_SYNC_SECONDS", "3"))
MSSQL_RETRY_SECONDS = float(os.environ.get("MSSQL_RETRY_SECONDS", "30"))
# Folder rieng tren storage (cung cap voi cac folder don vi) chua thumbnail va proxy
THUMB_FOLDER = "thumbs"
PROXY_FOLDER = "proxy"

FFMPEG_DIR = _path("FFMPEG_DIR", "ffmpeg")
FFMPEG_BIN = str(FFMPEG_DIR / "ffmpeg.exe") if (FFMPEG_DIR / "ffmpeg.exe").exists() else "ffmpeg"
FFPROBE_BIN = str(FFMPEG_DIR / "ffprobe.exe") if (FFMPEG_DIR / "ffprobe.exe").exists() else "ffprobe"

USERS_CSV = _path("USERS_CSV", "tailieu chuan bi lam app/Danh sách_user.csv")
# Dang nhap SSO HTV (htv_sso_fastapi.py). Secret phai GIONG HET Dashboard SSO; de trong => tu choi moi token.
HTV_SSO_SECRET = os.environ.get("HTV_SSO_SECRET", "")
HTV_SSO_SERVER_URL = os.environ.get("HTV_SSO_SERVER_URL", "")   # vd http://10.1.1.xxx:8080
HTV_SSO_APP_URL = os.environ.get("HTV_SSO_APP_URL", "")         # URL app nguoi dung truy cap, vd http://10.1.1.5:8004 (de trong = lay tu Host)
HTV_SSO_VERIFY_SLO = os.environ.get("HTV_SSO_VERIFY_SLO", "1") == "1"
DEFAULT_PASSWORD = os.environ.get("DEFAULT_PASSWORD", "14dth@HTV")
FORCE_PASSWORD_CHANGE = os.environ.get("FORCE_PASSWORD_CHANGE", "0") == "1"
# Cho nguoi dung tu doi mat khau (trang /password). Mac dinh TAT: chi admin dat lai mat khau o trang Nguoi dung.
# Khi tat, FORCE_PASSWORD_CHANGE khong co tac dung.
ALLOW_PASSWORD_CHANGE = os.environ.get("ALLOW_PASSWORD_CHANGE", "0") == "1"

TICKET_START = int(os.environ.get("TICKET_START", "1"))
FILE_ID_START = int(os.environ.get("FILE_ID_START", "1"))

# Yeu cau thong so file 4K (tam thoi) cho nut "Check file" (iCheck) o buoc Ky thuat.
# Chi mang tinh tham khao: ky thuat xem ket qua roi tu quyet dinh co Upload hay khong.
QC_SPEC = {
    "container": "MP4 (Base Media)",
    "video_codecs": ["h264", "hevc"],   # chap nhan H.264 va H.265/HEVC (h265 = hevc)
    "video_profiles": ["Main", "Main 10", "High"],   # dat khi profile nam trong danh sach
    "video_level_min": 4.0,         # dat khi level >= gia tri nay
    "width": 3840,
    "height": 2160,
    "aspect": "16:9",
    "fps": 50.0,
    "cadence": "constant",
    "scan": "progressive",
    "chroma": "4:2:0",
    "bit_depth": 8,
    # audio: "aac" = nen (chi nhan profile audio_aac_profile), "pcm" = khong nen (moi dinh dang PCM)
    "audio_formats": ["aac", "pcm"],
    "audio_aac_profile": "LC",
    "audio_rate": 48000,
    "audio_channels": 2,
    "start_tc": "00:00:00:00",
}

# Yeu cau thong so file HD (.mxf)
QC_SPEC_HD = {
    "container": "MXF",
    "video_codecs": ["mpeg2video"],
    "width": 1920,
    "height": 1080,
    "aspect": "16:9",
    "fps": 25.0,
    "scan": "interlaced",
    "field_order": "tff",           # upper / top field first
    "chroma": ["4:2:2", "4:2:0"],
    "video_bitrate_min": 25_000_000,
    "video_bitrate_max": 50_000_000,
    "audio_rate": 48000,
    # audio phai la PCM; so kenh / so track khong cham, chi hien thi
    "audio_bits": [16, 24, 32],
}

# Loai file upload (chon o buoc 1, mac dinh HD): duoi file duoc nhan va yeu cau thong so.
# Ten loai cung la ten folder con tren storage trong folder cua don vi.
VIDEO_FORMATS = {
    "HD": {"ext": ".mxf", "spec": QC_SPEC_HD},
    "4K": {"ext": ".mp4", "spec": QC_SPEC},
}
DEFAULT_VIDEO_FORMAT = "HD"

# Danh muc
CODE_CHUONG_TRINH_MAX = 32   # do dai toi da cua Code chuong trinh
KENH_SONG = ["HTV7", "HTV8", "HTV9", "HTV1", "HTV2", "HTV3", "HTV4", "HTV Thể Thao"]
NGUON_CUNG_CAP = ["HTV", "Sản xuất ngoài"]
# Don vi (ban phu trach duyet) chon khi upload file; cung la ten folder tren storage.
UNITS = [
    "Ban Chương trình",
    "Trung tâm Tin tức",
    "Ban Chuyên đề - Khoa giáo",
    "Ban Văn nghệ",
    "Ban Thể dục Thể thao",
    "Hãng phim Truyền hình TFS",
    "Trung tâm Phát hình - Tư liệu",
    "Trung tâm Dịch vụ truyền thông",
    "Trung tâm Phát triển nội dung số",
    "Trung tâm HTV Bình Dương",
    "Trung tâm HTV Bà Rịa",
    "Văn phòng",
    "Ban Tổ chức - Đào tạo",
    "Ban Chiến lược - Đầu tư",
    "Ban Kế hoạch - Tài chính",
    "Ban Kỹ thuật công nghệ",
    "Trung tâm Sản xuất chương trình",
    "Trung tâm Truyền dẫn Phát sóng",
    "Công ty TMS",
    "Trung tâm HTV Côn Đảo",
]
# Gia tri cot ds_ban trong CSV user -> ten don vi chinh thuc o UNITS (dung de xac dinh Ban phu trach duoc duyet).
# Gia tri khong co o day thi so truc tiep (vd da la ten chinh thuc).
DS_BAN_TO_UNIT = {
    "Ban CT": "Ban Chương trình",
    "TT Tin Tức": "Trung tâm Tin tức",
    "Ban Chuyên Đề Khoa Giáo": "Ban Chuyên đề - Khoa giáo",
    "Ban Văn Nghệ": "Ban Văn nghệ",
    "Ban Thể Thao": "Ban Thể dục Thể thao",
    "TFS": "Hãng phim Truyền hình TFS",
    "TTPHTL": "Trung tâm Phát hình - Tư liệu",
    "TTDVTT": "Trung tâm Dịch vụ truyền thông",
    "Ban PTNDS": "Trung tâm Phát triển nội dung số",
    "HTV_BD": "Trung tâm HTV Bình Dương",
    "HTV_BR": "Trung tâm HTV Bà Rịa",
    "Văn Phòng Đài": "Văn phòng",
    "TCĐT": "Ban Tổ chức - Đào tạo",
    "Ban KHTC": "Ban Kế hoạch - Tài chính",
    "Ban KTCN": "Ban Kỹ thuật công nghệ",
    "TTSXCT": "Trung tâm Sản xuất chương trình",
    "TT TDPS": "Trung tâm Truyền dẫn Phát sóng",
    "TMS": "Công ty TMS",
}
# Ma the loai -> mo ta (hien ke ben ma trong dropdown o phieu), theo dung thu tu nay
THE_LOAI = {
    "CT": "Chương Trình",
    "CTKL": "Chương trình không lưu",
    "CD": "Chuyên Đề",
    "TS": "Trung tâm tin tức",
    "PH": "Chuyển Mục",
    "TFS": "Hãng Phim",
    "KG": "Khoa Giáo",
    "TT": "Thể Thao",
    "TTDV": "Trung tâm dịch vụ",
    "QC": "Quảng Cáo",
    "CMUC": "Chuyen muc chung",
    "H1KL": "H1 Chuong trinh khong luu",
    "H1": "H1 Chuong trinh lưu",
    "LIVE": "LIVE",
    "CN": "Ca Nhạc",
    "QCPH": "Phat hinh test co Quang Cao",
    "AUD": "Phatthanh",
    "PT": "Phim Truyện",
    "VN": "Sân Khấu",
    "TC": "Tap chi HTV",
    "TN": "Thiếu Nhi",
    "TEST": "test",
    "SC": "Các kênh Truyền hình",
}
# Ma the loai -> don vi so huu (hien thi o muc "Don vi" tren phieu in). Ma khong co o day thi in chinh ma do.
THE_LOAI_DON_VI = {
    "CT": "Ban Chương trình",
    "CTKL": "Ban Chương trình",
    "CD": "Ban Chuyên đề - Khoa giáo",
    "TS": "Trung tâm Tin tức",
    "PH": "Trung tâm Phát hình - Tư liệu",
    "TFS": "Hãng phim Truyền hình TFS",
    "KG": "Ban Chuyên đề - Khoa giáo",
    "TT": "Ban Thể dục Thể thao",
    "TTDV": "Trung tâm Dịch vụ truyền thông",
    "QC": "Trung tâm Dịch vụ truyền thông",
    "CN": "Ban Văn nghệ",
    "VN": "Ban Văn nghệ",
}


def unit_of_ds_ban(ds_ban: str) -> str:
    ds_ban = (ds_ban or "").strip()
    return DS_BAN_TO_UNIT.get(ds_ban, ds_ban)
# Tai khoan admin cua app (tu dong cap quyen admin moi lan khoi dong, neu user ton tai trong CSV/DB).
# Co the doi bang bien moi truong ADMIN_USERS=admin,adminxe
ADMIN_USERS = [u.strip() for u in os.environ.get("ADMIN_USERS", "admin,adminxe").split(",") if u.strip()]
# Vai tro trong CSV (ds_vai_tro) duoc xem la "Ban phu trach"
BAN_PHU_TRACH_ROLES = {"truong_ban", "pho_ban", "truong_phong", "pho_phong"}
# Vai tro chuc nang gan trong app
# "mod" ho tro admin: co moi quyen nghiep vu (ky_thuat, ban phu trach moi don vi, bien_tap_vien, thu_ky)
# nhung khong vao duoc trang Nguoi dung va Storage
APP_ROLES = ["admin", "mod", "ky_thuat", "bien_tap_vien", "thu_ky"]
ROLE_LABELS = {
    "admin": "Quản trị",
    "mod": "MOD",
    "ky_thuat": "Kỹ thuật",
    "bien_tap_vien": "Biên tập viên",
    "thu_ky": "Thư ký",
    "ban_phu_trach": "Ban phụ trách",
}

# Gia tri mac dinh cua cau hinh storage (luu o bang settings, sua duoc tren trang admin)
STORAGE_DEFAULTS = {
    "storage_type": os.environ.get("STORAGE_TYPE", "ftp"),
    "ftp_host": os.environ.get("FTP_HOST", "127.0.0.1"),
    "ftp_port": os.environ.get("FTP_PORT", "2121"),
    "ftp_user": os.environ.get("FTP_USER", "dkps"),
    "ftp_pass": os.environ.get("FTP_PASS", "dkps"),
    "ftp_base_dir": os.environ.get("FTP_BASE_DIR", "/dkps"),
    # "1" = tao ban proxy H.264 720p de duyet (player xem proxy cho nhe bang thong); "0" = xem truc tiep file goc
    "create_proxy": os.environ.get("CREATE_PROXY", "1"),
}
