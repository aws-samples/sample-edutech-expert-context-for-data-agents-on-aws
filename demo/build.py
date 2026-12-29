#!/usr/bin/env python3
"""Build demo/index.html from recorded answers. Every number on the page comes from results/ or the generator.

  python -m demo.build
"""
import json
from pathlib import Path

from edu_context.departments import department_questions
from edu_context.expert import expert_facts
from edu_context.generate import AUT, CAMPUSES, build
from edu_context.questions import questions
from edu_context.run import Library, database
from edu_context.score import NEED, grade

HERE = Path(__file__).resolve().parent


def load(run):
    return grade([json.loads(x) for x in (HERE.parent / "results" / f"{run}.jsonl").read_text(encoding="utf-8").splitlines()])


def tries(rows, arm, qid):
    """The three recorded answers of one setup to one question, in order."""
    return [{"value": r["value"].strip("* "), "ok": r["ok"]} for r in sorted(rows, key=lambda r: r["repeat"]) if r["arm"] == arm and r["qid"] == qid]


def right(rows, arm):
    hidden = [r["ok"] for r in rows if r["arm"] == arm and r["kind"] == "hidden"]
    return [sum(hidden), len(hidden)]


def query(rows, arm, qid, value):
    """The shortest recorded SQL that returns just this value when run again on the same tables."""
    db = database()
    recorded = {" ".join(s.split()) for r in rows if (r["arm"], r["qid"]) == (arm, qid) for s in r["sql"]}
    return {"text": min((s for s in recorded if db.execute(s).fetchall() == [(value,)]), key=lambda s: (len(s), s)), "value": value}


def seen(rows):
    """How often the AI got the note it needed, before and after the correction, and how often it was right with and without it."""
    rows = [r for r in rows if r["kind"] == "hidden" and r["arm"] in ("G", "GR")]
    count = lambda key, keep: [sum(r[key] for r in rows if keep(r)), sum(keep(r) for r in rows)]  # noqa: E731
    return {"before": count("found", lambda r: r["arm"] == "G"), "after": count("found", lambda r: r["arm"] == "GR"),
            "yes": count("ok", lambda r: r["found"]), "no": count("ok", lambda r: not r["found"])}


def data():
    g2, h1, d1, d2 = load("step1"), load("step2"), load("step3-round1"), load("step3-round2")
    q = {x.id: x for x in questions() + department_questions()}
    classes, tables = build()
    switched = {c["jw"]: c["switched"] for c in classes}
    facts = {n: dict(who=src.split("-")[2], text=s, table=t, field=f, source=src) for n, (t, f, s, src) in expert_facts().items()}
    return {
        "campuses": [dict(name=c, classes=[dict(start=r["zj_gh_ks"], end=r["zj_gh_js"], real=switched[r["bh"]])
                                           for r in tables["jw_bjxx"] if r["xq"] == AUT and r["xiaoqu"] == c]) for c in CAMPUSES],
        "switchNaive": round(q["H05"].naive, 1), "switchTrue": round(q["H05"].truth, 1), "handoutGap": round(q["H09"].truth, 1),
        "count": {a: tries(h1, a, "H04") for a in ("G", "GR")}, "gap": {a: tries(h1, a, "H05") for a in ("G", "GR")},
        "handout": tries(h1, "GR", "H09"), "facts": facts, "documents": len(Library(True).text),
        "cards": [dict(dept=q[i].dept, id=i, before=tries(d2, "G", i), after=tries(d2, "GR", i), notes=[facts[NEED[f]] for f in q[i].facts])
                  for i in ("P07", "P03", "P10")],
        "why": {"S0": right(g2, "S0"), "S1": right(g2, "S1"), "G": right(h1, "G"), "GR": right(h1, "GR")},
        "sql": {a: query(h1, a, "H04", v) for a, v in (("G", q["H04"].naive), ("GR", q["H04"].truth))}, "seen": seen(h1 + d2),
        "before": right(d2, "G"), "after": right(d2, "GR"), "first": [right(d1, "G"), right(d1, "GR")], "beside": right(h1, "K4"),
    }


def main():
    text = json.dumps(data(), ensure_ascii=False).replace("<", "\\u003c")
    (HERE / "index.html").write_text((HERE / "page.html").read_text(encoding="utf-8").replace("/*DATA*/null", text), encoding="utf-8")


if __name__ == "__main__":
    main()
