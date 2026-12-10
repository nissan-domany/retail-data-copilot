import os

import psycopg
import pyarrow.parquet as pq
from dotenv import load_dotenv

load_dotenv()

PARQUET = "data/food.parquet"
TARGET = 5000
COLUMNS = ["code", "product_name", "brands", "categories_tags", "countries_tags",
           "ingredients_text", "nutriments", "nutriscore_grade", "nova_group", "obsolete"]
# OFF nutrient name -> our column (values are per 100g)
NUTRIENTS = {"energy-kcal": "energy_kcal", "sugars": "sugars_g", "proteins": "protein_g",
             "fat": "fat_g", "saturated-fat": "sat_fat_g", "salt": "salt_g",
             "fiber": "fiber_g", "carbohydrates": "carbs_g"}

DDL = """
CREATE TABLE IF NOT EXISTS products (
    code text PRIMARY KEY,
    name text NOT NULL,
    brands text,
    categories text[],
    ingredients text,
    nutriscore_grade text,
    nova_group int,
    energy_kcal real, sugars_g real, protein_g real, fat_g real,
    sat_fat_g real, salt_g real, fiber_g real, carbs_g real
)"""


def pick(entries, lang="en"):
    """Return the text for one language from a list of {lang, text} structs."""
    for e in entries or []:
        if e["lang"] == lang and e["text"]:
            return e["text"].strip()
    return None


def to_row(r):
    if r["obsolete"] or "en:united-states" not in (r["countries_tags"] or []):
        return None
    name, ingredients = pick(r["product_name"]), pick(r["ingredients_text"])
    if not (r["code"] and name and ingredients):
        return None
    nut = {n["name"]: n["100g"] for n in (r["nutriments"] or [])
           if n["name"] in NUTRIENTS and n["100g"] is not None}
    if "sugars" not in nut:
        return None
    return (r["code"], name, r["brands"], r["categories_tags"], ingredients,
            r["nutriscore_grade"], r["nova_group"],
            *[nut.get(k) for k in NUTRIENTS])


rows = []
for batch in pq.ParquetFile(PARQUET).iter_batches(batch_size=20000, columns=COLUMNS):
    for rec in batch.to_pylist():
        row = to_row(rec)
        if row:
            rows.append(row)
        if len(rows) >= TARGET:
            break
    if len(rows) >= TARGET:
        break
print("collected:", len(rows))

with psycopg.connect(host="localhost", port=5432, dbname="copilot", user="copilot",
                     password=os.environ["POSTGRES_PASSWORD"]) as conn:
    conn.execute(DDL)
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO products VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (code) DO NOTHING", rows)
    print("in table:", conn.execute("SELECT count(*) FROM products").fetchone()[0])