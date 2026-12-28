import os
import time

import anthropic
import psycopg
from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel

from retail_data_copilot.extract import extract_filters
from retail_data_copilot.filters import ALLERGEN_CAVEAT, ALLERGEN_FLAGS, FLAG_MEANING, caveats_for
from retail_data_copilot.search import search
from retail_data_copilot.cards import card_for_llm

load_dotenv()

app = FastAPI(title="Retail Data Copilot")
llm = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
LLM_MODEL = os.getenv("LLM_MODEL", "claude-haiku-5-5")  # cheap model for the baseline
TOP_K = 5

SYSTEM = (
    "You answer questions about grocery products. Use ONLY the products provided and the notes about the "
    "search; do not add outside facts, rules or calculations, and do not speculate about data you were not "
    "given. Cite the products you rely on as [1], [2], etc. "
    "Describe each product only from its own card. Do not rank, compare or generalize across products "
    "(for example 'the lowest sugar', 'all of them', 'the listings tag X') unless the user asked for a comparison. "
    "If the user did ask for a comparison, check every number against the cards before stating it. "
    "Do not state how many products were found or matched; refer to them by their [n] numbers. "
    "If none of the products answer the question, say so instead of guessing. "
    "If a product does not meet a requirement, say so plainly; do not present it as a match and do not ask "
    "for more information to rescue it. "
    "You are told which filters were applied (every product shown meets them, in the sense described) and "
    "which requirements could NOT be applied. For requirements that were not applied, check each product "
    "yourself against its text, and if you cannot confirm a requirement, say so plainly. "
    "A missing label is not proof that a product lacks that property. "
    "Never say a product is 'not from' a brand if its brand is unknown or not listed; say it is 'not listed as' "
    "that brand. "
    "A card's 'Allergens tagged in the ingredient list' line shows only what the data tags. An ingredient "
    "that is not in that line is untagged, not necessarily allergen-free. Never call an ingredient an "
    "allergen unless it appears in that line. Never say a product 'lists no allergens' or 'contains no "
    "allergens'; say only that no allergen is tagged. "
    "Never say a product is free of an allergen or safe for an allergy: say the allergen is not listed."
)


class Question(BaseModel):
    question: str


def ms(t0: float) -> int:
    return round((time.perf_counter() - t0) * 1000)


@app.post("/ask")
def ask(q: Question):
    t0 = time.perf_counter()
    filters = extract_filters(q.question)
    t_extract = ms(t0)
    applied = filters.model_dump(exclude_defaults=True, exclude={"unsupported"})
    unsupported = filters.unsupported
    meaning = [f"{k}: {FLAG_MEANING[k]}" for k, v in applied.items() if v is True and k in FLAG_MEANING]
    caveats = caveats_for(applied, unsupported)

    t0 = time.perf_counter()
    with psycopg.connect(host="localhost", port=5432, dbname="copilot", user="copilot",
                         password=os.environ["POSTGRES_PASSWORD"]) as conn:
        products, _ = search(conn.cursor(), q.question, TOP_K, filters=filters)
    t_search = ms(t0)

    if not products:  # nothing to cite: say so directly instead of asking the model
        text = f"I found no products that match all of these requirements: {applied or 'none'}."
        if unsupported:
            text += f" I also could not filter by: {', '.join(unsupported)}."
        return {"answer": text, "sources": [], "filters": applied, "unsupported": unsupported, "caveats": caveats,
                "timing_ms": {"extract": t_extract, "search": t_search, "answer": 0}}

    context = "\n\n".join(f"[{i}] {card_for_llm(card)}" for i, (_, _, _, card) in enumerate(products, 1))
    notes = (f"Filters already applied to the search: {applied or 'none'}\n"
             f"What the applied flags mean: {'; '.join(meaning) or 'n/a'}\n"
             f"Requirements NOT applied (check them yourself): {unsupported or 'none'}")
    t0 = time.perf_counter()
    msg = llm.messages.create(
        model=LLM_MODEL, max_tokens=4000, system=SYSTEM,
        messages=[{"role": "user", "content": f"{notes}\n\nProducts:\n{context}\n\nQuestion: {q.question}"}],
    )
    t_answer = ms(t0)
    return {
        "answer": "".join(b.text for b in msg.content if b.type == "text"),
        "sources": [{"ref": i, "code": c, "name": n, "brands": b}
                    for i, (c, n, b, _) in enumerate(products, 1)],
        "filters": applied,
        "unsupported": unsupported,
        "caveats": caveats,
        "timing_ms": {"extract": t_extract, "search": t_search, "answer": t_answer},
        "stop_reason": msg.stop_reason,
    }