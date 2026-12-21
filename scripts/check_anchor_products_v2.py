from collections import Counter

import pyarrow.parquet as pq

PARQUET = "data/food.parquet"
COLS = ["code", "product_name", "brands", "quantity", "product_quantity",
        "product_quantity_unit", "countries_tags"]
# (label, brand contains, name contains)
ANCHORS = [
    ("cheez-it original", "cheez", "original"),
    ("diet coke", "", "diet coke"),
    ("hershey milk chocolate bar", "hershey", "milk chocolate"),
    ("lindt milk chocolate bar", "lindt", "milk chocolate"),
]
found = {a[0]: [] for a in ANCHORS}
units, us, with_qty = Counter(), 0, 0

for batch in pq.ParquetFile(PARQUET).iter_batches(batch_size=50000, columns=COLS):
    for code, names, brands, qty, pqty, unit, countries in zip(
            *(batch.column(c).to_pylist() for c in COLS)):
        if "en:united-states" not in (countries or []):
            continue
        us += 1
        if pqty:
            with_qty += 1
            units[unit] += 1
        name = next((e["text"] for e in (names or []) if e["lang"] == "en" and e["text"]), "")
        b = (brands or "").lower()
        for label, brand_part, name_part in ANCHORS:
            if brand_part in b and name_part in name.lower() and len(found[label]) < 40:
                found[label].append((code, name, brands, qty, pqty, unit))

print(f"US products: {us}; with numeric package size: {with_qty} ({with_qty / us:.0%}); "
      f"units: {units.most_common(5)}")
for label, rows in found.items():
    print(f"\n{label}: {len(rows)} shown")
    for r in rows:
        print("  ", r)