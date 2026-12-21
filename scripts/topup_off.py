import os
import random
from collections import Counter

import psycopg
from dotenv import load_dotenv

from retail_data_copilot.cleaning import FIELDS, INSERT, iter_clean, norm

load_dotenv()

PARQUET = "data/food.parquet"
SEED = 42
TARGET_PER_CATEGORY = 250
CATEGORY_KEYWORDS = ["plant-based-milk", "yogurt", "soda", "cracker", "chocolate"]
# Hand-picked bars for the "Hershey's vs Lindt milk chocolate" question
BAR_CODES = {"0034000002405", "0034000170388",
             "0037466054810", "0037466019529", "0037466019864", "0037466083230"}
CHEEZIT_EXCLUDE = ("reduced fat", "extra toasty", "gluten", "mix", "dip", "whiz", "letters",
                   "gripz", "grab", "pack", "duoz", "junior", "jr", "scrambl")
DIETCOKE_EXCLUDE = ("lime", "cherry", "ginger", "caffeine", "caffine", "splenda", "mini",
                    "vanilla", "zero")

IDX = {f: i for i, f in enumerate(FIELDS)}
rng = random.Random(SEED)


class Reservoir:
    """Keeps a uniform random sample of k items from a stream."""

    def __init__(self, k):
        self.k, self.items, self.n = k, [], 0

    def add(self, item):
        self.n += 1
        if len(self.items) < self.k:
            self.items.append(item)
        else:
            j = rng.randrange(self.n)
            if j < self.k:
                self.items[j] = item


def anchor_label(row):
    code = row[IDX["code"]]
    name, brand = norm(row[IDX["name"]]), norm(row[IDX["brands"]])
    if code in BAR_CODES:
        return "bar_comparison"
    if "cheezit" in brand.replace(" ", "") and "original" in name \
            and not any(w in name for w in CHEEZIT_EXCLUDE):
        return "cheez_it_original"
    if name.startswith("diet coke") and ("coke" in brand or "coca" in brand) \
            and not any(w in name for w in DIETCOKE_EXCLUDE):
        return "diet_coke_plain"
    return None


stats = Counter()
with psycopg.connect(host="localhost", port=5432, dbname="copilot", user="copilot",
                     password=os.environ["POSTGRES_PASSWORD"]) as conn:
    conn.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS quantity_text text, "
                 "ADD COLUMN IF NOT EXISTS size_value real, ADD COLUMN IF NOT EXISTS size_unit text")
    conn.commit()

    existing_codes = {r[0] for r in conn.execute("SELECT code FROM products")}
    needed = {}
    for kw in CATEGORY_KEYWORDS:
        have = conn.execute(
            "SELECT count(*) FROM products p WHERE EXISTS "
            "(SELECT 1 FROM unnest(p.categories) c WHERE c ILIKE %s)", (f"%{kw}%",)).fetchone()[0]
        needed[kw] = max(0, TARGET_PER_CATEGORY - have)
    print("existing products:", len(existing_codes), "| extra needed per category:", needed)

    existing_keys, cand_keys, backfill, anchors = set(), set(), [], {}
    pools = {kw: Reservoir(needed[kw] * 2) for kw in CATEGORY_KEYWORDS}

    for key, row in iter_clean(PARQUET, stats):
        code = row[IDX["code"]]
        if code in existing_codes:  # already loaded: remember its key, backfill its size
            existing_keys.add(key)
            backfill.append((row[IDX["quantity_text"]], row[IDX["size_value"]],
                             row[IDX["size_unit"]], code))
            continue
        if key in cand_keys:
            stats["skipped_duplicate"] += 1
            continue
        cand_keys.add(key)
        label = anchor_label(row)
        if label:
            anchors[code] = (label, key, row)
        cats = row[IDX["categories"]] or []
        for kw in CATEGORY_KEYWORDS:
            if needed[kw] and any(kw in c for c in cats):
                pools[kw].add((key, row))

    selected = {}
    for code, (label, key, row) in anchors.items():
        if key not in existing_keys:
            selected[code] = (label, row)
    for kw in CATEGORY_KEYWORDS:
        rng.shuffle(pools[kw].items)
        added = 0
        for key, row in pools[kw].items:
            code = row[IDX["code"]]
            if added >= needed[kw]:
                break
            if key in existing_keys or code in selected:
                continue
            selected[code] = (f"category:{kw}", row)
            added += 1

    with conn.cursor() as cur:
        cur.executemany("UPDATE products SET quantity_text = %s, size_value = %s, size_unit = %s "
                        "WHERE code = %s", backfill)
        cur.executemany(INSERT, [row for _, row in selected.values()])
    conn.commit()

    print("\n--- top-up report ---")
    print(f"{len(backfill):6d}  existing rows backfilled with package size")
    for label, n in sorted(Counter(l for l, _ in selected.values()).items()):
        print(f"{n:6d}  added: {label}")
    missing = BAR_CODES - existing_codes - set(selected)
    if missing:
        print("WARNING bar codes not available after cleaning:", sorted(missing))
    print("\nAnchor products added (check these by eye):")
    for label, row in sorted(selected.values(), key=lambda x: x[0]):
        if not label.startswith("category"):
            print(f"  {label:18s} {row[IDX['code']]}  {row[IDX['name']]} | "
                  f"{row[IDX['brands']]} | {row[IDX['size_value']]} {row[IDX['size_unit']]}")
    print("\nproducts in table:", conn.execute("SELECT count(*) FROM products").fetchone()[0])
    print("without embedding:", conn.execute(
        "SELECT count(*) FROM products WHERE embedding IS NULL").fetchone()[0])