"""Xuất các dataset *_enriched.csv sang Excel (.xlsx) để xem và thống kê, không ghi đè CSV.

Mỗi file xlsx có 2 sheet:
    du_lieu   toàn bộ dòng của CSV (tọa độ là số), cố định dòng tiêu đề, có bộ lọc
    thong_ke  thống kê địa chỉ / tọa độ / ngày lễ / giờ lễ còn thiếu:
              - tổng quan: mỗi trường bao nhiêu nhà thờ và bao nhiêu dòng còn thiếu
              - danh sách các nhà thờ còn thiếu ít nhất 1 mục: Có/Thiếu/Thiếu 1 phần từng mục, các dòng còn
                thiếu trong du_lieu (vd "dòng 305–306: địa chỉ, tọa độ"; ghi lúc xuất), dòng đầu/cuối, link nguồn
              Số liệu là công thức trỏ vào du_lieu: bổ sung dữ liệu trong Excel thì "Thiếu" tự thành "Có".
              Danh sách nhà thờ lấy lúc xuất; chạy lại script để cập nhật danh sách.
              Một nhà thờ "thiếu" một mục khi không dòng nào của nhà thờ đó có giá trị.

CSV vẫn là nguồn cho pipeline (merge_complete.py, build_db.py): sửa trong xlsx không chảy ngược về CSV.
Đừng lưu đè file .csv từ Excel khi workbook có nhiều sheet (CSV chỉ giữ sheet đang mở).

Chạy từ thư mục gốc dự án:
    python scripts\\export_xlsx.py                     # mọi data/interim/*_enriched.csv
    python scripts\\export_xlsx.py data/interim/x.csv  # một hoặc vài file
Đầu ra: data/xlsx/<tên file>.xlsx
"""
import csv
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent.parent
INTERIM = ROOT / "data" / "interim"
OUT_DIR = ROOT / "data" / "xlsx"

NUMERIC = {"latitude", "longitude"}
BOLD = Font(bold=True)
TITLE = Font(bold=True, size=14)
LINK = Font(color="0563C1", underline="single")
HEAD_FILL = PatternFill("solid", fgColor="DDEBF7")
MISS_FILL = PatternFill("solid", fgColor="FCE4D6")
MISS_FONT = Font(color="C00000", bold=True)
DETAIL_ROW = 13  # dòng tiêu đề danh sách nhà thờ trong sheet thong_ke


def read(path: Path) -> tuple[list[str], list[dict]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def value(field: str, v: str):
    if v == "":
        return None  # ô trống thật, để COUNTIFS(..., "<>") / COUNTBLANK nhận đúng
    if field in NUMERIC:
        try:
            return float(v)
        except ValueError:
            return v
    return v


def checks(fields: list[str]) -> list[tuple[str, list[str]]]:
    """Các mục thống kê -> cột nguồn. Tọa độ thiếu khi thiếu vĩ độ (kinh độ luôn đi cùng)."""
    addr = next((f for f in fields if f.endswith("_parish_address")), None)
    out = [("Địa chỉ", [addr] if addr else []), ("Tọa độ", ["latitude", "longitude"]),
           ("Ngày lễ", ["day_of_week"]), ("Giờ lễ", ["mass_time"])]
    return [(name, cols) for name, cols in out if all(c in fields for c in cols) and cols]


def churches(rows: list[dict], items: list[tuple[str, list[str]]]) -> list[dict]:
    """Mỗi church_id một mục theo thứ tự xuất hiện: dòng đầu/cuối trong du_lieu, số dòng, mục còn thiếu."""
    out: dict[str, dict] = {}
    for i, r in enumerate(rows, start=2):
        c = out.setdefault(r["church_id"], {"id": r["church_id"], "name": r["display_name"],
                                            "deanery": r.get("deanery_name", ""), "first": i, "n": 0,
                                            "has": set(), "blank": {name: [] for name, _ in items}, "url": ""})
        c["last"], c["n"] = i, c["n"] + 1
        c["url"] = c["url"] or r.get("parish_mass_time_url") or next(
            (r[f] for f in r if f.endswith("_parish_url") and r[f]), "")
        c["has"] |= {name for name, cols in items if r.get(cols[0])}
        for name, cols in items:
            if not r.get(cols[0]):
                c["blank"][name].append(i)
    for c in out.values():
        c["missing"] = [name for name, _ in items if name not in c["has"]]
    return list(out.values())


def spans(rows: list[int]) -> str:
    """[305, 306, 307, 410] -> '305–307, 410'."""
    out, start = [], None
    for k, r in enumerate(rows):
        if start is None:
            start = r
        if k + 1 == len(rows) or rows[k + 1] != r + 1:
            out.append(str(start) if start == r else f"{start}–{r}")
            start = None
    return ", ".join(out)


def missing_rows(blank: dict[str, list[int]]) -> str:
    """{mục: dòng trống} -> 'dòng 305–306: địa chỉ, tọa độ; dòng 305: giờ lễ' (gộp các mục trùng dòng)."""
    groups: dict[str, list[str]] = {}
    for name, rows in blank.items():
        if rows:
            groups.setdefault(spans(rows), []).append(name.lower())
    return "; ".join(f"dòng {r}: {', '.join(names)}" for r, names in groups.items()) or None


def autosize(ws, widths: dict[int, int]) -> None:
    for col, w in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = w


def head(ws, row: int, labels: list[str]) -> None:
    for j, h in enumerate(labels, start=1):
        c = ws.cell(row, j, h)
        c.font, c.fill = BOLD, HEAD_FILL


def export(csv_path: Path, out_dir: Path = OUT_DIR) -> dict:
    fields, rows = read(csv_path)
    if not fields or fields[0] != "church_id":
        raise ValueError(f"{csv_path.name}: cột đầu không phải church_id (file có bị Excel ghi đè không?)")
    items = checks(fields)
    wb = Workbook()

    # ---- du_lieu ----
    ws = wb.active
    ws.title = "du_lieu"
    ws.append(fields)
    for r in rows:
        ws.append([value(f, r.get(f, "")) for f in fields])
    head(ws, 1, fields)
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions
    autosize(ws, {i + 1: min(max(len(f) + 2, 10), 40) for i, f in enumerate(fields)})

    # ---- thong_ke ----
    n = len(rows) + 1
    col = {f: get_column_letter(i + 1) for i, f in enumerate(fields)}

    def rng(field: str) -> str:
        return f"du_lieu!${col[field]}$2:${col[field]}${n}"

    ids = rng("church_id")
    cs = churches(rows, items)
    miss = [c for c in cs if any(c["blank"].values())]  # thiếu hẳn hoặc thiếu ở một số dòng
    ts = wb.create_sheet("thong_ke")
    ts["A1"] = f"Thống kê địa chỉ, tọa độ, ngày giờ lễ còn thiếu – {csv_path.stem}"
    ts["A1"].font = TITLE
    ts["A2"] = ("Nhà thờ thiếu 1 mục = không dòng nào của nhà thờ có giá trị. "
                "Công thức trỏ vào sheet du_lieu: bổ sung dữ liệu ở đó thì số liệu và Có/Thiếu tự cập nhật.")

    first, last = DETAIL_ROW + 1, DETAIL_ROW + max(len(miss), 1)
    item_col = {name: get_column_letter(7 + k) for k, (name, _) in enumerate(items)}  # G, H, I, J
    head(ws=ts, row=4, labels=["Mục", "Cột nguồn", "Số nhà thờ thiếu", "Số dòng thiếu"])
    r = 5
    for name, cols in items:
        ts.cell(r, 1, name)
        ts.cell(r, 2, ", ".join(f"{col[c]} ({c})" for c in cols))
        ts.cell(r, 3, f'=COUNTIF({item_col[name]}{first}:{item_col[name]}{last},"Thiếu")')
        ts.cell(r, 4, f"=COUNTBLANK({rng(cols[0])})")
        r += 1
    ts.cell(r, 1, "Thiếu ít nhất 1 mục")
    ts.cell(r, 3, f'=COUNTIF(F{first}:F{last},">0")')
    ts.cell(r + 1, 1, "Tổng số nhà thờ / số dòng")
    ts.cell(r + 1, 3, len(cs))
    ts.cell(r + 1, 4, f"=COUNTA({ids})")
    for rr in range(5, r + 2):
        ts.cell(rr, 1).font = BOLD

    ts.cell(DETAIL_ROW - 1, 1, f"Danh sách nhà thờ còn thiếu ({len(miss)} lúc xuất file)").font = BOLD
    labels = ["STT", "church_id", "Tên nhà thờ", "Giáo hạt", "Số dòng", "Số mục thiếu",
              *[f"{name}" for name, _ in items], "Dòng thiếu (du_lieu)", "Dòng đầu", "Dòng cuối", "Link nguồn"]
    head(ts, DETAIL_ROW, labels)
    c_rows = 7 + len(items)  # cột "Dòng thiếu"
    c_first = c_rows + 1
    for i, c in enumerate(miss, start=first):
        a = f"$B{i}"
        ts.cell(i, 1, i - DETAIL_ROW)
        ts.cell(i, 2, c["id"])
        ts.cell(i, 3, c["name"])
        ts.cell(i, 4, c["deanery"] or None)
        ts.cell(i, 5, f"=COUNTIF({ids},{a})")
        ts.cell(i, 6, f'=COUNTIF(G{i}:{item_col[items[-1][0]]}{i},"Thiếu*")')  # cả "Thiếu 1 phần"
        for k, (name, cols) in enumerate(items):
            has = f'COUNTIFS({ids},{a},{rng(cols[0])},"<>")'
            ts.cell(i, 7 + k, f'=IF({has}=0,"Thiếu",IF({has}<COUNTIF({ids},{a}),"Thiếu 1 phần","Có"))')
        ts.cell(i, c_rows, missing_rows(c["blank"]))
        link = ts.cell(i, c_first, f'=HYPERLINK("#du_lieu!A{c["first"]}",{c["first"]})')
        link.font = LINK
        ts.cell(i, c_first + 1, c["last"])
        if c["url"]:
            u = ts.cell(i, c_first + 2, c["url"])
            u.hyperlink, u.font = c["url"], LINK
    if not miss:
        ts.cell(first, 2, "Không còn nhà thờ nào thiếu dữ liệu")
    end_col = get_column_letter(c_first + 2)
    ts.auto_filter.ref = f"A{DETAIL_ROW}:{end_col}{last}"
    ts.freeze_panes = f"A{first}"
    ts.conditional_formatting.add(f"G{first}:{item_col[items[-1][0]]}{last}",
                                  CellIsRule(operator="equal", formula=['"Thiếu"'], fill=MISS_FILL, font=MISS_FONT))
    ts.conditional_formatting.add(f"G{first}:{item_col[items[-1][0]]}{last}",
                                  CellIsRule(operator="equal", formula=['"Thiếu 1 phần"'], fill=MISS_FILL))
    widths = {1: 22, 2: 42, 3: 34, 4: 14, 5: 9, 6: 12}
    widths |= {7 + k: 10 for k in range(len(items))}
    widths |= {c_rows: 40, c_first: 10, c_first + 1: 10, c_first + 2: 55}
    autosize(ts, widths)
    ts.column_dimensions["B"].width = 42

    out_dir.mkdir(parents=True, exist_ok=True)
    wb.save(out_dir / f"{csv_path.stem}.xlsx")
    stats = {"rows": len(rows), "churches": len(cs), "any": len(miss)}
    stats |= {name: sum(1 for c in cs if name in c["missing"]) for name, _ in items}
    return stats


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:] if argv is None else argv
    paths = [Path(a) for a in args] or sorted(INTERIM.glob("*_enriched.csv"))
    bad = 0
    for p in paths:
        try:
            s = export(p)
        except ValueError as e:
            print(f"! bỏ qua {e}")
            bad += 1
            continue
        parts = ", ".join(f"{k.lower()} {v}" for k, v in s.items() if k not in ("rows", "churches", "any"))
        print(f"{p.stem}.xlsx: {s['churches']} nhà thờ, {s['rows']} dòng | thiếu: {parts}; ít nhất 1 mục {s['any']}")
    print(f"-> {OUT_DIR}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
