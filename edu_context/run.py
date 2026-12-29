#!/usr/bin/env python3
"""Ask an agent every question under one or more setups and record its answers, SQL and documents.

  python -m edu_context.run --run-id my-g  --arms G      # AWS Context, before the teachers' correction
  python -m edu_context.run --run-id my-gr --arms GR     # the same graph, after `setup_aws correct`

Options: --qids H04,H05  --repeats 1  --departments. SQL runs on this machine in DuckDB. S setups also search documents
here, K setups search the Bedrock knowledge base, and G setups the AWS Context graph. The script assumes the stack's
read-only AgentRole. Rerunning resumes, and refuses to mix answers from different code or data.
"""
import argparse
import hashlib
import json
import math
import re
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import duckdb

from edu_context.config import MODEL
from edu_context.departments import department_questions
from edu_context.expert import expert_facts
from edu_context.questions import questions

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"
MODEL_ID = f"us.{MODEL}"
CAP, K, MAX_ROWS = 30, 5, 200
TABLES = ("crm_xq_tj", "jw_bjxx", "lms_js_zq")


@dataclass(frozen=True)
class Arm:
    search: str              # "local", "kb" or "graph"
    notes: bool              # teacher notes are in the searched library
    prompt_files: tuple = ()
    field_notes: bool = False  # expert facts shown as field comments


ARMS = {
    "S0": Arm("local", False),
    "S1": Arm("local", False, ("ontology.md",)),
    "S2": Arm("local", True),
    "S3": Arm("local", False, tuple(sorted(str(p.relative_to(HERE)) for p in (HERE / "docs" / "notes").glob("*.md")))),
    "K2": Arm("kb", True),
    "K4": Arm("kb", True, field_notes=True),
    "G": Arm("graph", True),
    "GR": Arm("graph", True),  # same as G, after `setup_aws correct`
}
PROMPT = ("你是培优机构的数据分析助手，回答公司各部门同事的问题。只能使用给你的工具。表里的数可能有口径或录入上的坑，"
          "下结论之前先检索文档，确认字段含义和相关情况。说明用了哪些表和文档。仍有不确定的地方就写出来，但要给出你认为最可能的答案。"
          "最后单独一行写：最终答案：<值>")
STOP = "工具调用次数已达上限。根据已有信息作答。"


def grams(text):
    out = re.findall(r"[a-z0-9_]+", text.lower())
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        out += [run[i:i + 2] for i in range(len(run) - 1)] or [run]
    return out


class Library:
    """BM25 over whole documents. Reading is a lookup by listed name, so no path reaches the file system."""

    def __init__(self, with_notes):
        dirs = [HERE / "docs" / "core", HERE / "docs" / "other"] + [HERE / "docs" / "corpus" / d for d in ("admin", "meetings", "ops", "products")]
        if not all(d.is_dir() for d in dirs):
            sys.exit("Run `python -m edu_context.generate` first.")
        if with_notes:
            dirs.append(HERE / "docs" / "notes")
        self.text = {p.name: p.read_text(encoding="utf-8") for d in dirs for p in sorted(d.glob("*.md"))}
        self.tf = {n: Counter(grams(n + "\n" + t)) for n, t in self.text.items()}
        self.len = {n: sum(c.values()) for n, c in self.tf.items()}
        self.avg = sum(self.len.values()) / len(self.len)
        self.df = Counter(g for c in self.tf.values() for g in c)

    def search(self, query):
        def score(n):
            s = 0
            for g in set(grams(query)):
                f = self.tf[n].get(g, 0)
                if f:
                    idf = math.log(1 + (len(self.tf) - self.df[g] + 0.5) / (self.df[g] + 0.5))
                    s += idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * self.len[n] / self.avg))
            return s
        return sorted(self.text, key=lambda n: (-score(n), n))[:K]


def database():
    """In-memory copy of the tables. After loading, model SQL can't read files, reach the network or change settings."""
    con = duckdb.connect()
    for t in TABLES:
        con.read_csv(str(HERE / "data" / f"{t}.csv")).create(t)
    con.execute("SET enable_external_access=false; SET memory_limit='512MB'; SET threads=1; SET lock_configuration=true")
    return con


def schema():
    con = database()
    return "\n".join(r[0] for r in con.execute("SELECT sql FROM duckdb_tables() ORDER BY table_name").fetchall())


def system_prompt(arm, dept=""):
    role = PROMPT.replace("回答公司各部门同事的问题", f"专门为{dept}服务，回答{dept}同事的问题") if dept else PROMPT
    parts = [role, "\n\n## 表结构（DuckDB）\n\n" + schema()]
    if ARMS[arm].field_notes:
        parts.append("\n\n字段说明：\n" + "\n".join(f"- {t}.{f}：{text}" for t, f, text, _ in expert_facts().values()))
    parts += [f"\n\n## {f}\n\n{(HERE / f).read_text(encoding="utf-8")}" for f in ARMS[arm].prompt_files]
    return "".join(parts)


def answer(arm, q, lib, model, cloud=None):
    from strands import Agent, tool
    con, log = database(), {"calls": 0, "sql": [], "docs": []}

    def spend():
        log["calls"] += 1
        return log["calls"] <= CAP

    @tool
    def run_sql(sql: str) -> str:
        """执行一条只读 SQL（DuckDB 方言），返回表头和最多 200 行。"""
        if not spend():
            return STOP
        log["sql"].append(sql)
        try:
            cur = con.execute(sql)
            rows = cur.fetchmany(MAX_ROWS)
            return "\n".join("\t".join(map(str, r)) for r in [[d[0] for d in cur.description]] + rows)
        except Exception as e:  # the model reads the engine's message and fixes its SQL
            return f"ERROR: {e}"

    @tool
    def search_docs(query: str) -> str:
        """检索部门文档、会议纪要和教师反馈，返回最相关的 5 篇的文件名和正文（每篇最多 1500 字）。"""
        if not spend():
            return STOP
        hits = cloud.retrieve(query) if ARMS[arm].search == "kb" else [(n, lib.text[n]) for n in lib.search(query)]
        log["docs"] += [n for n, _ in hits]
        return "\n\n".join(f"### {n}\n{t[:1500]}" for n, t in hits)

    @tool
    def read_document(name: str) -> str:
        """按文件名读一篇文档的全文。"""
        if not spend():
            return STOP
        log["docs"].append(name)
        return lib.text.get(name, "ERROR: 没有这篇文档")[:20000]

    @tool
    def ask_context(question: str) -> str:
        """用自然语言向 AWS Context 图谱提问。它会自己搜索并沿关系遍历表、字段、文档和专家说明，返回相关内容。"""
        if not spend():
            return STOP
        text, names = cloud.ask(question)
        log["docs"] += names
        return text

    @tool
    def search_context(query: str) -> str:
        """在 AWS Context 图谱里搜索节点（表、字段、文档、专家说明），返回 5 个节点的 nodeId 和属性。"""
        if not spend():
            return STOP
        text, names = cloud.search(query)
        log["docs"] += names
        return text

    @tool
    def traverse_context(node_id: str) -> str:
        """从图谱的一个节点走一步，返回相邻节点和关系。看一个表或字段有哪些说明时用它。"""
        if not spend():
            return STOP
        text, names = cloud.neighbours(node_id)
        log["docs"] += names
        return text

    finders = [ask_context, search_context, traverse_context] if ARMS[arm].search == "graph" else [search_docs]
    agent = Agent(model=model, tools=[run_sql, *finders, read_document], system_prompt=system_prompt(arm, q.dept), callback_handler=None)
    t0 = time.monotonic()
    res = agent(f"{q.text}\n\n最终答案的格式：{q.fmt}。")
    u = res.metrics.accumulated_usage
    return {"answer": str(res).strip(), **log, "hit_cap": log["calls"] > CAP, "input_tokens": u["inputTokens"],
            "output_tokens": u["outputTokens"], "seconds": round(time.monotonic() - t0)}


def fingerprint():
    files = sorted(p for p in HERE.rglob("*") if p.suffix in (".py", ".md", ".csv", ".ttl"))
    return hashlib.sha256(b"".join(p.name.encode() + p.read_bytes() for p in files)).hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--arms", required=True)
    ap.add_argument("--qids")
    ap.add_argument("--departments", action="store_true", help="ask the 13 questions of three departments instead")
    ap.add_argument("--repeats", type=int, default=3)
    a = ap.parse_args()
    from botocore.config import Config
    from strands.models import BedrockModel

    from edu_context.cloud import Cloud, role_session
    session = role_session()
    cloud = Cloud(session)
    out = RESULTS / f"{a.run_id}.jsonl"
    out.parent.mkdir(exist_ok=True)
    if "G" in a.arms.split(",") or "GR" in a.arms.split(","):  # the two setups differ only in what the graph holds
        from edu_context.setup_aws import note_ids
        want = 0 if "G" in a.arms.split(",") else len(expert_facts())
        if {"G", "GR"} <= set(a.arms.split(",")) or len(note_ids()) != want:
            sys.exit("Run G before `setup_aws correct` and GR after it, in separate runs.")
    fp = fingerprint()
    old = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()] if out.exists() else []
    if any(r["fingerprint"] != fp for r in old):
        sys.exit("the kit changed since this run started; use a new --run-id")
    have = {(r["arm"], r["qid"], r["repeat"]) for r in old}
    jobs = [(arm, q, n) for n in range(1, a.repeats + 1) for q in (department_questions() if a.departments else questions()) for arm in a.arms.split(",")
            if (not a.qids or q.id in a.qids.split(",")) and (arm, q.id, n) not in have]
    libs = {w: Library(w) for w in (False, True)}
    model = BedrockModel(boto_session=session, model_id=MODEL_ID, max_tokens=16000,
                         boto_client_config=Config(read_timeout=300, retries={"max_attempts": 8, "mode": "adaptive"}))
    lock = threading.Lock()

    def one(job):
        arm, q, n = job
        try:
            r = answer(arm, q, libs[ARMS[arm].notes], model, cloud)
        except Exception as e:  # not logged as an answer, so the next run retries it
            print(f"ERR {arm} {q.id} r{n}: {e!r}"[:300], flush=True)
            return
        with lock, open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps({"arm": arm, "qid": q.id, "repeat": n, "fingerprint": fp, **r}, ensure_ascii=False) + "\n")

    with ThreadPoolExecutor(12) as ex:
        list(ex.map(one, jobs))
    print(f"{len(jobs)} jobs, {len(out.read_text(encoding="utf-8").splitlines())} answers in {out.name}")


if __name__ == "__main__":
    main()
