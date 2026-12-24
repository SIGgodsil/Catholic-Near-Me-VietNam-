# Cách cào dữ liệu nhà thờ và đưa lên web

Cập nhật 24/12/2026. Hiện có 2308 nhà thờ: Tổng Giáo phận Sài Gòn và 14 giáo phận.

## 1. Tóm tắt

Mỗi giáo phận đi qua năm bước:

```
i-catholic.org ──┐
                 ├─ ghép ─ bổ sung giaoduong.com ─ gộp ─ tạo DB ─ push main ─ trang thật
trang giáo phận ─┘
```

1. **Cào** i-catholic.org (nguồn chính) và trang riêng của giáo phận.
2. **Ghép** hai nguồn, soát giờ lễ và tọa độ.
3. **Bổ sung** chỗ còn trống từ giaoduong.com.
4. **Gộp** vào file dữ liệu chung `data/processed/catholic_churches_complete.csv`, rồi tạo `data/churches.db`.
5. **Push** lên nhánh `main`. Vercel tự cập nhật timnhathogantoi.id.vn.

Trong tài liệu này, "metadata" là file CSV chung ở bước 4. Web và chatbot đọc `churches.db`, được tạo từ file đó.

## 2. Nguồn dữ liệu

| Nguồn | Lấy gì | Cách đọc |
|---|---|---|
| i-catholic.org | Tên, địa chỉ, tọa độ, giờ lễ, giáo hạt của cả 27 giáo phận | HTML tĩnh, một script dùng chung |
| Trang giáo phận | Bổn mạng, năm thành lập, giờ lễ, địa chỉ; ít trang có tọa độ | Mỗi trang một script riêng |
| giaoduong.com | Địa chỉ, tọa độ, giờ lễ còn thiếu | JSON-LD trong trang, chỉ tải trang cần |
| Google Maps, OpenStreetMap | Đối chiếu tọa độ nghi sai hoặc còn trống | Tra từng nơi, ghi tay vào file `missing_coords` |

Trang giáo phận có hai kiểu:

- **Có API JSON công khai** (trang tự gọi khi mở): Nha Trang, Phú Cường, Mỹ Tho, Xuân Lộc, Phan Thiết, Vĩnh Long, Kon Tum. Nên tìm API trước, vì ít request và dữ liệu sạch hơn.
- **Chỉ có HTML**: Sài Gòn, Bà Rịa, Đà Lạt, Ban Mê Thuột, Long Xuyên, Đà Nẵng (đọc khối JSON-LD trong trang).

Ngoại lệ:

- **Sài Gòn** lấy từ tgpsaigon.net, không qua i-catholic.
- **Mỹ Tho** lấy giaophanmytho.net làm gốc, i-catholic chỉ bổ sung.
- **Cần Thơ** chỉ dùng i-catholic, chưa có script cho trang giáo phận.
- **Qui Nhơn**: gpquinhon.net chỉ có bài lược sử dạng văn xuôi, không có giờ lễ và tọa độ. Bổn mạng, ngày thành lập đọc tay vào bảng trong `scrape_gpquinhon.py`, script đối chiếu lại với bài gốc. Tọa độ sửa tay nằm ngay trong bảng của `enrich_icatholic_quinhon.py`, không dùng file `missing_coords`.
- **Kon Tum**: danh sách giáo xứ lấy từ API WordPress của giaophankontum.com, không có tọa độ, chỉ 35 nơi có giờ lễ. Tọa độ sửa tay cũng nằm trong bảng của `enrich_icatholic_kontum.py`. Nơi chỉ có trên trang giáo phận mang mã `gpkt:`; nơi nào chưa tìm được tọa độ thì ghi trong `icatholic_kontum_gpkt_match.csv` và chưa đưa lên web.
- **Đà Nẵng**: giaophandanang.org có đủ tọa độ, bổn mạng và giờ lễ cả tuần cho 65 giáo xứ, giáo họ; danh sách lấy từ `gpdn_church-sitemap.xml`. Giờ lễ ưu tiên trang giáo phận. Khi hai trang đặt điểm cách nhau quá 100 m, `enrich_icatholic_danang.py` dừng lại cho tới khi nơi đó được đối chiếu và ghi vào `COORD_NOTES`; script tự tạo luôn file `coord_review`.

## 3. Làm một giáo phận mới

Chạy từ thư mục gốc của dự án. Ví dụ dưới đây là Nha Trang (mã `nha-trang`).

### Bước 1: Cào hai nguồn

```powershell
$py = "chatbot\.venv\Scripts\python.exe"
& $py scripts\scrape_icatholic.py --list
& $py scripts\scrape_icatholic.py --diocese nha-trang
& $py scripts\scrape_gpnhatrang.py
```

- `--list` in ra mã của các giáo phận.
- Giáo phận mới cần viết `scrape_gp<tên>.py`; chép từ script của trang có cấu trúc gần giống nhất.
- Bản gốc được lưu trong `data/raw/`. Sửa cách đọc thì chạy lại với `--offline`, không phải tải lại.

### Bước 2: Ghép và soát

```powershell
& $py scripts\enrich_icatholic_nhatrang.py
```

Script ghép theo tên và giáo hạt. Nơi hai trang ghi tên khác nhau thì khai báo tay trong bảng `MANUAL`.

Lần chạy đầu tạo `data/interim/icatholic_nha-trang_missing_coords.csv`, liệt kê các nơi thiếu tọa độ. Điền `latitude`, `longitude`, ghi `gmaps_status` là `ok_tay` và nguồn vào `gmaps_note`, rồi chạy lại script. File này chỉ tạo một lần nên phần điền tay không bị mất.

Các file cần xem lại trước khi gộp:

| File trong `data/interim/` | Để xem |
|---|---|
| `icatholic_nhatrang_gpnt_match.csv` | Hai nguồn ghép đúng chưa, chỗ nào giờ lễ khác nhau |
| `icatholic_nha-trang_coord_review.csv` | Tọa độ đã thay, để trống hoặc còn nghi |

File `coord_review` được lập lúc soát tọa độ, chưa có script trong dự án tạo tự động. Giáo phận mới phải làm lại bước này.

### Bước 3: Xuất Excel, bổ sung từ giaoduong.com

Thêm giáo phận vào bảng `DIOCESES` trong `scripts/enrich_giaoduong.py`, rồi chạy:

```powershell
& $py scripts\export_xlsx.py data\interim\icatholic_nha-trang_churches_enriched.csv
& $py scripts\enrich_giaoduong.py --diocese nha-trang
& $py scripts\enrich_giaoduong.py --diocese nha-trang --offline --write-xlsx
```

Kết quả là `data/xlsx/icatholic_nha-trang_churches_enriched.xlsx`; ô lấy từ giaoduong.com tô vàng. **Bước gộp đọc chính file Excel này.** Nếu xuất lại Excel thì phải chạy lại lệnh cuối, không thì mất phần bổ sung.

### Bước 4: Gộp vào dữ liệu chung và tạo DB

Thêm tên giáo phận vào `DIOCESE_NAMES` trong `scripts/merge_complete.py`. **Tắt server web**, rồi chạy:

```powershell
Copy-Item data\churches.db data\churches_truoc.db
& $py scripts\merge_complete.py
& $py scripts\build_db.py
```

- Nhà thờ chưa có tọa độ không được gộp.
- Dòng của Sài Gòn giữ nguyên; các giáo phận khác được đọc lại từ file Excel của mình.
- Script dừng nếu trùng `church_id`, và cảnh báo nếu nhà thờ cũ bị mất.

**Giữ đường dẫn cũ.** Khi có nhà thờ mới trùng tên, đường dẫn cũ có thể đổi, ví dụ `cho-moi` thành `cho-moi-long-xuyen`. Lệnh sau in ra các dòng cần thêm vào `data/processed/church_slugs_overrides.csv`:

```powershell
& $py -c "import sqlite3; q=lambda f: dict(sqlite3.connect(f).execute('select church_id,slug from churches')); a=q('data/churches_truoc.db'); b=q('data/churches.db'); [print(c+','+a[c]) for c in a if b.get(c)!=a[c]]"
```

Thêm xong thì chạy lại `build_db.py`. Lệnh trên không in gì nữa là được; khi đó xóa `data\churches_truoc.db`.

### Bước 5: Cập nhật chữ, chạy test, đưa lên trang thật

Sửa số nhà thờ và số giáo phận ở:

- `src/bot.py`: `SCOPE_NOTE`
- `static/js/app.js`, `static/js/chat.js`: câu giới thiệu
- `server/nominatim.py`: `VIEWBOX`, nếu giáo phận nằm ngoài vùng đang ưu tiên

```powershell
& $py -m pytest
```

Chạy thử web bằng `scripts\run.ps1`, sau đó commit và push `main`. Push là lên thẳng trang thật. Kiểm tra tại <https://www.timnhathogantoi.id.vn/api/health>: trang này trả về số nhà thờ và danh sách giáo phận đang chạy.

## 4. Quy tắc chọn dữ liệu

- **Tọa độ quan trọng nhất.** Tọa độ sai tệ hơn để trống. Chỉ thay điểm của i-catholic khi có bằng chứng, ví dụ hai nguồn khác trùng nhau hoặc điểm cũ nằm xa hẳn địa chỉ. Coi chừng điểm đặt ở làng mang tên giáo xứ trong khi nhà thờ đã dời đi nơi khác (Kỳ Tân, Cù Và, Bàu Gốc ở Qui Nhơn), và điểm đặt ở tâm xã thay vì ở nhà thờ (nhiều nơi ở Kon Tum). Điểm trên giaoduong.com có khi chép nguyên từ trang giáo phận (Đà Nẵng), nên hai nơi này trùng nhau chưa phải là hai nguồn.
- **Giờ lễ:** thường giữ i-catholic, trang giáo phận chỉ điền chỗ trống. Riêng Nha Trang và Đà Nẵng ưu tiên trang giáo phận vì đầy đủ và mới hơn.
- **Giờ 0:00** trên i-catholic nghĩa là không có giờ, phải bỏ.
- **Bổn mạng, năm thành lập:** trang giáo phận thường đầy đủ hơn. Cách chọn của từng nơi ghi ở đầu script `enrich_*`.
- **giaoduong.com** chỉ điền chỗ trống, không ghi đè.
- **Lễ đầu tháng, giờ chầu, lễ dịp đặc biệt** không tính là giờ lễ hằng tuần.
- **Không lấy tên linh mục, giáo dân.**
- **`church_id` không được đổi**, vì đường dẫn và các đề nghị cập nhật đã duyệt đều bám vào nó.

## 5. Các cột chính của file chung

Mỗi giờ lễ là một dòng, nên một nhà thờ có nhiều dòng. Nhà thờ chưa có giờ lễ có một dòng để trống phần giờ.

| Cột | Ý nghĩa |
|---|---|
| `church_id` | Mã cố định, có tiền tố theo nguồn: `icath:`, `gpnt:`, `gpkt:`, `gppc:`, `gpmt:`, `tgpsg:`, `osm:`… |
| `display_name`, `diocese`, `deanery_name` | Tên hiển thị, giáo phận, giáo hạt |
| `tgpsg_parish_name`, `tgpsg_parish_address`, `tgpsg_parish_url` | Tên, địa chỉ, link nguồn. Tên cột có từ thời chỉ có Sài Gòn, nay dùng cho mọi giáo phận |
| `latitude`, `longitude` | Tọa độ |
| `day_of_week`, `mass_time`, `mass_note` | Thứ (`Monday`…`Sunday`), giờ, ghi chú |
| `patron`, `founded`, `phone` | Bổn mạng, thành lập, điện thoại |
| `parish_mass_time_url`, `gd_url` | Link nguồn giờ lễ, link giaoduong.com |
| `gmaps_*` | Dấu vết việc tìm và đối chiếu tọa độ |

Đề nghị cập nhật do người dùng gửi và đã được duyệt nằm ở kho riêng. `build_db.py` áp lại chúng lên trên dữ liệu cào, nên cào lại không làm mất.

## 6. Lưu ý khi cào

- **Tải chậm:** khoảng 1 request/giây, riêng gpquinhon.net là 4 giây (nhanh hơn trang chặn, trả lỗi 429), giaoduong.com là 6 giây. Xem `robots.txt` trước.
- **i-catholic.org** chỉ cho dùng cá nhân, phi thương mại khi chưa có đồng ý bằng văn bản. Liên hệ: contact@i-catholic.org.
- **giaoduong.com** yêu cầu ghi nguồn GIAODUONG.COM kèm link, không dùng cho quảng cáo hay thương mại.
- **Không đưa lên GitHub** HTML/JSON gốc có nguyên văn bài viết và cache Google Maps. `.gitignore` đã chặn các file hiện có; nguồn mới nhớ kiểm tra lại.
- **Giờ lễ hay sai nhất khi đọc máy.** Luôn viết test cho các kiểu ghi lạ, như "T2-T6", "4h45", "Thứ 7: 18:30".
