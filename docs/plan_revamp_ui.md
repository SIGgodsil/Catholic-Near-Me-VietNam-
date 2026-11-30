# Kế hoạch: revamp giao diện và thêm trang thông tin nhà thờ

Ngày lập: 2026-11-30. Trạng thái: **chưa làm**. File này viết để giao cho một phiên Claude Code khác thực hiện.
Đọc `CLAUDE.md` trước. Giao diện, comment, commit message: tiếng Việt.

## Mục tiêu

1. Nâng cấp giao diện hiện có (giữ nhận diện): bo góc thẻ và nút nhiều hơn, animation vừa phải.
2. Bản đồ dễ nhìn hơn khi thu nhỏ: đổi bản đồ nền sang loại nhạt, ít chi tiết.
3. Nút "Chỉ đường" mở Google Maps thay cho công cụ chỉ đường của OSM.
4. Rút gọn popup nhà thờ trên bản đồ, thêm nút "Xem chi tiết".
5. Thêm **trang thông tin riêng cho mỗi nhà thờ**, có URL để chia sẻ.
6. Bỏ ô nhập địa chỉ, thay bằng **ghim vị trí trên bản đồ** (ghim cố định giữa màn hình, kéo bản đồ).
7. Lưu nhà thờ (cờ vàng) và mục "Nhà thờ đã lưu"; chia sẻ bằng cách sao chép link.
8. Có sẵn chỗ cho tính năng "Đề nghị cập nhật" sau này (chỉ là trang chờ ở `/de-nghi-cap-nhat`). Tính năng thật
   nằm ở `docs/plan_quan_tri.md`: người dùng không đăng nhập, xác nhận email, admin duyệt.

## Giả định đầu vào

- **Dữ liệu Sài Gòn và 7 giáo phận (Xuân Lộc, Bà Rịa, Phú Cường, Mỹ Tho, Vĩnh Long, Cần Thơ, Long Xuyên) đã được gộp
  vào `data/processed/catholic_churches_complete.csv`** (người dùng xác nhận coi như đã xong). Định dạng giữ như hiện
  tại: mỗi giờ lễ một dòng, `church_id` ổn định.
- Bước 0 bên dưới kiểm tra lại giả định này cùng các cột cần dùng. Nếu thiếu thì báo người dùng, không tự gộp từ
  `data/interim/`.
- Kế hoạch ảnh `docs/plan_anh_nha_tho.md` có thể chưa làm xong. Plan này **đọc bảng `church_photos` nếu có**, nếu
  chưa có thì dùng hình minh họa thay thế (xem mục 4.2). Hai plan làm độc lập được.

## Các quyết định đã chốt với người dùng

| Vấn đề | Quyết định |
|---|---|
| Trang thông tin | Trang riêng có URL `/nha-tho/<slug>`, slug tiếng Việt không dấu (ví dụ `/nha-tho/tan-dinh`) |
| Phong cách | Giữ nhận diện hiện tại (chữ có chân, navy, nền trắng), chỉ nâng cấp: bo góc, khoảng cách, animation |
| Ô nhập địa chỉ | **Bỏ hẳn**. Chỉ còn "Tìm nhà thờ gần tôi" (GPS) và "Ghim vị trí" |
| Cách ghim | Ghim cố định giữa bản đồ, người dùng kéo bản đồ rồi bấm "Tìm quanh đây" |
| Bản đồ khi thu nhỏ | **Chỉ đổi bản đồ nền nhạt**, không gom cụm ghim |
| Popup trên bản đồ | Tên nhà thờ + giáo xứ, khoảng cách, dòng Ngày thường, dòng Chúa Nhật, "Lễ lúc …, còn X phút" (nếu có), dòng lưu ý lịch phụng vụ, nút Chỉ đường + Xem chi tiết |
| Nhãn "Ngày thường" | T2–T7 cùng giờ → "Ngày thường". T2–T6 cùng giờ, T7 khác → "Ngày thường" + dòng "Thứ Bảy" riêng (dòng Thứ Bảy chỉ hiện ở trang chi tiết). Còn lại giữ tên thứ |
| Câu hỏi thường gặp | Trang chi tiết có cửa sổ chat; bấm câu hỏi → mở chat và **tự gửi** câu đó |
| Giải tội, chầu, cập nhật giờ lễ | **Chỉ giao diện chờ**: hiện "Chưa có thông tin", nút "Đề nghị cập nhật" dẫn tới `/de-nghi-cap-nhat` (trang "Đang phát triển"). Không có đăng nhập cho người dùng (kể cả sau này), chưa có bảng mới. Phần thật thuộc `docs/plan_quan_tri.md` |
| Lược sử | Dùng các cột có sẵn (bổn mạng, năm thành lập, giáo hạt, liên hệ…); phần bài lược sử để "Chưa có thông tin", có sẵn cột `history` trong DB |
| Lưu | Cờ vàng; lưu trong `localStorage`; trang chủ có mục "Nhà thờ đã lưu". **Popup không có nút lưu** |
| Chia sẻ | Chỉ sao chép link trang chi tiết |
| Quy chuẩn khi đến giáo đường | Nội dung ở mục 4.9, giọng thân thiện, **đã duyệt** |
| Animation | Vừa phải, chủ yếu đáp lại thao tác; tắt hết khi máy bật "giảm chuyển động" |

## Hiện trạng (đã khảo sát)

- Frontend thuần, không có bước build: `static/index.html`, `static/css/style.css` (362 dòng),
  `static/js/{app,map,popup,chat,api,format,state}.js` (ES modules), Leaflet 1.9.4 ở `static/vendor/leaflet/`.
- `static/css/style.css`: token ở `:root`: `--ink #1a1a1a`, `--muted #555`, `--accent #1f3a5f`, `--upcoming #b42318`,
  `--radius: 4px`, font `"Times New Roman", …, serif`. Đã có `@media (prefers-reduced-motion)` và breakpoint 860px.
- `static/js/map.js`: tile `tile.openstreetmap.org`, ghim SVG hình giọt nước có chữ thập, ghim đỏ (`pin--upcoming`)
  khi có lễ trong 2 giờ tới. Bản đồ chỉ hiện nhà thờ trong bán kính quanh vị trí, không hiện toàn bộ dataset.
- `static/js/popup.js`: popup đang có tên, giáo xứ, địa chỉ, khoảng cách, lễ kế tiếp, **cả lịch tuần**, liên hệ,
  link "Trang giáo xứ", "Nguồn giờ lễ", "Chỉ đường" (OSM `openstreetmap.org/directions`).
- `static/js/app.js`: nút GPS, form tìm địa chỉ (`/api/geocode` → `server/nominatim.py`), thanh trượt bán kính
  (500 m – 5 km, nhớ trong localStorage), danh sách kết quả, làm mới mỗi 60 giây.
- `static/js/chat.js`: chat gắn vào phần tử có sẵn trong `index.html` (`#chat-fab`, `#chat-panel`…); gửi kèm
  `state.location` nếu có.
- `server/main.py`: `/api/health`, `/api/churches/nearby`, `/api/geocode`, `/api/chat`, `/api/chat/reset`; static
  mount ở `/` (phải đặt sau cùng).
- `src/nearby.py` `church_json()`: lịch nhóm bằng `src/answer.py` `schedule_groups()` (nhãn kiểu
  "Thứ Hai – Thứ Sáu"). **`schedule_groups` cũng được chatbot dùng** (`schedule_lines`), không đổi hàm này.
- `scripts/build_db.py`: bảng `churches` chỉ có `name, parish_name, address, districts, wards, lat/lon, parish_url,
  mass_url, phone, email, website`. Các cột `patron`, `founded`, `deanery_name`, `mass_note` có trong CSV nhưng
  **chưa vào DB**. `id` số tự tăng nên có thể đổi khi build lại; không được dùng làm URL.
- `src/db.py` còn nhiều chỗ giả định "toàn bộ dataset là Sài Gòn" (thuộc chatbot, ngoài phạm vi plan này; ghi nhận
  để báo người dùng).

---

## Hệ thống thiết kế (token)

Giữ nhận diện, nâng cấp có chủ đích. Không đổi font, không thêm webfont (Times New Roman hiển thị tiếng Việt tốt;
Android tự rơi về Noto Serif).

### Màu

| Tên | Giá trị | Dùng cho |
|---|---|---|
| `--ink` | `#1a1a1a` | chữ chính (giữ) |
| `--muted` | `#555555` | chữ phụ (giữ) |
| `--paper` / `--paper-alt` | `#ffffff` / `#f6f6f4` | nền / nền khối phụ (giữ) |
| `--accent` / `--accent-dark` / `--accent-faint` | `#1f3a5f` / `#142840` / `#eef2f7` | nút chính, link, vòng bán kính (giữ) |
| `--upcoming` / `--upcoming-faint` | `#b42318` / `#fbeeec` | chỉ để báo lễ sắp diễn ra (giữ) |
| `--saved` / `--saved-ink` (mới) | `#e9b10a` / `#7a5600` | cờ vàng đã lưu (nền cờ / viền + chữ, đạt 4.5:1 trên trắng) |

Đỏ chỉ dùng cho "lễ sắp diễn ra", vàng chỉ dùng cho "đã lưu". Không thêm màu trang trí, không gradient.

### Bo góc: có thứ bậc, không một giá trị cho tất cả

| Token | Giá trị | Áp dụng |
|---|---|---|
| `--r-xs` | `8px` | ô nhập, chip nhỏ, mục trong danh sách kết quả |
| `--r-md` | `14px` | thẻ: popup, mục nhà thờ lân cận, khối nội dung ở trang chi tiết, thông báo trạng thái |
| `--r-lg` | `22px` | lớp nổi lớn: cửa sổ chat, ảnh bìa trang chi tiết, thanh dưới khi ghim |
| `--r-pill` | `999px` | **mọi nút** (chính, phụ, nút nổi chat), chip câu hỏi thường gặp, thanh trượt |

Thay `--radius: 4px` bằng bộ trên, rà mọi chỗ dùng `var(--radius)` trong `style.css` để gán đúng cấp. Bo góc của
popup Leaflet: ghi đè `.leaflet-popup-content-wrapper` (đã có sẵn chỗ ở dòng ~226) và làm tròn mũi tên popup cho khớp.

### Bóng đổ: chỉ cho lớp nổi

- `--shadow-float: 0 8px 28px rgba(20, 40, 64, .18)`: popup, cửa sổ chat, nút chat, thanh ghim vị trí.
- Thẻ nằm trong trang (danh sách, khối ở trang chi tiết) **không có bóng**, chỉ có viền `--line`. Tránh kiểu "mọi
  thẻ bo góc giống nhau, cùng một bóng xám".

### Chữ

Giữ font và cỡ chữ gốc 17px. Thang chữ: 14 / 15 / 17 / 20 / 26 / 34px. Tiêu đề trang chi tiết 34px (mobile 28px),
đậm 700, line-height 1.15. Không viết hoa toàn bộ cho nhãn (bỏ `text-transform: uppercase` ở `.radius-head label`).
Số giờ lễ dùng `font-variant-numeric: tabular-nums`.

### Nút

- Chính: nền `--accent`, chữ trắng, pill, cao tối thiểu 44px (dễ chạm).
- Phụ: viền `--ink` 1px, nền trắng, pill.
- Nút biểu tượng (lưu, chia sẻ): tròn 44×44, có `aria-label`, có chữ đi kèm khi đủ chỗ.
- Chữ trên nút nói đúng việc sẽ xảy ra: "Chỉ đường", "Xem chi tiết", "Lưu" / "Đã lưu", "Sao chép link",
  "Tìm quanh đây". Không thêm "→" vào chữ nút.

### Điểm nhấn duy nhất

Chỉ đầu tư mạnh tay vào **phần đầu trang chi tiết**: ảnh bìa bo `--r-lg`, tên nhà thờ chữ có chân 34px đặt dưới ảnh,
nút hành động ngay bên dưới. Mọi chỗ khác giữ yên, gọn.

---

## Các bước thực hiện

### Bước 0. Kiểm tra đầu vào (không sửa gì)

- Đếm `church_id` khác nhau theo giáo phận trong file gộp. Tìm cột giáo phận (ví dụ `diocese`, `diocese_name`).
  Không có cột nào → dừng, báo người dùng (slug và trang chi tiết cần tên giáo phận).
- Kiểm tra có các cột `patron`, `founded`, `deanery_name`, `mass_note`, `phone` (header hiện tại đã có). Ghi tỷ lệ có
  dữ liệu của từng cột để biết mục nào thường trống.
- Kiểm tra `data/churches.db` đã có bảng `church_photos` chưa (plan ảnh).
- Chạy `chatbot/.venv/Scripts/python.exe -m pytest` để có mốc ban đầu.

### Bước 1. Dữ liệu và API (backend)

**1.1 `scripts/build_db.py`**: thêm cột vào bảng `churches`:
`slug TEXT UNIQUE NOT NULL, diocese TEXT, patron TEXT, founded TEXT, deanery TEXT, mass_note TEXT, history TEXT`
(`history` để NULL, sau này điền qua đề nghị cập nhật đã duyệt, xem `docs/plan_quan_tri.md`; plan đó thêm cột
`confession`, `adoration` và một bước áp dữ liệu đã duyệt **ở cuối** build, nên giữ phần tạo bảng gọn để chèn
thêm được). Tạo bảng `church_photos` theo đúng schema trong `docs/plan_anh_nha_tho.md`
nếu bước đó chưa có (CREATE IF NOT EXISTS, nạp CSV nếu tồn tại), để API luôn truy vấn được.

**Slug**: hàm `make_slug()` riêng (đặt trong `src/normalize.py` hoặc module mới), test kỹ:
- Bỏ dấu tiếng Việt (chú ý `đ` → `d`), chữ thường, ký tự khác chữ/số → `-`, gộp `-` liên tiếp.
- Bỏ tiền tố "nhà thờ", "giáo xứ", "giáo họ" ở đầu tên (`norm_name` đã có logic tương tự, tái sử dụng).
- Trùng tên → thêm tên giáo phận (`tan-dinh-sai-gon`); vẫn trùng → thêm phường/xã; cuối cùng thêm `-2`, `-3`
  theo thứ tự `church_id` (để chạy lại cho ra cùng kết quả).
- Tuỳ chọn: `data/processed/church_slugs_overrides.csv` (`church_id, slug`) để giữ link cũ khi dữ liệu đổi.

**1.2 Nhóm lịch cho giao diện**: hàm mới `schedule_summary(by_day)` (ví dụ trong `src/nearby.py` hoặc
`src/schedule.py`), **không sửa** `schedule_groups` của chatbot. Trả về danh sách `{key, label, times}`:
- T2–T7 giống hệt → một nhóm `key="weekday"`, nhãn "Ngày thường".
- T2–T6 giống hệt, T7 khác → `weekday` "Ngày thường" + `key="saturday"` "Thứ Bảy".
- Còn lại → nhóm theo `schedule_groups` như cũ (`key="other"`).
- Chúa Nhật luôn tách riêng: `key="sunday"`, nhãn "Chúa Nhật".
- Thứ không có lễ: không tạo dòng (khác với "giống nhau"; T2–T6 phải **cùng có lễ** và cùng giờ).

**1.3 `/api/churches/nearby`** (`church_json`): thêm `slug`, `summary` (kết quả 1.2). Giữ `schedule` cũ nếu chat
hoặc chỗ khác còn dùng, nếu không thì bỏ. Payload nhỏ gọn: bỏ `email`, `website`, `mass_url`, `parish_url`, `address`
khỏi API này nếu frontend trang chủ không còn dùng (danh sách bên trái vẫn dùng `address`, giữ lại).

**1.4 API mới `GET /api/churches/{slug}`**: 404 với thông báo tiếng Việt nếu không có. Trả về:
`id, slug, name, parish_name, diocese, deanery, address, lat, lon, patron, founded, history, phone, email, website,
parish_url, mass_url, mass_note, summary (đủ các nhóm), next_mass, photos [{url, credit, page_url}],
nearby [{slug, name, distance_km, next_mass}]` (5 nhà thờ gần nhất trong 5 km, bỏ chính nó, dùng `within_radius`).
Hỗ trợ `?at=` giống API nearby để thử thời điểm khác.

**1.5 Route trang** (đặt **trước** `app.mount("/")`):
- `GET /nha-tho/{slug}` → trả `static/church.html`. Nên thay sẵn `<title>`, `og:title`, `og:description`,
  `og:image` (ảnh đầu tiên nếu có) bằng dữ liệu thật để link chia sẻ qua Zalo/Facebook có xem trước; **escape HTML**
  mọi giá trị. Slug không tồn tại vẫn trả trang (status 404) để JS hiện thông báo "Không tìm thấy nhà thờ này" kèm
  link về bản đồ.
- `GET /de-nghi-cap-nhat` → `static/request.html` (trang chờ, Bước 7). Không tạo `/quan-tri` ở plan này:
  `/quan-tri` để dành cho trang duyệt của admin trong `docs/plan_quan_tri.md`.
- Static mount hiện là `/`, nên đường dẫn CSS/JS trong `church.html` phải là **tuyệt đối** (`/css/style.css`,
  `/js/...`), không dùng đường dẫn tương đối.

**1.6 Bỏ tìm địa chỉ**: xoá form và code gọi `/api/geocode` ở frontend. **Giữ** `server/nominatim.py`, endpoint và
test `tests/test_nominatim.py` (không gây hại, có thể dùng lại sau). Ghi chú điều này trong commit.

**1.7 Test** (`tests/`): `make_slug` (dấu, `đ`, tiền tố, trùng tên, ổn định khi chạy lại), `schedule_summary`
(T2–T7 giống, T2–T6 giống + T7 khác, lịch lẻ, thiếu một thứ, chỉ có Chúa Nhật), API chi tiết (200, 404, `nearby`
không chứa chính nó, `photos` rỗng khi chưa có ảnh), route `/nha-tho/{slug}` trả HTML có title đã escape,
`/de-nghi-cap-nhat` trả 200. Mở rộng `tests/test_api.py` theo mẫu có sẵn.

### Bước 2. CSS chung và token

- Viết lại khối `:root` theo mục "Hệ thống thiết kế"; rà toàn bộ `style.css` thay `--radius`.
- Tách CSS: giữ `style.css` cho phần dùng chung (token, nút, chat, popup), thêm `css/church.css` cho trang chi tiết.
  Không có bước build nên chỉ là thêm `<link>`.
- Popup Leaflet: bo `--r-md`, padding 16px, nút đóng tròn 32px.
- Giữ focus rõ ràng (`:focus-visible`), kiểm tra tương phản các màu mới.

### Bước 3. Trang chủ (bản đồ)

**3.1 Bản đồ nền nhạt** (`static/js/map.js`):
- Dùng CARTO basemap (miễn phí cho dự án phi thương mại, bắt buộc ghi nguồn):
  - zoom ≤ 13: `https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png` (Positron, rất ít chi tiết)
  - zoom ≥ 14: `https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png` (Voyager, rõ đường hơn
    để đi tới nhà thờ)
  - Đổi lớp theo sự kiện `zoomend`. Thuộc tính: `© OpenStreetMap contributors © CARTO`. `subdomains: "abcd"`,
    `maxZoom: 20`, giữ `referrerPolicy` như hiện tại.
  - Nếu tile CARTO lỗi liên tục (sự kiện `tileerror`, ví dụ ≥ 5 lần) thì quay về tile OSM hiện tại.
  - Kiểm tra điều khoản hiện hành của CARTO trước khi làm; nếu không còn phù hợp thì báo người dùng.
- Ghim nhà thờ: giữ hình dáng, ghim nhỏ đi một chút khi zoom ≤ 13 (class theo zoom) để đỡ rối.
- Chú thích (legend): thêm "Nhà thờ đã lưu" nếu ghim có đánh dấu (xem 5.2); bo `--r-md`.

**3.2 Chỉ đường bằng Google Maps**: `https://www.google.com/maps/dir/?api=1&destination=<lat>,<lon>` mở tab mới
(`rel="noopener noreferrer"`). Không truyền `origin`: Google tự dùng vị trí thật của người dùng (đúng cả khi họ chỉ
ghim vị trí giả định để xem). Trên điện thoại link này tự mở app Google Maps. Dùng chung một hàm
`directionsUrl(lat, lon)` trong `format.js` cho popup và trang chi tiết.

**3.3 Popup rút gọn** (`static/js/popup.js`), theo thứ tự:
```
┌───────────────────────────────────┐
│ Nhà thờ Tân Định              [×] │  tên, 20px đậm
│ Giáo xứ Tân Định · cách 1,2 km    │  chữ phụ (khoảng cách tính từ GPS hoặc ghim)
│ ┌───────────────────────────────┐ │
│ │ Lễ lúc 17:30, còn 45 phút     │ │  chỉ khi có lễ trong 2 giờ tới (nền --upcoming-faint)
│ └───────────────────────────────┘ │
│ Ngày thường   5:00 · 6:15 · 17:30 │
│ Chúa Nhật     5:00 · 6:15 · 7:30… │
│ Giờ lễ có thể thay đổi theo lịch  │  chữ nhỏ 14px, --muted
│ phụng vụ, nên xem lại thông báo   │
│ của giáo xứ.                      │
│ (Chỉ đường)   (Xem chi tiết)      │  nút pill: phụ / chính
└───────────────────────────────────┘
```
- "Ngày thường" lấy nhóm `key="weekday"`; không có nhóm đó (lịch lẻ) thì hiện dòng "Ngày thường: xem lịch đủ ở
  trang chi tiết". Không có lễ Chúa Nhật thì bỏ dòng đó. Không hiện dòng "Thứ Bảy" trong popup.
- Chúa Nhật nhiều giờ: hiện tối đa 6 giờ, còn lại "+ 3 giờ khác".
- Bỏ khỏi popup: địa chỉ, liên hệ, "Trang giáo xứ", "Nguồn giờ lễ" (chuyển sang trang chi tiết).
- Tên giáo xứ chỉ hiện khi khác tên nhà thờ (tránh "Nhà thờ Tân Định / Giáo xứ Tân Định" lặp ý); nếu cần quyết định
  khác thì hỏi người dùng.
- Câu lưu ý chính xác: **"Giờ lễ có thể thay đổi theo lịch phụng vụ, nên xem lại thông báo của giáo xứ."**
  Dùng cùng câu ở trang chi tiết.
- "Xem chi tiết" → `/nha-tho/<slug>`. Trước khi đi, lưu vị trí hiện tại vào `sessionStorage` (`lastLocation`) để
  trang chi tiết hiện "Cách bạn X km" và nút quay lại khôi phục đúng vị trí/bán kính.
- Danh sách kết quả bên trái: giữ tên, khoảng cách, địa chỉ, lễ kế tiếp; bo `--r-xs`; thêm cờ vàng nhỏ nếu đã lưu.

**3.4 Ghim vị trí (thay ô địa chỉ)**: thanh trên còn: thương hiệu | "Tìm nhà thờ gần tôi" (chính) | "Ghim vị trí" (phụ).
- Bấm "Ghim vị trí" → vào chế độ ghim:
  - Một ghim lớn màu `--user` cố định ở **giữa bản đồ** (phần tử HTML đè lên bản đồ, `pointer-events: none`),
    đầu ghim chỉ đúng tâm bản đồ.
  - Thanh dưới bản đồ (bo `--r-lg`, bóng nổi): chữ "Kéo bản đồ để đặt ghim vào vị trí bạn muốn",
    nút "Tìm quanh đây" (chính) và "Hủy" (phụ).
  - Khi đang kéo (`movestart`) ghim nhấc lên ~8px và bóng dưới chân nhỏ lại; thả tay (`moveend`) ghim hạ xuống.
  - Ẩn popup, danh sách giữ nguyên cho tới khi bấm "Tìm quanh đây".
  - Vào chế độ ghim: nếu đã có vị trí thì bắt đầu từ đó, nếu chưa thì từ tâm bản đồ hiện tại. Zoom tối thiểu 15 để
    đặt cho chính xác.
- "Tìm quanh đây" → `searchAround(center.lat, center.lng, { label: "Vị trí đã ghim" })`, thoát chế độ ghim.
  Marker người dùng cho vị trí ghim dùng hình ghim (khác chấm xanh của GPS) để người dùng biết đây không phải vị trí
  thật. Bấm lại "Ghim vị trí" để chỉnh.
- Phím Esc = Hủy. Chế độ ghim phải dùng được bằng bàn phím: Leaflet cho phép di chuyển bản đồ bằng phím mũi tên
  khi bản đồ được focus; thêm hướng dẫn vào thanh dưới cho người dùng bàn phím.
- Thông báo trạng thái: sửa các câu đang nhắc "nhập địa chỉ" (`GEO_ERRORS`, `showIntro`, cảnh báo sai số GPS, thông
  báo 0 kết quả nhắc "địa chỉ khác ở TP.HCM") thành hướng dẫn dùng "Ghim vị trí", bỏ nhắc riêng TP.HCM vì dữ liệu
  đã có 8 giáo phận.
- Mobile (≤ 860px): hai nút trên một hàng, chia đôi chiều ngang.

### Bước 4. Trang thông tin nhà thờ `static/church.html` + `static/js/church.js`

Bố cục một cột, rộng tối đa 760px, căn trái, canh giữa trang. Thứ tự các mục:

```
┌──────────────────────────────────────────────┐
│ ‹ Về bản đồ                 Catholic Near Me  │  thanh trên gọn
├──────────────────────────────────────────────┤
│ ┌──────────────────────────────────────────┐ │
│ │              ẢNH BÌA (16:9)              │ │  4.2, bo --r-lg
│ └──────────────────────────────────────────┘ │
│  ▫ ▫ ▫  ảnh nhỏ          Ảnh: giaoduong.com  │
│ Nhà thờ Tân Định                              │  34px
│ Giáo xứ Tân Định, Tổng Giáo phận Sài Gòn      │
│ 289 Hai Bà Trưng, … · Cách bạn 1,2 km         │
│ (Chỉ đường) (⚑ Lưu) (Sao chép link)           │  4.1
├──────────────────────────────────────────────┤
│ Giờ Thánh lễ                                  │  4.3
│ Lễ lúc 17:30, còn 45 phút                     │
│ Ngày thường  …   Thứ Bảy …   Chúa Nhật …      │
│ ghi chú mass_note · Nguồn giờ lễ              │
│ Giờ lễ có thể thay đổi theo lịch phụng vụ…    │
│ (Cập nhật & báo cáo giờ lễ)                   │
├──────────────────────────────────────────────┤
│ Giờ giải tội & chầu Thánh Thể                 │  4.4
├──────────────────────────────────────────────┤
│ Lược sử & thông tin giáo xứ                   │  4.5
├──────────────────────────────────────────────┤
│ Câu hỏi thường gặp  [chip] [chip] [chip]      │  4.6
├──────────────────────────────────────────────┤
│ Nhà thờ lân cận                               │  4.7
├──────────────────────────────────────────────┤
│ Khi đến nhà thờ                               │  4.9 (mục cố định)
└──────────────────────────────────────────────┘
                                   (Hỏi giờ lễ)   nút chat nổi
```
Trên màn hình rộng ≥ 1100px có thể đặt "Giờ Thánh lễ" và "Lược sử" thành hai cột; không bắt buộc.

- **4.1 Đầu trang**: `<h1>` tên nhà thờ; giáo xứ + giáo phận; địa chỉ; "Cách bạn X km" chỉ khi có `lastLocation`.
  Nút: "Chỉ đường" (Google Maps, 3.2), "Lưu" / "Đã lưu" (5.1), "Sao chép link" (5.3).
  "‹ Về bản đồ" → `/` và khôi phục vị trí từ `sessionStorage` (trang chủ đọc `lastLocation` khi tải: có thì tự
  `searchAround`, không thì như hiện tại).
- **4.2 Ảnh**: lấy `photos` từ API (bảng `church_photos` của `docs/plan_anh_nha_tho.md`, tối đa 3, vị trí 1 là ảnh
  bìa). Ảnh bìa `loading="eager"`, ảnh nhỏ `loading="lazy"`; bấm ảnh nhỏ để đổi ảnh bìa (không cần lightbox).
  `alt` = "Nhà thờ <tên>". **Bắt buộc dòng ghi nguồn** dưới ảnh đang hiển thị: "Ảnh: <credit>" link về `page_url`
  (điều khoản của giaoduong; ảnh thêm tay có thể có nguồn khác nên không ghi cứng "giaoduong.com"). Không có
  `page_url` thì chỉ hiện chữ. Nếu API trả `width/height` thì dùng để đặt khung ảnh. Không có ảnh, hoặc ảnh lỗi (`onerror`) → hình minh họa SVG đơn giản (mặt tiền nhà thờ nét mảnh màu
  `--accent` trên nền `--accent-faint`), không ghi nguồn. Đặt `width/height` hoặc `aspect-ratio` để trang không nhảy.
- **4.3 Giờ Thánh lễ**: lễ kế tiếp (nếu trong 2 giờ tới, cùng kiểu popup); bảng đủ các nhóm của `summary`
  (Ngày thường, Thứ Bảy, Chúa Nhật, các dòng lẻ); `mass_note` nếu có; link "Nguồn giờ lễ" (`mass_url`); câu lưu ý
  lịch phụng vụ; nút phụ **"Đề nghị cập nhật giờ lễ"** → `/de-nghi-cap-nhat?church=<slug>&muc=gio-le`.
  Nếu API trả `updated_at` (có sau khi làm `docs/plan_quan_tri.md`) thì hiện thêm "Cập nhật ngày …, theo đề nghị
  của người dùng, đã được kiểm duyệt."; không có thì bỏ qua.
- **4.4 Giờ giải tội & chầu Thánh Thể**: hai dòng "Giờ giải tội", "Chầu Thánh Thể", hiện "Chưa có thông tin".
  Dưới cùng: "Thông tin chưa đúng hoặc còn thiếu? Gửi đề nghị cập nhật, không cần tài khoản." + nút
  "Đề nghị cập nhật" → `/de-nghi-cap-nhat?church=<slug>&muc=giai-toi`. Viết code sao cho sau này API trả thêm
  `confession`/`adoration` thì chỉ cần hiện ra (đọc trường nếu có, không có thì "Chưa có thông tin").
- **4.5 Lược sử & thông tin giáo xứ**: danh sách định nghĩa (`<dl>`), **chỉ hiện dòng có dữ liệu**: Bổn mạng, Năm
  thành lập, Giáo hạt, Giáo phận, Điện thoại (`tel:`), Email, Website, Trang giáo xứ. Đoạn "Lược sử": `history` nếu
  có; không có thì "Chưa có thông tin lược sử." + link "Đề xuất bổ sung" → `/de-nghi-cap-nhat?church=<slug>&muc=luoc-su`.
- **4.6 Câu hỏi thường gặp**: chip pill, nội dung theo mẫu có tên nhà thờ, ví dụ:
  - "Chúa Nhật nhà thờ <tên> có lễ mấy giờ?"
  - "Hôm nay nhà thờ <tên> còn lễ nào không?"
  - "Tối ngày thường nhà thờ <tên> có lễ lúc mấy giờ?"
  - "Thứ Bảy nhà thờ <tên> có lễ chiều không?"

  Bấm chip → mở cửa sổ chat và tự gửi câu đó (xem 4.8). **Trước khi chốt danh sách, thử từng câu với chatbot thật
  trên 3–4 nhà thờ** (có tên trùng/gần giống); câu nào chatbot trả lời sai hoặc không hiểu thì bỏ hoặc sửa, ghi lại
  kết quả trong commit/PR.
- **4.7 Nhà thờ lân cận**: tối đa 5 mục từ `nearby`: tên, khoảng cách tính từ nhà thờ này, "Lễ lúc … còn …" nếu có.
  Mỗi mục là link sang `/nha-tho/<slug>` khác. Viền `--line`, bo `--r-md`, không bóng. Không có → "Không có nhà thờ
  nào khác trong bán kính 5 km."
- **4.8 Chat trên trang chi tiết**: tái sử dụng `chat.js`:
  - Tách phần HTML của chat thành hàm dựng (`mountChat()`), hoặc copy y nguyên khối markup vào `church.html`; ưu
    tiên dựng bằng JS để không lặp markup ở hai file.
  - Thêm API công khai, ví dụ `export function askInChat(question)` (mở panel + gửi) hoặc sự kiện
    `document.dispatchEvent(new CustomEvent("chat:ask", { detail: { question } }))`.
  - Trên trang chi tiết, gửi kèm vị trí nhà thờ (`lat/lon`) làm vị trí ngữ cảnh để câu "gần đây" có nghĩa.
  - Phiên chat (`sessionStorage`) dùng chung giữa hai trang là được.
- **4.9 Khi đến nhà thờ** (mục cố định, nội dung tĩnh trong HTML). Giọng văn **thân thiện, mời gọi**, không ra
  lệnh. **Người dùng đã duyệt nội dung này ngày 2026-11-30, dùng nguyên văn:**

  Đoạn mở đầu: "Lần đầu đến nhà thờ? Vài điều nhỏ dưới đây giúp bạn thấy thoải mái và cùng mọi người giữ không khí
  trang nghiêm."
  1. Mặc gọn gàng, kín đáo một chút: áo có tay, quần hoặc váy dài qua gối là vừa đẹp.
  2. Đến sớm khoảng 10–15 phút để kịp gửi xe và tìm chỗ ngồi.
  3. Nhớ chuyển điện thoại sang chế độ im lặng nhé.
  4. Trong nhà thờ, mọi người thường nói nhỏ và không ăn uống hay hút thuốc.
  5. Muốn chụp ảnh? Bạn có thể chụp trước hoặc sau thánh lễ, nhớ tắt đèn flash; trong giờ lễ thì nên cất máy.
     Một số giáo xứ không cho chụp, nếu chưa chắc hãy hỏi ban quản lý giáo xứ.
  6. Đến lúc rước lễ, nếu bạn không phải người Công giáo, bạn có thể ngồi tại chỗ, hoặc lên khoanh tay trước ngực
     để linh mục ban phép lành (tùy nơi).
  7. Nếu bạn là người Công giáo: nhớ giữ chay một giờ trước khi rước lễ.
  8. Gửi xe đúng chỗ để cổng và lối đi luôn thông thoáng.
  9. Đi cùng bé nhỏ? Không sao cả. Nếu bé quấy, bạn có thể bế bé ra phía sau một lát.

  Câu kết: "Nhà thờ luôn chào đón mọi người, kể cả khi bạn không theo đạo."
- **Lỗi/trống**: slug không có → "Không tìm thấy nhà thờ này. Có thể đường dẫn đã cũ." + nút "Về bản đồ".
  API lỗi → "Không tải được thông tin nhà thờ. Kiểm tra kết nối rồi tải lại trang." Có trạng thái đang tải (khung
  xương đơn giản, không nhấp nháy khi bật giảm chuyển động).
- `<title>`: "<Tên nhà thờ> – Giờ lễ | Catholic Near Me". Dùng thẻ ngữ nghĩa: `<main>`, mỗi mục là `<section>` có
  `<h2>`.

### Bước 5. Lưu và chia sẻ

**5.1 Lưu (cờ vàng)**: module mới `static/js/saved.js`:
- `localStorage` khoá `cnm-saved-churches`: mảng `{ church_id, slug, name, saved_at }`. Lưu `church_id` vì ổn định
  hơn slug; khi mở dùng slug, nếu 404 thì thử tìm lại theo `church_id` (thêm `GET /api/churches/by-id/{church_id}`
  hoặc cho API chi tiết nhận cả hai). Bọc `try/catch` như cách `app.js` đang làm với localStorage.
- Hàm: `isSaved`, `toggleSaved`, `listSaved`, và sự kiện `storage` để đồng bộ giữa các tab.
- Nút trên trang chi tiết: biểu tượng lá cờ; chưa lưu = cờ viền, chữ "Lưu"; đã lưu = cờ tô `--saved`, chữ "Đã lưu",
  `aria-pressed="true"`. Thông báo ngắn (toast, `role="status"`): "Đã lưu nhà thờ" / "Đã bỏ lưu".
- **Popup không có nút lưu** (đã chốt).

**5.2 Mục "Nhà thờ đã lưu" ở trang chủ**: panel bên trái có hai tab "Kết quả" | "Đã lưu (n)" (dùng
`role="tablist"`, đổi tab bằng phím mũi tên). Tab "Đã lưu": danh sách tên, bấm vào → trang chi tiết; nút bỏ lưu
trên từng dòng. Trống → "Chưa lưu nhà thờ nào. Mở trang một nhà thờ và bấm Lưu để thêm vào đây."
Ghim của nhà thờ đã lưu trên bản đồ có thêm cờ vàng nhỏ ở góc.

**5.3 Sao chép link**: `navigator.clipboard.writeText(location.origin + "/nha-tho/" + slug)`; không dùng được
clipboard thì hiện ô chữ có sẵn link đã chọn sẵn để người dùng tự sao chép. Toast: "Đã sao chép link".

### Bước 6. Animation (vừa phải, theo thao tác)

Tất cả dùng CSS `transition`/`@keyframes` hoặc Web Animations, thời lượng 150–350ms, easing
`cubic-bezier(.2,.8,.2,1)`. Không thêm thư viện.

| Khi nào | Hiệu ứng |
|---|---|
| Có kết quả tìm (một lần mỗi lần tìm) | Vòng bán kính lan từ tâm ra (scale 0.6 → 1, opacity), ghim rơi nhẹ xuống từng cái (lệch 20ms/ghim, tối đa 400ms tổng). **Không** chạy lại khi tự làm mới mỗi 60 giây |
| Ghim đỏ (lễ sắp diễn ra) | Vòng sáng mờ lan ra quanh chân ghim, chu kỳ 2.4s, nhẹ |
| Mở popup | Phóng từ 0.96 → 1 + mờ dần vào, gốc ở mũi tên |
| Chế độ ghim | Ghim nhấc lên khi kéo, hạ xuống khi thả (3.4) |
| Bấm Lưu | Cờ bật nhẹ (scale 1 → 1.15 → 1) và đổi màu |
| Toast | Trượt lên từ dưới, tự ẩn sau 2.5s |
| Đổi ảnh bìa | Mờ chéo 200ms |
| Mở chat | Giữ như hiện có, chỉ chỉnh bo góc |

Không làm hiệu ứng "trượt lên khi cuộn" cho từng mục ở trang chi tiết. Khi `prefers-reduced-motion: reduce`: tắt
hết keyframes và nhịp ghim đỏ, chỉ đổi trạng thái tức thì (mở rộng khối `@media` đã có ở `style.css` dòng ~327).

### Bước 7. Trang chờ đề nghị cập nhật `static/request.html`

Trang đơn giản, cùng token: tiêu đề "Đề nghị cập nhật thông tin nhà thờ", đoạn "Tính năng này đang được phát triển.
Sau này bạn có thể gửi đề nghị cập nhật giờ lễ, giờ giải tội, chầu Thánh Thể và lược sử mà không cần tài khoản;
thông tin sẽ được kiểm duyệt trước khi hiển thị." Nếu có `?church=<slug>` thì hiện tên nhà thờ (gọi API chi tiết)
và link quay lại trang đó. Không có form, không gửi dữ liệu. `docs/plan_quan_tri.md` sẽ thay trang này bằng form thật
(cùng tên file, cùng đường dẫn).

### Bước 8. Kiểm tra

- `chatbot/.venv/Scripts/python.exe -m pytest` xanh hết (kể cả test mới ở 1.7).
- Mở preview "catholic-near-me" (`.claude/launch.json`), kiểm tra bằng công cụ trình duyệt:
  - Trang chủ: GPS bị từ chối → thông báo hướng tới "Ghim vị trí"; chế độ ghim (kéo, Tìm quanh đây, Hủy, Esc);
    popup đúng nội dung và câu lưu ý; nhãn "Ngày thường" đúng 3 trường hợp; bản đồ nền đổi ở zoom 13/14; Chỉ đường mở
    đúng URL Google Maps; tab Đã lưu.
  - Thử giờ khác bằng `?at=2026-11-29T16:30` (Chúa Nhật) để thấy ghim đỏ và đếm ngược.
  - Trang chi tiết: nhà thờ có đủ dữ liệu, nhà thờ thiếu gần hết dữ liệu, slug sai (404), có/không có ảnh, chip câu
    hỏi → chat trả lời, Lưu/Bỏ lưu, Sao chép link, Về bản đồ khôi phục vị trí.
  - `/de-nghi-cap-nhat` có và không có `?church=`; ba nút ở mục 4.3, 4.4, 4.5 dẫn đúng `muc`.
  - Kích thước 375×812 (mobile) và desktop; bàn phím (Tab qua mọi nút, focus thấy rõ); giảm chuyển động.
  - Console không lỗi; xem request tile CARTO thành công.
- Chụp màn hình trang chủ, popup, chế độ ghim, trang chi tiết (desktop + mobile) gửi người dùng.

## Thứ tự làm và commit gợi ý

Mỗi bước một commit tiếng Việt, có thể dừng giữa chừng mà web vẫn chạy:
1. Bước 1 (backend + test) → 2. Bước 2 (token CSS) → 3. Bước 3.1–3.3 (bản đồ nền, Google Maps, popup) →
4. Bước 3.4 (ghim vị trí, bỏ ô địa chỉ) → 5. Bước 4 + 7 (trang chi tiết, trang chờ đề nghị cập nhật) → 6. Bước 5 (lưu, chia
sẻ) → 7. Bước 6 (animation) → 8. Bước 8 (kiểm tra, sửa lỗi).
Làm trên nhánh mới (không làm trên `main`), không push khi chưa được người dùng cho phép.

## Ngoài phạm vi lần này

- Form đề nghị cập nhật có lưu dữ liệu, xác nhận email, trang duyệt của admin, giờ giải tội/chầu: thuộc
  `docs/plan_quan_tri.md` (làm sau Bước 1 của plan này).
- Cào bài lược sử giáo xứ (nên là một plan dữ liệu riêng).
- Gom cụm ghim (người dùng chọn chỉ đổi nền nhạt).
- Thu thập ảnh (thuộc `docs/plan_anh_nha_tho.md`).
- Sửa phần chatbot đang giả định dữ liệu chỉ có Sài Gòn (`src/db.py` `CITY_ALIASES`, `DIOCESE_ALIASES`,
  `SCOPE_NOTE`). Ghi nhận: sau khi gộp 8 giáo phận, chatbot có thể trả lời sai câu hỏi theo giáo phận; nên làm plan
  riêng. Báo người dùng khi giao.

## Những điểm người thực hiện cần hỏi lại người dùng nếu gặp

- File gộp không có cột giáo phận, hoặc các cột `patron/founded/deanery_name` gần như trống.
- Điều khoản CARTO không còn cho dùng miễn phí.
- Chatbot trả lời sai phần lớn câu hỏi thường gặp mẫu.
