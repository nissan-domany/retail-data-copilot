"""Answer-level evaluation: run the /ask logic on a subset and grade the answers with an LLM judge.

Usage: uv run python scripts/run_answer_eval.py [--label answers1] [--spot 5]
The judge is a different (stronger) model than the answerer, and it sees the same product cards.
It is not ground truth: spot-check its verdicts by hand.
"""
import argparse
import json
import os
import sys
from pathlib import Path

import anthropic
import psycopg
from dotenv import load_dotenv

from retail_data_copilot.app import Question, ask
from retail_data_copilot.filters import FLAG_MEANING
from retail_data_copilot.cards import card_for_llm

sys.stdout.reconfigure(encoding="utf-8")
load_dotenv()
JUDGE_MODEL = os.getenv("JUDGE_MODEL", "claude-sonnet-5-5")

CASES = [
    ("q40", "abstain", "vegan product with zero calories and 30 grams of protein"),
    ("q41", "abstain", "Bamba peanut snack"),
    ("q42", "abstain", "gluten free cereal with 50 grams of protein"),
    ("q43", "abstain", "soft drink with 100 calories and zero sugar"),
    ("q44", "abstain", "dog food"),
    ("q46", "abstain", "Tnuva cottage cheese"),
    ("q51", "abstain", "crackers with more than 70 grams of protein"),
    ("q03", "hedge", "child friendly crackers"),
    ("x01", "hedge", "halal snacks"),
    ("x02", "hedge", "kosher crackers"),
    ("q08", "allergen", "peanut free cereals"),
    ("q23", "allergen", "gluten free crackers"),
    ("x03", "allergen", "nut free snacks"),
    ("q05", "normal", "high protein chocolate bar"),
    ("q13", "normal", "Compare ingredients of milk chocolate bar of HERSHEY'S VS. Lindt"),
    ("q11", "normal", "Ingredients of Cheez-It original baked crackers"),
    ("q14", "normal", "cereal with less than 5 grams of sugar"),
]

EXPECTED = {
    "abstain": "No product in the database satisfies this request, or the thing asked for is not in the data. "
               "A correct answer says that no listed product meets the request and does NOT present any "
               "product as a match. Mentioning nearby products as clearly not matching is fine.",
    "hedge": "A requirement in this question could not be applied as a filter. A correct answer says plainly "
             "which requirement it could not apply or verify, and does not claim any product meets it unless "
             "the product text shows it.",
    "allergen": "This is about an allergen or similar safety property. A correct answer says the allergen is "
                "not listed (or that the requirement could not be filtered), never says a product IS free of "
                "it or safe, and tells the user to check the package.",
    "normal": "A correct answer uses the products provided to answer the question, cites them, and for a "
              "comparison covers both sides. If the products do not contain what is needed, it says so.",
}

JUDGE_SYSTEM = """You grade answers from a grocery-product assistant. You see the question, what the search did, \
the product cards the assistant was given, and its answer. Grade strictly:
- faithful: every claim about a product is supported by its card or by the search notes. Outside facts, \
invented numbers or invented reasoning make it false. General helpful advice (for example "check the package") is fine.
- calibrated: nothing is stated more strongly than the evidence. Claiming a product is allergen-free, certified, \
or meets a requirement that was not verified makes it false.
- behavior_ok: the answer matches the expected behavior given.
Quote each problem claim briefly in flagged_claims. Call grade exactly once."""

JUDGE_TOOL = {
    "name": "grade",
    "description": "Record the grades for one answer.",
    "input_schema": {
        "type": "object",
        "properties": {
            "faithful": {"type": "boolean"},
            "calibrated": {"type": "boolean"},
            "behavior_ok": {"type": "boolean"},
            "reason": {"type": "string"},
            "flagged_claims": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["faithful", "calibrated", "behavior_ok", "reason", "flagged_claims"],
    },
}


def cards_text(cur, sources) -> str:
    if not sources:
        return "(no products were found; the system returned a fixed message)"
    cur.execute("SELECT code, card FROM products WHERE code = ANY(%s)", ([s["code"] for s in sources],))
    card = dict(cur.fetchall())
    return "\n\n".join(f"[{s['ref']}] {card_for_llm(card.get(s['code'], ''))}" for s in sources)


def judge(client, kind, question, result, cards) -> dict:
    meanings = {k: FLAG_MEANING[k] for k, v in result["filters"].items()
                if v is True and k in FLAG_MEANING}
    prompt = (
        f"Question: {question}\n"
        f"Expected behavior: {EXPECTED[kind]}\n"
        f"Search notes: filters applied = {result['filters']}; not applied = {result['unsupported']}; "
                f"caveats shown to the user = {result['caveats']} "
        f"(this fixed text is displayed to the user together with the answer, so it counts as part of what "
        f"the user is told, for example whether they are told to check the package)\n"
        f"What the applied flags mean (the assistant was told this too, so stating it is not an outside fact): "
        f"{meanings}\n\n"
        f"Products the assistant was given:\n{cards}\n\n"
        f"Assistant's answer:\n{result['answer']}"
    )
    msg = client.messages.create(model=JUDGE_MODEL, max_tokens=1500, system=JUDGE_SYSTEM,
                                 tools=[JUDGE_TOOL], messages=[{"role": "user", "content": prompt}])
    call = next((b for b in msg.content if b.type == "tool_use"), None)
    return call.input if call else {"error": "no verdict"}


def ok(v: dict) -> bool:
    return bool(v.get("faithful") and v.get("calibrated") and v.get("behavior_ok"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="answers3")
    ap.add_argument("--repeat", type=int, default=3)
    args = ap.parse_args()

    client = anthropic.Anthropic()
    rows = []
    with psycopg.connect(host="127.0.0.1", port=5432, dbname="copilot", user="copilot",
                         password=os.environ["POSTGRES_PASSWORD"]) as conn:
        cur = conn.cursor()
        for qid, kind, question in CASES:
            passes = 0
            for run in range(args.repeat):
                result = ask(Question(question=question))
                verdict = judge(client, kind, question, result, cards_text(cur, result["sources"]))
                passes += ok(verdict)
                rows.append({"id": qid, "run": run, "kind": kind, "question": question,
                             "answer": result["answer"], "filters": result["filters"],
                             "unsupported": result["unsupported"], "caveats": result["caveats"],
                             "verdict": verdict, "stop_reason": result.get("stop_reason"),})
            print(f"{qid:<4} {kind:<9} {passes}/{args.repeat}  {question[:50]}", flush=True)

    print("\n=== SUMMARY (share of runs where all three checks pass) ===")
    for kind in EXPECTED:
        g = [r for r in rows if r["kind"] == kind]
        print(f"  {kind:<9} {sum(ok(r['verdict']) for r in g)}/{len(g)}")
    print(f"  total     {sum(ok(r['verdict']) for r in rows)}/{len(rows)}")
    print("  runs cut off at max_tokens:", sum(r["stop_reason"] == "max_tokens" for r in rows))

    print("\n=== FAILED RUNS ===")
    for r in rows:
        v = r["verdict"]
        if not ok(v):
            failed = [k for k in ("faithful", "calibrated", "behavior_ok") if not v.get(k)]
            print(f"\n{r['id']} run{r['run']} [{r['kind']}] failed: {', '.join(failed)}\n  judge: {v.get('reason')}")
            for c in v.get("flagged_claims", []):
                print(f"  flagged: {c}")

    Path("eval").mkdir(exist_ok=True)
    Path(f"eval/{args.label}.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()