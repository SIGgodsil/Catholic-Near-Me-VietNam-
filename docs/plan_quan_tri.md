# Kế hoạch: đề nghị cập nhật thông tin nhà thờ và trang duyệt của admin

Ngày lập: 2026-11-30. Trạng thái: **chưa làm**. File này viết để giao cho một phiên Claude Code khác thực hiện.
Đọc `CLAUDE.md` trước. Giao diện, comment, commit message: tiếng Việt.

## Mục tiêu

- Bất kỳ ai (cha xứ, thư ký giáo xứ, giáo dân) cũng gửi được **đề nghị cập nhật** giờ lễ và thông tin nhà thờ,
  **không cần tài khoản, không đăng nhập**.
- Người gửi phải **xác nhận email** (bấm link trong thư) thì đề nghị mới vào hàng chờ.
- **Chỉ admin (chủ dự án, một người)** xem, duyệt hoặc từ chối. Duyệt xong, web và chatbot dùng dữ liệu mới ngay.
- Dữ liệu đã duyệt **không bao giờ mất** khi cào lại và chạy lại `scripts/build_db.py`.

## Liên quan tới hai plan khác

| Plan | Quan hệ |
|---|---|
| `docs/plan_revamp_ui.md` | **Phải làm trước, ít nhất Bước 1** (slug, cột mới `patron, founded, deanery, mass_note, history`, API `GET /api/churches/{slug}`). Trang chi tiết đã có sẵn nút dẫn tới `/de-nghi-cap-nhat?church=<slug>&muc=...` và trang chờ ở đường dẫn đó (Bước 7). Plan này thay trang chờ bằng form thật |
| `docs/plan_anh_nha_tho.md` | Độc lập. Plan này **không nhận ảnh**. Bổ sung ảnh vẫn qua `data/processed/church_photos_manual.csv` |

Ba plan cùng sửa `scripts/build_db.py`. Thứ tự trong lần build (mục 3) là bản chuẩn chung.

**Kiểm tra trước khi làm:** bảng `churches` trong `data/churches.db` đã có cột `slug`, `history`, `mass_note` và API
chi tiết đã chạy. Nếu chưa → dừng, báo người dùng là cần làm plan revamp UI Bước 1 trước.

## Các quyết định đã chốt với người dùng

| Vấn đề | Quyết định |
|---|---|
| Đăng nhập | **Người dùng thường không đăng nhập.** Không có tài khoản, mật khẩu, link mời, phân quyền theo giáo xứ |
| Xác minh người gửi | **Chỉ mức 1: xác nhận email** (dự án còn nhỏ). Chưa xác minh qua email/điện thoại chính thức của giáo xứ, chưa có mã giáo xứ |
| Người duyệt | Một admin duy nhất, bảo vệ bằng mật khẩu trong biến môi trường |
| Nơi lưu | DB riêng `data/admin.db` (nguồn gốc), đồng thời áp vào `data/churches.db` để web/chatbot đọc như cũ |
| Ảnh | Không nhận ảnh trong form |
| Nhãn hiển thị | Không ghi "Cập nhật bởi giáo xứ" (chưa xác minh được). Ghi "Cập nhật ngày …, theo đề nghị của người dùng, đã được kiểm duyệt" |

## Hiện trạng liên quan (đã khảo sát)

- `scripts/build_db.py` tạo DB mới ở file `.tmp` rồi `tmp.replace(db_path)` (dòng ~64–109): mọi thứ chỉ nằm trong
  `churches.db` sẽ mất sau mỗi lần build.
- `src/db.py`: `_churches()` và `all_masses()` có `@lru_cache`; đã có sẵn hàm `reload()` (dòng ~90) xoá cả hai
  cache. **Sau khi duyệt phải gọi `reload()`**, nếu không web và chatbot vẫn hiện dữ liệu cũ.
- `src/config.py`: `DB_PATH` đọc từ biến môi trường `CHURCH_DB`. `tests/conftest.py` đặt `CHURCH_DB` sang file tạm
  rồi build. Làm tương tự cho `admin.db` (biến `ADMIN_DB`).
- `churches.id` là số tự tăng, đổi sau mỗi lần build; slug cũng có thể đổi. **Mọi bảng trong `admin.db` khoá bằng
  `church_id` (chuỗi, ổn định).**
- `requirements.txt` ở thư mục gốc.

---

## Luồng

```
Trang chi tiết nhà thờ ── "Đề nghị cập nhật" ──► /de-nghi-cap-nhat?church=<slug>&muc=gio-le
        │
        ▼
Form (điền sẵn dữ liệu hiện tại) ── gửi ──► requests: cho_xac_nhan ── thư có link ──► người gửi
                                                                                         │
                                           requests: cho_duyet ◄── /xac-nhan/<token> ────┘
                                                   │
                                   /quan-tri (admin) ── Duyệt ──► church_updates (admin.db)
                                                   │                    │
                                                   │                    └─► áp vào churches.db + reload()
                                                   └── Từ chối (kèm lý do) ──► thư báo người gửi
```

Trạng thái `requests.status`: `cho_xac_nhan` → `cho_duyet` → `da_duyet` | `tu_choi`. Đề nghị `cho_xac_nhan` quá
7 ngày thì xoá (dọn lúc server khởi động hoặc mỗi lần có đề nghị mới).

## Các bước thực hiện

### Bước 0. Kiểm tra đầu vào (không sửa gì)

- Kiểm tra điều kiện ở mục "Liên quan" (cột, API chi tiết).
- Chạy `chatbot/.venv/Scripts/python.exe -m pytest` để có mốc ban đầu.

### Bước 1. `data/admin.db` và module `src/admin_db.py`

Đường dẫn: biến môi trường `ADMIN_DB`, mặc định `data/admin.db` (thêm vào `src/config.py`). Tạo bảng bằng
`CREATE TABLE IF NOT EXISTS` khi server khởi động. **Không bao giờ xoá file này trong code.**

```sql
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY,
    church_id TEXT NOT NULL,          -- mã ổn định từ file gộp, không phải churches.id
    section TEXT NOT NULL,            -- 'gio-le' | 'giai-toi' | 'luoc-su' (mục người dùng mở form)
    payload TEXT NOT NULL,            -- JSON: chỉ các trường người gửi đã đổi (xem Bước 2)
    snapshot TEXT NOT NULL,           -- JSON: giá trị hiện tại lúc gửi, để admin so sánh và phát hiện lệch
    sender_name TEXT,
    sender_role TEXT,                 -- 'linh-muc' | 'thu-ky' | 'ban-hanh-giao' | 'giao-dan' | 'khac'
    sender_email TEXT NOT NULL,
    note TEXT,                        -- lời nhắn cho admin
    status TEXT NOT NULL,             -- cho_xac_nhan | cho_duyet | da_duyet | tu_choi
    reject_reason TEXT,
    ip_hash TEXT,                     -- sha256(ip + ADMIN_SECRET_KEY), chỉ để giới hạn tần suất
    created_at TEXT NOT NULL,
    confirmed_at TEXT,
    decided_at TEXT
);

CREATE TABLE IF NOT EXISTS email_tokens (
    token_hash TEXT PRIMARY KEY,      -- sha256 của token, không lưu token gốc
    request_id INTEGER NOT NULL REFERENCES requests(id),
    expires_at TEXT NOT NULL,         -- 24 giờ
    used_at TEXT
);

CREATE TABLE IF NOT EXISTS church_updates (
    church_id TEXT PRIMARY KEY,       -- mỗi nhà thờ một dòng hiện hành
    fields TEXT NOT NULL,             -- JSON: các trường đã duyệt (gộp dần qua nhiều đề nghị)
    request_id INTEGER NOT NULL REFERENCES requests(id),  -- đề nghị gần nhất
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    action TEXT NOT NULL,             -- 'gui' | 'xac_nhan' | 'duyet' | 'tu_choi' | 'hoan_tac' | 'dang_nhap_admin'
    request_id INTEGER,
    church_id TEXT,
    detail TEXT
);
```

- `church_updates.fields` gộp dần: duyệt đề nghị mới chỉ đè các khoá có trong `payload`, khoá cũ giữ nguyên.
  Trước khi gộp, ghi bản `fields` cũ vào `audit_log.detail` để **hoàn tác** được.
- Thời gian lưu ISO 8601 giờ Việt Nam (dùng cách `src/` đang xử lý múi giờ, `tzdata` đã có).

### Bước 2. Trường trong form và kiểm tra dữ liệu

`payload` chỉ chứa các khoá dưới đây (Pydantic model, khoá lạ → 422):

| Khoá | Kiểu | Áp vào `churches.db` | Ràng buộc |
|---|---|---|---|
| `masses` | `{"0": ["5:00","17:30"], ..., "6": [...]}` (0 = Thứ Hai … 6 = Chúa Nhật, như bảng `masses`) | **Thay toàn bộ** lịch của nhà thờ trong `masses` | giờ `H:MM`, 0–23 giờ, phút 0–59, không trùng trong một ngày, tối đa 15 giờ/ngày; mảng rỗng = ngày đó không có lễ |
| `mass_note` | chuỗi | `churches.mass_note` | ≤ 500 ký tự |
| `confession` | chuỗi tự do | `churches.confession` (cột mới) | ≤ 300 ký tự |
| `adoration` | chuỗi tự do | `churches.adoration` (cột mới) | ≤ 300 ký tự |
| `phone`, `email`, `website` | chuỗi | cột cùng tên | email/URL hợp lệ, website chỉ `http(s)://` |
| `patron`, `founded` | chuỗi | cột cùng tên | ≤ 100 ký tự |
| `history` | chuỗi nhiều dòng | `churches.history` | ≤ 5.000 ký tự, chỉ văn bản thuần |

- Giờ lễ thay **cả lịch**, không trộn từng ngày, để không lẫn giờ cũ với giờ mới.
- Giờ giải tội và chầu là **chữ tự do** ở giai đoạn này (ví dụ "Thứ Bảy 16:00–17:00; trước mỗi thánh lễ"). Trang
  chi tiết của plan revamp (mục 4.4) đã đọc `confession`/`adoration` nếu có. Thêm hai trường này vào
  `GET /api/churches/{slug}`.
- Mọi chữ người dùng nhập **phải escape khi hiển thị** (lược sử hiện công khai). Hiển thị bằng `textContent`, xuống
  dòng bằng CSS `white-space: pre-line`, không dùng `innerHTML`.
- Đề nghị không đổi gì so với `snapshot` → báo "Bạn chưa thay đổi thông tin nào", không lưu.

### Bước 3. `scripts/build_db.py`: thêm cột và áp lại dữ liệu đã duyệt

- Thêm cột `confession TEXT, adoration TEXT` vào bảng `churches` (cạnh các cột plan revamp đã thêm).
- **Thứ tự chuẩn trong một lần build** (chung cho ba plan):
  `churches` (có slug và các cột mới) → `masses` → `church_photos` → **áp `church_updates` từ `admin.db`** (cuối
  cùng, ngay trước `tmp.replace(db_path)`).
- Hàm áp dùng chung với server: `apply_update(con, church_id, fields)` đặt trong `src/admin_db.py`, nhận một kết nối
  SQLite tới `churches.db`, tra `church_id` → `churches.id`, cập nhật cột và thay `masses`. Build và server gọi
  cùng một hàm để không lệch nhau.
- `admin.db` không tồn tại → bỏ qua bước này, build vẫn chạy.
- `church_id` trong `church_updates` không còn trong file gộp → bỏ qua và in cảnh báo (không xoá dòng trong
  `admin.db`).
- **Báo lệch:** với mỗi nhà thờ có `church_updates`, so dữ liệu vừa cào với giá trị đã duyệt. Khác nhau → in
  danh sách và ghi `data/interim/admin_conflicts.csv` (`church_id, truong, gia_tri_cao, gia_tri_da_duyet,
  ngay_duyet`). Bản đã duyệt **vẫn thắng**; file này để admin biết giáo xứ có thể lại đổi giờ.
- In tổng kết: "Áp 12 cập nhật đã duyệt, 1 nhà thờ không còn trong dữ liệu, 3 nhà thờ lệch với dữ liệu cào".

### Bước 4. Gửi email `src/mailer.py`

- `smtplib` + `email.message` (thư viện chuẩn). Cấu hình qua biến môi trường: `SMTP_HOST`, `SMTP_PORT`,
  `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM`, `SITE_URL` (để tạo link tuyệt đối). Gợi ý cho người dùng: Gmail App
  Password hoặc Brevo (gói miễn phí).
- **Thiếu cấu hình SMTP** (máy dev): không gửi, in link xác nhận ra log server, để vẫn thử được toàn bộ luồng.
- Thư tiếng Việt, văn bản thuần:
  - Xác nhận: "Bạn vừa đề nghị cập nhật thông tin nhà thờ <tên>. Bấm link sau trong 24 giờ để gửi đề nghị tới
    người kiểm duyệt: <link>. Nếu không phải bạn, hãy bỏ qua thư này."
  - Đã duyệt: "Đề nghị cập nhật nhà thờ <tên> đã được duyệt và hiển thị trên trang: <link trang chi tiết>. Cảm ơn
    bạn."
  - Từ chối: kèm lý do admin nhập.
- Gửi thư trong `BackgroundTasks` của FastAPI để request trả về nhanh. Lỗi gửi thư → ghi log, không làm hỏng request.

### Bước 5. API công khai (`server/requests_api.py`, include vào `server/main.py`)

Đặt router **trước** `app.mount("/")`.

- `GET /de-nghi-cap-nhat` → `static/request.html` (thay trang chờ của plan revamp Bước 7).
- `POST /api/de-nghi`: body `{church_id, section, payload, sender_name, sender_role, sender_email, note, website_hp}`.
  - `website_hp` là ô ẩn bẫy bot: có giá trị → trả 200 giả, không lưu.
  - Server tự lấy `snapshot` từ `churches.db` (không tin snapshot từ client).
  - Giới hạn: tối đa **5 đề nghị/giờ** theo `ip_hash` và **3 đề nghị/giờ** theo email; vượt → 429 "Bạn gửi hơi
    nhiều, vui lòng thử lại sau." Đếm bằng truy vấn bảng `requests`, không cần thêm thư viện.
  - Trả 202 + "Đã gửi. Vui lòng mở email và bấm link xác nhận trong 24 giờ."
- `GET /xac-nhan/{token}`: token hợp lệ, chưa dùng, chưa hết hạn → `cho_duyet`, trả trang HTML ngắn "Đã xác nhận.
  Đề nghị của bạn đang chờ kiểm duyệt." Sai/hết hạn/đã dùng → trang báo lỗi tương ứng (không lộ đề nghị có tồn tại
  hay không). Token: `secrets.token_urlsafe(32)`, lưu sha256.

### Bước 6. Admin (`server/admin_api.py`)

- Biến môi trường: `ADMIN_PASSWORD` (bắt buộc để bật trang quản trị; thiếu → `/quan-tri` trả 503 "Chưa cấu hình
  trang quản trị") và `ADMIN_SECRET_KEY` (ký cookie, băm IP).
- `GET /quan-tri` → `static/admin.html`. `POST /api/quan-tri/dang-nhap`: so mật khẩu bằng `hmac.compare_digest`;
  sai quá 5 lần/15 phút theo IP → khoá 15 phút. Đúng → cookie phiên ký bằng `itsdangerous`
  (`HttpOnly`, `SameSite=Strict`, `Secure` khi chạy https, hết hạn 12 giờ). `POST /api/quan-tri/dang-xuat`.
- Dependency `require_admin` cho mọi API dưới `/api/quan-tri/`. Các API ghi (POST) kiểm tra thêm header
  `X-CSRF-Token` khớp với giá trị lưu trong cookie phiên.
- API:
  - `GET /api/quan-tri/de-nghi?status=cho_duyet` → danh sách (tên nhà thờ, giáo phận, mục, người gửi, thời gian).
  - `GET /api/quan-tri/de-nghi/{id}` → chi tiết: `snapshot`, `payload`, **giá trị hiện tại** trong `churches.db`,
    cờ `stale` nếu hiện tại khác `snapshot` (có đề nghị khác đã được duyệt sau khi người này gửi).
  - `POST /api/quan-tri/de-nghi/{id}/duyet` (cho phép admin sửa `payload` trước khi duyệt, kiểm tra lại bằng cùng
    model Bước 2) → trong một lần: cập nhật `church_updates` (admin.db) → `apply_update` vào `churches.db` →
    `src.db.reload()` → ghi `audit_log` → gửi thư báo.
    Nếu ghi `churches.db` lỗi thì không đổi trạng thái đề nghị và báo lỗi cho admin.
  - `POST /api/quan-tri/de-nghi/{id}/tu-choi` (bắt buộc lý do).
  - `POST /api/quan-tri/cap-nhat/{church_id}/hoan-tac` → khôi phục `fields` trước đó từ `audit_log`. Nếu không còn
    bản trước (cập nhật đầu tiên) thì xoá dòng `church_updates` và báo admin "Dữ liệu gốc sẽ trở lại sau lần chạy
    build_db tiếp theo".
- Ghi rõ trong code và README: **muốn chạy lại `build_db.py` thì tắt server trước** (trên Windows, thay file DB khi
  server đang mở kết nối có thể lỗi; dữ liệu đã duyệt vẫn an toàn trong `admin.db` và được áp lại).

### Bước 7. Giao diện

Dùng token và component của plan revamp (`style.css`, nút pill, `--r-md`…). CSS riêng: `static/css/forms.css`.

**`static/request.html` + `static/js/request.js`** (form công khai):
- Đọc `?church=<slug>&muc=...`, gọi `GET /api/churches/{slug}` để lấy tên và dữ liệu hiện tại, điền sẵn form.
  Không có `church` hoặc slug sai → "Không tìm thấy nhà thờ này" + link về bản đồ.
- Đầu trang: "Đề nghị cập nhật thông tin – <Tên nhà thờ>", câu giải thích: "Thông tin bạn gửi sẽ được kiểm duyệt
  trước khi hiển thị. Chúng tôi chỉ dùng email để xác nhận và báo kết quả."
- Mục mở sẵn theo `muc` (`gio-le` → Giờ Thánh lễ, `giai-toi` → Giờ giải tội & chầu, `luoc-su` → Lược sử & thông
  tin); các mục khác thu gọn (`<details>`), vẫn sửa được.
- **Lưới giờ lễ**: 7 hàng (Thứ Hai … Chúa Nhật), mỗi hàng là các ô giờ (`<input type="time">`) + nút "Thêm giờ",
  nút xoá từng giờ. Nút **"Chép lịch Thứ Hai sang Thứ Ba – Thứ Bảy"**. Ô đã thay đổi so với dữ liệu hiện tại có
  viền `--accent`.
- Phần người gửi: Họ tên (không bắt buộc), Vai trò (select), Email (bắt buộc), Lời nhắn (không bắt buộc).
- Gửi thành công → thay form bằng thông báo xác nhận email. Lỗi kiểm tra → hiện ngay dưới ô sai, focus vào ô đầu
  tiên bị lỗi.
- Dùng được bằng bàn phím, mọi ô có `<label>`, mobile 375px không tràn ngang.

**`static/admin.html` + `static/js/admin.js`** (chỉ admin):
- Chưa đăng nhập → ô mật khẩu.
- Danh sách đề nghị theo tab: Chờ duyệt (n) | Đã duyệt | Từ chối.
- Chi tiết: **bảng so sánh** Trường | Hiện tại | Đề nghị, ô khác nhau tô `--accent-faint`; giờ lễ so theo từng
  ngày. Cảnh báo vàng nếu `stale`. Thông tin người gửi, lời nhắn, link mở trang nhà thờ.
- Nút "Duyệt", "Sửa rồi duyệt" (mở form như trang công khai, điền `payload`), "Từ chối" (bắt nhập lý do).
- Mục "Đã duyệt" có nút "Hoàn tác" cho mỗi nhà thờ.

**Trang chi tiết nhà thờ** (`static/js/church.js` của plan revamp):
- API chi tiết trả thêm `updated_at` (từ `church_updates`, nếu có). Hiện dưới bảng giờ lễ: **"Cập nhật ngày
  30/11/2026, theo đề nghị của người dùng, đã được kiểm duyệt."** Không có thì không hiện dòng này.
- Câu lưu ý lịch phụng vụ giữ nguyên.

### Bước 8. Test (pytest, mỗi module một file, không gọi mạng, không gửi thư thật)

- `tests/conftest.py`: đặt `ADMIN_DB` sang file tạm (giống `CHURCH_DB`), `ADMIN_PASSWORD`, `ADMIN_SECRET_KEY` giả;
  mailer thay bằng hàm ghi thư vào danh sách trong bộ nhớ.
- `tests/test_admin_db.py`: tạo bảng; gộp `fields` qua nhiều lần duyệt; hoàn tác; `apply_update` thay đúng lịch
  `masses`, không đụng nhà thờ khác.
- `tests/test_requests_api.py`: gửi hợp lệ → `cho_xac_nhan` + có thư; payload sai giờ/khoá lạ → 422; không đổi gì →
  từ chối; bẫy bot; giới hạn tần suất → 429; token đúng → `cho_duyet`; token hết hạn / dùng lại / sai → trang lỗi;
  đề nghị `cho_xac_nhan` không hiện trong hàng chờ admin.
- `tests/test_admin_api.py`: không cookie → 401; sai mật khẩu nhiều lần → khoá; thiếu CSRF → 403; duyệt → API
  nearby và API chi tiết trả **dữ liệu mới ngay** (kiểm tra `reload()` được gọi); chatbot trả giờ mới
  (`/api/chat` hoặc hàm `src/db.py`); từ chối bắt lý do; cờ `stale`.
- `tests/test_build_db.py` (hoặc mở rộng test có sẵn): build lại sau khi duyệt → dữ liệu đã duyệt vẫn còn; không
  có `admin.db` → build vẫn chạy; `church_id` không còn → cảnh báo; file `admin_conflicts.csv` đúng.

### Bước 9. Kiểm tra bằng trình duyệt

Preview "catholic-near-me", không cấu hình SMTP (link xác nhận lấy từ log server):
- Trang chi tiết → "Đề nghị cập nhật" → form điền sẵn đúng → sửa giờ Chúa Nhật → gửi → mở link từ log → vào
  `/quan-tri` → đăng nhập → thấy bảng so sánh → Duyệt → trang chi tiết và popup bản đồ hiện giờ mới, có dòng
  "Cập nhật ngày …" → hỏi chatbot giờ lễ nhà thờ đó → trả lời giờ mới.
- Tắt server, chạy `build_db.py`, bật lại → giờ đã duyệt vẫn còn.
- Hoàn tác → giờ cũ trở lại.
- Mobile 375×812, bàn phím, console không lỗi. Chụp màn hình form, trang admin, trang chi tiết sau khi duyệt.

## Thư viện và biến môi trường

- Thêm vào `requirements.txt`: `itsdangerous` (ký cookie admin). Pydantic có sẵn trong FastAPI. Email, SQLite,
  `secrets`, `hmac`, `hashlib` dùng thư viện chuẩn.
- Biến môi trường mới (ghi vào README, **không đưa giá trị vào code hay git**): `ADMIN_PASSWORD`,
  `ADMIN_SECRET_KEY`, `ADMIN_DB` (tuỳ chọn), `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM`,
  `SITE_URL`.
- `.gitignore` đã có `data/*.db` nên `data/admin.db` (chứa email người gửi) không bị commit. Kiểm tra lại, đừng
  đặt file này ở chỗ khác.

## Sao lưu

`admin.db` là dữ liệu duy nhất không tạo lại được bằng cách cào. Thêm `scripts/export_updates.py` xuất
`church_updates` ra `data/processed/church_updates.csv` (**chỉ** `church_id, fields, updated_at`, **không có email**
người gửi) để commit vào git. `build_db.py` dùng file CSV này khi không có `admin.db` (ví dụ trên máy mới). Ghi vào
README: chép `data/admin.db` định kỳ nếu muốn giữ cả lịch sử đề nghị.

## Thứ tự làm và commit gợi ý

Mỗi bước một commit tiếng Việt, web vẫn chạy được giữa chừng:
1. Bước 1 + 3 (admin.db, apply, build) → 2. Bước 2 + 5 (API công khai) + 4 (mailer) → 3. Bước 6 (admin API) →
4. Bước 7 (giao diện) → 5. Bước 8 + 9 (test, kiểm tra), sao lưu.
Làm trên nhánh mới (không làm trên `main`), không push khi chưa được người dùng cho phép.

## Ngoài phạm vi lần này

- Xác minh mạnh hơn: gửi mã tới email/điện thoại chính thức của giáo xứ, mã giáo xứ cấp cho người phụ trách, nhãn
  "Đã xác minh giáo xứ". Thiết kế bảng đã để chỗ: sau này thêm cột `verify_level` vào `requests`.
- Nhiều admin, admin theo giáo phận.
- Người gửi tải ảnh lên.
- Lịch theo mùa (áp dụng từ ngày … đến ngày …) và bảng giờ giải tội/chầu có cấu trúc.
- Captcha (chỉ thêm Cloudflare Turnstile nếu bẫy bot + giới hạn tần suất không đủ).

## Những điểm người thực hiện cần hỏi lại người dùng nếu gặp

- Plan revamp UI Bước 1 chưa làm (thiếu slug, cột mới, API chi tiết).
- Web sẽ chạy ở đâu (máy nhà hay máy chủ) và dùng dịch vụ SMTP nào; có `SITE_URL` công khai chưa.
- Chatbot không trả giờ mới sau khi duyệt dù đã gọi `reload()` (có thể còn cache ở chỗ khác).
