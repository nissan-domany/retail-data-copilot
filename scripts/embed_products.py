import os
import time

import httpx
import psycopg
from dotenv import load_dotenv

load_dotenv()

OLLAMA_URL = "http://localhost:11434/api/embed"
MODEL = "bge-m3"
BATCH = 32


def fmt(v, unit="g"):
    return "unknown" if v is None else f"{v:.1f} {unit}"


def make_card(r):
    (code, name, brands, cats, labels, ingredients, nutri, nova, vegan, vegetarian,
     kcal, sugar, protein, fat, sat, salt, fiber, carbs) = r
    clean = lambda tags, n: ", ".join(t.removeprefix("en:").replace("-", " ") for t in (tags or [])[:n])
    return (
        f"Product: {name}. Brand: {brands or 'unknown'}. Categories: {clean(cats, 8) or 'unknown'}. "
        f"Labels: {clean(labels, 8) or 'none'}. Vegan: {vegan}. Vegetarian: {vegetarian}. "
        f"Ingredients: {(ingredients or '')[:500]}. "
        f"Nutrition per 100g: energy {fmt(kcal, 'kcal')}, sugars {fmt(sugar)}, protein {fmt(protein)}, "
        f"fat {fmt(fat)}, saturated fat {fmt(sat)}, salt {fmt(salt)}, fiber {fmt(fiber)}, "
        f"carbohydrates {fmt(carbs)}. Nutri-Score: {nutri or 'unknown'}. NOVA group: {nova or 'unknown'}."
    )


with psycopg.connect(host="localhost", port=5432, dbname="copilot", user="copilot",
                     password=os.environ["POSTGRES_PASSWORD"]) as conn:
    rows = conn.execute(
        "SELECT code, name, brands, categories, labels, ingredients, nutriscore_grade, nova_group, "
        "vegan_status, vegetarian_status, energy_kcal, sugars_g, protein_g, fat_g, sat_fat_g, "
        "salt_g, fiber_g, carbs_g FROM products WHERE embedding IS NULL").fetchall()
    print("to embed:", len(rows))

    start = time.time()
    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        cards = [make_card(r) for r in chunk]
        resp = httpx.post(OLLAMA_URL, json={"model": MODEL, "input": cards}, timeout=300)
        resp.raise_for_status()
        for r, card, vec in zip(chunk, cards, resp.json()["embeddings"]):
            conn.execute("UPDATE products SET card = %s, embedding = %s::vector WHERE code = %s",
                         (card, str(vec), r[0]))
        conn.commit()
        done = i + len(chunk)
        rate = done / (time.time() - start)
        print(f"{done} / {len(rows)}  ({rate:.1f} products/s, ~{(len(rows) - done) / rate / 60:.0f} min left)")