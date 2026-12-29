import json
import sys
from pathlib import Path

import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Annotations, Match, Template
from cdk_nag import AwsSolutionsChecks

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "infra"))
from app import tables  # noqa: E402
from stack import ContextSampleStack  # noqa: E402

RUNNER = "arn:aws:iam::111111111111:role/Runner"


@pytest.fixture(scope="module")
def tpl():
    return Template.from_stack(ContextSampleStack(cdk.App(), "T", tables=tables(), runner_arn=RUNNER,
                                              env=cdk.Environment(account="111111111111", region="us-east-1")))


def test_buckets_are_private_encrypted_and_tls_only(tpl):
    buckets = tpl.find_resources("AWS::S3::Bucket").values()
    assert len(buckets) == 2
    for b in buckets:
        assert set(b["Properties"]["PublicAccessBlockConfiguration"].values()) == {True}
        assert b["Properties"]["BucketEncryption"]
    assert json.dumps(tpl.find_resources("AWS::S3::BucketPolicy")).count('"aws:SecureTransport": "false"') == 2


def test_only_the_runner_assumes_the_agent_role(tpl):
    roles = {k: v["Properties"]["AssumeRolePolicyDocument"]["Statement"][0] for k, v in tpl.find_resources("AWS::IAM::Role").items()}
    agent = next(v for k, v in roles.items() if k.startswith("AgentRole"))
    assert agent["Principal"] == {"AWS": RUNNER}
    services = [v for v in roles.values() if v["Principal"].get("Service") in ("bedrock.amazonaws.com", "glue.amazonaws.com")]
    assert len(services) == 3
    assert all(v["Condition"]["StringEquals"]["aws:SourceAccount"] == "111111111111" and v["Condition"]["ArnLike"] for v in services)


def test_no_wildcard_resource_and_the_agent_writes_nothing(tpl):
    stmts = [s for p in tpl.find_resources("AWS::IAM::Policy").values() for s in p["Properties"]["PolicyDocument"]["Statement"]]
    actions = [a for s in stmts for a in ([s["Action"]] if isinstance(s["Action"], str) else s["Action"])]
    assert all(s["Resource"] != "*" for s in stmts)
    assert not [a for a in actions if a.split(":")[1].startswith(("Create", "Put", "Delete", "Update", "*"))]


def test_cdk_nag_finds_nothing_that_is_not_explained_in_the_stack():
    app = cdk.App()
    stack = ContextSampleStack(app, "Nag", tables=tables(), runner_arn=RUNNER)
    cdk.Aspects.of(app).add(AwsSolutionsChecks())
    found = Annotations.from_stack(stack)
    assert [m.entry.data for m in found.find_error("*", Match.any_value()) + found.find_warning("*", Match.any_value())] == []


def test_three_tables_with_typed_columns(tpl):
    cols = {t["Properties"]["TableInput"]["Name"]: {c["Name"]: c["Type"] for c in t["Properties"]["TableInput"]["StorageDescriptor"]["Columns"]}
            for t in tpl.find_resources("AWS::Glue::Table").values()}
    assert set(cols) == {"crm_xq_tj", "jw_bjxx", "lms_js_zq"}
    assert cols["crm_xq_tj"]["rs_lb"] == "bigint" and cols["jw_bjxx"]["zj_gh_js"] == "string"


def test_field_comments_hold_the_documented_meaning_and_no_teacher_fact():
    comments = {c: m for cols in tables().values() for c, _, m in cols}
    assert comments["rs_xb"] == "续报订单人数" and comments["zj_gh_js"] == "结课时主讲工号"
    assert comments["crm_bjbm"] == "对应的交易系统班级编码" and comments["xiaoqu"] == "校区"
    assert not any(w in m for m in comments.values() for w in ("新工号", "订正", "顺延", "印刷件"))
