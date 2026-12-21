from collections import Counter

import pyarrow as pa
import pyarrow.parquet as pq

from retail_data_copilot.cleaning import COLUMNS, pick, to_row

CODES = {"0009542014827", "03417005", "03422007"}


def wanted(code, name, brand):
    return code in CODES or ("lindt" in (brand or "").lower() and "milk" in name.lower())


stats, rows = Counter(), []
for batch in pq.ParquetFile("data/food.parquet").iter_batches(batch_size=20000, columns=COLUMNS):
    cols = ("code", "product_name", "brands", "countries_tags")
    mask = [
        "en:united-states" in (countries or []) and wanted(code, pick(names) or "", brands)
        for code, names, brands, countries in zip(*(batch.column(c).to_pylist() for c in cols))
    ]
    for rec in batch.filter(pa.array(mask)).to_pylist():
        key, row = to_row(rec, stats)
        status = "CLEAN" if row else f"rejected: {key}"
        rows.append((status, rec["code"], pick(rec["product_name"]), rec["brands"], rec["quantity"]))

for r in sorted(rows, key=lambda r: (r[0], r[1])):
    print(r)