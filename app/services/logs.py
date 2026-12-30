"""Ghi log ra file co xoay vong (LOG_FILE): dung luong toi da = LOG_MAX_MB x (LOG_BACKUPS + 1)."""
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from uvicorn.logging import AccessFormatter, DefaultFormatter

from app import config


class _Formatter(logging.Formatter):
    """Mot file chung cho ca log truy cap va log ung dung, co ghi ngay gio."""

    def __init__(self):
        super().__init__()
        self.access = AccessFormatter('%(asctime)s %(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s',
                                      use_colors=False)
        self.default = DefaultFormatter("%(asctime)s %(levelprefix)s %(message)s", use_colors=False)

    def format(self, record):
        return (self.access if record.name == "uvicorn.access" else self.default).format(record)


def setup() -> None:
    """Goi luc khoi dong. Khong co LOG_FILE (chay tay bang run.bat) thi log van hien tren cua so."""
    if not config.LOG_FILE:
        return
    path = Path(config.LOG_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    # mot handler duy nhat: Windows khong doi ten duoc file dang mo o hai noi
    handler = RotatingFileHandler(path, maxBytes=int(config.LOG_MAX_MB * 1024 * 1024),
                                  backupCount=config.LOG_BACKUPS, encoding="utf-8")
    handler.setFormatter(_Formatter())
    for name in ("uvicorn", "uvicorn.access"):
        logging.getLogger(name).handlers = [handler]


def usage() -> dict:
    """Dung luong log hien tai va toi da, cho trang quan tri."""
    if not config.LOG_FILE:
        return {"enabled": False}
    path = Path(config.LOG_FILE)
    files = [path] + [path.with_name(f"{path.name}.{i}") for i in range(1, config.LOG_BACKUPS + 1)]
    return {"enabled": True, "path": str(path), "size": sum(f.stat().st_size for f in files if f.is_file()),
            "max": int(config.LOG_MAX_MB * 1024 * 1024) * (config.LOG_BACKUPS + 1)}
