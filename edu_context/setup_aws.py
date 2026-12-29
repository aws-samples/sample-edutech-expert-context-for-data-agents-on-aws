#!/usr/bin/env python3
"""Create, correct and remove what the AWS CDK stack can't: the knowledge base, the ontology, two connections and the Agent Context.

  python -m edu_context.setup_aws runner-arn   # the IAM role or user you are signed in as, for `cdk deploy -c runner_arn=...`
  python -m edu_context.setup_aws create       # after `cdk deploy`; safe to run again if it stops
  python -m edu_context.setup_aws correct      # attach the five teacher sentences to the fields they explain
  python -m edu_context.setup_aws uncorrect    # take them out again
  python -m edu_context.setup_aws status
  python -m edu_context.setup_aws cleanup      # before `cdk destroy`

Every step looks a resource up by name first, so a step can be repeated.
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import boto3
from botocore.config import Config

from edu_context.config import DATABASE, NAME, REGION, STACK
from edu_context.expert import expert_facts
from edu_context.generate import HERE

STATE = Path(__file__).resolve().parents[1] / ".setup-state.json"  # remembers whether this script turned discovery on
NS = "CUSTOM::EXAMPLE_EDU_ONTOLOGY_LEARNING"  # AWS Context derives this from the ontology's IRI


@lru_cache
def client(name):
    return boto3.Session(region_name=REGION).client(name, config=Config(max_pool_connections=30, retries={"max_attempts": 8, "mode": "adaptive"}))


@lru_cache
def outputs():
    stack = client("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]
    return {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}


def pages(call, key, **kw):
    """All items of a list call, following nextToken."""
    while True:
        r = call(**kw)
        yield from r[key]
        if not r.get("nextToken"):
            return
        kw["nextToken"] = r["nextToken"]


def by_name(items, name, key="id"):
    return next((x[key] for x in items if x["name"] == name), None)


def kb_id():
    return by_name(pages(client("bedrock-agent").list_knowledge_bases, "knowledgeBaseSummaries"), NAME, "knowledgeBaseId")


def ds_id():
    return by_name(pages(client("bedrock-agent").list_data_sources, "dataSourceSummaries", knowledgeBaseId=kb_id()), NAME, "dataSourceId")


def connection_id(kind):
    return by_name(pages(client("context").list_connections, "items"), f"{NAME}-{kind}")


def ontology_id():
    return by_name(pages(client("context").list_ontologies, "items"), NAME)


def context_id():
    return by_name(pages(client("context").list_agent_contexts, "items"), NAME)


def wait(what, check, minutes=10, every=5):
    """Poll check() until it is true. A status that says it failed stops the script."""
    print(f"waiting for {what} ...", flush=True)
    for _ in range(int(minutes * 60 / every)):
        state = check()
        if isinstance(state, str) and ("FAIL" in state or "UNSUCCESSFUL" in state):
            sys.exit(f"{what}: {state}")
        if state is True:
            return
        time.sleep(every)
    sys.exit(f"{what} is not ready after {minutes} minutes. Run the same command again to continue.")


def is_or_status(status, want):
    return True if status == want else status


# ---------- create

def upload():
    from edu_context.run import Library
    s3, o = client("s3"), outputs()
    docs = Library(True).text
    with ThreadPoolExecutor(20) as ex:
        list(ex.map(lambda d: s3.put_object(Bucket=o["DocsBucket"], Key=f"docs/{d[0]}", Body=d[1].encode()), docs.items()))
    for p in (HERE / "data").glob("*.csv"):
        s3.upload_file(str(p), o["LakeBucket"], f"{p.stem}/{p.name}")
    print(f"uploaded {len(docs)} documents and 3 tables")


def knowledge_base():
    a, o = client("bedrock-agent"), outputs()
    if not kb_id():
        a.create_knowledge_base(name=NAME, roleArn=o["KbServiceRoleArn"], knowledgeBaseConfiguration={
            "type": "MANAGED", "managedKnowledgeBaseConfiguration": {"embeddingModelType": "MANAGED"}})
    wait("the knowledge base", lambda: bool(kb_id()) and is_or_status(a.get_knowledge_base(knowledgeBaseId=kb_id())["knowledgeBase"]["status"], "ACTIVE"))
    if not ds_id():
        a.create_data_source(knowledgeBaseId=kb_id(), name=NAME, dataDeletionPolicy="DELETE", dataSourceConfiguration={
            "type": "MANAGED_KNOWLEDGE_BASE_CONNECTOR", "managedKnowledgeBaseConnectorConfiguration": {"connectorParameters": {
                "type": "S3", "version": "1", "connectionConfiguration": {
                    "bucketName": o["DocsBucket"], "bucketOwnerAccountId": o["AccountId"]},
                "deletionProtectionConfiguration": {"enableDeletionProtection": False}}}})


def discovery():
    """Business context and search for the AWS Glue Data Catalog. The setting covers this account and Region."""
    glue = client("glue")
    if glue.get_catalog_discovery().get("Mode") != "OPTED_IN":
        STATE.write_text(json.dumps({"turned_discovery_on": REGION}), encoding="utf-8")
        glue.put_catalog_discovery(Mode="OPTED_IN")
    wait("AWS Glue catalog discovery", lambda: glue.get_catalog_discovery().get("Mode") == "OPTED_IN")


def ontology():
    c = client("context")
    if not ontology_id():
        c.create_ontology(name=NAME, sourceFormat="TURTLE", source=(HERE / "ontology.ttl").read_text(encoding="utf-8"))
    wait("the ontology", lambda: bool(ontology_id()) and is_or_status(c.get_ontology(ontologyId=ontology_id())["status"], "PUBLISHED"))


def connections():
    c, o = client("context"), outputs()
    if not connection_id("glue"):  # scoped to the sample's database; without a scope it would read the whole catalog
        c.create_connection(name=f"{NAME}-glue", ingestionConfig={"roleArn": o["ContextGlueIngestionRoleArn"]},
                            dataSource={"type": "GLUE_DATA_CATALOG", "location": {"arn": f"arn:aws:glue:{REGION}:{o['AccountId']}:catalog"}},
                            scope={"selectors": [{"path": [{"level": "glueService", "id": "GLUE"}, {"level": "glueDatabase", "id": DATABASE}]}]})
    if not connection_id("docs"):
        c.create_connection(name=f"{NAME}-docs", ingestionConfig={"roleArn": o["ContextKbIngestionRoleArn"]}, dataSource={
            "type": "BEDROCK_KNOWLEDGE_BASE", "location": {"arn": f"arn:aws:bedrock:{REGION}:{o['AccountId']}:knowledge-base/{kb_id()}"}})
    for kind in ("glue", "docs"):
        wait(f"the {kind} connection", lambda: bool(connection_id(kind)) and is_or_status(c.get_connection(connectionId=connection_id(kind))["status"], "ACTIVE"))


def agent_context():
    c = client("context")
    if not context_id():
        c.create_agent_context(name=NAME, entityResolutionConfig={"status": "ENABLED"}, connectionMappings=[
            {"connectionId": connection_id("glue"), "type": "GLUE_DATA_CATALOG", "ontologyMappings": [{"ontologyId": f"arn:aws:context:{REGION}::ontology/data"}]},
            {"connectionId": connection_id("docs"), "type": "BEDROCK_KNOWLEDGE_BASE", "ontologyMappings": [{"ontologyId": ontology_id()}]}])
    wait("the Agent Context", lambda: bool(context_id()) and is_or_status(c.get_agent_context(agentContextId=context_id())["status"], "ACTIVE"))


def table_node(table):
    items = client("context").search_agent_context(agentContextId=context_id(), query=table, maxResults=10, searchType="KEYWORD")["items"]
    return next((x["nodeId"] for x in items if x["nodeId"].startswith("glueTable:") and x["nodeId"].endswith(f"%2F{DATABASE}%2F{table}")), None)


def sync_tables():
    """The connection syncs on change events, and these tables are older than the connection. Update each one to send an event."""
    glue, names = client("glue"), sorted(p.stem for p in (HERE / "data").glob("*.csv"))
    for name in names:
        if not table_node(name):
            t = glue.get_table(DatabaseName=DATABASE, Name=name)["Table"]
            glue.update_table(DatabaseName=DATABASE, TableInput={
                "Name": name, "TableType": t["TableType"], "StorageDescriptor": t["StorageDescriptor"],
                "Parameters": {**t["Parameters"], "context_sync": str(int(time.time()))}})
    wait("the tables and fields to reach the graph (this can take 20 minutes or more)", lambda: all(table_node(n) for n in names) and all(
        field_node(t, f) for t, f, _, _ in expert_facts().values()), minutes=60, every=10)


def ingest():
    a = client("bedrock-agent")
    ids = dict(knowledgeBaseId=kb_id(), dataSourceId=ds_id())

    def latest():
        jobs = list(pages(a.list_ingestion_jobs, "ingestionJobSummaries", **ids))
        return max(jobs, key=lambda j: j["startedAt"])["status"] if jobs else None
    if latest() not in ("COMPLETE", "IN_PROGRESS", "STARTING"):
        a.start_ingestion_job(**ids)
    wait("the documents to be indexed", lambda: is_or_status(latest(), "COMPLETE"), minutes=60, every=15)


def extracted(quiet_minutes=5):
    """After indexing, AWS Context still copies the documents into the graph, about 100 a minute, one change set each.
    Until that stops, a search can miss the teachers' notes. The list is newest first."""
    last = client("context").list_change_sets(agentContextId=context_id(), status="PUBLISHED", generatedBy="DATA_SOURCE_EXTRACTION", maxResults=1)["items"]
    return bool(last) and time.time() - last[0]["createdAt"].timestamp() > quiet_minutes * 60


def extraction():
    wait("the documents to reach the graph (this can take 30 minutes or more)", extracted, minutes=120, every=30)


def create():
    for step in (upload, knowledge_base, discovery, ontology, connections, agent_context, sync_tables, ingest, extraction):
        step()
    status()


# ---------- the teachers' correction

def field_node(table, field):
    near = client("context").traverse_agent_context(agentContextId=context_id(), nodeId=table_node(table), maxResults=50,
                                                    traversalStrategy={"direction": "OUTGOING", "maxDepth": 1})["items"]
    return next((x["nodeId"] for x in near if x["nodeId"].startswith("glueColumn:") and x["nodeId"].endswith(f":{field}")), None)


def change(operations):
    c = client("context")
    r = c.create_change_set(agentContextId=context_id(), operations=operations)
    for _ in range(60):
        if r["status"] in ("PUBLISHED", "FAILED", "SUPPRESSED"):
            break
        time.sleep(1)  # nosemgrep: arbitrary-sleep  (pause between two status checks)
        r = c.get_change_set(agentContextId=context_id(), changeSetId=r["id"])
    if r["status"] == "PENDING":
        sys.exit(f"A curation policy holds change set {r['id']} for review. Accept it on the Curation tab of the Agent Context, then run this again.")
    if r["status"] != "PUBLISHED":
        raise RuntimeError(f"change set {r['id']} is {r['status']}: {r.get('failureReasons')}")


def note_ids():
    """The expert notes that hang on the five fields right now."""
    found = set()
    for table, field, _, _ in expert_facts().values():
        near = client("context").traverse_agent_context(agentContextId=context_id(), nodeId=field_node(table, field), maxResults=50,
                                                        traversalStrategy={"direction": "BOTH", "maxDepth": 1})["items"]
        found |= {x["nodeId"] for x in near if x["nodeId"].startswith("expertNote:")}
    return found


def correct():
    """One EXPERT_NOTE node per sentence, and one EXPLAINS_FIELD edge from it to the field it explains."""
    facts = expert_facts()

    def text(**p):
        return {k: {"stringValue": v} for k, v in p.items()}
    change([{"put": {"properties": text(nodeType=f"{NS}::V::EXPERT_NOTE", expertNoteId=k, name=f"专家说明：{f}", summary=s, source=src)}}
            for k, (_, f, s, src) in facts.items()])
    change([{"put": {"entity": {"edgeId": {"from": f"expertNote:{k}", "to": field_node(t, f)}},
                     "properties": text(edgeType=f"{NS}::E::EXPLAINS_FIELD")}} for k, (t, f, _, _) in facts.items()])
    wait("the five sentences to show on their fields", lambda: len(note_ids()) == len(facts), minutes=3)


def uncorrect():
    change([{"delete": {"entity": {"nodeId": f"expertNote:{k}"}}} for k in expert_facts()])
    wait("the sentences to be gone", lambda: not note_ids(), minutes=3)


# ---------- status and cleanup

def status():
    print("knowledge base ", kb_id())
    print("ontology       ", ontology_id())
    print("connections    ", connection_id("glue"), connection_id("docs"))
    print("Agent Context  ", context_id())
    if context_id() and all(table_node(p.stem) for p in (HERE / "data").glob("*.csv")):
        print("teacher notes  ", len(note_ids()), "of", len(expert_facts()), "attached")


def cleanup():
    """Delete in dependency order. Only resources that carry this sample's name are touched."""
    c, a = client("context"), client("bedrock-agent")
    if context_id():
        c.delete_agent_context(agentContextId=context_id())
        wait("the Agent Context to be deleted", lambda: not context_id())
    for kind in ("glue", "docs"):
        if connection_id(kind):
            c.delete_connection(connectionId=connection_id(kind))
    if ontology_id():
        c.delete_ontology(ontologyId=ontology_id())
    wait("the connections and the ontology to be deleted", lambda: not (connection_id("glue") or connection_id("docs") or ontology_id()))
    if kb_id():
        def source_status():
            return next((x["status"] for x in pages(a.list_data_sources, "dataSourceSummaries", knowledgeBaseId=kb_id())), True)
        if ds_id() and source_status() != "DELETING":
            a.delete_data_source(knowledgeBaseId=kb_id(), dataSourceId=ds_id())
        wait("the data source to be deleted (this can take 30 minutes or more)", source_status, minutes=90, every=15)
        a.delete_knowledge_base(knowledgeBaseId=kb_id())
        wait("the knowledge base to be deleted", lambda: not kb_id(), minutes=15)
    if STATE.exists() and json.loads(STATE.read_text(encoding="utf-8"))["turned_discovery_on"] == REGION:
        client("glue").put_catalog_discovery(Mode="OPTED_OUT")
        STATE.unlink()
        print("turned AWS Glue catalog discovery off again")
    print("done. Now run `cdk destroy`.")


def runner_arn():
    arn = client("sts").get_caller_identity()["Arn"]
    if ":assumed-role/" in arn:  # a session; the trust policy needs the role behind it, with its path
        arn = client("iam").get_role(RoleName=arn.split("/")[1])["Role"]["Arn"]
    elif arn.endswith(":root"):
        sys.exit("Sign in as an IAM role or user, not as the root user.")
    print(arn)


COMMANDS = {"runner-arn": runner_arn, "create": create, "correct": correct, "uncorrect": uncorrect, "status": status, "cleanup": cleanup}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]]()
