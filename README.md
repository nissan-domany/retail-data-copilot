# Retail Data Copilot

An AI assistant that answers questions about grocery products using retrieval-augmented generation (RAG). Work in progress: a personal project that applies LLM techniques to retail data.

## Current status (week 1: baseline RAG)
- 5,000 US products from Open Food Facts, loaded into Postgres.
- Each product is turned into a text "card", embedded locally with bge-m3 (via Ollama) and stored with pgvector.
- `POST /ask` retrieves the 5 nearest products and asks Claude to answer **only** from them, citing sources.

## Architecture
```
question -> FastAPI -> embed (bge-m3, Ollama) -> pgvector top-5 -> Claude (answer + citations)
```

## Known limitations (baseline, measured next)
- Pure vector search ignores numeric constraints such as "low sugar".
- Labels (e.g. vegan) are not part of the product cards yet.
- Duplicate products and implausible values (e.g. sugar > 100 g per 100 g) are not cleaned yet.
- Sample is the first 5,000 matching products, not a representative one.

## Roadmap
Evaluation harness with a golden question set, hybrid search and reranking, a LangGraph agent with SQL tools over Instacart data, an MCP server, tracing, and a fully local on-prem setup.

## Run locally
1. `docker compose up -d --wait` (needs a `.env` with `POSTGRES_PASSWORD` and `ANTHROPIC_API_KEY`)
2. `ollama pull bge-m3`
3. `uv run python scripts/inspect_off.py`, `scripts/load_off.py`, `scripts/embed_products.py`
4. `uv run uvicorn retail_data_copilot.app:app --reload`

## Data
Product data from [Open Food Facts](https://world.openfoodfacts.org), available under the Open Database License.