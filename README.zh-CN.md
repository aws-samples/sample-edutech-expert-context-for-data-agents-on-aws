# 用 AWS Context 沉淀专家经验：让数据 Agent 答对只有老师才知道的问题

[English](README.md)

一家培训机构问 AI：*这学期有几个班换过老师？* AI 比较开学和期末的老师编号，回答 26 个。正确答案是 6 个。十月有两个校区合并了人事系统，编号全部重发，人没有动。表格记下了"变了"，没记下"为什么变"。老师知道。

这个示例把老师的那句话存进 [AWS Context](https://aws.amazon.com/data/context/)，连到它解释的字段上，再测量答案有什么变化。你可以自己部署、自己提问，每个答案都能和标准答案核对。

> **这是示例代码，不用于生产环境。** 部署之前，请与您的安全和法务团队一起确认，它满足您所在组织的安全、监管和合规要求。学校、数据和老师都是模拟的，不包含任何学生或客户数据。

## 不用 AWS 账号，先看 demo

下载 [`demo/index.html`](demo/index.html)，用浏览器打开，不需要联网。讲稿在 [`demo/STORYLINE.zh-CN.md`](demo/STORYLINE.zh-CN.md)。

安装并运行离线测试（需要 Python 3.12）：

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m edu_context.generate     # 生成表格和文档
python -m pytest -q
```

## 架构

![架构图：表和文档进入 AWS Context 的上下文图谱，老师的话写入图谱并连到字段，本机上的 Agent 用只读角色查询图谱、调用模型，再在 DuckDB 中运行 SQL](images/architecture.zh-CN.png)

1. AWS Glue Data Catalog 中表和字段的说明同步到图谱。
2. Amazon Bedrock 托管知识库为文档建立索引，AWS Context 再把文档写入图谱。
3. 老师的每句话存成一个节点（`EXPERT_NOTE`），用一条边（`EXPLAINS_FIELD`）连到它解释的字段。由设置脚本写入。
4. Agent 用只读的 IAM 角色查询图谱。
5. Agent 调用 Amazon Bedrock 上的 Claude Sonnet 5，用的是同一个角色。
6. Agent 写出的 SQL 在本机的 DuckDB 中运行，读取同一份表。

## 部署

请使用非生产账号，区域选 `us-east-1`（默认）或 `us-west-2`。需要 Node.js，以及 Amazon Bedrock 上 Claude Sonnet 5 的使用权限。

```bash
export AWS_PROFILE=<你的 profile>
export AWS_REGION=us-east-1

cd infra
npx aws-cdk@2 bootstrap            # 每个账号和区域只需一次
npx aws-cdk@2 deploy -c runner_arn=$(cd .. && python -m edu_context.setup_aws runner-arn)
cd ..
python -m edu_context.setup_aws create     # 中途停下可以重新运行
```

`create` 会等表、字段和全部 2,896 篇文档进入图谱，我们测试时约 40 分钟。不要提前提问：知识库显示索引完成后，AWS Context 还在把文档逐篇写入图谱，每分钟约 115 篇。

**注意一个账号级设置：** AWS Glue 的 catalog discovery 打开后，AWS Context 才能收到表的信息。它对整个账号的这个区域生效。脚本发现它没开时会打开；清理时，只有当初是脚本打开的才会关闭。连接只读取这个示例的数据库。

## 核对每一步改变了什么

这些命令只读取数据，只有 Athena 会把查询结果写到示例自己的存储桶。请在同一个终端里依次运行。需要带 `context` 命令的 AWS CLI。

**`cdk deploy` 之后，看 AWS Glue Data Catalog 里的表。** 应有三张表，列数是 6、9、6，字段带中文说明。

```bash
aws glue get-tables --database-name edutech_context_sample \
  --query 'TableList[].[Name,length(StorageDescriptor.Columns)]' --output table
aws glue get-table --database-name edutech_context_sample --name jw_bjxx \
  --query "Table.StorageDescriptor.Columns[?starts_with(Name,'zj_gh')].[Name,Comment]" --output table
```

用 Amazon Athena 查表里的数据，数一数编号变了的班。东城和南湖应是 10 个班全变，北苑和西山各 3 个，合计就是错误答案里的 26。

```bash
BUCKET=$(aws cloudformation describe-stacks --stack-name EdutechContextSample \
  --query "Stacks[0].Outputs[?OutputKey=='LakeBucket'].OutputValue" --output text)
QUERY=$(aws athena start-query-execution \
  --query-string "SELECT xiaoqu, count(*) AS total, count_if(zj_gh_ks <> zj_gh_js) AS id_changed FROM edutech_context_sample.jw_bjxx WHERE xq = '2026A' GROUP BY xiaoqu ORDER BY 3 DESC" \
  --result-configuration OutputLocation=s3://$BUCKET/athena-results/ --query QueryExecutionId --output text)
sleep 5
aws athena get-query-results --query-execution-id $QUERY --query 'ResultSet.Rows[].Data[].VarCharValue' --output json
```

**`create` 之后，看知识库和图谱里的文档。** 知识库应为 `COMPLETE`、2896 篇、失败 0 篇。AWS Context 的抽取变更应不少于 2896 条，我们测到 2899 条。

```bash
KB=$(aws bedrock-agent list-knowledge-bases --query "knowledgeBaseSummaries[?name=='edutech-context-sample'].knowledgeBaseId | [0]" --output text)
DS=$(aws bedrock-agent list-data-sources --knowledge-base-id $KB --query "dataSourceSummaries[0].dataSourceId" --output text)
aws bedrock-agent list-ingestion-jobs --knowledge-base-id $KB --data-source-id $DS \
  --query "ingestionJobSummaries[].[status,statistics.numberOfNewDocumentsIndexed,statistics.numberOfDocumentsFailed]" --output table

CTX=$(aws context list-agent-contexts --query "items[?name=='edutech-context-sample'].id | [0]" --output text)
aws context list-change-sets --agent-context-id $CTX --status PUBLISHED \
  --generated-by DATA_SOURCE_EXTRACTION --query 'length(items)' --output json
```

**`correct` 前后，各看一次字段的相邻节点。**

```bash
FIELD=$(aws context search-agent-context --agent-context-id $CTX --search-type KEYWORD --search-query zj_gh_js \
  --query "items[?starts_with(nodeId,'glueColumn:') && ends_with(nodeId,':zj_gh_js')].nodeId | [0]" --output text)
aws context traverse-agent-context --agent-context-id $CTX --node-id "$FIELD" \
  --traversal-strategy direction=BOTH,maxDepth=1 --output yaml \
  --query "items[].{edge:pathEdges[0].properties.edgeType.stringValue, name:properties.name.stringValue, text:properties.summary.stringValue, source:properties.source.stringValue}"
```

之前，`zj_gh_js` 只连着它所在的表：

```yaml
- edge: AWS::CONTEXT::HAS_COLUMN
  name: jw_bjxx
```

之后，多了何老师的话：

```yaml
- edge: CUSTOM::EXAMPLE_EDU_ONTOLOGY_LEARNING::E::EXPLAINS_FIELD
  name: 专家说明：zj_gh_js
  source: 教师反馈-20261019-何老师-61.md
  text: 东城和南湖十月并了人事系统，所有主讲都发了新工号。人没有动，这学期我们两个校区没有换过主讲。
- edge: AWS::CONTEXT::HAS_COLUMN
  name: jw_bjxx
```

写入会留下两条变更记录，一条写节点，一条写边：

```bash
aws context list-change-sets --agent-context-id $CTX --status PUBLISHED --generated-by DIRECT_MODIFICATION \
  --query 'items[].[createdAt,status,id]' --output table
```

也可以在 AWS Context 控制台打开这个 Agent Context：**Graph explorer view** 能看到同样的节点和边，**Curation** 里的 **Changes** 列出变更记录。

## 测试

```bash
python -m edu_context.run --run-id my-g  --arms G  --qids H04   # 老师开口前，我们测到 26、26、26
python -m edu_context.setup_aws correct                         # 存入五位老师的话
python -m edu_context.run --run-id my-gr --arms GR --qids H04   # 老师开口后，我们测到 26、6、6
python -m edu_context.score my-g my-gr
```

模型的回答会有波动，所以每题问 3 次。去掉 `--qids` 会问全部 16 题，加上 `--departments` 会改问三个部门的 13 道题。换一组题时，请换一个 `--run-id`。

## 我们测到的结果

| 需要老师的话才能答对的题 | 老师开口前 | 老师开口后 |
|---|---|---|
| 10 道题，每题 3 次 | 12/30 | 21/30 |
| 三个部门的另外 10 道题 | 15/30 | 28/30 |

**这些结果不能说明的事：**

- **只接入 AWS Context 不够。** 提升来自老师的话，不接老师的话时，和普通知识库差不多。
- **表格很少时，把这些话直接写进提示词里的字段说明效果更好（30/30）。** 表格多到提示词放不下时会怎样，还没有测。
- **存入之后仍会答错。** “换过几个老师”问 3 次，还有 1 次答 26，因为那次 AI 没有查到这句话。最难的两题（H05、H09）各问 3 次只答对 1 次。用来决定花钱的答案，要有人核对。
- **老师的话需要有人审核。** 有时 AI 看到了说明，但没有采用，或者只用了一部分。
- **第一组题重测过一次。** 原来的结果（12/30 和 25/30，见 `step2-void`）是在文档还没有全部进入图谱时测的，作废。我们先写好重测规则，只测一次，照实公布。
- **示例没有配置 Amazon Bedrock Guardrails，也没有测试公平性。** 用于生产环境之前，请加上 [Guardrails](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails.html)，并检查答案对受影响的各个校区和学生群体是否同样可靠。
- 数据是模拟的，规模很小。

各组设置、全部结果和无效轮次的说明见 [英文 README](README.md#what-we-measured)。

## 清理

```bash
python -m edu_context.setup_aws cleanup
cd infra && npx aws-cdk@2 destroy -c runner_arn=$(cd .. && python -m edu_context.setup_aws runner-arn)
```

先运行 `cleanup`。删除知识库的数据源可能需要 30 分钟以上。最后会剩一个以 `/aws/lambda/EdutechContextSample-` 开头的空日志组，请手动删除。

## 许可证

MIT-0，见 [LICENSE](LICENSE)。

本仓库以 MIT-0 许可证发布，但它的 Python 依赖包含第三方项目 [certifi](https://github.com/certifi/python-certifi)，该项目的许可证包含 MPL-2.0。
