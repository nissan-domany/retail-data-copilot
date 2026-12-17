import os
import random
import re
from collections import Counter

import psycopg
import pyarrow as pa
import pyarrow.parquet as pq
from dotenv import load_dotenv

load_dotenv()

PARQUET = "data/food.parquet"
SAMPLE_SIZE = 10_000
SEED = 42
COLUMNS = ["code", "product_name", "brands", "categories_tags", "countries_tags",
           "ingredients_text", "nutriments", "nutriscore_grade", "nova_group", "obsolete",
           "ingredients_analysis_tags", "labels_tags", "allergens_tags"]
# OFF nutrient name -> our column (values are per 100 g)
NUTRIENTS = {"energy-kcal": "energy_kcal", "sugars": "sugars_g", "proteins": "protein_g",
             "fat": "fat_g", "saturated-fat": "sat_fat_g", "salt": "salt_g",
             "fiber": "fiber_g", "carbohydrates": "carbs_g"}
MAX_PER_100G = {"energy-kcal": 900}  # every other nutrient: 0-100

DDL = """
DROP TABLE IF EXISTS products;
CREATE TABLE products (
    code text PRIMARY KEY,
    name text NOT NULL,
    brands text,
    categories text[],
    labels text[],
    allergens text[],
    analysis_tags text[],
    ingredients text,
    nutriscore_grade text,
    nova_group int,
    vegan_status text,
    vegetarian_status text,
    energy_kcal real, sugars_g real, protein_g real, fat_g real,
    sat_fat_g real, salt_g real, fiber_g real, carbs_g real,
    card text,
    embedding vector(1024)
)"""
INSERT = (
    "INSERT INTO products (code, name, brands, categories, labels, allergens, analysis_tags, "
    "ingredients, nutriscore_grade, nova_group, vegan_status, vegetarian_status, energy_kcal, "
    "sugars_g, protein_g, fat_g, sat_fat_g, salt_g, fiber_g, carbs_g) "
    f"VALUES ({','.join(['%s'] * 20)})"
)


def pick(entries, lang="en"):
    """Return the text for one language from a list of {lang, text} structs."""
    for e in entries or []:
        if e["lang"] == lang and e["text"]:
            return e["text"].strip()
    return None


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def status(tags, yes, no, maybe):
    if no in tags:
        return "no"
    if yes in tags:
        return "yes"
    if maybe in tags:
        return "maybe"
    return "unknown"


def validate(n):
    """Return a rejection reason, or None if the nutrition values are plausible."""
    for key, v in n.items():
        if v != v:  # NaN
            return "invalid_value"
        if v < 0 or v > MAX_PER_100G.get(key, 100):
            return "out_of_range"
    sugars, carbs = n.get("sugars"), n.get("carbohydrates")
    if sugars is not None and carbs is not None and sugars > carbs + 1:
        return "inconsistent"
    fat, sat = n.get("fat"), n.get("saturated-fat")
    if fat is not None and sat is not None and sat > fat + 1:
        return "inconsistent"
    if (n.get("fat") or 0) + (n.get("proteins") or 0) + (n.get("carbohydrates") or 0) > 105:
        return "inconsistent"
    return None


def to_row(r, stats):
    """Return (key, row) for a clean product, or (reason, None) if rejected."""
    if r["obsolete"]:
        return "obsolete", None
    if not r["code"]:
        return "no_code", None
    name, ingredients = pick(r["product_name"]), pick(r["ingredients_text"])
    if not name:
        return "no_english_name", None
    if not ingredients:
        return "no_english_ingredients", None
    nut = {n["name"]: n["100g"] for n in (r["nutriments"] or [])
           if n["name"] in NUTRIENTS and n["100g"] is not None}
    if "sugars" not in nut:
        return "no_sugar_data", None
    reason = validate(nut)
    if reason:
        return reason, None

    analysis, labels = set(r["ingredients_analysis_tags"] or []), r["labels_tags"] or []
    vegan = status(analysis, "en:vegan", "en:non-vegan", "en:maybe-vegan")
    vegetarian = status(analysis, "en:vegetarian", "en:non-vegetarian", "en:maybe-vegetarian")
    if "en:vegan" in labels:
        if vegan == "no":
            stats["label_vs_analysis_conflict"] += 1  # analysis wins
        else:
            vegan = "yes"

    key = (norm(name), norm(r["brands"]), round(nut["sugars"], 1),
           round(nut.get("proteins", -1), 1), round(nut.get("fat", -1), 1))
    row = (r["code"], name, r["brands"], r["categories_tags"], labels, r["allergens_tags"],
           sorted(analysis), ingredients[:1000], r["nutriscore_grade"], r["nova_group"],
           vegan, vegetarian, *[nut.get(k) for k in NUTRIENTS])
    return key, row


stats = Counter()
unique = {}
for batch in pq.ParquetFile(PARQUET).iter_batches(batch_size=20000, columns=COLUMNS):
    mask = ["en:united-states" in (c or []) for c in batch.column("countries_tags").to_pylist()]
    for rec in batch.filter(pa.array(mask)).to_pylist():
        stats["us_products"] += 1
        key, row = to_row(rec, stats)
        if row is None:
            stats["rejected_" + key] += 1
        elif key in unique:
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
    conn.execute(DDL)
    with conn.cursor() as cur:
        for i in range(0, len(sample), 1000):
            cur.executemany(INSERT, sample[i:i + 1000])
    for col in ("labels", "allergens", "analysis_tags"):
        conn.execute(f"CREATE INDEX products_{col}_gin ON products USING GIN ({col})")
    print("in table:", conn.execute("SELECT count(*) FROM products").fetchone()[0])
    print(conn.execute(
        "SELECT vegan_status, count(*) FROM products GROUP BY 1 ORDER BY 2 DESC").fetchall())