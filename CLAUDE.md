# CatholicNearMe

Web tìm nhà thờ Công giáo gần vị trí người dùng (bản đồ Leaflet/OSM) và chatbot tiếng Việt (Gemini) trả lời giờ lễ từ dataset. Chi tiết người dùng xem README.md.

## Cấu trúc
- `server/`: FastAPI (`main.py` là app, `nominatim.py` tìm địa chỉ). Server không lưu phiên chat: ngữ cảnh do trình duyệt giữ và gửi lại
- `src/`: logic chatbot và truy vấn (`bot.py`, `llm.py` gọi Gemini, `db.py` SQLite, `nearby.py`, `schedule.py` giờ lễ, `geo.py`, `aliases.py` tên gọi quen thuộc như "nhà thờ Con Gà")
- `static/`: frontend thuần HTML/CSS/JS, không có bước build
- `scripts/`: scraper (`scrape_*.py`), gộp dữ liệu (`merge_complete.py`), tạo DB (`build_db.py`)
- `tests/`: pytest, mỗi module một file `test_*.py`
- `archive/`: code cũ, không sửa, không cần đọc

## Dữ liệu
- Nguồn chính cho web: `data/processed/catholic_churches_complete.csv` → `scripts/build_db.py` → `data/churches.db`
- `data/raw/` chứa HTML/geojson đã tải về, rất lớn. Không đọc cả file, chỉ dùng `head`/`grep` khi thật cần.
- `data/interim/`: CSV trung gian do scraper tạo ra

## Lệnh (chạy từ thư mục gốc)
- Python: `chatbot/.venv/Scripts/python.exe`
- Chạy web: `scripts/run.ps1` → http://localhost:8000 (hoặc preview "catholic-near-me" trong `.claude/launch.json`)
- Test: `chatbot/.venv/Scripts/python.exe -m pytest` (một file: thêm `tests/test_x.py`)
- Tạo lại DB: `chatbot/.venv/Scripts/python.exe scripts/build_db.py`

## Quy ước
- Comment, commit message, giao diện, trả lời người dùng: tiếng Việt
- Cần biến môi trường `GEMINI_API_KEY`, không đưa key vào code
