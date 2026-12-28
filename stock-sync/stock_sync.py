#!/usr/bin/env python3
"""스마트스토어 상품목록과 거래처 재고표를 대조해 할 일 목록(xlsx)을 만든다.

네이버에 아무것도 올리거나 바꾸지 않는다. 사용법은 README.md 참고.
"""
import argparse
import csv
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

SOLD_OUT, STOCK_CHANGE, REVIEW, SAME, NEW = "품절 의심", "재고 변경", "확인 필요", "변경 없음", "신규 후보"

COLORS = {
    "BLACK": ["블랙", "검정", "네로"], "WHITE": ["화이트", "아이보리", "크림"],
    "BLUE": ["블루", "네이비"], "BROWN": ["브라운", "카멜", "모카"],
    "BEIGE": ["베이지", "샌드"], "GREY": ["그레이", "회색"], "GREEN": ["그린", "카키"],
    "RED": ["레드", "버건디"], "PINK": ["핑크"], "YELLOW": ["옐로우", "옐로"],
    "ORANGE": ["오렌지"], "VIOLET": ["퍼플", "바이올렛", "라일락"],
    "SILVER": ["실버"], "GOLD": ["골드"], "MULTICOLOR": ["멀티컬러", "멀티"],
}
SUPPLIER_COLOR_ALIASES = {
    "GRAY": "GREY", "NAVY": "BLUE", "CREAM": "WHITE", "IVORY": "WHITE", "CAMEL": "BROWN",
    "PURPLE": "VIOLET", "LILAC": "VIOLET", "BURGUNDY": "RED", "KAKI": "GREEN", "KHAKI": "GREEN",
    "MULTICOLOUR": "MULTICOLOR",
}


# 거래처 표에 이탈리아어, 영어, 두 글자 코드가 섞여 있다
EU_ORIGINS = {
    "IT", "ITALY", "ITALIA", "RO", "ROMANIA", "PT", "PORTUGAL", "PORTOGALLO", "BG", "BULGARIA",
    "HU", "HUNGARY", "UNGHERIA", "PL", "POLAND", "POLONIA", "FR", "FRANCE", "FRANCIA", "ES", "SPAIN", "SPAGNA",
    "DE", "GERMANY", "GERMANIA", "HR", "CROATIA", "CROAZIA", "CZ", "SK", "SLOVAKIA", "SI", "SLOVENIA",
    "LT", "LITHUANIA", "LITUANIA", "LV", "LATVIA", "LETTONIA", "EE", "ESTONIA", "GR", "GREECE", "GRECIA",
}
NON_EU_ORIGINS = {
    "AM", "ARMENIA", "MD", "MOLDOVA", "MOLDAVIA", "TR", "TURKEY", "TURCHIA", "CN", "CHINA", "CINA",
    "VN", "VIETNAM", "TN", "TUNISIA", "AL", "ALBANIA", "MA", "MOROCCO", "MAROCCO", "KH", "CAMBODIA", "CAMBOGIA",
    "INDONESIA", "INDIA", "THAILAND", "MACAO", "JAPAN", "SERBIA", "BOSNIA", "MM", "PE",
}


class ColumnsNotFound(SystemExit):
    pass


def norm(value):
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def is_eu_origin(value):
    """EU면 True, 아니면 False, 비었거나 읽을 수 없으면 None."""
    words = set(re.findall(r"[A-Z]+", str(value or "").upper()))
    eu, other = bool(words & EU_ORIGINS), bool(words & NON_EU_ORIGINS)
    return None if eu == other else eu


def to_int(value):
    try:
        return int(float(str(value).replace(",", "").strip() or 0))
    except ValueError:
        return 0


def to_float(value):
    try:
        return float(str(value).replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def read_ods(path):
    table = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
    text = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read("content.xml"))
    rows = []
    for row in next(root.iter(table + "table")).iter(table + "table-row"):
        cells = []
        for cell in row:
            repeat = min(int(cell.get(table + "number-columns-repeated", "1")), 200)
            value = "\n".join("".join(p.itertext()) for p in cell.findall(text + "p"))
            cells += [value] * repeat
        if any(cells):
            rows.append(cells)
    return rows


def read_rows(path):
    suffix = Path(path).suffix.lower()
    if suffix == ".ods":
        return read_ods(path)
    if suffix in (".xlsx", ".xlsm"):
        sheet = load_workbook(path, data_only=True).worksheets[0]
        return [["" if c is None else str(c) for c in row] for row in sheet.iter_rows(values_only=True)]
    raw = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "cp949", "latin-1"):
        try:
            content = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    first_line = content.split("\n", 1)[0]
    delimiter = max(",;\t|", key=first_line.count)
    return list(csv.reader(content.splitlines(), delimiter=delimiter))


def read_table(path, required):
    """필요한 열이 모두 있는 첫 행을 제목 행으로 보고 dict 목록으로 읽는다."""
    rows = read_rows(path)
    for index, header in enumerate(rows[:10]):
        names = [h.strip() for h in header]
        if all(name in names for name in required):
            positions = {}
            for i, name in enumerate(names):
                if name:
                    positions.setdefault(name, i)
            return [
                {name: (row[i].strip() if i < len(row) else "") for name, i in positions.items()}
                for row in rows[index + 1:] if any(row)
            ]
    raise ColumnsNotFound(f"{path}: 필요한 열을 찾지 못했습니다: {', '.join(required)}")


def store_colors(name):
    """상품명에 적힌 색상 계열. 네이비는 거래처 표의 BLUE에 해당한다."""
    return {eng for eng, words in COLORS.items() if any(w in name for w in words)}


def supplier_colors(value):
    words = re.findall(r"[A-Z]+", value.upper())
    found = {SUPPLIER_COLOR_ALIASES.get(w, w) for w in words}
    return found & set(COLORS)


LIST_COLUMNS = ["상품번호(스마트스토어)", "판매자상품코드", "상품명", "판매상태", "재고수량", "판매가",
                "브랜드명", "판매자바코드"]
EDIT_COLUMNS = {"상품번호(스마트스토어)": "상품번호", "판매자상품코드": "판매자 상품코드", "상품명": "상품명",
                "재고수량": "재고수량", "판매가": "판매가", "브랜드명": "브랜드", "판매자바코드": "판매자바코드",
                "옵션값": "옵션값", "옵션 재고수량": "옵션 재고수량"}


def load_live(path):
    """상품목록 CSV와 일괄수정 엑셀을 같은 모양으로 읽는다. 사이즈별 재고는 일괄수정 엑셀에만 있다."""
    try:
        return read_table(path, LIST_COLUMNS)
    except ColumnsNotFound:
        rows = read_table(path, list(EDIT_COLUMNS.values()))
    live = []
    for row in rows:
        if not row["상품번호"].isdigit():
            continue
        item = {name: row[source] for name, source in EDIT_COLUMNS.items()}
        item["판매상태"] = "판매중"
        names, counts = item["옵션값"].split("\n"), item["옵션 재고수량"].split("\n")
        if len(names) == len(counts) and all(c.strip() for c in counts):
            item["sizes"] = {n.strip(): to_int(c) for n, c in zip(names, counts)}
        live.append(item)
    return live


def load_supplier(path, cfg):
    col = cfg["columns"]
    keys = ["code", "color_code", "color", "brand", "size", "quantity"]
    variants = {}
    for row in read_table(path, [col[k] for k in keys]):
        code = norm(row[col["code"]])
        if not code:
            continue
        key = (code, norm(row[col["color_code"]]))
        item = variants.setdefault(key, {
            "code": row[col["code"]], "color_code": row[col["color_code"]],
            "color": row[col["color"]], "brand": row[col["brand"]],
            "name": row.get(col.get("name"), ""), "season": row.get(col.get("season"), ""),
            "designer_code": row.get(col.get("designer_code"), ""),
            "url": row.get(col.get("url"), ""), "category": row.get(col.get("category"), ""),
            "origin": row.get(col.get("origin"), ""), "price": 0.0, "sizes": defaultdict(int),
        })
        # 사이즈마다 값이 다르면 가장 비싼 값을 기준으로 본다
        item["price"] = max(item["price"], to_float(row.get(col.get("price"), "")))
        item["sizes"][row[col["size"]]] += max(to_int(row[col["quantity"]]), 0)
    return list(variants.values())


def available(variant):
    return {size: qty for size, qty in variant["sizes"].items() if qty > 0}


def size_differences(store, supplier):
    gone = [size for size, qty in store.items() if qty > 0 and not supplier.get(size)]
    changed = [f"{size} (스토어 {store[size]}, 거래처 {supplier[size]})" for size in store
               if supplier.get(size) and store[size] != supplier[size]]
    added = [size for size in supplier if not store.get(size)]
    parts = [("품절 사이즈", gone), ("수량 다름", changed), ("추가 가능", added)]
    return " / ".join(f"{label}: {', '.join(items)}" for label, items in parts if items)


def find_code(product, by_code):
    """바코드가 비었거나 잘못됐으면 상품명에 적힌 거래처 코드나 디자이너 코드로 찾는다."""
    code = norm(product["판매자바코드"])
    if len(code) >= 5:
        return code
    for word in re.findall(r"[A-Za-z0-9]+", product["상품명"]):
        if len(word) >= 6 and norm(word) in by_code:
            return norm(word)
    return ""


def compare(live, variants, cfg):
    by_code = defaultdict(list)
    for v in variants:
        designer = norm(v["designer_code"].split("~")[0])
        for key in {norm(v["code"]), designer} - {""}:
            by_code[key].append(v)
    brands = {norm(v["brand"]) for v in variants}
    # 한글은 norm()에서 사라지므로 한글 브랜드명은 원문 그대로 찾는다
    aliases = {k: {norm(b) for b in v} for k, v in cfg.get("brand_aliases", {}).items()}
    prefixes = tuple(cfg["seller_code_prefixes"])
    results, seen = [], set()

    for p in live:
        if not p["판매자상품코드"].startswith(prefixes) or p["판매상태"] != "판매중":
            continue
        brand = p["브랜드명"]
        names = {norm(brand)} | aliases.get(brand, set())
        code, qty = find_code(p, by_code), to_int(p["재고수량"])
        entry = {"product": p, "store_qty": qty, "variant": None}
        candidates = by_code.get(code, []) if code else []

        if candidates:
            seen.update(norm(v["code"]) for v in candidates)
            title = p["상품명"].upper()
            wanted = store_colors(p["상품명"])
            matched = [v for v in candidates if v["color"] and v["color"].upper() in title] or [
                v for v in candidates if wanted & supplier_colors(v["color"])]
            sizes = p.get("sizes")
            if len(matched) != 1 and sizes:
                # 사이즈별 재고가 한 색상과 완전히 같으면 그 색상으로 본다
                exact = [v for v in candidates if available(v) == {k: q for k, q in sizes.items() if q > 0}]
                matched = exact if len(exact) == 1 else matched
            if len(matched) == 1:
                variant = entry["variant"] = matched[0]
                stock = sum(available(variant).values())
                if stock == 0:
                    entry.update(kind=SOLD_OUT, why="거래처 재고가 0입니다")
                elif sizes and size_differences(sizes, available(variant)):
                    entry.update(kind=STOCK_CHANGE, why=size_differences(sizes, available(variant)))
                elif stock != qty:
                    entry.update(kind=STOCK_CHANGE, why=f"스토어 {qty}개, 거래처 {stock}개")
                else:
                    entry.update(kind=SAME, why="")
            elif wanted and not matched and all(supplier_colors(v["color"]) for v in candidates):
                listed = ", ".join(sorted({v["color"] for v in candidates}))
                entry.update(kind=SOLD_OUT, why=f"모델은 있으나 이 색상이 재고표에 없습니다 (거래처: {listed})")
            else:
                listed = ", ".join(sorted({v["color"] or "색상 없음" for v in candidates}))
                entry.update(kind=REVIEW, why=f"모델은 있으나 색상을 확정할 수 없습니다 (거래처: {listed})")
        elif not code:
            entry.update(kind=REVIEW, why="거래처 코드를 찾을 수 없습니다 (판매자바코드 확인)")
        elif not names & brands:
            entry.update(kind=REVIEW, why="이 재고표에 없는 브랜드입니다")
        else:
            entry.update(kind=SOLD_OUT, why="거래처 재고표에서 사라졌습니다")
        results.append(entry)

    season = cfg.get("new_item_season", "")
    fresh = [v for v in variants
             if norm(v["code"]) not in seen and season in v["season"]
             and len(available(v)) >= cfg.get("new_item_min_sizes", 3)]
    fresh.sort(key=lambda v: (-len(available(v)), -sum(available(v).values())))
    return results, fresh


def price_rows(results, pricing):
    """대조된 상품의 현재 판매가로 남는 이익을 계산한다. 이익률이 기준보다 낮은 것만 돌려준다."""
    skipped, rows = 0, []
    covered = {c.upper() for c in pricing["categories"]}
    for r in results:
        v = r["variant"]
        if not v or not available(v):
            continue
        if not v["price"] or v["category"].upper() not in covered:
            skipped += 1
            continue
        eu = is_eu_origin(v["origin"])
        duty = pricing.get("eu_duty_factor", pricing["duty_factor"]) if eu else pricing["duty_factor"]
        cost = (v["price"] + pricing["shipping_eur"]) * pricing["krw_per_eur"] * duty
        price = to_int(r["product"].get("할인가")) or to_int(r["product"]["판매가"])
        if not price:
            skipped += 1
            continue
        profit = price / 1.1 - cost - price * pricing["store_fee"]
        # 부가세와 수수료를 뺀 뒤 판매가의 min_margin만큼 남는 가격
        target = cost / (1 / 1.1 - pricing["store_fee"] - pricing["min_margin"])
        target = -(-target // 1000) * 1000
        if price < target:
            rows.append([r["product"]["상품번호(스마트스토어)"], r["product"]["판매자상품코드"],
                         r["product"]["상품명"], price, int(target), round(cost), round(profit),
                         round(profit / price, 3), v["price"], v["origin"] if eu is not None else "원산지 확인 필요", duty])
    rows.sort(key=lambda row: row[7])
    return rows, skipped


def warnings_for(results, stock_date, today, cfg):
    notes = []
    age = (today - stock_date).days
    if age > cfg.get("max_age_days", 2):
        notes.append(f"재고표가 {age}일 전 자료입니다. 이 결과로 품절 처리하지 마세요.")
    if age < 0:
        notes.append("재고표 날짜가 미래입니다. 날짜를 확인하세요.")
    sold = sum(r["kind"] == SOLD_OUT for r in results)
    if results and sold / len(results) > cfg.get("max_sold_out_ratio", 0.3):
        notes.append(f"품절 의심이 {sold}/{len(results)}건으로 너무 많습니다. 재고표가 일부만 받아졌는지 먼저 확인하세요.")
    return notes


def write_report(path, results, fresh, notes, stock_date, prices=None):
    book = Workbook()
    summary = book.active
    summary.title = "요약"
    summary.append(["재고표 날짜", stock_date.isoformat()])
    for kind in (SOLD_OUT, STOCK_CHANGE, REVIEW, SAME):
        summary.append([kind, sum(r["kind"] == kind for r in results)])
    summary.append([NEW, len(fresh)])
    for note in notes:
        summary.append(["주의", note])
        summary.cell(summary.max_row, 2).font = Font(bold=True, color="C00000")

    def sheet(title, header, rows, widths):
        ws = book.create_sheet(title)
        ws.append(header)
        for cell in ws[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor="E8E4DC")
        for row in rows:
            ws.append(row)
        for i, width in enumerate(widths):
            ws.column_dimensions["ABCDEFGHIJK"[i]].width = width
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

    def sizes(v):
        return ", ".join(f"{s}({q})" for s, q in available(v).items()) if v else ""

    header = ["상품번호", "판매자상품코드", "상품명", "판매가", "스토어 재고", "거래처 사이즈(수량)", "이유"]
    for kind in (SOLD_OUT, STOCK_CHANGE, REVIEW):
        sheet(kind, header, [
            [r["product"]["상품번호(스마트스토어)"], r["product"]["판매자상품코드"], r["product"]["상품명"],
             to_int(r["product"]["판매가"]), r["store_qty"], sizes(r["variant"]), r["why"]]
            for r in results if r["kind"] == kind], [15, 18, 55, 12, 12, 35, 50])
    sheet(NEW, ["브랜드", "거래처 코드", "디자이너 코드", "상품", "색상", "시즌", "사이즈(수량)", "링크"], [
        [v["brand"], v["code"], v["designer_code"], v["name"], v["color"], v["season"], sizes(v), v["url"]]
        for v in fresh], [18, 14, 26, 35, 18, 22, 40, 50])
    if prices is not None:
        summary.append(["가격 낮음", len(prices)])
        sheet("가격 낮음", ["상품번호", "판매자상품코드", "상품명", "현재가", "기준가", "원가", "이익", "이익률",
                         "매입가(유로)", "원산지", "관세계수"],
              prices, [15, 18, 55, 12, 12, 12, 12, 10, 12, 18, 10])
        for cell in book["가격 낮음"]["H"][1:]:
            cell.number_format = "0.0%"
    summary.column_dimensions["A"].width = 16
    summary.column_dimensions["B"].width = 80
    book.save(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", required=True, help="상품목록 CSV 또는 일괄수정 엑셀")
    parser.add_argument("--stock", required=True, nargs="+", help="거래처 재고표 (csv, xlsx, ods), 여러 개 가능")
    parser.add_argument("--stock-date", required=True, help="재고표를 받은 날짜 YYYY-MM-DD")
    parser.add_argument("--config", required=True, help="거래처 설정 JSON")
    parser.add_argument("--pricing", help="가격 기준 JSON (선택). 공개 저장소에 올리지 말 것")
    parser.add_argument("--out", required=True, help="결과 xlsx 경로")
    args = parser.parse_args(argv)

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    stock_date = datetime.strptime(args.stock_date, "%Y-%m-%d").date()
    live = load_live(args.live)
    variants = [v for path in args.stock for v in load_supplier(path, cfg)]
    if not variants:
        sys.exit("재고표에서 상품을 하나도 읽지 못했습니다.")
    results, fresh = compare(live, variants, cfg)
    notes = warnings_for(results, stock_date, date.today(), cfg)
    prices = None
    if args.pricing:
        prices, skipped = price_rows(results, json.loads(Path(args.pricing).read_text(encoding="utf-8")))
        if skipped:
            notes.append(f"가격을 따로 확인해야 하는 상품이 {skipped}건 있습니다 (가방·신발 등 세율이 다른 품목).")
    write_report(args.out, results, fresh, notes, stock_date, prices)
    for kind in (SOLD_OUT, STOCK_CHANGE, REVIEW, SAME):
        print(f"{kind}: {sum(r['kind'] == kind for r in results)}")
    print(f"{NEW}: {len(fresh)}")
    if prices is not None:
        print(f"가격 낮음: {len(prices)}")
    for note in notes:
        print(f"주의: {note}")


if __name__ == "__main__":
    main()
