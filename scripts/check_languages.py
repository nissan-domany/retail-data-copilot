from collections import Counter

import pyarrow.parquet as pq

PARQUET = "data/food.parquet"
reasons, main_langs = Counter(), Counter()

for batch in pq.ParquetFile(PARQUET).iter_batches(
        batch_size=50000, columns=["countries_tags", "lang", "ingredients_text"]):
    countries, langs, ingredients = (batch.column(i).to_pylist() for i in range(3))
    for c, lang, ing in zip(countries, langs, ingredients):
        if "en:united-states" not in (c or []):
            continue
        have = {e["lang"] for e in (ing or []) if e["text"]}
        if "en" in have:
            reasons["has_en"] += 1
        elif not have:
            reasons["no_ingredient_text_at_all"] += 1
        elif "main" in have:
            reasons["has_main_but_no_en"] += 1
            main_langs[lang] += 1
        else:
            reasons["other_languages_only"] += 1

for k, v in reasons.most_common():
    print(f"{v:9d}  {k}")
print("\nproduct language for has_main_but_no_en:", main_langs.most_common(8))