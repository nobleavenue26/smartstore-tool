# 재고 대조

스마트스토어 상품목록과 거래처 재고표를 비교해 할 일 목록을 엑셀로 만듭니다. 네이버에는 아무것도 올리거나 바꾸지 않습니다.

```bash
pip install openpyxl
python3 stock-sync/stock_sync.py \
  --live 스마트스토어상품.csv --stock 거래처재고표.ods --stock-date 2026-12-28 \
  --config stock-sync/giglio.json --pricing stock-sync/pricing.json --out 결과.xlsx
```

- `--live`: 스마트스토어센터 > 상품 조회/수정에서 받은 상품목록 CSV
- `--stock`: 거래처 재고표 (csv, xlsx, ods)
- `--stock-date`: 재고표를 받은 날짜. 오래된 재고표면 경고합니다.
- `--config`: 거래처별 열 이름과 판매자상품코드 접두사. 새 거래처는 `giglio.json`을 복사해 열 이름만 바꿉니다.
- `--pricing`: 선택. `pricing.example.json`을 `pricing.json`으로 복사해 실제 값을 넣습니다. 이 저장소는 공개이므로 `pricing.json`은 커밋되지 않게 해 두었습니다.

## 결과 시트

| 시트 | 뜻 |
|---|---|
| 품절 의심 | 재고가 0이거나, 모델 또는 색상이 재고표에서 사라진 상품 |
| 재고 변경 | 스토어 재고 합계와 거래처 재고 합계가 다른 상품 |
| 확인 필요 | 바코드가 없거나 색상을 확정할 수 없는 상품 |
| 신규 후보 | 스토어에 없는 이번 시즌 상품 중 사이즈가 충분한 것 |
| 가격 낮음 | 세금과 수수료를 빼면 기준 이익률에 못 미치는 상품 |

## 한계

- 스토어 상품목록 CSV에는 사이즈별 재고가 없어 합계로 비교합니다.
- 상품은 판매자바코드에 적힌 거래처 코드와 상품명의 색상으로 연결합니다.
- 네이비와 블루처럼 비슷한 색은 한 계열로 봅니다. 후보가 둘 이상이면 확인 필요로 보냅니다.

테스트: `cd stock-sync && python3 -m unittest`
