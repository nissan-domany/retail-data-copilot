import os

import anthropic
import httpx
import psycopg
from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel

load_dotenv()

app = FastAPI(title="Retail Data Copilot")
llm = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
LLM_MODEL = os.getenv("LLM_MODEL", "claude-haiku-5-5")  # cheap model for the baseline
TOP_K = 5

SYSTEM = (
    "You answer questions about grocery products. Use ONLY the products provided. "
    "Cite the products you rely on as [1], [2], etc. "
    "If none of the products answer the question, say so instead of guessing."
)


class Question(BaseModel):
    question: str


def embed(text: str) -> list[float]:
    r = httpx.post("http://localhost:11434/api/embed",
                   json={"model": "bge-m3", "input": [text]}, timeout=120)
    r.raise_for_status()
    return r.json()["embeddings"][0]


def search(vec: list[float], k: int):
    with psycopg.connect(host="localhost", port=5432, dbname="copilot", user="copilot",
                         password=os.environ["POSTGRES_PASSWORD"]) as conn:
        return conn.execute(
            "SELECT code, name, brands, card FROM products "
            "ORDER BY embedding <=> %s::vector LIMIT %s", (str(vec), k)).fetchall()


@app.post("/ask")
def ask(q: Question):
    products = search(embed(q.question), TOP_K)
    context = "\n\n".join(f"[{i}] {card}" for i, (_, _, _, card) in enumerate(products, 1))
    msg = llm.messages.create(
        model=LLM_MODEL, max_tokens=2000, system=SYSTEM,
        messages=[{"role": "user", "content": f"Products:\n{context}\n\nQuestion: {q.question}"}],
    )
    return {
                "answer": "".join(b.text for b in msg.content if b.type == "text"),
        "sources": [{"ref": i, "code": c, "name": n, "brands": b}
                    for i, (c, n, b, _) in enumerate(products, 1)],
    }