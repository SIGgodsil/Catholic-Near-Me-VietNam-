"""Test chạy trên DB tạm build từ CSV gốc, không đụng tới data/churches.db, data/admin.db, không gọi Gemini
và không gửi thư thật."""
import os
import shutil
import tempfile
from pathlib import Path

import pytest

# Phải đặt trước khi import src.config.
_TMP = Path(tempfile.mkdtemp())
os.environ["CHURCH_DB"] = str(_TMP / "churches_test.db")
os.environ["ADMIN_DB"] = str(_TMP / "admin_test.db")
os.environ["ADMIN_PASSWORD"] = "mat-khau-thu"
os.environ["ADMIN_SECRET_KEY"] = "khoa-thu"
os.environ["SMTP_HOST"] = ""

from scripts.build_db import build  # noqa: E402
from src import mailer  # noqa: E402
from src.config import DB_PATH, SOURCE_CSV  # noqa: E402

build(SOURCE_CSV, DB_PATH)


@pytest.fixture(autouse=True)
def sent_mail(monkeypatch) -> list[dict]:
    """Thư "đã gửi" trong test nằm ở danh sách này."""
    outbox: list[dict] = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: outbox.append(
        {"to": to, "subject": subject, "body": body}))
    return outbox


@pytest.fixture
def fresh_dbs():
    """Test ghi dữ liệu (duyệt, hoàn tác) chạy trên bản sao churches.db và admin.db trống, xong thì trả lại."""
    from server import admin_api
    from src import db
    from src.config import ADMIN_DB

    backup = _TMP / "churches_backup.db"
    shutil.copyfile(DB_PATH, backup)
    ADMIN_DB.unlink(missing_ok=True)
    admin_api._failed_logins.clear()
    yield
    shutil.copyfile(backup, DB_PATH)
    ADMIN_DB.unlink(missing_ok=True)
    db.reload()
