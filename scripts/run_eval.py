"""Retrieval evaluation on the golden set.

Usage: uv run python scripts/run_eval.py [--k 5] [--label baseline] [--split all|dev|test] [--filters]
--filters = experiment 2: LLM-extracted filters applied as a SQL WHERE before the vector ranking.
Writes eval/results_<label>_<split>.json.
"""
import argparse
import json
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from retail_data_copilot.golden import GROUPS, QUESTIONS
from retail_data_copilot.search import search

sys.stdout.reconfigure(encoding="utf-8")
load_dotenv()


def esc(sql: str) -> str:
    return sql.replace("%", "%%")  # literal % inside a query that also has parameters


def count_where(cur, preds: dict) -> int:
    where = " AND ".join(f"({p})" for p in preds.values())
    cur.execute(f"SELECT count(*) FROM products WHERE embedding IS NOT NULL AND {where}")
    return cur.fetchone()[0]


def satisfied(cur, codes: list, preds: dict) -> dict:
    cols = ", ".join(f"COALESCE(({esc(p)}), false)" for p in preds.values())
    cur.execute(f"SELECT code, {cols} FROM products WHERE code = ANY(%s)", (codes,))
    return {row[0]: list(row[1:]) for row in cur.fetchall()}


def show(hits, sat):
    for i, h in enumerate(hits, 1):
        marks = " ".join(("Y" if ok else "-") for ok in sat[h[0]])
        print(f"  {i}. [{marks}] {h[1][:55]} | {(h[2] or '')[:20]}")


def score_constraints(cur, q, hits, k):
    names = list(q["constraints"])
    codes = [h[0] for h in hits]
    sat = satisfied(cur, codes, q["constraints"])
    n_all = count_where(cur, q["constraints"])
    per = {n: sum(sat[c][i] for c in codes) / max(len(hits), 1) for i, n in enumerate(names)}
    valid = [c for c in codes if all(sat[c])]
    precision = len(valid) / k
    ceiling = min(k, n_all)
    normalized = len(valid) / ceiling if ceiling else None
    print(f"  valid products in DB: {n_all}" + ("  -> expected behaviour: ABSTAIN" if n_all == 0 else ""))
    if q.get("expect") == "abstain" and n_all > 0:
        print("  !! this question was meant to have NO valid answer, but the DB has some: fix the question")
    if not hits:
        print("  returned nothing" + (" (correct abstention)" if n_all == 0 else " (missed valid products)"))
    show(hits, sat)
    print(f"  constraints: {' | '.join(names)}")
    print("  per-constraint: " + ", ".join(f"{n}={v:.0%}" for n, v in per.items()))
    if normalized is None:
        print(f"  precision@k: {precision:.0%}")
    else:
        print(f"  precision@k: {precision:.0%}   vs best possible: {len(valid)}/{ceiling} = {normalized:.0%}")
    out = {"answer_set_size": n_all, "per_constraint": per, "precision_at_k": precision,
           "normalized": normalized}
    if q.get("distinct_sizes") and valid:
        cur.execute("SELECT DISTINCT size_value, size_unit FROM products WHERE code = ANY(%s)", (valid,))
        sizes = cur.fetchall()
        print(f"  distinct volumes among valid hits: {len(sizes)} {sizes}")
        out["distinct_sizes"] = len(sizes)
    return out


def score_compare(cur, q, hits):
    names = list(q["entities"])
    codes = [h[0] for h in hits]
    sat = satisfied(cur, codes, q["entities"])
    covered = {n: any(sat[c][i] for c in codes) for i, n in enumerate(names)}
    show(hits, sat)
    in_db = {n: count_where(cur, {n: q["entities"][n]}) for n in names}
    print("  entities (in DB): " + ", ".join(f"{n}={in_db[n]}" for n in names))
    print("  covered: " + ", ".join(f"{n}={'yes' if v else 'NO'}" for n, v in covered.items()))
    return {"groups_covered": sum(covered.values()) / len(names), "mrr": 0.0}


def score_pinned(q, hits):
    codes = [h[0] for h in hits]
    group_hits, ranks = [], []
    for g in q["groups"]:
        pos = [i for i, c in enumerate(codes, 1) if c in g]
        group_hits.append(bool(pos))
        if pos:
            ranks.append(pos[0])
    for i, h in enumerate(hits, 1):
        mark = "Y" if any(h[0] in g for g in q["groups"]) else "-"
        print(f"  {i}. [{mark}] {h[1][:55]} | {(h[2] or '')[:20]}")
    mrr = 1 / min(ranks) if ranks else 0.0
    print(f"  groups covered: {sum(group_hits)}/{len(q['groups'])}  first-hit MRR: {mrr:.2f}")
    return {"groups_covered": sum(group_hits) / len(q["groups"]), "mrr": mrr}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--label", default="baseline")
    ap.add_argument("--split", choices=["all", "dev", "test"], default="all")
    ap.add_argument("--filters", action="store_true")
    args = ap.parse_args()
    qs = [q for q in QUESTIONS if args.split == "all" or q.get("split", "dev") == args.split]

    results = {}
    with psycopg.connect(host="127.0.0.1", port=5432, user="copilot", dbname="copilot",
                         password=os.environ["POSTGRES_PASSWORD"]) as conn:
        cur = conn.cursor()
        for q in qs:
            print(f"\n{q['id']} [{q.get('split', 'dev')}]  {q['text']}")
            if q.get("caveat"):
                print(f"  note: {q['caveat']}")
            hits, f = search(cur, q["text"], args.k, use_filters=args.filters)
            used = f.model_dump(exclude_defaults=True)
            if args.filters:
                print(f"  filters: {used}")
            if q["type"] == "constraints":
                r = score_constraints(cur, q, hits, args.k)
            elif q["type"] == "compare":
                r = score_compare(cur, q, hits)
            else:
                r = score_pinned(q, hits)
            r["returned"] = len(hits)
            r["filters"] = used
            results[q["id"]] = r

    cons = [results[q["id"]] for q in qs
            if q["type"] == "constraints" and results[q["id"]]["normalized"] is not None]
    multi = [results[q["id"]] for q in qs if q["type"] in ("pinned", "compare")]
    noans = [q["id"] for q in qs if q["type"] == "constraints" and results[q["id"]]["answer_set_size"] == 0]
    silent = [i for i in noans if results[i]["returned"] == 0]
    print(f"\n=== SUMMARY (split={args.split}, k={args.k}, filters={args.filters}) ===")
    if cons:
        print(f"filter/lookup questions ({len(cons)}): mean normalized precision = "
              f"{sum(r['normalized'] for r in cons) / len(cons):.0%}")
    if multi:
        print(f"pinned/compare questions ({len(multi)}): mean entities covered = "
              f"{sum(r['groups_covered'] for r in multi) / len(multi):.0%}")
    print(f"no-answer questions: {len(noans)}; returned nothing (correct abstention): {len(silent)}")
    print("by question type (mean normalized precision):")
    for name, ids in GROUPS.items():
        vals = [results[i]["normalized"] for i in ids
                if i in results and results[i].get("normalized") is not None]
        if vals:
            print(f"  {name:<36} {sum(vals) / len(vals):.0%}  (n={len(vals)})")

    Path("eval").mkdir(exist_ok=True)
    Path(f"eval/results_{args.label}_{args.split}.json").write_text(json.dumps(results, indent=2),
                                                                    encoding="utf-8")


if __name__ == "__main__":
    main()