#!/usr/bin/env python3
"""cdk deploy -c runner_arn=<role or user ARN> [-c kb_id=<id>]     (see README.md)"""
import csv
import os
import re
import sys
from pathlib import Path

import aws_cdk as cdk

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "infra")]
from edu_context.config import REGION, STACK  # noqa: E402
from stack import ContextSampleStack  # noqa: E402

DATA = ROOT / "edu_context" / "data"


def meanings():
    """{field: meaning} from the IT department's document, which every setup can also read."""
    text = (DATA.parent / "docs" / "core" / "信息部-报表字段说明.md").read_text(encoding="utf-8")
    out = {}
    for fields, meaning in re.findall(r"^\| ([a-z_、]+) \| (.+) \|$", text, re.M):
        names, parts = fields.split("、"), meaning.split("、")
        out.update(zip(names, parts if len(parts) == len(names) else [meaning] * len(names)))
    return out


def tables():
    """{table: [(field, hive type, comment)]}"""
    out, comment = {}, meanings()
    for p in sorted(DATA.glob("*.csv")):
        rows = list(csv.DictReader(p.open(encoding="utf-8")))
        out[p.stem] = [(c, "bigint" if all(r[c].isdigit() for r in rows) else "string", comment[c]) for c in rows[0]]
    return out


if __name__ == "__main__":
    app = cdk.App()
    runner = app.node.try_get_context("runner_arn")
    if not runner:
        sys.exit("Pass -c runner_arn=$(python -m edu_context.setup_aws runner-arn)")
    ContextSampleStack(app, STACK, tables=tables(), runner_arn=runner, kb_id=app.node.try_get_context("kb_id") or "*",
                       env=cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region=REGION))
    app.synth()
