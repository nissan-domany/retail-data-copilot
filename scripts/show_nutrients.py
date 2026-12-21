import sys

import pyarrow as pa
import pyarrow.parquet as pq

wanted = set(sys.argv[1:])
for batch in pq.ParquetFile("data/food.parquet").iter_batches(batch_size=20000, columns=["code", "nutriments"]):
    mask = pa.array([c in wanted for c in batch.column("code").to_pylist()])
    for rec in batch.filter(mask).to_pylist():
        print(f"\n=== {rec['code']}")
        for n in rec["nutriments"] or []:
            print(f"  {n['name']:<22} 100g={n['100g']}  serving={n['serving']}  unit={n['unit']}")