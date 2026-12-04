# Kế hoạch: đề nghị cập nhật thông tin nhà thờ và trang duyệt của admin

Ngày lập: 2026-11-30. Sửa lần cuối: 2026-12-04 (bỏ xác nhận email, form thân thiện người cao tuổi, thiết kế cho
điện thoại trước; ghi lại các điểm đã đổi khi thực hiện). Trạng thái:
**đã làm** trên nhánh `de-nghi-cap-nhat` (2026-12-04). Những chỗ làm khác bản plan ban đầu ghi ở mục "Điều chỉnh khi
thực hiện" cuối file.
Đọc `CLAUDE.md` trước. Giao diện, comment, commit message: tiếng Việt.

## Mục tiêu

- Bất kỳ ai (cha xứ, thư ký giáo xứ, giáo dân) cũng gửi được **đề nghị cập nhật** giờ lễ và thông tin nhà thờ,
  **không cần tài khoản, không đăng nhập, không cần xác nhận email**. Bấm "Gửi" là xong.
- Người gửi nhập thay đổi bằng **form có sẵn từng ô, điền sẵn dữ liệu hiện tại** (không phải gõ chữ tự do), dễ
  dùng cho **người cao tuổi** (người dùng chính của web): chữ to, nút có chữ, không ô nào bắt buộc.
- **Thiết kế cho điện thoại trước.** Hầu hết người gửi dùng điện thoại; màn hình máy tính chỉ cần hiển thị gọn
  gàng, không có chức năng riêng.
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
| Xác minh người gửi | **Không xác nhận email** (chốt 2026-12-04, để người cao tuổi gửi được dễ nhất). Đề nghị vào thẳng hàng chờ. Chống rác bằng ô bẫy bot + giới hạn tần suất; admin duyệt từng đề nghị nên rác không lên web |
| Email người gửi | **Không bắt buộc**, chỉ dùng để báo kết quả duyệt/từ chối nếu người gửi muốn |
| Cách nhập | **Form có sẵn ô**, điền sẵn dữ liệu hiện tại, người dùng chỉ sửa chỗ sai. Giờ lễ chọn bằng hai ô chọn to Giờ ▾ / Phút ▾. Không dùng ô chữ tự do làm cách nhập chính (chỉ có ô "Ghi chú thêm" không bắt buộc) |
| Thiết bị | **Điện thoại trước** (chốt 2026-12-04): thiết kế và kiểm tra ở màn hình 360–375px trước, rồi mới tới máy tính. Áp dụng cho cả form công khai và trang admin (admin cũng duyệt được trên điện thoại) |
| Người duyệt | Một admin duy nhất, bảo vệ bằng mật khẩu trong biến môi trường |
| Nơi lưu | DB riêng `data/admin.db` (nguồn gốc), đồng thời áp vào `data/churches.db` để web/chatbot đọc như cũ |
| Ảnh | Không nhận ảnh trong form |
| Nút "✓ Giờ lễ này đúng" | Chưa làm lần này (xem "Ngoài phạm vi") |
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
Form (điền sẵn dữ liệu hiện tại) ── Gửi ──► requests: cho_duyet ── "Cảm ơn bạn!" (không cần làm gì thêm)
                                                   │
                                   /quan-tri (admin) ── Duyệt ──► church_updates (admin.db)
                                                   │                    │
                                                   │                    ├─► áp vào churches.db + reload()
                                                   │                    └─► thư báo (nếu có email)
                                                   └── Từ chối (kèm lý do) ──► thư báo (nếu có email)
```

Trạng thái `requests.status`: `cho_duyet` → `da_duyet` | `tu_choi`; `da_duyet` → `hoan_tac` khi admin hoàn tác.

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
    sender_name TEXT,                 -- không bắt buộc
    sender_role TEXT,                 -- không bắt buộc: 'linh-muc' | 'thu-ky' | 'ban-hanh-giao' | 'giao-dan' | 'khac'
    sender_email TEXT,                -- không bắt buộc, chỉ để báo kết quả
    note TEXT,                        -- "Ghi chú thêm" cho admin, không bắt buộc
    status TEXT NOT NULL,             -- cho_duyet | da_duyet | tu_choi | hoan_tac
    reject_reason TEXT,
    ip_hash TEXT,                     -- sha256(ip + ADMIN_SECRET_KEY), chỉ để giới hạn tần suất
    created_at TEXT NOT NULL,
    decided_at TEXT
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
    action TEXT NOT NULL,             -- 'gui' | 'duyet' | 'tu_choi' | 'hoan_tac' | 'dang_nhap_admin'
    request_id INTEGER,
    church_id TEXT,
    detail TEXT
);
```

- `church_updates.fields` gộp dần: duyệt đề nghị mới chỉ đè các khoá có trong `payload`, khoá cũ giữ nguyên.
  Khi duyệt, `audit_log.detail` lưu `payload` đã duyệt, dòng `church_updates` cũ (`prev`) và giá trị đang hiển thị
  của các trường sắp đổi (`prev_values`) để **hoàn tác** trả về đúng như trước ngay lập tức.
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

Thông tin người gửi (ngoài `payload`): `sender_name` ≤ 100, `sender_role` thuộc danh sách trên, `sender_email`
đúng định dạng email **nếu có nhập**, `note` ≤ 1.000 ký tự. **Tất cả đều không bắt buộc.**

- Giờ lễ thay **cả lịch**, không trộn từng ngày, để không lẫn giờ cũ với giờ mới.
- Giờ giải tội và chầu là **chữ tự do** ở giai đoạn này (ví dụ "Thứ Bảy 16:00–17:00; trước mỗi thánh lễ"). Trang
  chi tiết của plan revamp (mục 4.4) đã đọc `confession`/`adoration` nếu có. Thêm hai trường này vào
  `GET /api/churches/{slug}`.
- Mọi chữ người dùng nhập **phải escape khi hiển thị** (lược sử hiện công khai). Hiển thị bằng `textContent`, xuống
  dòng bằng CSS `white-space: pre-line`, không dùng `innerHTML`.
- Đề nghị không đổi gì so với `snapshot` **và** không có `note` → báo "Bạn chưa thay đổi thông tin nào", không
  lưu. (Chỉ có `note` mà không đổi ô nào thì vẫn nhận, để người gửi báo được điều form không có chỗ nhập.)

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
  ngay_duyet`); giờ lễ so từng ngày, `truong` là `masses.6` (Chúa Nhật), `masses.0` (Thứ Hai)… Bản đã duyệt **vẫn thắng**; file này để admin biết giáo xứ có thể lại đổi giờ.
- In tổng kết: "Áp 12 cập nhật đã duyệt, 1 nhà thờ không còn trong dữ liệu, 3 nhà thờ lệch với dữ liệu cào".

### Bước 4. Gửi email `src/mailer.py`

- `smtplib` + `email.message` (thư viện chuẩn), STARTTLS. Cấu hình qua biến môi trường: `SMTP_HOST`, `SMTP_PORT`,
  `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM`, `SITE_URL` (để tạo link tuyệt đối). Gợi ý cho người dùng: Gmail App
  Password hoặc Brevo (gói miễn phí).
- **Chỉ gửi thư báo kết quả, và chỉ khi người gửi có để lại email.** Không có thư xác nhận.
- **Thiếu cấu hình SMTP** (máy dev hoặc chưa cài): không gửi, in nội dung thư ra log server (mức WARNING, vì uvicorn
  mặc định ẩn log INFO của app). Web vẫn chạy bình
  thường, toàn bộ luồng gửi → duyệt vẫn dùng được.
- Thư tiếng Việt, văn bản thuần:
  - Đã duyệt: "Đề nghị cập nhật nhà thờ <tên> đã được duyệt và hiển thị trên trang: <link trang chi tiết>. Cảm ơn
    bạn."
  - Từ chối: kèm lý do admin nhập.
- Gửi thư trong `BackgroundTasks` của FastAPI để request trả về nhanh. Lỗi gửi thư → ghi log, không làm hỏng request.

### Bước 5. API công khai (`server/requests_api.py`, include vào `server/main.py`)

Đặt router **trước** `app.mount("/")`.

- `GET /de-nghi-cap-nhat` → `static/request.html` (thay trang chờ của plan revamp Bước 7).
- `GET /api/de-nghi/hien-tai?church=<slug>` → `{church_id, slug, name, diocese, values}`; `values` có cùng dạng với
  `snapshot` (giờ lễ đủ 7 ngày dạng `H:MM`, trường chữ rỗng là chưa có) để form điền sẵn.
- `POST /api/de-nghi`: body `{church_id, section, payload, sender_name, sender_role, sender_email, note, website_hp}`.
  - `website_hp` là ô ẩn bẫy bot: có giá trị → trả 201 giả, không lưu.
  - Server tự lấy `snapshot` từ `churches.db` (không tin snapshot từ client).
  - Giới hạn: tối đa **5 đề nghị/giờ** theo `ip_hash`, và **3 đề nghị/giờ** theo email nếu có email; vượt → 429
    "Bạn gửi hơi nhiều, vui lòng thử lại sau." Đếm bằng truy vấn bảng `requests`, không cần thêm thư viện.
  - Hợp lệ → lưu với `status = 'cho_duyet'`, ghi `audit_log` ('gui'), trả 201 + "Cảm ơn bạn! Chúng tôi sẽ kiểm tra
    và cập nhật trong vài ngày."

### Bước 6. Admin (`server/admin_api.py`)

- Biến môi trường: `ADMIN_PASSWORD` (bắt buộc để bật trang quản trị; thiếu → `/quan-tri` trả 503 "Chưa cấu hình
  trang quản trị") và `ADMIN_SECRET_KEY` (ký cookie, băm IP).
- `GET /quan-tri` → `static/admin.html`. `POST /api/quan-tri/dang-nhap`: so mật khẩu bằng `hmac.compare_digest`;
  sai quá 5 lần/15 phút theo IP → khoá 15 phút. Đúng → cookie phiên ký bằng `itsdangerous`
  (`HttpOnly`, `SameSite=Strict`, `Secure` khi chạy https, hết hạn 12 giờ). `POST /api/quan-tri/dang-xuat`.
- Dependency `require_admin` cho mọi API dưới `/api/quan-tri/`. Các API ghi (POST) kiểm tra thêm header
  `X-CSRF-Token` khớp với giá trị lưu trong cookie phiên.
- API:
  - `GET /api/quan-tri/de-nghi?status=cho_duyet` → danh sách (tên nhà thờ, giáo phận, mục, người gửi nếu có,
    thời gian).
  - `GET /api/quan-tri/de-nghi/{id}` → chi tiết: `snapshot`, `payload`, `note`, **giá trị hiện tại** trong
    `churches.db`, cờ `stale` nếu hiện tại khác `snapshot` (có đề nghị khác đã được duyệt sau khi người này gửi).
  - `POST /api/quan-tri/de-nghi/{id}/duyet` (cho phép admin sửa `payload` trước khi duyệt, kiểm tra lại bằng cùng
    model Bước 2) → trong một lần: cập nhật `church_updates` (admin.db) → `apply_update` vào `churches.db` →
    `src.db.reload()` → ghi `audit_log` → gửi thư báo nếu có email.
    Nếu ghi `churches.db` lỗi thì không đổi trạng thái đề nghị và báo lỗi cho admin.
    Đề nghị chỉ có `note`, `payload` rỗng: admin phải dùng "Sửa rồi duyệt" (duyệt `payload` rỗng → 422).
  - `POST /api/quan-tri/de-nghi/{id}/tu-choi` (bắt buộc lý do).
  - `POST /api/quan-tri/de-nghi/{id}/hoan-tac` → chỉ cho lần duyệt **gần nhất** của nhà thờ đó (nếu không: 409),
    để không đè lên các lần duyệt sau. Trả `church_updates` về dòng trước đó (hoặc xoá nếu là lần duyệt đầu) và ghi
    lại `prev_values` vào `churches.db`, nên trang nhà thờ trở lại như cũ ngay, không phải chờ build. Đề nghị
    chuyển sang `hoan_tac`.
  - `GET /api/quan-tri/phien` → `{csrf}` nếu cookie còn hạn (trang admin dùng khi tải lại), 401 nếu chưa đăng nhập.
  - Chi tiết đề nghị trả thêm `can_undo` và `approved_payload` (bản admin thực sự đã duyệt, có thể khác bản gốc khi
    "Sửa rồi duyệt").
- Ghi rõ trong code và README: **muốn chạy lại `build_db.py` thì tắt server trước** (trên Windows, thay file DB khi
  server đang mở kết nối có thể lỗi; dữ liệu đã duyệt vẫn an toàn trong `admin.db` và được áp lại).

### Bước 7. Giao diện

Dùng token và component của plan revamp (`style.css`, nút pill, `--r-md`…). CSS riêng: `static/css/forms.css`.

**Nguyên tắc chung: điện thoại trước** (áp dụng cho `request.html` và `admin.html`):
- Viết CSS cho màn hình hẹp trước (một cột, rộng 100%), rồi dùng `@media (min-width: 768px)` để căn giữa nội dung
  trong khung rộng tối đa ~600px trên máy tính. Không làm bố cục nhiều cột cho máy tính.
- Kích thước chuẩn khi thiết kế: **360×740** (Android phổ biến) và **375×812** (iPhone). Màn hình nhỏ nhất phải
  dùng được: **320px**, không tràn ngang, không chữ bị cắt.
- `<meta name="viewport" content="width=device-width, initial-scale=1">`. **Không** chặn phóng to
  (`user-scalable=no`, `maximum-scale=1`): người cao tuổi hay phóng to để đọc.
- Chữ trong mọi ô nhập và ô chọn **≥ 16px** (dưới 16px iPhone tự phóng to trang khi bấm vào ô). Chữ thường ≥ 18px.
- Vùng bấm (nút, ô chọn, tiêu đề mục thu gọn) cao **≥ 48px**, cách nhau ≥ 8px để không bấm nhầm ô bên cạnh.
- **Nút chính dính ở đáy màn hình** ("Gửi đề nghị", hoặc "Duyệt"/"Từ chối" ở trang admin): thanh cố định đáy, có
  `padding-bottom: env(safe-area-inset-bottom)` cho iPhone có thanh vuốt. Thêm khoảng trống cuối trang bằng chiều
  cao thanh để thanh không che ô cuối. Khi bàn phím đang mở (đang gõ vào ô chữ), ẩn thanh này đi để không che ô
  đang nhập; dùng `visualViewport` để phát hiện, trình duyệt không hỗ trợ thì giữ nút ở cuối trang như bình thường.
- Ô nhập dùng đúng loại để bàn phím điện thoại hiện phù hợp: email `type="email" inputmode="email"
  autocomplete="email"`, điện thoại nhà thờ `type="tel" inputmode="tel"`, website `type="url" inputmode="url"`, họ
  tên `autocomplete="name"`.
- Giờ lễ dùng `<select>` gốc của trình duyệt: trên điện thoại nó mở danh sách chọn to của hệ điều hành, dễ bấm hơn
  mọi ô tự vẽ.
- Mở một mục thu gọn → cuộn mục đó lên đầu màn hình. Báo lỗi → cuộn tới ô lỗi đầu tiên, chừa chỗ cho thanh dính.
- **Lưu nháp** vào `sessionStorage` mỗi khi đổi một ô, khôi phục khi tải lại trang (điện thoại hay tự tải lại tab
  khi chuyển ứng dụng, ví dụ người dùng ra ngoài xem lịch rồi quay lại). Xoá nháp khi gửi thành công.
- Không thư viện JS, không font tải thêm; trang phải nhẹ để mở nhanh trên mạng 3G/4G yếu.
- Không dùng kéo/vuốt, không di chuột (hover) mới hiện chức năng, không cửa sổ bật lên nhỏ.

**`static/request.html` + `static/js/request.js`** (form công khai, thiết kế cho người cao tuổi):

Hình dung trên điện thoại:

```
┌─────────────────────────────────────┐
│  Đề nghị cập nhật                   │
│  Nhà thờ Tân Phú                    │
│  Bạn chỉ cần sửa chỗ chưa đúng,     │
│  rồi bấm "Gửi đề nghị" ở cuối trang.│
├─────────────────────────────────────┤
│  GIỜ THÁNH LỄ                       │
│  Chúa Nhật                          │
│    [  6 ▾ ] : [ 00 ▾ ]   [ Xoá ]    │
│    [ 17 ▾ ] : [ 00 ▾ ]   [ Xoá ]    │
│    [ + Thêm giờ lễ ]                │
│  Thứ Hai                            │
│    [  5 ▾ ] : [ 00 ▾ ]   [ Xoá ]    │
│    [ + Thêm giờ lễ ]                │
│  [ Chép giờ Thứ Hai sang            │
│    Thứ Ba – Thứ Bảy ]               │
│  ... (Thứ Ba → Thứ Bảy)             │
├─────────────────────────────────────┤
│  ▸ Giờ giải tội và chầu  (bấm mở)   │
│  ▸ Điện thoại, website   (bấm mở)   │
│  ▸ Lược sử nhà thờ       (bấm mở)   │
├─────────────────────────────────────┤
│  Ghi chú thêm (nếu có)              │
│  ▸ Thông tin của bạn (nếu muốn)     │
│      Họ tên, Bạn là…, Email         │
╞═════════════════════════════════════╡
│  [         GỬI ĐỀ NGHỊ          ]   │ ← thanh dính đáy màn hình
└─────────────────────────────────────┘
```

- Đầu trang gọn: nút "‹ Quay lại" (về trang nhà thờ) + tên nhà thờ, không có thanh menu lớn chiếm chỗ.
- Một hàng giờ lễ trên màn hình 320px: `[Giờ ▾] : [Phút ▾]  [Xoá]` phải vừa một dòng; nếu không vừa thì nút "Xoá"
  xuống dòng dưới, không thu nhỏ chữ.

- Đọc `?church=<slug>&muc=...`, gọi `GET /api/de-nghi/hien-tai?church=<slug>` để lấy tên và dữ liệu hiện tại, **điền sẵn mọi ô**.
  Không có `church` hoặc slug sai → "Không tìm thấy nhà thờ này" + nút "Về bản đồ".
- Đầu trang: "Đề nghị cập nhật – <Tên nhà thờ>", câu hướng dẫn: "Bạn chỉ cần sửa chỗ chưa đúng, rồi bấm "Gửi đề
  nghị" ở cuối trang. Thông tin sẽ được kiểm duyệt trước khi hiển thị."
- Mục mở sẵn theo `muc` (`gio-le` → Giờ Thánh lễ, `giai-toi` → Giờ giải tội & chầu, `luoc-su` → Lược sử & thông
  tin); các mục khác thu gọn bằng `<details>`, tiêu đề có chữ "(bấm mở)", vẫn sửa được.
- **Giờ lễ:** 7 nhóm xếp dọc, **Chúa Nhật đứng đầu** rồi Thứ Hai … Thứ Bảy (thứ tự quen thuộc khi xem giờ lễ; dữ
  liệu gửi đi vẫn đánh số 0 = Thứ Hai … 6 = Chúa Nhật).
  - Mỗi giờ lễ là **hai ô `<select>` to: Giờ (0–23) và Phút (00, 05, 10 … 55)**. Không dùng
    `<input type="time">` (trên điện thoại là vòng xoay nhỏ, khó bấm). Nếu dữ liệu hiện tại có phút không chia
    hết cho 5 thì thêm đúng giá trị đó vào danh sách phút của ô đó.
  - Nút có chữ: **"Xoá"** cạnh mỗi giờ, **"+ Thêm giờ lễ"** cuối mỗi ngày (giờ mới mặc định trống, phải chọn giờ),
    **"Chép giờ Thứ Hai sang Thứ Ba – Thứ Bảy"**.
  - Sắp xếp giờ trong một ngày theo thứ tự tăng dần khi gửi. Trùng giờ → báo ngay dưới ngày đó.
- **Ô đã sửa** so với dữ liệu hiện tại: viền `--accent` và dòng chữ nhỏ "đã thay đổi". Giờ bị xoá vẫn hiện mờ
  với nút "Hoàn lại" cho tới khi gửi, để người dùng không lỡ tay mất dữ liệu.
- **"Ghi chú thêm (nếu có)"**: ô chữ nhiều dòng, để báo điều form không có chỗ nhập (ví dụ "Tháng 12 có thêm lễ
  đêm").
- **"Thông tin của bạn (nếu muốn)"**: thu gọn, gồm Họ tên, "Bạn là" (select: Linh mục, Thư ký giáo xứ, Ban hành
  giáo, Giáo dân, Khác), Email kèm câu "Để báo cho bạn khi thông tin được cập nhật". **Không ô nào bắt buộc.**
- Nút **"Gửi đề nghị"** to, đầy chiều ngang, nằm trên thanh dính đáy màn hình (luôn thấy, không phải cuộn tìm).
  Chưa sửa ô nào và không có ghi chú → báo "Bạn chưa thay đổi thông tin nào" ngay trên nút. Bấm rồi thì nút đổi
  thành "Đang gửi…" và khoá lại để không gửi hai lần.
- Gửi thành công → thay form bằng màn hình lớn: "Cảm ơn bạn! Chúng tôi sẽ kiểm tra và cập nhật trong vài ngày." +
  nút "Về trang nhà thờ". Lỗi kiểm tra → hiện ngay dưới ô sai bằng chữ dễ hiểu, focus vào ô đầu tiên bị lỗi.
  Lỗi mạng → "Chưa gửi được, bạn bấm Gửi lại nhé", **giữ nguyên mọi ô đã nhập**.
- Cho người cao tuổi: mọi nút có chữ (không chỉ biểu tượng), tương phản đủ đọc ngoài trời (người dùng hay mở
  điện thoại ngay ở sân nhà thờ). Kích thước chữ, vùng bấm: theo "Nguyên tắc chung" ở trên.
- Mọi ô có `<label>`, dùng được bằng bàn phím trên máy tính.

**`static/admin.html` + `static/js/admin.js`** (chỉ admin):
Admin cũng duyệt trên điện thoại, nên trang này theo cùng "Nguyên tắc chung".
- Chưa đăng nhập → ô mật khẩu (`autocomplete="current-password"` để trình duyệt điện thoại tự điền).
- Danh sách đề nghị theo tab: Chờ duyệt (n) | Đã duyệt | Từ chối. Trên điện thoại, mỗi đề nghị là một thẻ xếp dọc
  (tên nhà thờ, mục, thời gian gửi), bấm cả thẻ để mở. Không dùng bảng nhiều cột.
- Chi tiết: **so sánh** Trường | Hiện tại | Đề nghị, ô khác nhau tô `--accent-faint`; giờ lễ so theo từng ngày.
  Trên điện thoại không dùng bảng 3 cột: mỗi trường là một thẻ, dòng trên "Hiện tại", dòng dưới "Đề nghị". Mặc
  định chỉ hiện các trường **có thay đổi**, nút "Xem tất cả" để hiện phần còn lại. **"Ghi chú thêm" của người gửi hiện nổi bật ở đầu.** Cảnh báo vàng nếu `stale`. Thông tin người gửi (nếu
  có), link mở trang nhà thờ.
- Nút "Duyệt", "Sửa rồi duyệt" (mở form như trang công khai, điền `payload`), "Từ chối" (bắt nhập lý do), đặt trên
  thanh dính đáy màn hình. "Duyệt" và "Từ chối" hỏi lại một lần ("Duyệt đề nghị này?") để tránh bấm nhầm trên màn
  hình cảm ứng. Đề nghị chỉ có ghi chú thì chỉ hiện "Sửa rồi duyệt" và "Từ chối".
- Mục "Đã duyệt": đề nghị là lần duyệt gần nhất của nhà thờ có nút "Hoàn tác" (hỏi lại một lần).

**Trang chi tiết nhà thờ** (`static/js/church.js` của plan revamp):
- API chi tiết trả thêm `updated_at` (từ `church_updates`, nếu có). Hiện dưới bảng giờ lễ: **"Cập nhật ngày
  30/11/2026, theo đề nghị của người dùng, đã được kiểm duyệt."** Không có thì không hiện dòng này.
- Câu lưu ý lịch phụng vụ giữ nguyên.

### Bước 8. Test (pytest, mỗi module một file, không gọi mạng, không gửi thư thật)

- `tests/conftest.py`: đặt `ADMIN_DB` sang file tạm (giống `CHURCH_DB`), `ADMIN_PASSWORD`, `ADMIN_SECRET_KEY` giả;
  mailer thay bằng hàm ghi thư vào danh sách trong bộ nhớ.
- `tests/test_admin_db.py`: tạo bảng; gộp `fields` qua nhiều lần duyệt; hoàn tác; `apply_update` thay đúng lịch
  `masses`, không đụng nhà thờ khác.
- `tests/test_requests_api.py`: gửi hợp lệ **không có email** → 201, `cho_duyet` ngay, không có thư; gửi có email
  sai định dạng → 422; payload sai giờ/khoá lạ → 422; không đổi gì và không ghi chú → từ chối; chỉ có ghi chú →
  nhận; bẫy bot; giới hạn tần suất theo IP và theo email → 429.
- `tests/test_admin_api.py`: không cookie → 401; sai mật khẩu nhiều lần → khoá; thiếu CSRF → 403; duyệt → API
  nearby và API chi tiết trả **dữ liệu mới ngay** (kiểm tra `reload()` được gọi); chatbot trả giờ mới
  (`/api/chat` hoặc hàm `src/db.py`); duyệt có email → có thư, không email → không thư; duyệt `payload` rỗng →
  422; từ chối bắt lý do; cờ `stale`.
- `tests/test_build_db.py` (hoặc mở rộng test có sẵn): build lại sau khi duyệt → dữ liệu đã duyệt vẫn còn; không
  có `admin.db` → build vẫn chạy; `church_id` không còn → cảnh báo; file `admin_conflicts.csv` đúng.

### Bước 9. Kiểm tra bằng trình duyệt

Preview "catholic-near-me", không cấu hình SMTP (nội dung thư lấy từ log server). **Làm toàn bộ luồng dưới đây ở
chế độ điện thoại trước** (`resize_window` preset `mobile`, 375×812), sau đó mới xem lại trên máy tính:
- Trang chi tiết → "Đề nghị cập nhật" → form điền sẵn đúng → đổi một giờ Chúa Nhật bằng ô chọn Giờ/Phút, thêm một
  giờ, xoá một giờ → gửi không nhập email → thấy màn hình "Cảm ơn bạn!" → vào `/quan-tri` → đăng nhập → đề nghị
  có ngay trong "Chờ duyệt" → thấy bảng so sánh → Duyệt → trang chi tiết và popup bản đồ hiện giờ mới, có dòng
  "Cập nhật ngày …" → hỏi chatbot giờ lễ nhà thờ đó → trả lời giờ mới.
- Gửi một đề nghị chỉ có ghi chú → admin "Sửa rồi duyệt" được.
- Tắt server, chạy `build_db.py`, bật lại → giờ đã duyệt vẫn còn.
- Hoàn tác → giờ cũ trở lại.
- Kiểm tra thêm ở **360×740** và **320×640**: không tràn ngang (`document.documentElement.scrollWidth` ≤ chiều
  rộng màn hình), hàng giờ lễ không vỡ, thanh nút dính đáy không che ô cuối cùng. Xoay ngang (812×375) vẫn dùng được.
- Kiểm tra bằng `javascript_tool`: chữ trong ô nhập/ô chọn ≥ 16px, nút và ô chọn cao ≥ 48px.
- Điền dở form → tải lại trang → các ô đã sửa vẫn còn (nháp `sessionStorage`). Gửi xong → tải lại → form về
  dữ liệu gốc.
- Trang admin trên điện thoại: danh sách là thẻ, phần so sánh đọc được không cần cuộn ngang, "Duyệt" hỏi lại.
- Sau cùng xem trên máy tính (preset `desktop`): nội dung căn giữa, không vỡ bố cục. Bàn phím, console không lỗi.
- Chụp màn hình **ở kích thước điện thoại**: form, trang admin (danh sách và chi tiết), trang chi tiết sau khi
  duyệt; thêm một ảnh form trên máy tính.

## Thư viện và biến môi trường

- Thêm vào `requirements.txt`: `itsdangerous` (ký cookie admin). Pydantic có sẵn trong FastAPI. Email, SQLite,
  `secrets`, `hmac`, `hashlib` dùng thư viện chuẩn.
- Biến môi trường mới (ghi vào README, **không đưa giá trị vào code hay git**): `ADMIN_PASSWORD`,
  `ADMIN_SECRET_KEY`, `ADMIN_DB` (tuỳ chọn), và nếu muốn gửi thư báo kết quả: `SMTP_HOST`, `SMTP_PORT`,
  `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM`, `SITE_URL`.
- `.gitignore` đã có `data/*.db` nên `data/admin.db` (có thể chứa email người gửi) không bị commit. Kiểm tra lại,
  đừng đặt file này ở chỗ khác.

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

- Xác nhận email người gửi (đã bỏ ngày 2026-12-04). Chỉ cân nhắc lại nếu bị spam nhiều mà bẫy bot + giới hạn tần
  suất không đủ; khi đó ưu tiên Cloudflare Turnstile (người dùng không phải làm gì) trước.
- Nút một chạm "✓ Giờ lễ này đúng" dưới bảng giờ lễ.
- Xác minh mạnh hơn: gửi mã tới email/điện thoại chính thức của giáo xứ, mã giáo xứ cấp cho người phụ trách, nhãn
  "Đã xác minh giáo xứ". Thiết kế bảng đã để chỗ: sau này thêm cột `verify_level` vào `requests`.
- Nhiều admin, admin theo giáo phận.
- Người gửi tải ảnh lên (ví dụ ảnh bảng giờ lễ).
- Lịch theo mùa (áp dụng từ ngày … đến ngày …) và bảng giờ giải tội/chầu có cấu trúc.

## Những điểm người thực hiện cần hỏi lại người dùng nếu gặp

- Plan revamp UI Bước 1 chưa làm (thiếu slug, cột mới, API chi tiết).
- Web sẽ chạy ở đâu (máy nhà hay máy chủ) và có muốn gửi thư báo kết quả không (dùng dịch vụ SMTP nào, có
  `SITE_URL` công khai chưa).
- Chatbot không trả giờ mới sau khi duyệt dù đã gọi `reload()` (có thể còn cache ở chỗ khác).

## Điều chỉnh khi thực hiện (2026-12-04)

- Điều kiện đầu vào đã đủ (slug, cột mới, API chi tiết có sẵn trên `main`), không phải dừng.
- Form lấy dữ liệu từ API riêng `GET /api/de-nghi/hien-tai` thay vì API chi tiết, để có giờ lễ đủ 7 ngày đúng dạng
  server so sánh. API chi tiết chỉ thêm `confession`, `adoration`, `updated_at`.
- Hoàn tác theo từng đề nghị (lần duyệt gần nhất của nhà thờ), khôi phục ngay cả `churches.db`; thêm trạng thái
  `hoan_tac` và tab "Đã hoàn tác" ở trang admin. Bỏ thông báo "dữ liệu gốc trở lại sau lần build".
- Form có 3 mục thu gọn: Giờ Thánh lễ (kèm ghi chú giờ lễ), Giờ giải tội và chầu, Lược sử và liên lạc (bổn mạng,
  năm thành lập, điện thoại, email, website, lược sử). Hình vẽ ở Bước 7 tách "Điện thoại, website" riêng, khi làm gộp
  lại cho khớp ba giá trị `muc`.
- Ở hàng giờ lễ không ghi chữ "đã thay đổi" (làm hàng rớt dòng trên 375px); hàng đổi có viền và nền màu nhấn,
  dòng tên ngày có chữ "đã thay đổi". Giờ bị xoá hiện mờ, gạch ngang, nút "Hoàn lại".
- Ô Giờ của giờ lễ mới có `required`: bấm Gửi khi chưa chọn giờ thì báo dưới ngày đó và đưa con trỏ vào đúng ô.
- Phím Enter/"Đi" trên bàn phím điện thoại không gửi form (chỉ đóng bàn phím), tránh gửi khi chưa xong.
- Màn hình thấp (xoay ngang, cao ≤ 500px): thanh trên cùng cuộn theo trang, thanh nút đáy mỏng lại.
- Trang admin: thanh nút đáy xuống hai hàng ở màn hình < 360px ("Duyệt" một hàng, hai nút còn lại hàng dưới);
  khoảng trống cuối trang tính theo chiều cao thật của thanh. "Sửa rồi duyệt" mở sẵn mục người gửi đã chọn.
- Khoá đăng nhập sai 5 lần/15 phút lưu trong nơi lưu đề nghị (bảng `login_failures`), để có hiệu lực trên mọi
  server Vercel.
- Deploy Vercel: ổ đĩa chỉ đọc, nhiều server chạy cùng lúc, nên `admin.db` không dùng được. Nơi lưu tách ra
  `src/admin_store.py`: file SQLite trên máy, Turso (SQLite online qua HTTP) khi có `TURSO_DATABASE_URL` và
  `TURSO_AUTH_TOKEN`. Cân nhắc dùng SQL Server Express có sẵn trên máy, nhưng Vercel không kết nối được vào máy cá
  nhân nếu không mở cổng ra internet, nên chọn Turso.
- Duyệt không ghi thẳng vào `churches.db` nữa: mỗi lần duyệt/hoàn tác ghi một sự kiện vào `audit_log` (kèm đủ dữ liệu
  để áp), `src/live_updates.py` áp các sự kiện sau `meta.last_event_id` vào bản `churches.db` của server (bản chép
  trong thư mục tạm nếu thư mục gốc chỉ đọc). Ngày "Cập nhật ngày…" lấy từ cột mới `churches.updated_at`.
  `build_db.py` ghi mốc sự kiện cuối khi áp dữ liệu đã duyệt; không đọc được Turso thì để mốc 0 và server tự áp lại.
- IP để chống gửi dồn lấy từ header `x-real-ip` khi chạy trên Vercel; cookie admin có cờ Secure khi
  `x-forwarded-proto` là https.
- Đã kiểm tra trên trình duyệt: luồng đầy đủ ở 375×812; 360×740 và 320×640 không tràn ngang, chữ ô nhập ≥ 16px,
  vùng bấm ≥ 48px, thanh đáy không che ô cuối; xoay ngang 812×375; nháp `sessionStorage` khôi phục sau khi tải lại
  và bị xoá sau khi gửi; build lại giữ dữ liệu đã duyệt; chatbot trả giờ mới; máy tính 1280×800 căn giữa.
