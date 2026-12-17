# Retail Data Copilot

An AI assistant that answers questions about grocery products using retrieval-augmented generation (RAG). Work in progress: a personal project that applies LLM techniques to retail data.

## Current status (baseline RAG + data cleaning)
- 10,000 random US products from Open Food Facts, selected from 1,000,063 US products: 347,074 remained after cleaning and deduplication.
- Each product becomes a text card (name, brand, categories, labels, vegan/vegetarian status, ingredients, nutrition per 100 g), embedded locally with bge-m3 (Ollama) and stored in Postgres + pgvector.
- `POST /ask` retrieves the 5 nearest products and asks Claude to answer only from them, with citations.

## Architecture
```
question -> FastAPI -> embed (bge-m3, Ollama) -> pgvector top-5 -> Claude (answer + citations)
```

## Data quality findings
| Check | Products |
|---|---|
| US products in Open Food Facts | 1,000,063 |
| No ingredient text at all | 543,254 (54%) |
| Duplicates (same normalized name, brand, nutrition) | 34,776 (~9%) |
| Implausible nutrition values (out of range or inconsistent) | 23,801 (~6% of products reaching validation) |
| Clean unique products | 347,074 |

The corpus skews toward well-documented products, so results describe products with complete data.

## Baseline result and what it showed
Query: "vegan snack with low sugar". Pure vector search returned products with 13-76 g sugar per 100 g, including a sweetener. Embeddings capture topic, not numeric constraints or hard filters, and adding the vegan status to the cards did not fix it. Next step: SQL filters for hard constraints, then measure each change on a golden question set.
### SQL vs vector search on the same question
In the 10K sample, 856 products (8.6%) are vegan with under 5 g sugar per 100 g, so the answer exists in the data. Pure vector search did not find it, while a hand-written SQL filter on `vegan_status`, `sugars_g` and the snacks category returned sensible products immediately (roasted plantains, popcorn chips, peanuts). Conclusion: constraints belong in SQL, semantics in vectors; the open problem is converting the question into filters automatically (week 3 agent).

## Limitations
- Vector search ignores numeric constraints ("low sugar") and does not enforce filters.
- Local embedding on a CPU is slow (~1.15 products/s), so the index is limited to 10K products for now.
- The evaluation harness is not built yet, so quality is not measured in numbers.

## Roadmap
Evaluation harness with a golden question set, hybrid search and reranking, a LangGraph agent with SQL tools over Instacart data, an MCP server, tracing, and a fully local on-prem setup.

## Run locally
1. `docker compose up -d --wait` (needs a `.env` with `POSTGRES_PASSWORD` and `ANTHROPIC_API_KEY`)
2. `ollama pull bge-m3`
3. `uv run python scripts/inspect_off.py`, `scripts/load_off.py`, `scripts/embed_products.py`
4. `uv run uvicorn retail_data_copilot.app:app --reload`

## Data
Product data from [Open Food Facts](https://world.openfoodfacts.org), available under the Open Database License.