import csv
import hashlib
import json

import pytest

from edu_context import run
from edu_context.departments import DEPARTMENTS, department_questions
from edu_context.expert import expert_facts
from edu_context.generate import HERE, build
from edu_context.questions import questions
from edu_context.score import final, grade, same


def test_csv_matches_generator():
    for name, rows in build()[1].items():
        with open(HERE / "data" / f"{name}.csv", newline="", encoding="utf-8") as f:
            assert list(csv.DictReader(f)) == [{k: str(v) for k, v in r.items()} for r in rows]


@pytest.mark.parametrize("q", questions() + department_questions(), ids=lambda q: q.id)
def test_truth_and_naive_are_told_apart(q):
    show = lambda v: v if isinstance(v, str) else f"{v:.1f}%"  # noqa: E731
    assert same(show(q.truth), q.truth, q.tol, q.signed)
    if q.naive is not None:
        assert not same(show(q.naive), q.truth, q.tol, q.signed), (q.truth, q.naive)


def test_final_line():
    assert final("分析\n**最终答案：45.7%**") == "45.7%**"
    assert final("最终答案：1\n最终答案: 2") == "2"
    assert not same("东城或北苑", "东城", 0)
    assert not same("", 3, 0)
    assert same(final("最终答案：-3.3 个百分点"), -3.3, 0.6, True) and not same("−3.3", 3.3, 0.6, True)


def test_only_s2_can_search_the_notes_and_only_s3_reads_them():
    notes = {p.name for p in (HERE / "docs" / "notes").glob("*.md")}
    assert len(notes) == 5
    assert not notes & set(run.Library(False).text) and notes <= set(run.Library(True).text)
    assert "工号" not in run.system_prompt("S1").replace("主讲工号", "") and "新工号" in run.system_prompt("S3")


@pytest.mark.parametrize("sql", ["SELECT * FROM read_text('/etc/hostname')", "COPY jw_bjxx TO '/tmp/x.csv'", "SET enable_external_access=true"])
def test_model_sql_cannot_leave_the_database(sql):
    with pytest.raises(Exception):
        run.database().execute(sql)


def test_field_notes_and_graph_correction_use_the_teachers_own_sentences():
    facts = expert_facts()
    assert len(facts) == 5
    for table, field, sentence, source in facts.values():
        assert sentence in (HERE / "docs" / "notes" / source).read_text(encoding="utf-8") and field in run.schema()
        assert sentence in run.system_prompt("K4") and sentence not in run.system_prompt("K2") + run.system_prompt("GR")


def test_departments_ask_new_questions_and_each_gets_its_own_agent():
    old, new = questions(), department_questions()
    assert not {q.text for q in old} & {q.text for q in new}
    for d in DEPARTMENTS:
        mine = [q for q in new if q.dept == d]
        assert sum(q.kind == "hidden" for q in mine) >= 3 and sum(q.kind == "control" for q in mine) == 1
        assert f"专门为{d}服务" in run.system_prompt("GR", d)


def test_recorded_runs_reproduce_the_published_results():
    def right(run, arm, kind="hidden"):
        rows = grade([json.loads(x) for x in (HERE.parent / "results" / f"{run}.jsonl").read_text(encoding="utf-8").splitlines()])
        ok = [r["ok"] for r in rows if r["arm"] == arm and r["kind"] == kind]
        return sum(ok), len(ok)
    assert [right("step1", a) for a in ("S0", "S1", "S2", "S3")] == [(5, 30), (6, 30), (15, 30), (28, 30)]
    assert [right("step2", a) for a in ("K2", "K4", "G", "GR")] == [(13, 30), (30, 30), (12, 30), (21, 30)]
    assert [right("step3-round1", a) for a in ("G", "GR", "K4")] == [(11, 30), (27, 30), (30, 30)]
    assert [right("step3-round2", a) for a in ("G", "GR")] == [(15, 30), (28, 30)]


def test_library_is_the_one_the_recorded_runs_searched():
    text = run.Library(True).text
    assert len(text) == 2896
    assert hashlib.sha256("".join(k + v for k, v in sorted(text.items())).encode()).hexdigest() == "8c6a33870f3a48f8555dffbe8741b7bf6932968a3fb0483d25e0d5bce18ec65a"  # pragma: allowlist secret


def test_correct_explains_a_change_that_a_curation_policy_holds(monkeypatch):
    from edu_context import setup_aws

    class Held:
        def create_change_set(self, **kw):
            return {"id": "cs-1", "status": "PENDING"}

        get_change_set = create_change_set
    monkeypatch.setattr(setup_aws, "client", lambda name: Held())
    monkeypatch.setattr(setup_aws, "context_id", lambda: "ac-1")
    monkeypatch.setattr(setup_aws.time, "sleep", lambda s: None)
    with pytest.raises(SystemExit, match="Curation tab"):
        setup_aws.change([])


def test_field_that_has_not_reached_the_graph_is_reported_as_missing(monkeypatch):
    from edu_context import setup_aws

    class OnlyTable:
        def traverse_agent_context(self, **kw):
            return {"items": [{"nodeId": "glueColumn:x:other"}]}
    monkeypatch.setattr(setup_aws, "client", lambda name: OnlyTable())
    monkeypatch.setattr(setup_aws, "context_id", lambda: "ac-1")
    monkeypatch.setattr(setup_aws, "table_node", lambda t: "glueTable:x")
    assert setup_aws.field_node("jw_bjxx", "zj_gh_js") is None


@pytest.mark.parametrize("age, done", [(None, False), (60, False), (600, True)])
def test_extraction_is_done_only_after_changes_stop(monkeypatch, age, done):
    import datetime
    import time

    from edu_context import setup_aws

    class Graph:
        def list_change_sets(self, **kw):
            return {"items": [] if age is None else [{"createdAt": datetime.datetime.fromtimestamp(time.time() - age, datetime.timezone.utc)}]}
    monkeypatch.setattr(setup_aws, "client", lambda name: Graph())
    monkeypatch.setattr(setup_aws, "context_id", lambda: "ac-1")
    assert setup_aws.extracted() is done
