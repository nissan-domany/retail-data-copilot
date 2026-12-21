import os
import random
from collections import Counter

import psycopg
from dotenv import load_dotenv

from retail_data_copilot.cleaning import CREATE_SQL, INSERT, iter_clean

load_dotenv()

PARQUET = "data/food.parquet"
SAMPLE_SIZE = 10_000
SEED = 42

stats, unique = Counter(), {}
for key, row in iter_clean(PARQUET, stats):
    if key in unique:
        stats["rejected_duplicate"] += 1
    else:
        unique[key] = row

print("\n--- cleaning report ---")
for k, v in sorted(stats.items()):
    print(f"{v:9d}  {k}")
print(f"{len(unique):9d}  clean unique products")

sample = random.Random(SEED).sample(list(unique.values()), min(SAMPLE_SIZE, len(unique)))
print(f"{len(sample):9d}  sampled (seed {SEED})")

with psycopg.connect(host="localhost", port=5432, dbname="copilot", user="copilot",
                     password=os.environ["POSTGRES_PASSWORD"]) as conn:
    conn.execute("DROP TABLE IF EXISTS products")
    conn.execute(CREATE_SQL)
    with conn.cursor() as cur:
        for i in range(0, len(sample), 1000):
            cur.executemany(INSERT, sample[i:i + 1000])
    for col in ("labels", "allergens", "analysis_tags"):
        conn.execute(f"CREATE INDEX products_{col}_gin ON products USING GIN ({col})")
    print("in table:", conn.execute("SELECT count(*) FROM products").fetchone()[0])