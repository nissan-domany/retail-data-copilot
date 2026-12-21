import sys

import pyarrow as pa
import pyarrow.parquet as pq

from retail_data_copilot.cleaning import COLUMNS

code = sys.argv[1]
for batch in pq.ParquetFile("data/food.parquet").iter_batches(batch_size=20000, columns=COLUMNS):
    mask = pa.array([c == code for c in batch.column("code").to_pylist()])
    for rec in batch.filter(mask).to_pylist():
        for k, v in rec.items():
            print(f"{k}: {str(v)[:150]}")