# Retail Data Copilot

An AI assistant that answers questions about grocery products using retrieval-augmented generation (RAG). Work in progress: a personal project that applies LLM techniques to retail data.

## Current status (baseline RAG, data cleaning and evaluation harness)
- 10,595 US products from Open Food Facts: a 10,000 random sample plus 595 added on purpose for the evaluation questions (see `DECISIONS.md`).
- Each product becomes a text card (name, brand, categories, labels, vegan/vegetarian status, ingredients, nutrition per 100 g), embedded locally with bge-m3 (Ollama) and stored in Postgres + pgvector.
- `POST /ask` retrieves the 5 nearest products and asks Claude to answer only from them, with citations.
- A golden set of 50 questions with an automatic scorer measures retrieval quality (see Evaluation).

## Architecture
```
question -> [LLM filter extraction -> SQL WHERE] -> embed (bge-m3) -> pgvector top-5 -> Claude (answer + citations)
```
`POST /ask` returns the answer, the sources, the filters that were applied, the requirements that could not be applied (`unsupported`), allergen `caveats` and `timing_ms` per step. Requests that cannot be filtered (halal, "child friendly") are reported instead of silently dropped, and the model is told to check them itself against the product text.
Allergen warnings and "these requirements were not applied as filters" notes are built in code, not left to the model.

## Data quality findings
| Check | Products |
|---|---|
| US products in Open Food Facts | 1,000,063 |
| No ingredient text at all | 543,254 (54%) |
| Duplicates (same normalized name, brand, nutrition) | 34,776 (~9%) |
| Implausible nutrition values (out of range or inconsistent) | 23,801 (~6% of products reaching validation) |
| Clean unique products | 347,074 |

The corpus skews toward well-documented products, so results describe products with complete data.
Counts come from the first cleaning run, before package size was added to the dedup key; with size in the key more products survive. About 45 Lindt products were rejected because per-100 g values were typed into the per-serving field (inflating them 2.5x for a 40 g serving), which shows validation catches inflated values only.

## Baseline result and what it showed
Query: "vegan snack with low sugar". Pure vector search returned products with 13-76 g sugar per 100 g, including a sweetener. Embeddings capture topic, not numeric constraints or hard filters, and adding the vegan status to the cards did not fix it. Next step: SQL filters for hard constraints, then measure each change on a golden question set.
### SQL vs vector search on the same question
In the 10K sample, 856 products (8.6%) are vegan with under 5 g sugar per 100 g, so the answer exists in the data. Pure vector search did not find it, while a hand-written SQL filter on `vegan_status`, `sugars_g` and the snacks category returned sensible products immediately (roasted plantains, popcorn chips, peanuts). Conclusion: constraints belong in SQL, semantics in vectors; the open problem is converting the question into filters automatically (week 3 agent).

## Evaluation (baseline: pure vector search, top 5)
50 questions; ground truth comes from SQL rules on structured fields, because many questions have hundreds of valid answers. Score = precision@5 normalized by the best possible (min(5, number of valid products)).

| Question type | Questions | Score |
|---|---|---|
| Meaning (words in name or category) | 7 | 80% |
| Product lookup | 7 | 96% |
| Tags, diets and negation | 9 | 33% |
| Numeric limits | 11 | 13% |
| Paraphrase, typo and Hebrew variants | 4 | 55% |

Comparisons: 5.5 of 6 entities retrieved. What it shows: vector search handles meaning and names but ignores numbers and negation ("peanut free" returned peanut butter; "cereal under 5 g sugar" returned 0 of 5 valid cereals). Information missing from the card cannot be retrieved. One query for a comparison can miss one side. A Hebrew question retrieved English products, so the multilingual embeddings work. 15 questions are held out as a test set. Run it with `uv run python scripts/run_eval.py`.

### Experiment 2: LLM-extracted filters
An LLM turns the question into structured filters (numeric limits, diets, labels, category, package size) that are applied in SQL before the vector ranking. On the full set, tags and diets went from 33% to 100% and numeric limits from 13% to 94%. Filters cannot help comparisons or products that are not in the data, so a LangGraph agent with one search per product comes next. Requests that cannot be filtered (halal, "child friendly") are listed as unsupported and shown to the user.

| Question type | Vector search only | + LLM-extracted filters |
|---|---|---|
| Meaning (words in name or category) | 80% | 97% |
| Product lookup | 96% | 100% |
| Tags, diets and negation | 33% | 100% |
| Numeric limits | 13% | 94% |
| Paraphrase, typo and Hebrew variants | 55% | 95% |

26 questions improved, 0 got worse. Both columns are scored with the same ground truth. I audited the category definitions against the data and rewrote the ones that were wrong (`cereal`, `cracker`, `chocolate`; `snack` now excludes baking mixes). See `DECISIONS.md`.

### Answer-level evaluation (LLM as judge)

17 questions (no-answer, hedge, allergen, normal), each answered 3 times and graded by a stronger model on
faithfulness, calibration and correct behavior. Share of runs passing all three checks:

| Kind | Early version | Current |
|---|---|---|
| no-answer | 20/21 | 21/21 |
| hedge | 8/9 | 7/9 |
| allergen | 2/9 | 9/9 |
| normal | 9/12 | 10/12 |
| **total** | **39/51** | **47/51** |

The biggest gains came from code changes, not prompt wording: plain-text cards with an explicit
"allergens tagged" line, and safety caveats built in code. Small sample; the judge is an LLM and I
checked its verdicts by hand. Details in `DECISIONS.md`.
These answers were generated before the category audit and have not been re-run since.

## Limitations
- Vector search ignores numeric constraints and negation (measured above).
- Local embedding on a CPU is slow (~1.15 products/s), so the index is limited to ~10K products for now.
- Only 21% of products have a parsed package size; unknown size never counts as a match.
- The corpus is a random sample plus targeted additions, so scores describe this corpus, not all of Open Food Facts.
- Nutrition is per 100 g only (no per-serving matching), and one question takes about 8-11 s on a CPU.
- Allergen tags in Open Food Facts are incomplete, so "no allergen tagged" never means "allergen-free"; the app says so.
- `yogurt`, `soda` and `plant-based-milk` use a plain substring match over category text (checked against the data and fine for now); canned coconut milk counts as plant-based milk.
- Category filters other than `cereal` (snack, cracker, yogurt, chocolate, soda, plant-based milk) are plain substring matches over category text and have not been audited.
- Typos still cost ranking quality (e.g. "choclate cereal" returns one non-chocolate cereal).

## Roadmap
Done in week 2: golden set and scorer, LLM filter extraction, answer-level evaluation with an LLM judge, category audit. Next: re-run the answer-level evaluation after the category changes, compare Sonnet and Haiku as the answering model, ~10 fresh test questions, then a LangGraph agent with SQL tools (one search per product for comparisons), an MCP server, tracing, and a fully local on-prem setup.

## Run locally
1. `docker compose up -d --wait` (needs a `.env` with `POSTGRES_PASSWORD` and `ANTHROPIC_API_KEY`)
2. `ollama pull bge-m3`
3. `uv run python scripts/inspect_off.py`, `scripts/load_off.py`, `scripts/topup_off.py`, `scripts/embed_products.py`
4. `uv run uvicorn retail_data_copilot.app:app --reload`
5. Tests and evaluation: `uv run pytest`, `uv run python scripts/run_eval.py`

## Data
Product data from [Open Food Facts](https://world.openfoodfacts.org), available under the Open Database License.