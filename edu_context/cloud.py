"""Reads from the knowledge base and the AWS Context graph, as the read-only AgentRole."""
import json
import re
import urllib.parse

import boto3
from botocore.config import Config

from edu_context import setup_aws
from edu_context.config import REGION

NOISE = re.compile(r"aws:|sourceVersion|receivedAt|createdAt|updatedAt|eventTime|indexId|contentHash|attributes|"
                   r"applicationId|sourceUri|url|catalogId")


def role_session():
    c = setup_aws.client("sts").assume_role(RoleArn=setup_aws.outputs()["AgentRoleArn"], RoleSessionName="edutech-context-run")["Credentials"]
    return boto3.Session(c["AccessKeyId"], c["SecretAccessKey"], c["SessionToken"], region_name=REGION)


def note_names(text):
    """Every document file name in text; node IDs are URL-encoded, sometimes twice."""
    for _ in range(3):
        text = urllib.parse.unquote(text)
    return re.findall(r"([^/\s\"'：:]+\.md)", text)


def compact(item):
    props = {k: next(iter(v.values())) for k, v in item.get("properties", {}).items() if not NOISE.search(k)}
    out = {"nodeId": item.get("nodeId"), **{k: v[:600] if isinstance(v, str) else v for k, v in props.items()}}
    if item.get("pathEdges"):
        out["edges"] = [e["properties"]["edgeType"]["stringValue"] + ("→" if e["edgeId"]["to"] == item["nodeId"] else "←")
                        for e in item["pathEdges"]]
    return out


class Cloud:
    def __init__(self, session):
        cfg = Config(read_timeout=120, max_pool_connections=30, retries={"max_attempts": 8, "mode": "adaptive"})
        self.kb = session.client("bedrock-agent-runtime", config=cfg)
        self.ctx = session.client("context", config=cfg)
        self.kb_id, self.context_id = setup_aws.kb_id(), setup_aws.context_id()

    def retrieve(self, query, k=5):
        r = self.kb.retrieve(knowledgeBaseId=self.kb_id, retrievalQuery={"text": query},
                             retrievalConfiguration={"managedSearchConfiguration": {"numberOfResults": k}})
        return [((note_names(json.dumps(x.get("location", {}), ensure_ascii=False)) or ["?"])[0], x["content"].get("text", ""))
                for x in r["retrievalResults"]]

    def _items(self, items):
        text = json.dumps([compact(i) for i in items], ensure_ascii=False)[:20000]
        return text, note_names(text)

    def search(self, query, k=5):
        return self._items(self.ctx.search_agent_context(agentContextId=self.context_id, query=query, maxResults=k, searchType="AUTO")["items"])

    def neighbours(self, node_id):
        try:
            return self._items(self.ctx.traverse_agent_context(
                agentContextId=self.context_id, nodeId=node_id, maxResults=20,
                traversalStrategy={"direction": "BOTH", "maxDepth": 1})["items"])
        except (self.ctx.exceptions.ResourceNotFoundException, self.ctx.exceptions.ValidationException) as e:
            return f"ERROR: {e}", []

    def ask(self, question):
        r = self.ctx.agentic_retrieve(agentContextId=self.context_id, messages=[{"role": "USER", "content": question}])
        text = json.dumps({"answer": r.get("answer"), "retrievedContext": r["retrievedContext"]}, ensure_ascii=False, default=str)[:20000]
        return text, note_names(text)
