# Kế hoạch: bộ ảnh cho mỗi nhà thờ (nguồn giaoduong.com)

Ngày lập: 2026-11-30. Trạng thái: **đã làm xong phần database ảnh (2026-12-02)**.

Kết quả và điểm khác so với kế hoạch ban đầu:
- Script: `scripts/scrape_giaoduong.py` → `scripts/match_giaoduong.py` → `scripts/build_church_photos.py --check`
  → `scripts/build_db.py`. Album ảnh nằm trong `<script id="gd-gal-all">` của trang chi tiết (có sẵn kích thước).
- Nhà thờ nổi tiếng (`data/processed/church_famous.csv`, sửa tay được: chính tòa, đền thánh, hành hương, nhà thờ có
  trên sách/tạp chí du lịch quốc tế, "Giáo điểm Tin Mừng") có tới **5 ảnh**; nhà thờ khác mục tiêu 1, tối đa 3.
  API `photos_of` trả tối đa 5.
- Ảnh `gd-maps-*` là ảnh nhà thờ do người dùng gửi (không phải ảnh bản đồ): giữ lại, xếp ưu tiên thấp.
- giaoduong có mục trùng (vd Đức Bà mã 12 và 3899): ghép tay qua `giaoduong_match_overrides.csv`, ảnh mục trùng
  được gộp qua cột `gd_alt_ids`.
- Nhà thờ thiếu ảnh (để tìm tay): `data/processed/church_photos_missing.csv`; thêm ảnh vào
  `data/processed/church_photos_manual.csv`.

## Mục tiêu

- Mỗi nhà thờ có **tối thiểu 1, tối đa 3 ảnh**.
- Phạm vi lần này: **chỉ làm xong database ảnh** (script thu thập, CSV, bảng trong DB, test).
  **Chưa làm phần hiển thị** trên giao diện (popup/carousel) — để bước sau.
- Web không có mục đích thương mại. Mỗi ảnh phải giữ thông tin ghi nguồn "giaoduong.com" và link về trang nhà thờ
  trên giaoduong (điều khoản của họ: được chia sẻ, phải ghi nguồn GIAODUONG.COM, không dùng cho quảng cáo/thương mại).

## Giả định đầu vào (điều kiện để bắt đầu)

Kế hoạch này giả định **dữ liệu đầy đủ của 8 giáo phận đã được gộp vào một file duy nhất**:
`data/processed/catholic_churches_complete.csv`, gồm TGP Sài Gòn và 7 giáo phận Xuân Lộc, Bà Rịa, Phú Cường,
Mỹ Tho, Vĩnh Long, Cần Thơ, Long Xuyên. File vẫn theo định dạng hiện tại (mỗi giờ lễ một dòng, cột `church_id`,
`display_name`, `latitude`, `longitude`, ...), và `church_id` trong file gộp là mã chính thức, ổn định.

**Trước khi làm, kiểm tra giả định này.** Đếm số nhà thờ (`church_id` khác nhau) theo giáo phận trong file. Nếu file
vẫn chỉ có Sài Gòn (207 nhà thờ, tại thời điểm lập kế hoạch) thì dừng lại và báo người dùng, không tự ghép với các
file `data/interim/icatholic_*` thay thế.

## Liên quan: `docs/plan_revamp_ui.md`

Plan revamp UI dùng kết quả của plan này (trang chi tiết nhà thờ, mục 1.1, 1.4, 4.2) và có thể được làm trước hoặc
sau. Hai plan cùng sửa `scripts/build_db.py`, nên:
- **Schema `church_photos` ở mục 4 dưới đây là bản chuẩn chung.** Nếu plan UI đã tạo bảng (dạng
  `CREATE TABLE IF NOT EXISTS`) thì chỉ bổ sung phần còn thiếu, không tạo bảng thứ hai hay đổi tên cột.
- API của plan UI trả `photos [{url, credit, page_url}]`, đọc theo `position` tăng dần, vị trí 1 làm ảnh bìa 16:9.
  Vì vậy cột `credit` và `page_url` phải luôn có giá trị với ảnh giaoduong, và ảnh vị trí 1 nên là ảnh ngang.
- Không làm API hay giao diện ở plan này (đã thuộc plan UI).

## Bối cảnh dự án (đọc CLAUDE.md trước)

- Luồng dữ liệu: `data/processed/catholic_churches_complete.csv` → `scripts/build_db.py` → `data/churches.db`.
- File gộp là **nguồn duy nhất** để ghép ảnh. Không ghép với các file trung gian theo từng nguồn
  (`data/interim/icatholic_*`, `gpmytho_*`, ...), vì `church_id` ở đó có thể khác mã sau khi gộp.
- Vẫn tách hai lớp để không phải cào lại khi dữ liệu thay đổi: kết quả cào lưu theo mã giaoduong (`gd_id`), việc
  ghép sang `church_id` là bước cuối, chạy lại được bất cứ lúc nào (ví dụ khi file gộp được cập nhật hoặc đổi mã).
- Scraper mẫu nên theo phong cách: `scripts/scrape_icatholic.py` (Scrapling, docstring tiếng Việt, lưu HTML thô,
  có `--limit`, `--offline`), test mẫu: `tests/test_scrape_icatholic.py`.

## Những gì đã khảo sát về giaoduong.com

- `robots.txt`: `User-agent: *` cho phép tất cả (chỉ khai báo sitemap `https://giaoduong.com/wp-sitemap.xml`).
- **Toàn bộ dữ liệu bản đồ nằm trong một file JSON** (~1 MB) mà trang `https://giaoduong.com/ban-do-nha-tho/` tải về:
  `https://giaoduong.com/asset/uploads/gd-cache/s/<mã-hash>/map2` (lúc khảo sát: `<mã-hash>` = `7ff488c9fa`).
  Mã hash đổi theo phiên bản trang → **phải đọc HTML trang bản đồ (hoặc JS của nó) để tìm URL**, không ghi cứng.
- Cấu trúc JSON: `{"v":4, "ver":"2.3.4.95", "gp":[27 tên giáo phận], "prov":[32 tỉnh], "gt":[3 giáo tỉnh], "items":[3484 mục]}`.
  Mỗi mục là một mảng, ví dụ:
  ```
  [12, 10.7798, 106.699, "Vương Cung Thánh Đường Chính Tòa Đức Mẹ Vô Nhiễm", "/nha-tho/duc-ba-sai-gon/",
   "01 Công xã Paris, Phường Sài Gòn, Hồ Chí Minh", 0, 0, 0,
   "05:30 · 08:00 · 09:30 · 16:00 · 17:30 · 19:00",
   "/wp-content/uploads/2026/10/vuong-cung-thanh-duong-chinh-toa-Duc-Me.webp", 1, "Phường Sài Gòn", "05:30 · 17:30"]
  ```
  Suy đoán vị trí (cần xác nhận lại khi làm): `0` id, `1` lat, `2` lon, `3` tên, `4` đường dẫn trang, `5` địa chỉ,
  `6` chỉ số `gp`, `7` chỉ số `prov`, `8` chỉ số `gt`, `9` giờ lễ Chúa Nhật?, `10` **ảnh đại diện**, `11` cờ ?,
  `12` phường/xã, `13` giờ lễ ngày thường?
  - Đường dẫn ảnh trong JSON dạng `/wp-content/uploads/...`; URL thật đang phục vụ là
    `https://giaoduong.com/asset/uploads/...` (cần kiểm tra cả hai, chọn URL trả 200).
- **Độ phủ ảnh đại diện**: 3.244/3.484 nhà thờ (93%). Theo giáo phận (có ảnh/tổng):
  Sài Gòn 208/208, Xuân Lộc 306/308, Phú Cường 111/114, Cần Thơ 138/141, Vĩnh Long 176/191,
  Bà Rịa 87/93, Mỹ Tho 85/90, Phan Thiết 82/90, Long Xuyên 93/141.
- **Ảnh 2–3 nằm ở trang chi tiết** `https://giaoduong.com/nha-tho/<slug>/`. Ví dụ Tân Định có khoảng 10 ảnh,
  tên file mô tả loại ảnh: `...-mat-tien-...` (mặt tiền), `...-goc-ben-...` (góc bên), `...-thap-chuong-...`
  (tháp chuông), `...-noi-that-...` (nội thất). Trang cũng có:
  - ảnh của **nhà thờ lân cận** (khối gợi ý, `img` trong `noscript`, `alt` là tên nhà thờ khác) → phải loại;
  - ảnh bản đồ `gd-maps-*.webp` → phải loại;
  - favicon/logo `gdt-brand/...` → phải loại;
  - JSON-LD (`WebPage` + `#church` + `primaryImageOfPage`) → có thể dùng để lấy ảnh chính và xác nhận thông tin.
  - **Chưa xác định chính xác** phần HTML chứa album ảnh (có thể ảnh album nằm trong một khối script/JSON hoặc
    thuộc tính data-*). Đây là việc đầu tiên khi bắt tay làm: lưu 2–3 trang mẫu và tìm.
- Ảnh do người dùng gửi, được kiểm duyệt trước khi đăng.

## Các bước thực hiện

### 1. `scripts/scrape_giaoduong.py` — thu thập
- Lấy trang bản đồ → tìm URL `map2` → tải JSON → lưu `data/raw/giaoduong/map2.json`.
- Ghi `data/interim/giaoduong_churches.csv` (mỗi nhà thờ một dòng): `gd_id, name, page_url, address, ward,
  diocese, province, latitude, longitude, cover_url, ...`.
- Tải trang chi tiết (chỉ khi cần ảnh 2–3), lưu `data/raw/giaoduong/html/<slug>.html`.
  - Lọc theo giáo phận: `--diocese` (mặc định đúng 8 giáo phận trong file gộp: Sài Gòn, Xuân Lộc, Bà Rịa,
    Phú Cường, Mỹ Tho, Vĩnh Long, Cần Thơ, Long Xuyên), `--limit`, `--offline` (parse lại bản đã lưu, không gọi mạng).
  - Lịch sự: nghỉ 1–2 giây giữa các request, User-Agent chung chung (không ghi email/tên người dùng), bỏ qua trang
    đã có trong `html/` trừ khi `--refresh`. Khoảng 1.300 trang ≈ 30–45 phút → chạy nền.
- Ghi `data/interim/giaoduong_photos.csv`: `gd_id, position, url, kind (mat-tien/goc-ben/thap-chuong/noi-that/khac),
  page_url`.
  - Ưu tiên chọn: ảnh đại diện → mặt tiền → góc bên → tháp chuông → khác → nội thất. Tối đa 3, bỏ trùng URL.
  - Ảnh vị trí 1 dùng làm ảnh bìa 16:9 ở trang chi tiết (plan UI): nếu ảnh đại diện là ảnh dọc (biết sau bước kiểm
    tra kích thước ở mục 3) mà có ảnh mặt tiền/góc bên dạng ngang, đưa ảnh ngang lên vị trí 1.

### 2. Ghép giaoduong ↔ `church_id` trong file gộp
- Script riêng, ví dụ `scripts/match_giaoduong.py`. Đầu vào là file gộp, nhận qua tham số (mặc định
  `data/processed/catholic_churches_complete.csv`), đọc mỗi `church_id` một lần (file lặp theo giờ lễ).
- Chỉ so trong cùng giáo phận khi xác định được giáo phận ở cả hai bên (giảm ghép nhầm ở vùng giáp ranh).
- Quy tắc: khoảng cách tọa độ (dùng `src/geo.py`) dưới ~150 m **và** tên giống nhau sau chuẩn hóa
  (`src/normalize.py`: `norm_name`). Trùng một-một mới nhận. Nhà thờ trong file gộp thiếu tọa độ thì ghép theo tên
  và địa chỉ, đánh dấu cần xem tay.
- Ghi `data/interim/giaoduong_match.csv` (`church_id, gd_id, distance_m, name_score, status`)
  và file cần xem tay cho các trường hợp không chắc / nhiều ứng viên (theo mẫu `*_match.csv` đã có trong `data/interim/`).
- Cho phép sửa tay: `data/interim/giaoduong_match_overrides.csv` (`church_id, gd_id`, `gd_id` rỗng = không ghép),
  được áp dụng sau quy tắc tự động.
- In tỷ lệ ghép theo giáo phận (ví dụ "Xuân Lộc: 290/305 nhà thờ ghép được").

### 3. `data/processed/church_photos.csv` — dữ liệu ảnh cuối
- Cột: `church_id, position (1–3), url, source, credit, page_url, width, height, checked_at`.
- Gộp theo thứ tự ưu tiên: `data/processed/church_photos_manual.csv` (ảnh thêm tay, cùng cột, tạo file rỗng có
  header) → ảnh giaoduong → (tùy chọn, sau này) ảnh bìa i-catholic (`cdn.i-catholic.org/.../-bp-cover-image.jpg`
  có trong HTML đã tải ở `data/raw/icatholic/`).
- Kiểm tra link: request HEAD/GET, loại ảnh lỗi hoặc quá nhỏ, ghi `width/height`, `checked_at`.
- Ghi `data/processed/church_photos_missing.csv`: nhà thờ trong file gộp chưa có ảnh nào, kèm giáo phận.
  In tỷ lệ phủ theo từng giáo phận và tổng (ví dụ "Sài Gòn 207/207, Long Xuyên 95/150, tổng 1.150/1.300").
- Mọi `church_id` trong `church_photos.csv` phải có trong file gộp; dòng nào không có thì bỏ và báo.
- Tối thiểu 1 ảnh là **mục tiêu**, không làm script lỗi; nhà thờ thiếu ảnh được bổ sung tay qua file manual.

### 4. `scripts/build_db.py` — thêm bảng
```sql
CREATE TABLE IF NOT EXISTS church_photos (
    church_id INTEGER NOT NULL REFERENCES churches(id),
    position INTEGER NOT NULL,       -- 1..3, 1 là ảnh đại diện (ảnh bìa)
    url TEXT NOT NULL,
    source TEXT NOT NULL,            -- 'giaoduong', 'manual', 'icatholic', ...
    credit TEXT,                     -- chữ ghi nguồn hiển thị, ví dụ 'giaoduong.com'
    page_url TEXT,                   -- link về trang gốc để ghi nguồn
    width INTEGER,                   -- để giao diện đặt khung ảnh, tránh trang bị nhảy
    height INTEGER,
    UNIQUE (church_id, position)
);
```
- `churches.id` là số tự tăng, đổi khi build lại, nên bảng này phải được nạp lại trong **cùng lần** build với bảng
  `churches` (tra `church_id` dạng chữ → `id`), không giữ dữ liệu ảnh từ DB cũ.
- Đọc `church_photos.csv` nếu có (không có thì bỏ qua, DB vẫn tạo được). Ảnh có `church_id` không khớp nhà thờ
  nào trong DB thì bỏ qua và in số lượng.

### 5. Test (pytest, mỗi module một file)
- `tests/test_scrape_giaoduong.py`: parse JSON mẫu nhỏ (fixture vài mục), parse HTML trang chi tiết mẫu (loại ảnh
  lân cận, ảnh bản đồ, favicon; chọn đúng thứ tự ưu tiên; tối đa 3).
- `tests/test_match_giaoduong.py`: ghép theo khoảng cách + tên, trường hợp trùng nhiều ứng viên, không ghép khác
  giáo phận, file override, file gộp lặp nhiều dòng giờ lễ cho cùng `church_id`.
- Test `build_db` có bảng `church_photos` và bỏ qua ảnh không khớp.
- Không gọi mạng trong test.

## Ngoài phạm vi lần này
- Hiển thị ảnh và trả ảnh qua API: đã thuộc `docs/plan_revamp_ui.md` (mục 1.4 API chi tiết, 4.2 ảnh ở trang chi
  tiết; popup bản đồ không có ảnh).
- Tải ảnh về máy / nén WebP. Lần này **chỉ lưu URL** (link thẳng tới giaoduong). Sau này nếu muốn chuyển sang lưu
  ảnh cục bộ trong `static/photos/<church_id>/` thì chỉ cần đổi cột `url`.

## Ghi chú thêm
- JSON `map2` của giaoduong còn có **giờ lễ và tọa độ cho ~2.735 nhà thờ ở mọi giáo phận**. Có thể dùng để đối chiếu
  hoặc bổ sung dữ liệu giáo phận. Không làm trong kế hoạch này, nhưng nên lưu giữ `map2.json`.
- Các nguồn ảnh khác đã đánh giá và **không dùng làm nguồn chính**: website các giáo phận (đa số "All rights
  reserved", Cần Thơ/Long Xuyên chỉ có ảnh sự kiện), i-catholic (65% nhà thờ chỉ có 1 ảnh, 35% không có),
  Wikimedia Commons (chỉ ~54 nhà thờ cả nước, giấy phép CC BY-SA tốt — có thể dùng sau cho nhà thờ nổi tiếng),
  erct.com (không truy cập được do lỗi chứng chỉ).
- Comment, commit message, giao diện: tiếng Việt (theo CLAUDE.md).
