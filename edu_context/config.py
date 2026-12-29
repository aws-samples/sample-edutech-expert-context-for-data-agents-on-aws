"""Settings shared by the stack, the setup script and the runner. AWS_PROFILE and AWS_REGION select the account and Region."""
import os

REGION = os.environ.get("AWS_REGION", "us-east-1")
if REGION not in ("us-east-1", "us-west-2"):
    raise SystemExit("Set AWS_REGION to us-east-1 or us-west-2. The sample uses AWS Context and a US inference profile.")
STACK = "EdutechContextSample"
NAME = "edutech-context-sample"          # knowledge base, connections, ontology and Agent Context
DATABASE = "edutech_context_sample"      # AWS Glue database, and the only one the connection reads
MODEL = "anthropic.claude-sonnet-5"
