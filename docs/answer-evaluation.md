# 回答质量评测设计

## 目标与边界

检索评测回答“证据有没有被召回”，回答质量评测进一步回答“系统最终是否正确作答、是否忠于证据、
引用是否命中人工标准来源，以及无答案时是否正确拒答”。评测复用已人工审批的V2合成制度题集，
每道题保留标准答案和来源证据，不使用真实企业或个人数据。

正确性和忠实度使用结构化LLM Judge评分；引用与拒答指标由程序确定性计算。LLM Judge不是客观真值，
正式报告必须保留逐题评分理由并进行人工抽查，不能只引用汇总数字。

## 指标口径

| 指标 | 口径 |
|---|---|
| 请求成功率 | Chat API成功返回且响应通过Schema校验的问题数 / 全部评测问题数 |
| 回答正确率 | 可回答题中`correctness_score >= 0.8`的题数 / 全部可回答题数；请求失败、错误拒答或Judge失败均不算正确 |
| 平均正确性 | Judge成功的可回答题`correctness_score`宏平均 |
| 平均忠实度 | Judge成功的可回答题`faithfulness_score`宏平均，只判断结论能否由实际引用支持 |
| 引用准确率 | 命中人工标准文档及证据的引用数 / 系统返回的全部引用数，按引用微平均 |
| 引用召回率 | 被引用覆盖的人工标准来源数 / 全部可回答题的标准来源数；失败和错误拒答贡献0召回 |
| 拒答准确率 | 系统“回答/拒答”决策与题目`answerable`标记一致的问题数 / 全部问题数 |
| 无答案拒答率 | 正确拒答的无答案题数 / 全部无答案题数 |
| 响应时间 | 从发起Chat API请求到完整JSON响应的端到端耗时，记录平均值与P95 |
| 模型成本 | 分开记录产品回答模型与Judge模型的Token和估算成本；Rerank单独记录Token |

Embedding调用目前没有可靠的Provider Token或计费字段，因此不会伪造Embedding成本。若环境变量中的
LLM单价为0，报告中的货币成本也会明确为0；需要使用当前厂商官方价格手工配置后才能产生估算值。

## Judge输入与安全

Judge只对“可回答且系统未拒答”的题目执行，输入包括用户问题、人工参考答案、系统回答和系统实际
引用的证据。提示词要求输出以下JSON Schema对应的四个字段：

```json
{
  "correctness_score": 0.0,
  "faithfulness_score": 0.0,
  "correctness_reason": "评分理由",
  "faithfulness_reason": "评分理由"
}
```

所有输入均被标记为不可信数据。非JSON、字段缺失、分数越界或Provider失败都会记录为`judge_error`，
不会静默填充一个看似合理的分数。当前Judge复用配置的LLM Provider，这可能产生同模型自评偏差，
因此正式结果必须人工抽查，后续可接入不同Judge模型做交叉验证。

两个评分维度在提示词中被显式隔离：正确性只能比较生成答案和人工参考答案，忽略引用编号是否正确；
忠实度只能检查实际返回的引用正文，不能使用参考答案、常识、问题暗示或同名文档的其他内容补证。
这避免“答案正确但引错来源”同时污染两个指标，也避免Judge用行业常识替错误引用打高分。

## 状态与防误用门禁

- 未显式传入`--confirm-paid-run`时，在创建结果目录和发起任何请求前停止。
- `--limit 5`试跑会选择4道可回答题和1道无答案题，报告固定标记为`PILOT - SUBSET ONLY`。
- 只有覆盖完整数据集并且所有题目均为`approved`时，报告才标记为`OFFICIAL`。
- `--allow-unreviewed`只能生成草稿，不得用于简历或正式报告。
- 每道题使用独立新会话，避免历史对后续题目产生污染，也不会触发查询改写。

## 结果产物

每次运行生成独立时间戳目录：

```text
evaluation-results/answer-quality/<run-id>/
├── config.json
├── raw_results.jsonl
├── summary.json
└── report.md
```

- `config.json`保存数据集哈希、知识库ID、选中题目ID、阈值、模型及检索配置。
- `raw_results.jsonl`保存每题原始回答、拒答状态、实际检索问题、引用、两类评分、理由、Token与错误。
- `summary.json`保存机器可读汇总。
- `report.md`提供展示用报告，但不能替代原始结果和人工错误分析。

## 运行方式

先确认目标知识库使用V2的10份文档、300/45分块和百炼`text-embedding-v4`索引。若需要货币成本，
在本地`.env`填写当前模型单价，禁止把容易过期的价格提交到仓库。

推荐先在项目根目录通过单终端脚本执行5题试跑：

```powershell
.\scripts\run-answer-pilot.ps1 `
  -KnowledgeBaseId <V2知识库UUID> `
  -ApiToken $env:EVALUATION_API_TOKEN `
  -ConfirmPaidRun
```

脚本会检查模型配置、在后台临时启动FastAPI、执行4道可回答题和1道无答案题，然后停止服务。
它把`Limit`限制在1到10，不能误用于50题正式运行。
JWT可通过`-ApiToken`传入或提前写入当前进程的`EVALUATION_API_TOKEN`；它只进入HTTP请求头，
不会保存到`config.json`、逐题结果或报告。

人工检查试跑的`raw_results.jsonl`后，完整50题使用已经启动的API执行：

```powershell
cd backend
python -m app.evaluation.cli run-answers `
  --knowledge-base-id <V2知识库UUID> `
  --confirm-paid-run
```

正式运行前应至少检查：Judge理由是否与分数一致、标准来源是否被正确匹配、5道无答案题是否确实
应当拒答、成本单价是否配置，以及运行期间是否出现限流或网络重试偏差。

## 2026-07-21真实PILOT

最终试跑目录为`evaluation-results/answer-quality/20260721T082201_447782Z`，覆盖4道可回答题和
1道无答案题。请求成功率和Judge成功率均为100%；当前5题上的回答正确率、平均忠实度、引用准确率、
引用召回率、拒答准确率和无答案拒答率均为100%；平均/P95响应时间为3838.8/5513 ms。回答与Judge
分别使用7557和2800 Token，未启用Rerank。

这仍是`PILOT - SUBSET ONLY`：样本只占完整题集的10%，且`expense-001`依赖确定性引用对齐把原始
`[S3]`修正为`[S1]`。本次LLM输入/输出单价为0，货币成本数字表示未配置估价，不表示服务免费。
逐题人工检查和四轮问题修正记录见最终目录中的`analysis.md`。未经再次明确确认，不运行完整50题付费评测。
