"""Thư báo kết quả duyệt đề nghị cập nhật. Thiếu cấu hình SMTP thì chỉ ghi nội dung thư ra log."""
import logging
import smtplib
from email.message import EmailMessage

from . import config

log = logging.getLogger("catholic_near_me.mailer")


def send(to: str, subject: str, body: str) -> None:
    if not config.SMTP_HOST:
        # WARNING để hiện ra cả khi uvicorn chạy với cấu hình log mặc định (INFO của app bị ẩn).
        log.warning("Chưa cấu hình SMTP, không gửi thư.\nTới: %s\nTiêu đề: %s\n%s", to, subject, body)
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = config.MAIL_FROM, to, subject
    msg.set_content(body)
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as smtp:
        smtp.starttls()
        if config.SMTP_USER:
            smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
        smtp.send_message(msg)


def send_safely(to: str, subject: str, body: str) -> None:
    """Dùng trong BackgroundTasks: lỗi gửi thư chỉ ghi log, không ảnh hưởng việc duyệt."""
    try:
        send(to, subject, body)
    except Exception:
        log.exception("Không gửi được thư tới %s", to)
