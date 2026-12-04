# Catholic Near Me — tìm nhà thờ gần bạn & hỏi đáp giờ lễ

Trang web chạy trên máy này: bản đồ OpenStreetMap hiển thị các nhà thờ trong bán kính 3 km quanh vị trí của bạn,
đánh dấu nơi có lễ trong 2 giờ tới, kèm chatbot tiếng Việt (Gemini API, gói miễn phí) trả lời từ dataset.

Dữ liệu: `data/processed/catholic_churches_complete.csv`, gồm 207 nhà thờ và 3.158 giờ lễ thuộc Tổng Giáo phận
Sài Gòn. Ngoài TP.HCM sẽ không có kết quả. 80 nhà thờ có tọa độ từ OpenStreetMap; 127 nhà thờ còn lại thu thập từ
tgpsaigon.net, tọa độ lấy trên Google Maps bằng `scripts/gpm/gmaps_coords.mjs` rồi gộp bằng `scripts/merge_complete.py`.

## Cài đặt (một lần)

Cần Python 3.13 và một Gemini API key miễn phí, lấy tại https://aistudio.google.com/apikey (không cần thẻ).
Không liên kết tài khoản thanh toán với project của key, nếu không mọi lượt gọi sẽ bị tính tiền.

Đặt key một lần cho tài khoản Windows (mở lại PowerShell sau khi chạy):

```powershell
setx GEMINI_API_KEY "key-của-bạn"
```

Không đưa key vào code hay Git. Khi deploy (Vercel, Render...), đặt `GEMINI_API_KEY` trong phần Environment Variables.

```powershell
cd "C:\Users\ADMIN\OneDrive\Desktop\Personel Project\CatholicNearMe project\chatbot"
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe scripts\build_db.py
```

`requirements.txt` có `tzdata` vì Windows không có sẵn múi giờ `Asia/Ho_Chi_Minh` cho Python.

## Chạy

```powershell
cd "C:\Users\ADMIN\OneDrive\Desktop\Personel Project\CatholicNearMe project\chatbot"
.\run.ps1
```

Nếu PowerShell báo không được chạy script (ExecutionPolicy), dùng `powershell -ExecutionPolicy Bypass -File .\run.ps1`
hoặc chạy trực tiếp:

```powershell
.venv\Scripts\python.exe -m uvicorn server.main:app --host 127.0.0.1 --port 8000
```

Mở **http://localhost:8000**. Muốn dừng thì bấm Ctrl+C. Sau khi sửa code Python thì phải chạy lại server; file trong `static/` chỉ cần tải lại trang.
Không nên dùng `--reload`, vì trên Windows chế độ này đôi khi bị treo khi nạp lại.

- **Chỉ chạy trên máy này.** Server nghe ở `127.0.0.1`, máy khác trong mạng không truy cập được.
  Trình duyệt coi `http://localhost` là ngữ cảnh an toàn nên định vị vẫn chạy mà không cần HTTPS.
- **Chỉ backend gọi Gemini.** Key nằm ở server, trình duyệt không thấy key.
- Cần Internet cho tile bản đồ OSM, thư viện Leaflet (unpkg), font Google và chức năng tìm địa chỉ (Nominatim).
  Chatbot cần Internet để gọi Gemini; dữ liệu nhà thờ nằm trong SQLite trên server.

## Chức năng

| Chức năng | Cách hoạt động |
|---|---|
| Định vị | Chỉ xin quyền khi bấm “Tìm nhà thờ gần tôi”. Nếu bị từ chối, gặp lỗi hoặc sai số trên 500 m thì gợi ý nhập địa chỉ |
| Tìm địa chỉ | Nominatim gọi qua backend: User-Agent riêng, tối đa 1 request/giây, cache 7 ngày, `countrycodes=vn`, ưu tiên vùng TP.HCM. Chỉ tìm khi bấm “Tìm”, không gợi ý theo từng phím gõ (Nominatim cấm điều này) |
| Bán kính 3 km | Tính bằng Haversine ở backend, vẽ vòng tròn trên bản đồ. Không có nhà thờ nào trong bán kính thì báo rõ |
| Popup | Tên, giáo xứ, địa chỉ, khoảng cách, giờ lễ gộp theo ngày, liên hệ, link nguồn, chỉ đường (OSM). Trường trống bị ẩn |
| Lễ sắp diễn ra | Ghim đỏ khi có lễ bắt đầu trong [bây giờ, bây giờ + 120 phút] theo giờ Asia/Ho_Chi_Minh, tính cả trường hợp qua nửa đêm. Trang tự làm mới mỗi phút |
| Chatbot | Nút góc phải dưới. Đã định vị thì câu hỏi “gần tôi” tìm trong 3 km quanh vị trí đó. Bấm tên nhà thờ trong câu trả lời để mở trang chi tiết; quay lại trang chủ thì bản đồ ghim tới nhà thờ đó. Khi không gọi được Gemini hoặc hết hạn mức miễn phí (lỗi 429) sẽ hiện thông báo lỗi thân thiện |

**Thử giao diện ở giờ khác:** mở `http://localhost:8000/?at=2026-10-25T16:30` để giả lập thời điểm (giờ VN) khi tính lễ sắp diễn ra.

## API

| Endpoint | Mô tả |
|---|---|
| `GET /api/health` | Số nhà thờ, model, `llm`: `ok` nếu đã đặt `GEMINI_API_KEY`, `no_key` nếu chưa (không gọi Gemini để khỏi tốn hạn mức) |
| `GET /api/churches/nearby?lat=&lon=&radius_km=3[&at=]` | Nhà thờ trong bán kính (tối đa 20 km), gần nhất trước, kèm `next_mass` nếu có lễ trong 2 giờ tới |
| `GET /api/geocode?q=` | Tìm tọa độ từ địa chỉ (Nominatim) |
| `GET /api/de-nghi/hien-tai?church=<slug>` | Dữ liệu hiện tại để điền sẵn form đề nghị cập nhật |
| `POST /api/de-nghi` | Gửi đề nghị cập nhật (không cần tài khoản), vào thẳng hàng chờ duyệt. Tối đa 5 đề nghị/giờ mỗi IP |
| `/api/quan-tri/...` | API trang quản trị, cần đăng nhập (xem mục "Đề nghị cập nhật và trang quản trị") |
| `POST /api/chat` | `{message, context?, lat?, lon?, radius_km?}` → `{reply, status, context, table, churches}`. `context` là ngữ cảnh server trả ở câu trước, trình duyệt gửi lại nguyên văn; bỏ đi là bắt đầu hội thoại mới |

Tài liệu tự sinh xem tại http://localhost:8000/docs.

## Biến môi trường (tùy chọn)

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `GEMINI_API_KEY` | trống (bắt buộc) | Key Gemini API |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Model dùng cho chatbot. Flash-Lite có hạn mức miễn phí cao hơn Flash/Pro |
| `GEMINI_TIMEOUT` | `30` | Giây chờ tối đa mỗi lần gọi |
| `CHAT_NATURAL` | `1` | `0` để tắt câu trả lời tự nhiên do Gemini viết (đỡ 1 lần gọi Gemini mỗi câu hỏi) |
| `CHURCH_CSV` / `CHURCH_DB` | xem `src/config.py` | Dataset nguồn / file SQLite |
| `NOMINATIM_CONTACT` | trống | Email liên hệ gắn vào User-Agent (Nominatim khuyến khích) |
| `NOMINATIM_VIEWBOX` | vùng TP.HCM | Vùng ưu tiên khi tìm địa chỉ |
| `ADMIN_PASSWORD`, `ADMIN_SECRET_KEY` | trống | Bật trang `/quan-tri`. Thiếu một trong hai thì trang trả 503. `ADMIN_SECRET_KEY` là chuỗi ngẫu nhiên dài, dùng để ký cookie đăng nhập |
| `ADMIN_DB` | `data/admin.db` | Nơi lưu đề nghị và dữ liệu đã duyệt khi chạy trên máy |
| `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN` | trống | Có cả hai thì lưu đề nghị ở Turso thay cho `ADMIN_DB`. Bắt buộc khi deploy lên Vercel (xem dưới) |
| `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM`, `SITE_URL` | trống | Gửi thư báo kết quả duyệt cho người gửi có để lại email (ví dụ Gmail App Password hoặc Brevo). Thiếu `SMTP_HOST` thì nội dung thư chỉ ghi ra log server |

Không đưa giá trị các biến này vào code hay Git.

## Đề nghị cập nhật và trang quản trị

- Trên trang nhà thờ, nút "Đề nghị cập nhật" mở form `/de-nghi-cap-nhat?church=<slug>` đã điền sẵn dữ liệu hiện tại.
  Người gửi chỉ sửa chỗ sai rồi bấm Gửi: không tài khoản, không xác nhận email, không ô nào bắt buộc.
- Admin mở `/quan-tri` (đăng nhập bằng `ADMIN_PASSWORD`, dùng được trên điện thoại) để Duyệt, Sửa rồi duyệt, Từ chối
  hoặc Hoàn tác. Duyệt xong, trang nhà thờ, bản đồ và chatbot dùng dữ liệu mới ngay.
- Nơi lưu đề nghị là nguồn gốc của dữ liệu đã duyệt: `data/admin.db` khi chạy trên máy (Git bỏ qua file này vì
  có email người gửi), Turso khi có biến `TURSO_*`. Mỗi lần chạy
  `build_db.py`, dữ liệu đã duyệt được áp lại lên dữ liệu cào; chỗ nào khác dữ liệu cào được ghi vào
  `data/interim/admin_conflicts.csv` để biết giáo xứ có thể đã đổi giờ.
- **Tắt server trước khi chạy `build_db.py`** (Windows không thay được file DB đang mở).
- Sao lưu: `.venv\Scripts\python.exe scripts\export_updates.py` xuất dữ liệu đã duyệt (không có thông tin người
  gửi) ra `data/processed/church_updates.csv` để commit; `build_db.py` dùng file này khi máy chưa có `admin.db`.
  Muốn giữ cả lịch sử đề nghị thì chép `data/admin.db` định kỳ.

### Chạy trên Vercel: lưu đề nghị ở Turso

Ổ đĩa trên Vercel chỉ đọc và mất sau mỗi lần deploy, nên đề nghị phải lưu ở cơ sở dữ liệu online. Dự án dùng
[Turso](https://turso.tech) (SQLite online, gói miễn phí đủ dùng), gọi qua HTTP nên không cần cài thêm thư viện.

1. Tạo tài khoản Turso, tạo một database (chọn vùng gần Việt Nam, ví dụ Singapore hoặc Tokyo).
2. Lấy URL database (dạng `libsql://ten-db-ten-ban.turso.io`) và tạo một token (Create Token, quyền đọc ghi).
3. Trên Vercel, Settings → Environment Variables, thêm `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, `ADMIN_PASSWORD`,
   `ADMIN_SECRET_KEY` (chuỗi ngẫu nhiên dài) rồi Redeploy. Bảng trong Turso tự tạo ở lần dùng đầu.
4. Kiểm tra: mở `/api/health`, mục `de_nghi` phải là `turso`. Là `chua_cau_hinh` nghĩa là Vercel chưa có hai
   biến `TURSO_*` (hoặc chưa Redeploy sau khi thêm): form đề nghị và trang quản trị sẽ báo thử lại sau.

Cách hoạt động: lúc build, `build_db.py` đọc dữ liệu đã duyệt từ Turso và ghi vào `churches.db` mốc sự kiện cuối
(`meta.last_event_id`). Mỗi lần duyệt/hoàn tác là một sự kiện trong Turso; mỗi server Vercel giữ một bản
`churches.db` trong thư mục tạm và tự áp sự kiện mới (server vừa duyệt áp ngay, server khác trong vòng 30 giây).
Turso tạm lỗi thì bản đồ và chatbot vẫn chạy, chỉ form và trang quản trị báo thử lại sau.

## Cập nhật dataset

File gốc chỉ được đọc, không bao giờ bị ghi. CSV mới cần có các cột `church_id, display_name, tgpsg_parish_name,
tgpsg_parish_address, day_of_week` (Monday…Sunday) và `mass_time` (H:MM, 24h).

Các cột tùy chọn:
- `latitude, longitude`: không có tọa độ thì nhà thờ không hiện trên bản đồ.
- `tgpsg_parish_url, parish_mass_time_url`.
- `phone, email, website`: popup tự hiện mục “Liên hệ” khi các cột này có giá trị.

```powershell
.venv\Scripts\python.exe scripts\build_db.py                          # dùng đường dẫn mặc định
.venv\Scripts\python.exe scripts\build_db.py "D:\du_lieu\churches_moi.csv"
```

Script tạo lại `data/churches.db` (ghi ra file tạm rồi thay thế), sau đó khởi động lại server. Còn hai việc cần làm tay:
1. Sửa số nhà thờ trong `SCOPE_NOTE` (`src/bot.py`). Test `test_church_count_matches_scope_note` sẽ báo nếu bạn quên.
2. Đáp án kỳ vọng trong `tests/questions.json` và `tests/conversations.json` được viết theo dataset hiện tại, nên phải cập nhật lại.

Nếu dataset mới có nhiều giáo phận, cần thêm điều kiện lọc trong `src/db.py`. Hiện tại, hỏi giáo phận khác "Sài Gòn" luôn nhận câu trả lời "không có".

## Kiểm thử

```powershell
.venv\Scripts\python.exe -m pytest              # 69 test, không gọi mạng
.venv\Scripts\python.exe tests\eval.py          # chatbot với Gemini thật (tốn hạn mức, mất khoảng 4 phút): 28 câu đơn + 13 lượt hội thoại
```

`pytest` kiểm tra:
- khoảng cách Haversine và lọc bán kính 3 km, gồm cả biên và vĩ độ cao;
- lễ trong 2 giờ tới, gồm biên 120 phút, lễ vừa bắt đầu, qua nửa đêm (Thứ Bảy → Chúa Nhật, Chúa Nhật → Thứ Hai), Chúa Nhật và đổi múi giờ;
- các API, proxy Nominatim (giả lập HTTP) và chatbot (giả lập LLM).

Test chạy trên một bản DB tạm build từ CSV, không đụng tới `data/churches.db`.

## Chatbot hoạt động thế nào

```
Câu hỏi
  → Gemini (structured output theo JSON schema, temperature 0, few-shot)  [src/extract.py, src/llm.py]
  → luật cố định kiểm tra lại: thứ/buổi/giờ lấy bằng regex; tên/địa điểm phải xuất hiện trong câu hỏi
  → "gần tôi" + có vị trí → giới hạn trong các nhà thờ cách ≤ 3 km                       [src/bot.py]
  → truy vấn SQLite có tham số + so khớp không dấu / sai nhẹ (rapidfuzz)                 [src/db.py]
  → Gemini viết 1–3 câu trả lời tự nhiên từ dữ liệu đã tra; giờ/số không có trong dữ liệu thì bỏ  [src/answer.py]
  → danh sách chi tiết: giờ lễ, địa chỉ, link lấy thẳng từ DB                            [src/answer.py]
Câu hỏi chung về đạo Công giáo (ý định giao_ly) → Gemini trả lời từ kiến thức chung, ghi rõ là
giải đáp chung; bị loại nếu có giờ cụ thể, số điện thoại, link                         [src/faith.py]
```

LLM không bao giờ viết SQL và không tự đưa ra giờ lễ. Câu hỏi nối tiếp được xử lý bằng luật ghép bộ lọc
(`src/context.py`); Gemini còn thấy 2 lượt hỏi gần nhất (câu hỏi + tên nhà thờ đã trả lời) để hiểu "nhà thờ thứ hai",
"nhà thờ lúc nãy", và tên lấy từ đó phải khớp nhà thờ đã trả lời. Server không lưu ngữ cảnh: nó trả ngữ cảnh kèm câu
trả lời, trình duyệt giữ trong `sessionStorage` và gửi lại ở câu sau (chạy được trên Vercel, nơi bộ nhớ server không giữ
giữa các lần gọi). Ngữ cảnh gửi lên được kiểm tra kiểu và kích thước, và chỉ ảnh hưởng câu trả lời của chính người gửi.

### Quy ước

| Vấn đề | Quy ước |
|---|---|
| Buổi | sáng 0:00–10:59, trưa 11:00–12:59, chiều 13:00–17:59 (lễ 17:30 tính là chiều), tối 18:00–23:59 |
| "khoảng 6h", "lúc 6h" | ±30 phút |
| "6h tối/chiều" | cộng 12 giờ |
| "ngày thường" | Thứ Hai – Thứ Bảy |
| "hôm nay", "tối nay", "ngày mai" | theo ngày của máy |
| "gần đây", "gần tôi" | Đã định vị thì tìm trong 3 km, gần nhất trước; chưa định vị thì hỏi lại |
| Tên gần đúng | rapidfuzz ratio ≥ 85 và so khớp từng âm tiết (âm tiết ≤ 3 ký tự phải đúng hẳn). Khớp gần đúng thì câu trả lời ghi rõ |
| Quận/phường dạng số | phải khớp tuyệt đối ("quận 1" không khớp "quận 11") |
| Lễ sắp diễn ra | bắt đầu trong 0–120 phút tới, tính cả biên; lễ đã bắt đầu thì không tính; "còn X phút" làm tròn xuống |
| Khoảng cách | Haversine, bán kính Trái Đất 6371,0088 km; dưới 1 km ghi theo mét, làm tròn 10 m |

### Giới hạn đã biết

- Dataset chỉ có lịch lễ theo tuần, không có lễ trọng hay lễ theo mùa, cũng chưa có điện thoại/email/website.
- Nominatim thường không nhận tên quận cũ (ví dụ "Quận 3") sau khi sáp nhập hành chính. Nên nhập tên địa danh hoặc phường mới.
- 18/80 địa chỉ ghi theo địa giới mới nên chatbot không lọc được các nhà thờ này theo quận cũ.

## Cấu trúc

```
chatbot/
  run.ps1              chạy server
  server/main.py       FastAPI: API + phục vụ static/
  server/nominatim.py  proxy Nominatim (rate limit, cache)
  server/requests_api.py, admin_api.py  đề nghị cập nhật công khai, trang quản trị /quan-tri
  static/              index.html, css/style.css, js/ (app, map, popup, chat, api, format, state)
  scripts/build_db.py  CSV → data/churches.db
  scripts/export_updates.py  sao lưu dữ liệu đã duyệt ra CSV
  src/                 logic dùng chung (chatbot, tìm kiếm, khoảng cách, lịch lễ)
    config.py, normalize.py, extract.py, context.py, db.py, answer.py, bot.py
    faith.py           câu hỏi chung về đạo Công giáo
    llm.py             gọi Gemini API (REST qua httpx)
    geo.py             Haversine, lọc bán kính
    nearby.py          dữ liệu nhà thờ cho bản đồ
    admin_db.py        đề nghị cập nhật, dữ liệu đã duyệt
    admin_store.py     nơi lưu đề nghị: data/admin.db hoặc Turso
    live_updates.py    áp lần duyệt mới vào churches.db của từng server
    mailer.py          thư báo kết quả duyệt
    schedule.py        lễ sắp diễn ra (Asia/Ho_Chi_Minh)
  tests/               pytest + eval.py (gọi Gemini thật, tốn hạn mức)
```

## Ghi chú kỹ thuật

- Leaflet 1.9.4 tải từ unpkg, có kiểm tra SRI (integrity). Kế hoạch ban đầu là lưu sẵn trong `static/vendor`, nhưng
  bản đồ vẫn cần Internet để tải tile nên tải từ CDN cũng không làm mất thêm gì.
- Màu: vàng đồng `#C9A13B` chỉ dùng để trang trí (độ tương phản 2,4:1); chữ và nút dùng đồng đậm `#7A5410`
  (6,8:1 trên nền trắng, đạt WCAG AA).
- Ghim đỏ `#B42318` dành cho nhà thờ có lễ sắp diễn ra; marker người dùng là chấm xanh.
- Giao diện Streamlit cũ (`app.py`) đã bị xóa. Các tùy chọn trong sidebar cũ nay thay bằng:
  - đổi model: dùng biến môi trường `GEMINI_MODEL`;
  - "LLM viết câu mở đầu": vẫn còn trong code (`answer(..., use_llm_intro=True)`, `tests\eval.py --llm-intro`) nhưng web không bật;
  - xem bộ lọc đã trích: có trong `debug` khi chạy `eval.py`.
