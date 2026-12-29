"""Two private buckets, one AWS Glue database, and the roles that the setup script and the agent use.

Synthetic data only. Nothing here is reachable from the internet.
"""
from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack, Tags, aws_glue as glue, aws_iam as iam, aws_s3 as s3
from cdk_nag import NagSuppressions
from constructs import Construct

from edu_context.config import DATABASE, MODEL


class ContextSampleStack(Stack):
    def __init__(self, scope: Construct, cid: str, *, tables: dict, runner_arn: str, kb_id: str = "*", **kw):
        """tables: {table: [(column, hive type, comment)]}. runner_arn: the one role or user that may assume AgentRole."""
        super().__init__(scope, cid, **kw)
        Tags.of(self).add("project", "edutech-context-sample")
        Tags.of(self).add("data-classification", "synthetic")
        region, acct = self.region, self.account

        def bucket(name):
            return s3.Bucket(self, name, block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
                             encryption=s3.BucketEncryption.S3_MANAGED, enforce_ssl=True,
                             object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
                             removal_policy=RemovalPolicy.DESTROY, auto_delete_objects=True)

        lake, docs = bucket("Lake"), bucket("Docs")

        db = glue.CfnDatabase(self, "Db", catalog_id=acct, database_input=glue.CfnDatabase.DatabaseInputProperty(name=DATABASE))
        for name, cols in tables.items():
            glue.CfnTable(self, f"T{name}", catalog_id=acct, database_name=DATABASE, table_input=glue.CfnTable.TableInputProperty(
                name=name, table_type="EXTERNAL_TABLE", parameters={"classification": "csv", "skip.header.line.count": "1"},
                storage_descriptor=glue.CfnTable.StorageDescriptorProperty(
                    columns=[glue.CfnTable.ColumnProperty(name=c, type=t, comment=m) for c, t, m in cols],
                    location=f"s3://{lake.bucket_name}/{name}/",
                    input_format="org.apache.hadoop.mapred.TextInputFormat",
                    output_format="org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat",
                    serde_info=glue.CfnTable.SerdeInfoProperty(
                        serialization_library="org.apache.hadoop.hive.serde2.lazy.LazySimpleSerDe",
                        parameters={"field.delim": ","})))).add_dependency(db)

        catalog = f"arn:aws:glue:{region}:{acct}:catalog"
        kb = f"arn:aws:bedrock:{region}:{acct}:knowledge-base/{kb_id}"
        contexts = f"arn:aws:context:{region}:{acct}:agent-context/*"

        def service_role(rid, service, sources):
            return iam.Role(self, rid, assumed_by=iam.ServicePrincipal(service).with_conditions({
                "StringEquals": {"aws:SourceAccount": acct}, "ArnLike": {"aws:SourceArn": sources}}))

        def allow(role, actions, resources, conditions=None):
            role.add_to_policy(iam.PolicyStatement(actions=actions, resources=resources, conditions=conditions))

        same_account = {"StringEquals": {"aws:ResourceAccount": acct}}
        kb_role = service_role("KbServiceRole", "bedrock.amazonaws.com", kb)
        allow(kb_role, ["s3:ListBucket"], [docs.bucket_arn], same_account)
        allow(kb_role, ["s3:GetObject"], [docs.arn_for_objects("*")], same_account)

        kb_ingest = service_role("ContextKbIngestionRole", "bedrock.amazonaws.com", kb)
        allow(kb_ingest, ["context:IngestAgentContext"], [contexts], {"ArnLike": {"context:SourceArn": kb}})
        allow(kb_ingest, ["bedrock:SendKnowledgeBaseEntities"], [kb])

        glue_ingest = service_role("ContextGlueIngestionRole", "glue.amazonaws.com", [catalog, f"{catalog}/*"])
        allow(glue_ingest, ["context:IngestAgentContext"], [contexts], {"ArnLike": {"context:SourceArn": [catalog, f"{catalog}/*"]}})
        allow(glue_ingest, ["glue:SendMetadata"], [catalog])

        # Every measured answer runs under this role: it reads, retrieves and calls one model family, and writes nothing.
        agent = iam.Role(self, "AgentRole", assumed_by=iam.ArnPrincipal(runner_arn), max_session_duration=Duration.hours(4))
        allow(agent, ["s3:ListBucket"], [lake.bucket_arn])
        allow(agent, ["s3:GetObject"], [lake.arn_for_objects("*")])
        allow(agent, ["glue:GetCatalog", "glue:GetDatabase", "glue:GetDatabases", "glue:GetTable", "glue:GetTables"],
              [catalog, f"arn:aws:glue:{region}:{acct}:database/{DATABASE}", f"arn:aws:glue:{region}:{acct}:table/{DATABASE}/*"])
        allow(agent, ["bedrock:Retrieve", "bedrock:GetDocumentContent", "bedrock:GetKnowledgeBase"], [kb])
        allow(agent, ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
              [f"arn:aws:bedrock:*::foundation-model/{MODEL}*", f"arn:aws:bedrock:*:{acct}:inference-profile/us.{MODEL}*"])
        allow(agent, ["context:GetAgentContext", "context:SearchAgentContext", "context:TraverseAgentContext",
                      "context:AgenticRetrieve"], [contexts])

        def accept(construct, rule, reason):
            NagSuppressions.add_resource_suppressions(construct, [{"id": rule, "reason": reason}], apply_to_children=True)

        for b in (lake, docs):
            accept(b, "AwsSolutions-S1", "Synthetic sample data that cleanup deletes. For your own data, turn on access logs.")
        accept(kb_role, "AwsSolutions-IAM5", "Reads every object of the one documents bucket, and nothing else.")
        for r in (kb_ingest, glue_ingest, agent):
            accept(r, "AwsSolutions-IAM5", "Knowledge base and Agent Context IDs don't exist until the setup script runs after this stack. "
                   "The other wildcards stay inside this sample's bucket, its database, or one model family.")

        for k, v in dict(LakeBucket=lake.bucket_name, DocsBucket=docs.bucket_name, KbServiceRoleArn=kb_role.role_arn,
                         ContextKbIngestionRoleArn=kb_ingest.role_arn, ContextGlueIngestionRoleArn=glue_ingest.role_arn,
                         AgentRoleArn=agent.role_arn, AccountId=acct).items():
            CfnOutput(self, k, value=v)
