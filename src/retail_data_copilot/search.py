"""Search: optional LLM-extracted filters (SQL WHERE) + vector ranking."""
import httpx

from retail_data_copilot.extract import extract_filters
from retail_data_copilot.filters import Filters, to_sql


def embed(text: str) -> str:
    r = httpx.post("http://localhost:11434/api/embed", json={"model": "bge-m3", "input": text}, timeout=60)
    r.raise_for_status()
    return "[" + ",".join(str(x) for x in r.json()["embeddings"][0]) + "]"


def search(cur, question: str, k: int = 5, use_filters: bool = False, filters: Filters | None = None):
    """Return (hits, filters). Hits are (code, name, brands, card). The filters narrow the candidates;
    vector distance ranks what is left. No fallback: if the filters match fewer than k products we
    return fewer, because padding with products that break the filters is the baseline's mistake."""
    f = filters if filters is not None else (extract_filters(question) if use_filters else Filters())
    where, params = to_sql(f)
    cur.execute(
        "SELECT code, name, brands, card FROM products WHERE embedding IS NOT NULL AND " + where +
        " ORDER BY embedding <=> %s::vector LIMIT %s",
        [*params, embed(question), k],
    )
    return cur.fetchall(), f