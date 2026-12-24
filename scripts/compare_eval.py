"""Compare two evaluation runs: uv run python scripts/compare_eval.py baseline filters [dev|test|all]"""
import json
import sys

from retail_data_copilot.golden import GROUPS, QUESTIONS

a_label, b_label = sys.argv[1], sys.argv[2]
split = sys.argv[3] if len(sys.argv) > 3 else "dev"
A = json.load(open(f"eval/results_{a_label}_all.json", encoding="utf-8"))
B = json.load(open(f"eval/results_{b_label}_all.json", encoding="utf-8"))
ids = {q["id"] for q in QUESTIONS if split == "all" or q.get("split", "dev") == split}
text = {q["id"]: q["text"] for q in QUESTIONS}


def norm(res, i):
    return res.get(i, {}).get("normalized")


def fmt(x):
    return "-" if x is None else f"{x:.0%}"


print(f"split = {split}\n{'group':<36}{a_label:>10}{b_label:>10}")
for name, group in GROUPS.items():
    row = []
    for res in (A, B):
        vals = [norm(res, i) for i in group if i in ids and norm(res, i) is not None]
        row.append(sum(vals) / len(vals) if vals else None)
    print(f"{name:<36}{fmt(row[0]):>10}{fmt(row[1]):>10}")

worse = [i for i in sorted(ids) if None not in (norm(A, i), norm(B, i)) and norm(B, i) < norm(A, i) - 1e-9]
better = [i for i in sorted(ids) if None not in (norm(A, i), norm(B, i)) and norm(B, i) > norm(A, i) + 1e-9]
print(f"\nimproved: {len(better)}   got worse: {len(worse)}")
for i in worse:
    print(f"  worse {i}: {fmt(norm(A, i))} -> {fmt(norm(B, i))}  {text[i]}")

print("\nstill below 100% with filters:")
for i in sorted(ids):
    v = norm(B, i)
    if v is not None and v < 1 - 1e-9:
        print(f"  {i}: {fmt(v)}  {text[i]}  filters={B[i]['filters']}")