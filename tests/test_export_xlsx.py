"""Xuất CSV enriched sang xlsx. Chỉ ghi vào thư mục tạm."""
import pytest
from openpyxl import load_workbook

from scripts import export_xlsx as ex

HEADER = "church_id,display_name,icath_parish_address,deanery_name,latitude,longitude,day_of_week,mass_time\n"


def test_export_two_sheets_and_counts(tmp_path):
    src = tmp_path / "icatholic_x_churches_enriched.csv"
    src.write_text(HEADER
                   + "icath:a,Nhà thờ A,1 Lê Lợi,H1,10.5,106.7,Sunday,7:00\n"
                   + "icath:a,Nhà thờ A,1 Lê Lợi,H1,10.5,106.7,Sunday,17:00\n"
                   + "icath:b,Nhà thờ B,,H2,,,,\n", encoding="utf-8-sig")
    s = ex.export(src, tmp_path)
    assert s == {"rows": 3, "churches": 2, "any": 1, "Địa chỉ": 1, "Tọa độ": 1, "Ngày lễ": 1, "Giờ lễ": 1}
    wb = load_workbook(tmp_path / "icatholic_x_churches_enriched.xlsx")
    assert wb.sheetnames == ["du_lieu", "thong_ke"]
    d = wb["du_lieu"]
    assert d["E2"].value == 10.5 and d["E4"].value is None  # tọa độ là số, ô trống là trống thật
    t = wb["thong_ke"]
    row = ex.DETAIL_ROW + 1  # chỉ liệt kê nhà thờ còn thiếu: B, không có A
    assert t.cell(row, 2).value == "icath:b" and t.cell(row + 1, 2).value is None
    assert [t.cell(ex.DETAIL_ROW, j).value for j in range(7, 11)] == ["Địa chỉ", "Tọa độ", "Ngày lễ", "Giờ lễ"]
    assert t.cell(row, 7).value.startswith('=IF(COUNTIFS(du_lieu!$A$2:$A$4,$B14,du_lieu!$C$2:$C$4,"<>")=0,"Thiếu"')
    assert t.cell(ex.DETAIL_ROW, 11).value == "Dòng thiếu (du_lieu)"
    assert t.cell(row, 11).value == "dòng 4: địa chỉ, tọa độ, ngày lễ, giờ lễ"
    assert t["D5"].value == "=COUNTBLANK(du_lieu!$C$2:$C$4)"


def test_missing_rows_text():
    assert ex.spans([305, 306, 307, 410]) == "305–307, 410"
    blank = {"Địa chỉ": [], "Tọa độ": [5, 6], "Ngày lễ": [6], "Giờ lễ": [6]}
    assert ex.missing_rows(blank) == "dòng 5–6: tọa độ; dòng 6: ngày lễ, giờ lễ"
    assert ex.missing_rows({"Địa chỉ": []}) is None


def test_partly_missing_church_is_listed(tmp_path):
    src = tmp_path / "p_enriched.csv"
    src.write_text(HEADER + "icath:a,A,1 Lê Lợi,H,10.5,106.7,Sunday,7:00\n"
                   + "icath:a,A,,H,10.5,106.7,Monday,5:00\n", encoding="utf-8-sig")
    s = ex.export(src, tmp_path)
    assert s["any"] == 1 and s["Địa chỉ"] == 0  # được liệt kê, nhưng không tính là thiếu hẳn địa chỉ
    t = load_workbook(tmp_path / "p_enriched.xlsx")["thong_ke"]
    assert t.cell(ex.DETAIL_ROW + 1, 11).value == "dòng 3: địa chỉ"


def test_refuses_overwritten_csv(tmp_path):
    src = tmp_path / "bad.csv"
    src.write_text("Thống kê nhà thờ thiếu dữ liệu,,\n", encoding="utf-8-sig")
    with pytest.raises(ValueError):
        ex.export(src, tmp_path)
