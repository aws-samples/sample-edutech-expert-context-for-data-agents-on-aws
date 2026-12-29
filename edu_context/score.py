#!/usr/bin/env python3
"""Grade recorded answers by their last "最终答案" line. No model takes part in grading.

  python -m edu_context.score step2            # one of results/*.jsonl
  python -m edu_context.score my-g my-gr       # several files, side by side
"""
import json
import re
import sys
from pathlib import Path

from edu_context.departments import department_questions
from edu_context.questions import questions

NEED = {"BUNDLE": "63", "RENUMBER": "61", "LECTURE1": "64", "HANDOUT": "62", "TWINROOM": "65"}  # note number per fact


def final(text):
    m = re.findall(r"最终答案[\s*]*[：:][\s*]*(.+)", text)
    return m[-1].strip() if m else ""


def same(value, want, tol, signed=False):
    if want == "不能比较":
        return value.startswith(want)
    if isinstance(want, str):
        return want in value and sum(x in value for x in ("东城", "南湖", "西山", "北苑", "直播", "双师", "录播")) == 1
    m = re.search(r"-?\d+(?:\.\d+)?", value.replace(",", "").replace("−", "-").replace("－", "-"))
    if not m:
        return False
    got = float(m.group()) if signed else abs(float(m.group()))
    return abs(got - want) <= tol + 0.051 * (tol > 0)  # one-decimal rounding


def share(rows):
    return sum(r["ok"] for r in rows) / len(rows) if rows else float("nan")


def grade(rows):
    qs = {q.id: q for q in questions() + department_questions()}
    for r in rows:
        q = qs[r["qid"]]
        v = final(r["answer"])
        r.update(kind=q.kind, dept=q.dept, value=v, ok=same(v, q.truth, q.tol, q.signed), naive=q.naive is not None and same(v, q.naive, q.tol, q.signed),
                 found=all(any(d.endswith(f"-{NEED[f]}.md") for d in r["docs"]) for f in q.facts))
    return rows


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    results = Path(__file__).resolve().parents[1] / "results"
    rows = grade([json.loads(x) for run in sys.argv[1:] for x in (results / f"{run}.jsonl").read_text(encoding="utf-8").splitlines()])
    asked = {r["qid"] for r in rows}
    qs, arms = [q for q in questions() + department_questions() if q.id in asked], list(dict.fromkeys(r["arm"] for r in rows))
    print("| question | truth | naive | " + " | ".join(arms) + " |\n" + "|---" * (3 + len(arms)) + "|")
    fmt = lambda x: f"{x:.1f}" if isinstance(x, float) else ("" if x is None else str(x))  # noqa: E731
    for q in qs:
        cells = []
        for a in arms:
            rs = [r for r in rows if r["qid"] == q.id and r["arm"] == a]
            cells.append(f"{sum(r['ok'] for r in rs)}/{len(rs)} ({', '.join(r['value'][:12] for r in rs)})")
        print(f"| {q.id} | {fmt(q.truth)} | {fmt(q.naive)} | " + " | ".join(cells) + " |")
    for a in arms:
        rs = [r for r in rows if r["arm"] == a]
        h = [r for r in rs if r["kind"] == "hidden"]
        print(f"{a}: hidden {share(h):.2f}, control {share([r for r in rs if r['kind'] == 'control']):.2f}, note found "
              f"{sum(r['found'] for r in h)}/{len(h)}, right when found {sum(r['ok'] for r in h if r['found'])}, naive "
              f"{sum(r['naive'] and not r['ok'] for r in h)}, tokens {sum(r['input_tokens'] for r in rs)}/{sum(r['output_tokens'] for r in rs)}, "
              f"median {sorted(r['seconds'] for r in rs)[len(rs) // 2]} s, hit cap {sum(r['hit_cap'] for r in rs)}")


if __name__ == "__main__":
    main()
