# Decisions

## Postgres + pgvector, not a dedicated vector database
One system holds both tables and vectors, so semantic search and SQL filters run in a single query, with no syncing and one database to operate. At ~50K products exact search is fast. At tens of millions I would add an HNSW index and measure first, and move to a dedicated vector database only if needed.

## Local embeddings: bge-m3 via Ollama
Private, free, multilingual, and avoids re-embedding when I run fully on-prem later. Costs: slow on a CPU and possibly lower quality than top cloud models. I would use a cloud service for large-scale embedding or higher quality.

## US products, English text
Matches the US Instacart data and Open Food Facts has thin Hebrew coverage. Sugar data is required so numeric questions can be verified.

## Known baseline problems (measured in week 2)
- Vector search ignores numeric constraints ("low sugar"): fix with SQL filters.
- Vegan/label data not loaded: add label columns and an is_vegan flag.
- Duplicate products under different barcodes: deduplicate on normalized name, brand and nutrition.
- Biased sample (first 5,000 rows): sample randomly over the filtered dataset.
- Impossible values (e.g. 131 g sugar per 100 g): add range validation at load time.

## Lessons
- The model trusts its context: bad data becomes confident wrong answers.
- When an answer is wrong, check retrieval before generation.
- Changing the embedding model silently breaks search if dimensions match: re-embed everything.

## Data cleaning rules
Nutrition values per 100 g must be in range (0-100, energy up to 900 kcal) and consistent (sugars not above carbohydrates, saturated fat not above fat, fat + protein + carbohydrates not above 105). Reason: ~6% of products had impossible values, and the model repeats bad data with confidence.

## Deduplication
Key: normalized name + brand + rounded sugars, protein and fat. Reason: the same product appears under different barcodes and would fill several top-5 slots and distort recall@k. Limitation: the key is approximate.

## Sampling
Random sample (fixed seed) over the whole cleaned set, not the first rows of the file, which were dominated by a few brands. 10K products because embedding on a CPU runs at ~1.15 products/s (50K would take ~12 h). Inserted in random order, so any prefix is still a random sample.

## English-only text
Checked rather than assumed: 54% of US products have no ingredient text at all, and only ~0.1% have text under `main` without `en`. A fallback is not worth the complexity.

## Vegan and vegetarian status
Four values (yes, no, maybe, unknown) instead of true/false, because "not vegan" and "not known" are different. Sources: the automatic ingredient analysis and the package label. The analysis wins on conflict; only 1 conflict was found.

## Tags
Labels, allergens and analysis tags are stored as arrays with GIN indexes, so any tag can be filtered. Absence of a tag is not evidence (a product without `en:organic` may still be organic). Mapping user words to tag names (gluten-free = `en:no-gluten`) is a job for an agent tool in week 3.

## Definition of "low sugar"
Under 5 g per 100 g (the EU "low sugars" claim threshold for solid foods). A fixed, documented threshold keeps answers reproducible; the agent should use the same definition.

## Lesson from the second baseline test
Putting labels into the card text did not fix "vegan, low sugar": vector search cannot enforce constraints. Hard constraints go to SQL, and the semantic part handles the rest.

## Heads-up
Instacart has no barcodes, so joining it to Open Food Facts needs name matching (decide in week 3).
