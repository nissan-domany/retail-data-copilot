from collections import defaultdict

import pyarrow.parquet as pq

PARQUET = "data/food.parquet"
KEYS = ["cheez-it", "diet coke", "hershey", "lindt"]
COLS = ["code", "product_name", "brands", "quantity", "countries_tags"]
counts, found = defaultdict(int), defaultdict(list)

for batch in pq.ParquetFile(PARQUET).iter_batches(batch_size=50000, columns=COLS):
    for code, names, brands, qty, countries in zip(*(batch.column(c).to_pylist() for c in COLS)):
        if "en:united-states" not in (countries or []):
            continue
        name = next((e["text"] for e in (names or []) if e["lang"] == "en" and e["text"]), "")
        text = f"{name} {brands or ''}".lower()
        for key in KEYS:
            if key in text:
                counts[key] += 1
                if len(found[key]) < 6:
                    found[key].append((code, name, brands, qty))

for key in KEYS:
    print(f"\n{key}: {counts[key]} US products")
    for row in found[key]:
        print("  ", row)