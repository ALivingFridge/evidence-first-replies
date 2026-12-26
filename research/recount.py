"""Recompute paired outcomes from the public, de-identified v3.2 trial table."""
import csv
import json
from collections import Counter
from itertools import permutations
from math import comb
from pathlib import Path

MODELS = ("GPT-5.6", "GPT-6.2")
ARMS = "ABC"
TASKS = tuple(f"Q{i:02d}" for i in range(1, 31))
HERE = Path(__file__).resolve().parent


def load(path):
    cells = {}
    tasks = {}
    with path.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            key = model, task, arm = tuple(row[k] for k in ("model", "task", "arm"))
            if (key in cells or model not in MODELS or task not in TASKS
                    or arm not in tuple(ARMS)):
                raise ValueError(f"Invalid or duplicate trial {key}")
            values = {k: int(row[k]) for k in
                      ("position", "ended", "passed", "required", "present", "correct")}
            signature = row["category"], values["required"]
            if tasks.setdefault(task, signature) != signature:
                raise ValueError(f"Inconsistent task definition {task}")
            if (values["ended"] not in (0, 1) or values["passed"] not in (0, 1)
                    or not 0 <= values["correct"] <= values["present"] <= values["required"]
                    or values["passed"] and (not values["ended"] or
                                             values["correct"] != values["required"])):
                raise ValueError(f"Invalid outcome {key}")
            cells[key] = values
    if len(cells) != len(MODELS)*len(TASKS)*len(ARMS):
        raise ValueError("Incomplete trial grid")
    for model in MODELS:
        positions = Counter(tuple(cells[model, t, a]["position"] for a in ARMS) for t in TASKS)
        if positions != Counter({p: 5 for p in permutations((1, 2, 3))}):
            raise ValueError("Unbalanced arm order")
    return cells


def compare(cells, model, arm, base, completed_only=False):
    pairs = [(cells[model, t, arm], cells[model, t, base]) for t in TASKS]
    counts = Counter((x["passed"], y["passed"]) for x, y in pairs
                     if not completed_only or (x["ended"] and y["ended"]))
    wins, losses = counts[1, 0], counts[0, 1]
    n = wins + losses
    tail = sum(comb(n, k) for k in range(min(wins, losses) + 1))
    return dict(pairs=sum(counts.values()), gains=wins, losses=losses,
                both_pass=counts[1, 1], both_fail=counts[0, 0],
                delta_pp=round(100*(wins-losses)/sum(counts.values()), 2),
                p_exact=min(1.0, 2*tail/2**n))


def summarize(path=HERE / "trials.csv"):
    cells = load(path)
    results = {}
    for model in MODELS:
        totals = {a: {k: sum(cells[model, t, a][k] for t in TASKS)
                      for k in ("ended", "passed", "required", "present", "correct")}
                  for a in ARMS}
        results[model] = dict(totals=totals, primary=compare(cells, model, "C", "A"),
                              completed_only=compare(cells, model, "C", "A", True),
                              tools_vs_base=compare(cells, model, "B", "A"),
                              full_vs_tools=compare(cells, model, "C", "B"))
    # Holm adjustment applies solely to the two primary within-model contrasts.
    floor = 0.0
    primary = [results[m]["primary"] for m in MODELS]
    for i, row in enumerate(sorted(primary, key=lambda r: r["p_exact"])):
        floor = max(floor, min(1.0, (len(primary)-i)*row["p_exact"]))
        row["p_holm"] = floor
    return dict(trials=len(cells), ended=sum(v["ended"] for v in cells.values()), models=results)


if __name__ == "__main__":
    print(json.dumps(summarize(), indent=2))
