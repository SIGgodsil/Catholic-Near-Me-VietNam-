import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Dataset gốc chỉ được đọc, không bao giờ ghi.
SOURCE_CSV = Path(os.getenv(
    "CHURCH_CSV",
    ROOT / "data" / "processed" / "catholic_churches_complete.csv",
))
DB_PATH = Path(os.getenv("CHURCH_DB", ROOT / "data" / "churches.db"))

# Lấy key miễn phí tại https://aistudio.google.com/apikey. Không đưa key vào Git.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_TIMEOUT = float(os.getenv("GEMINI_TIMEOUT", "30"))
# Gemini viết câu trả lời tự nhiên từ dữ liệu (mỗi câu hỏi tốn thêm 1 lần gọi). Đặt CHAT_NATURAL=0 để tắt.
CHAT_NATURAL = os.getenv("CHAT_NATURAL", "1") != "0"

# Đề nghị cập nhật (docs/plan_quan_tri.md). admin.db là nguồn gốc của dữ liệu đã duyệt: không bao giờ xoá.
ADMIN_DB = Path(os.getenv("ADMIN_DB", ROOT / "data" / "admin.db"))
UPDATES_CSV = ROOT / "data" / "processed" / "church_updates.csv"   # bản sao lưu commit được, xem scripts/export_updates.py
# Chạy trên Vercel: lưu đề nghị ở Turso (SQLite online) vì ổ đĩa ở đó chỉ đọc. Có hai biến này thì không dùng ADMIN_DB.
TURSO_DATABASE_URL = os.getenv("TURSO_DATABASE_URL", "")
TURSO_AUTH_TOKEN = os.getenv("TURSO_AUTH_TOKEN", "")
# Thiếu một trong hai thì trang /quan-tri trả 503. Không đưa giá trị vào Git.
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
ADMIN_SECRET_KEY = os.getenv("ADMIN_SECRET_KEY", "")

# Thư báo kết quả duyệt. Thiếu SMTP_HOST thì chỉ ghi nội dung thư ra log.
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
MAIL_FROM = os.getenv("MAIL_FROM", SMTP_USER)
SITE_URL = os.getenv("SITE_URL", "http://localhost:8000").rstrip("/")
