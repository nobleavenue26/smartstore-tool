import tempfile
import unittest
from datetime import date

from openpyxl import Workbook

import stock_sync as s

CFG = {"seller_code_prefixes": ["GG"], "brand_aliases": {"몽클레어": ["MONCLER"]},
       "new_item_season": "2026", "new_item_min_sizes": 2, "max_age_days": 2, "max_sold_out_ratio": 0.3}


def product(code, name, qty="3", price="1000000", brand="몽클레어", seller="GG1", state="판매중"):
    return {"상품번호(스마트스토어)": "1", "판매자상품코드": seller, "상품명": name, "판매상태": state,
            "재고수량": qty, "판매가": price, "브랜드명": brand, "판매자바코드": code}


def variant(code, color, sizes, price=100.0, category="Jacket", origin=""):
    return {"code": code, "color_code": color, "color": color, "brand": "MONCLER", "name": "", "category": category,
            "season": "Fall/Winter 2026", "designer_code": "", "origin": origin, "url": "", "price": price, "sizes": sizes}


class CompareTest(unittest.TestCase):
    def kind(self, live, *variants):
        results, _ = s.compare([live], list(variants), CFG)
        return results[0]["kind"] if results else None

    def test_same_and_changed_stock(self):
        self.assertEqual(self.kind(product("A1234", "패딩 블랙"), variant("A1234", "Black", {"1": 3})), s.SAME)
        self.assertEqual(self.kind(product("A1234", "패딩 블랙"), variant("A1234", "Black", {"1": 1})), s.STOCK_CHANGE)

    def test_sold_out(self):
        self.assertEqual(self.kind(product("A1234", "패딩 블랙"), variant("A1234", "Black", {"1": 0})), s.SOLD_OUT)
        self.assertEqual(self.kind(product("A9999", "패딩 블랙"), variant("A1234", "Black", {"1": 1})), s.SOLD_OUT)

    def test_other_color_in_stock_does_not_hide_sold_out_color(self):
        self.assertEqual(self.kind(product("A1234", "패딩 블랙"), variant("A1234", "Pink", {"1": 3})), s.SOLD_OUT)

    def test_unclear_cases_go_to_review(self):
        self.assertEqual(self.kind(product("", "패딩 블랙"), variant("A1234", "Black", {"1": 3})), s.REVIEW)
        self.assertEqual(self.kind(product("A1234", "패딩"), variant("A1234", "Black", {"1": 3})), s.REVIEW)
        self.assertEqual(self.kind(product("A9999", "코트 블랙", brand="구찌"), variant("A1234", "Black", {"1": 3})), s.REVIEW)
        self.assertEqual(self.kind(product("A1234", "패딩 블루"), variant("A1234", "Blue", {"1": 3}),
                                   variant("A1234", "Navy", {"1": 3})), s.REVIEW)

    def test_code_in_name_is_used_when_barcode_is_missing(self):
        v = variant("J12345", "Black", {"1": 3})
        self.assertEqual(self.kind(product("", "패딩 블랙 J12345"), v), s.SAME)
        self.assertEqual(self.kind(product("Y", "패딩 블랙 J12345"), v), s.SAME)

    def test_sizes(self):
        live = product("A1234", "패딩 블랙", qty="4") | {"sizes": {"1": 2, "2": 1, "3": 1}}
        results, _ = s.compare([live], [variant("A1234", "Black", {"1": 1, "2": 1, "4": 2})], CFG)
        self.assertEqual(results[0]["kind"], s.STOCK_CHANGE)
        self.assertEqual(results[0]["why"], "품절 사이즈: 3 / 수량 다름: 1 (스토어 2, 거래처 1) / 추가 가능: 4")

    def test_identical_sizes_identify_the_color(self):
        live = product("A1234", "패딩") | {"sizes": {"1": 2, "2": 1}}
        results, _ = s.compare([live], [variant("A1234", "Black", {"1": 2, "2": 1}),
                                        variant("A1234", "Pink", {"1": 1})], CFG)
        self.assertEqual((results[0]["kind"], results[0]["variant"]["color"]), (s.SAME, "Black"))

    def test_other_suppliers_and_stopped_products_are_ignored(self):
        v = variant("A1234", "Black", {"1": 3})
        self.assertIsNone(self.kind(product("A1234", "패딩 블랙", seller="FZ1"), v))
        self.assertIsNone(self.kind(product("A1234", "패딩 블랙", state="판매중지"), v))

    def test_new_items_need_enough_sizes(self):
        _, fresh = s.compare([], [variant("N1", "Black", {"1": 1, "2": 1}), variant("N2", "Black", {"1": 9})], CFG)
        self.assertEqual([v["code"] for v in fresh], ["N1"])


class SafetyTest(unittest.TestCase):
    def test_old_or_partial_stock_list_warns(self):
        sold = [{"kind": s.SOLD_OUT}] * 4 + [{"kind": s.SAME}] * 6
        self.assertEqual(len(s.warnings_for(sold, date(2026, 1, 1), date(2026, 1, 10), CFG)), 2)
        self.assertEqual(s.warnings_for([{"kind": s.SAME}], date(2026, 1, 1), date(2026, 1, 1), CFG), [])


class PriceTest(unittest.TestCase):
    PRICING = {"krw_per_eur": 1000, "shipping_eur": 0, "duty_factor": 1.0, "store_fee": 0.05,
               "min_margin": 0.1, "categories": ["Jacket"]}

    def rows(self, price, category="Jacket"):
        results, _ = s.compare([product("A1234", "패딩 블랙", price=price)],
                               [variant("A1234", "Black", {"1": 3}, 500.0, category)], CFG)
        return s.price_rows(results, self.PRICING)

    def test_low_price_is_listed_with_target(self):
        rows, _ = self.rows("600000")
        # 500,000 / (1/1.1 - 0.05 - 0.1) = 658,682.6 -> 659,000
        self.assertEqual(rows[0][4], 659000)

    def test_duty_depends_on_origin(self):
        pricing = self.PRICING | {"duty_factor": 1.2, "eu_duty_factor": 1.0}
        def cost(origin):
            results, _ = s.compare([product("A1234", "패딩 블랙", price="1")],
                                   [variant("A1234", "Black", {"1": 3}, 500.0, origin=origin)], CFG)
            return s.price_rows(results, pricing)[0][0][5]
        self.assertEqual([cost(o) for o in ("MADE IN ITALY", "ROMANIA|RO", "ARMENIA", "MD - MOLDOVA, REPUBLIC OF", "-")],
                         [500000, 500000, 600000, 600000, 600000])

    def test_target_price_passes(self):
        self.assertEqual(self.rows("659000"), ([], 0))

    def test_other_categories_are_skipped(self):
        self.assertEqual(self.rows("600000", "Handbag"), ([], 1))


class LoadLiveTest(unittest.TestCase):
    def test_bulk_edit_workbook(self):
        columns = list(s.EDIT_COLUMNS.values())
        row = {"상품번호": "10", "판매자 상품코드": "GG1", "상품명": "패딩", "재고수량": "3", "판매가": "1000",
               "브랜드": "몽클레어", "판매자바코드": "A1234", "옵션값": "S\nM", "옵션 재고수량": "1\n2"}
        with tempfile.TemporaryDirectory() as folder:
            path = f"{folder}/edit.xlsx"
            book = Workbook()
            for line in (["수정불가"], columns, ["필수"] * len(columns), [row[c] for c in columns]):
                book.active.append(line)
            book.save(path)
            live = s.load_live(path)
        self.assertEqual(len(live), 1)
        self.assertEqual(live[0]["sizes"], {"S": 1, "M": 2})


if __name__ == "__main__":
    unittest.main()
