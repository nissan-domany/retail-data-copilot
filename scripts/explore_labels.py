from collections import Counter

import pyarrow.parquet as pq

PARQUET = "data/food.parquet"
COLUMNS = ["countries_tags", "ingredients_analysis_tags", "labels_tags"]

analysis, labels = Counter(), Counter()
us = 0
for batch in pq.ParquetFile(PARQUET).iter_batches(batch_size=50000, columns=COLUMNS):
    countries, ana, labs = (batch.column(i).to_pylist() for i in range(3))
    for c, a, l in zip(countries, ana, labs):
        if "en:united-states" in (c or []):
            us += 1
            analysis.update(a or [])
            labels.update(l or [])

print("US products:", us)
print("\ningredients_analysis_tags:")
for tag, n in analysis.most_common(25):
    print(f"{n:8d}  {tag}")
print("\nlabels_tags (top 40):")
for tag, n in labels.most_common(40):
    print(f"{n:8d}  {tag}")