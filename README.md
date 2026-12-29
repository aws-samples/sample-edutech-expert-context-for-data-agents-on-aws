# Edutech expert context for data agents on AWS

Teach your data agent what only teachers know, with AWS Context.

[中文说明](README.zh-CN.md)

A learning company asks its AI agent: *how many classes changed teachers this term?* The agent compares staff IDs at the start and end of term and answers 26. The right answer is 6. Two campuses merged their HR systems in October, so every teacher there got a new ID, and nobody left. The table shows that the IDs changed. It doesn't show why. A teacher knew.

This sample stores that teacher's sentence in [AWS Context](https://aws.amazon.com/data/context/), linked to the field it explains, and measures what changes. You can deploy it, ask the questions yourself, and check every answer against a known truth.

![The demo page: 40 classes, 26 changed IDs, 6 real changes](images/demo.png)

> The school, the data and the teachers are synthetic, and the content is in Chinese. No student or customer data is included.

## How it works

```mermaid
flowchart LR
  T[3 tables<br/>AWS Glue Data Catalog] --> C
  D[2,896 documents<br/>Amazon Bedrock knowledge base] --> C
  E[5 teacher sentences] -- "EXPERT_NOTE node +<br/>EXPLAINS_FIELD edge" --> C
  C[(AWS Context<br/>Agent Context)] -- "search, traverse,<br/>agentic retrieve" --> A
  A[Strands agent<br/>Claude on Amazon Bedrock] -- SQL --> Q[DuckDB<br/>on your machine]
```

Each sentence becomes one node that holds the text and its source, and one edge to the column it explains. When the agent looks up the column, it can reach the sentence, and it writes a different query:

```sql
-- without the sentence: 26
SELECT COUNT(*) FROM jw_bjxx WHERE xq='2026A' AND zj_gh_ks <> zj_gh_js
-- with the sentence: 6
SELECT COUNT(*) FROM jw_bjxx WHERE xq='2026A' AND zj_gh_ks <> zj_gh_js AND xiaoqu NOT IN ('东城','南湖')
```

> **This is sample code, for non-production usage.** You should work with your security and legal teams to meet your organizational security, regulatory and compliance requirements before deployment. The school, the data and the teachers are synthetic.

## See the demo without an AWS account

Download [`demo/index.html`](demo/index.html) and open it in a browser. It replays recorded answers and works offline. A presenter script is in [`demo/STORYLINE.zh-CN.md`](demo/STORYLINE.zh-CN.md).

To install the sample and run the offline tests, you need Python 3.12:

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m edu_context.generate     # writes the tables and the documents
python -m pytest -q
python -m edu_context.score step2  # grades the recorded answers again
```

## Architecture

![Architecture: tables and documents flow into the AWS Context graph, teachers' sentences are written to the graph and linked to fields, and an agent on your computer queries the graph with a read-only role, calls the model and runs SQL in DuckDB](images/architecture.png)

1. Descriptions of tables and fields sync from the AWS Glue Data Catalog to the graph.
2. An Amazon Bedrock managed knowledge base indexes the documents, and AWS Context then copies them into the graph.
3. Each teacher's sentence becomes a node (`EXPERT_NOTE`) with an edge (`EXPLAINS_FIELD`) to the field it explains. The setup script writes them.
4. The agent queries the graph with a read-only IAM role.
5. The agent calls Claude Sonnet 5 on Amazon Bedrock with the same role.
6. The agent's SQL runs in DuckDB on your computer, on the same tables.

## Deploy

**Before you start**

- Use a non-production account. You need permission to create the resources below and to assume the role that the stack creates.
- Use `us-east-1` (the default) or `us-west-2`.
- Install Node.js for the AWS CDK CLI, and get access to Claude Sonnet 5 in Amazon Bedrock.
- Finish the install steps above, including `edu_context.generate`.

```bash
export AWS_PROFILE=<your profile>
export AWS_REGION=us-east-1

cd infra
npx aws-cdk@2 bootstrap            # once per account and Region
npx aws-cdk@2 deploy -c runner_arn=$(cd .. && python -m edu_context.setup_aws runner-arn)
cd ..
python -m edu_context.setup_aws create
```

`create` waits for the tables, the fields and all 2,896 documents to reach the graph. In our test this took about 40 minutes. Don't ask questions earlier: when the knowledge base says that indexing is complete, AWS Context is still copying the documents into the graph, about 115 a minute.

The AWS CDK stack creates two private Amazon S3 buckets, an AWS Glue database with three tables, and four IAM roles. The setup script then creates a managed knowledge base, an ontology, two connections and an Agent Context. If the script stops, run it again. It continues where it left off.

**Account-wide setting:** AWS Context receives table metadata only when *catalog discovery* is on in AWS Glue. The setting covers the whole account in that Region. The script turns it on if it is off, and `cleanup` turns it off again only if the script turned it on. The connection reads only this sample's database.

## Check what each step changed

These commands only read, except that Athena writes its query result to the sample's bucket. Run them in one shell. They need the AWS CLI with the `context` commands. The outputs are from our test account.

**After `cdk deploy`: tables in the AWS Glue Data Catalog.** Expect three tables with 6, 9 and 6 columns, and Chinese descriptions on the columns.

```bash
aws glue get-tables --database-name edutech_context_sample \
  --query 'TableList[].[Name,length(StorageDescriptor.Columns)]' --output table
aws glue get-table --database-name edutech_context_sample --name jw_bjxx \
  --query "Table.StorageDescriptor.Columns[?starts_with(Name,'zj_gh')].[Name,Comment]" --output table
```

To query the rows with Amazon Athena, count the classes whose teacher ID changed. Expect 10 of 10 in 东城 and 南湖, and 3 of 10 in 北苑 and 西山. That is the 26 in the wrong answer.

```bash
BUCKET=$(aws cloudformation describe-stacks --stack-name EdutechContextSample \
  --query "Stacks[0].Outputs[?OutputKey=='LakeBucket'].OutputValue" --output text)
QUERY=$(aws athena start-query-execution \
  --query-string "SELECT xiaoqu, count(*) AS total, count_if(zj_gh_ks <> zj_gh_js) AS id_changed FROM edutech_context_sample.jw_bjxx WHERE xq = '2026A' GROUP BY xiaoqu ORDER BY 3 DESC" \
  --result-configuration OutputLocation=s3://$BUCKET/athena-results/ --query QueryExecutionId --output text)
sleep 5
aws athena get-query-results --query-execution-id $QUERY --query 'ResultSet.Rows[].Data[].VarCharValue' --output json
```

**After `setup_aws create`: documents in the knowledge base and in the graph.** Expect `COMPLETE`, 2896 documents and 0 failures. Then expect at least 2896 extraction changes in AWS Context (we got 2899).

```bash
KB=$(aws bedrock-agent list-knowledge-bases --query "knowledgeBaseSummaries[?name=='edutech-context-sample'].knowledgeBaseId | [0]" --output text)
DS=$(aws bedrock-agent list-data-sources --knowledge-base-id $KB --query "dataSourceSummaries[0].dataSourceId" --output text)
aws bedrock-agent list-ingestion-jobs --knowledge-base-id $KB --data-source-id $DS \
  --query "ingestionJobSummaries[].[status,statistics.numberOfNewDocumentsIndexed,statistics.numberOfDocumentsFailed]" --output table

CTX=$(aws context list-agent-contexts --query "items[?name=='edutech-context-sample'].id | [0]" --output text)
aws context list-change-sets --agent-context-id $CTX --status PUBLISHED \
  --generated-by DATA_SOURCE_EXTRACTION --query 'length(items)' --output json
```

**Before and after `setup_aws correct`: neighbors of one field.** Run this twice.

```bash
FIELD=$(aws context search-agent-context --agent-context-id $CTX --search-type KEYWORD --search-query zj_gh_js \
  --query "items[?starts_with(nodeId,'glueColumn:') && ends_with(nodeId,':zj_gh_js')].nodeId | [0]" --output text)
aws context traverse-agent-context --agent-context-id $CTX --node-id "$FIELD" \
  --traversal-strategy direction=BOTH,maxDepth=1 --output yaml \
  --query "items[].{edge:pathEdges[0].properties.edgeType.stringValue, name:properties.name.stringValue, text:properties.summary.stringValue, source:properties.source.stringValue}"
```

Before, the field `zj_gh_js` is linked only to its table:

```yaml
- edge: AWS::CONTEXT::HAS_COLUMN
  name: jw_bjxx
```

After, it is also linked to the teacher's sentence:

```yaml
- edge: CUSTOM::EXAMPLE_EDU_ONTOLOGY_LEARNING::E::EXPLAINS_FIELD
  name: 专家说明：zj_gh_js
  source: 教师反馈-20261019-何老师-61.md
  text: 东城和南湖十月并了人事系统，所有主讲都发了新工号。人没有动，这学期我们两个校区没有换过主讲。
- edge: AWS::CONTEXT::HAS_COLUMN
  name: jw_bjxx
```

The two writes, one for the nodes and one for the edges, are recorded as change sets:

```bash
aws context list-change-sets --agent-context-id $CTX --status PUBLISHED --generated-by DIRECT_MODIFICATION \
  --query 'items[].[createdAt,status,id]' --output table
```

In the AWS Context console, open the Agent Context. **Graph explorer view** shows the same nodes and edges, and **Curation** > **Changes** lists the change sets.

## Run the test

Ask one question before and after the teachers speak:

```bash
python -m edu_context.run --run-id my-g  --arms G  --qids H04   # before: we got 26, 26, 26
python -m edu_context.setup_aws correct                         # attach the five sentences
python -m edu_context.run --run-id my-gr --arms GR --qids H04   # after: we got 26, 6, 6
python -m edu_context.score my-g my-gr
```

Answers from a model vary, so each question is asked three times. Remove `--qids` to ask all 16 questions, or add `--departments` for 13 questions from three departments. Use a new `--run-id` for each set of questions. To go back to the state before the correction, run `python -m edu_context.setup_aws uncorrect`.

| Setup | What the agent has |
|---|---|
| `S0` | Tables and department documents |
| `S1` | S0 and a handwritten description of how the entities relate |
| `S2` | S0 and the teachers' notes as documents, local keyword search |
| `S3` | S0 and the teachers' notes in the prompt |
| `K2` | Tables and an Amazon Bedrock knowledge base that includes the teachers' notes |
| `K4` | K2 and the five sentences as field descriptions in the prompt |
| `G` | Tables and AWS Context over the same documents |
| `GR` | G after `setup_aws correct` |

## What we measured

Hidden questions need a fact that only a teacher stated. Control questions don't. Truths are computed from the data generator, and a program grades the last line of each answer.

| Hidden questions right | Before | After |
|---|---|---|
| 10 questions, 3 times each (`step2`) | G 12/30 | GR 21/30 |
| 10 new questions from three departments (`step3-round2`) | G 15/30 | GR 28/30 |

Other setups on the first 10 questions: S0 5/30, S1 6/30, S2 15/30, S3 28/30, K2 13/30, K4 30/30.

The sentence helps because the agent sees it more often. In the two tests above, the agent got the note it needed in 17 of 60 tries before the correction and 48 of 60 after. With the note it was right 60 of 65 times. Without it, 16 of 55.

**Read these results with care**

- **Connecting AWS Context was not enough.** G scored about the same as the plain knowledge base. The gain came from the teachers' sentences.
- **Field descriptions in the prompt did better here (K4, 30/30).** With 3 tables and 5 sentences, everything fits in the prompt. We didn't test a catalog that is too large for that.
- **S0 and S1 never had the teachers' notes.** They show what tables and relations hold by themselves. They don't show a limit of graphs.
- **GR isn't perfect.** It still answered 26 once in three tries, because that time the agent didn't look at the sentence. The two hardest questions, H05 and H09, were right only once in three tries each. In some answers the agent had the sentence and didn't use it, or used only part of it. Have a person check answers that decide where money goes.
- **We reran part of `step2`.** The first G and GR runs (12/30 and 25/30, in `step2-void`) started before all documents had reached the graph, so they don't count. We wrote the rules for the rerun down first, ran it once, and publish what we got. K2 and K4 don't use the graph, so we kept them. They ran earlier and in another Region.
- **One round didn't count.** `step3-round1` went from 11/30 to 27/30, but a reference setup missed the control threshold that we had set in advance. We changed that rule before round 2 and publish both rounds. An earlier first round of `step1` was also invalid: two notes didn't say where they applied. We clarified them and reran S2 and S3.
- **The sample doesn't set up Amazon Bedrock Guardrails, and we didn't test for fairness.** Before production use, add [guardrails](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails.html), and check that answers are equally reliable for each campus and group of students that they affect.
- The data is small and synthetic, and three tries of one question aren't independent.

## Cost

You pay for Amazon Bedrock model calls and the knowledge base, for Amazon S3, and for any AWS Context usage that isn't free. See the [Amazon Bedrock](https://aws.amazon.com/bedrock/pricing/) and [AWS Context](https://aws.amazon.com/data/context/) pages. Model tokens are the part you control: the full 48 answers of `step2` used about 5.7 million input tokens for G and 4.8 million for GR. Start with `--qids H04`.

## Clean up

```bash
python -m edu_context.setup_aws cleanup    # knowledge base, connections, ontology, Agent Context
cd infra && npx aws-cdk@2 destroy -c runner_arn=$(cd .. && python -m edu_context.setup_aws runner-arn)
```

Run `cleanup` first. Deleting the knowledge base's data source can take 30 minutes or more. AWS CDK leaves one empty Amazon CloudWatch log group that starts with `/aws/lambda/EdutechContextSample-`; delete it by hand.

## Security

- The buckets block public access, are encrypted, and accept only TLS. Nothing listens on a network.
- The agent runs under a role that can read, retrieve and call one model family. It can't write to AWS. Only the identity you pass as `runner_arn` can assume it.
- SQL that the model writes runs in an in-memory DuckDB with file and network access turned off.
- By default, the roles accept any knowledge base in your account. To restrict them to this one, deploy again with `-c kb_id=<id>`; `setup_aws status` prints the ID.
- To use your own data, add reviews for new sentences, and keep student names out of them.

See [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications) to report a security issue.

## Repository layout

| Path | Contents |
|---|---|
| `edu_context/` | Data generator, questions with computed truths, setup script, agent runner, grading |
| `edu_context/docs/notes/` | The five teacher notes |
| `infra/` | AWS CDK stack in Python |
| `results/` | Recorded answers, with the SQL that the agent ran |
| `demo/` | The demo page and its build script |
| `tests/` | Offline tests |

## License

This library is licensed under the MIT-0 License. See the [LICENSE](LICENSE) file.

Although this repository is released under the MIT-0 license, its Python dependencies include the third party [certifi](https://github.com/certifi/python-certifi) project. The certifi project's licensing includes the MPL-2.0 license.
