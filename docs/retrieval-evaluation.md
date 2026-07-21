# 检索评测设计

## 评测范围

本阶段只回答一个问题：给定用户问题，系统能否在Top K结果中找回正确的原文证据。

评测通过`POST /api/v1/knowledge-bases/{id}/search`黑盒调用完整检索链路，对比以下模式：

| 模式 | 执行链路 |
|---|---|
| `vector` | Query Embedding → pgvector |
| `keyword` | 确定性词元 → PostgreSQL全文检索 |
| `hybrid` | 向量与关键词召回 → RRF融合 |
| `hybrid_rerank` | 向量与关键词召回 → RRF融合 → Rerank |

本报告不评测最终答案质量。回答正确率、忠实度、引用准确率和无答案拒答率将在回答评测模块中实现，不能用本阶段指标替代。

## 数据集

语料全部位于`data/samples`，由项目自行编写，不对应任何真实企业：

- 差旅与费用报销制度
- 员工请假制度
- 采购管理制度
- 信息安全制度
- 财务内控制度
- 培训管理制度

题集位于`data/evaluation/retrieval_questions.jsonl`，每行一题。当前共50题：45题可回答、5题无答案，
其中9题需要组合两个来源。核心字段如下：

```json
{
  "id": "expense-001",
  "question": "问题",
  "answerable": true,
  "expected_answer": "人工标准答案",
  "relevant_sources": [
    {
      "document_name": "synthetic-expense-policy.md",
      "evidence": "必须能在该文档中找到的连续原文"
    }
  ],
  "tags": ["expense"],
  "review_status": "pending"
}
```

Ground Truth不保存chunk UUID，因为调整分块参数或重建索引后UUID会改变。运行时只有返回结果的文档名正确，
且证据原文完整出现在该分块中，才认为命中对应来源。匹配时忽略大小写和空白字符。

## 人工审核门禁

机器校验只能确认JSON格式、ID唯一和证据确实存在，不能判断问题设计与答案逻辑是否正确。
正式实验前必须逐题完成以下检查：

1. 问题表达清楚，在不补充隐藏条件的情况下只有合理解释。
2. `answerable=true`时，标准答案完整、无超出原文的推断。
3. 每条`evidence`足以支持对应结论，并来自正确文档。
4. 多来源题列出了回答所需的全部来源，而不是只列其中一个。
5. `answerable=false`时，确认6份语料中确实没有答案，且答案和来源保持空值。
6. 检查无误后，只把当前题的`review_status`从`pending`改为`approved`。

不要批量替换全部状态。修改后重新运行：

```powershell
cd backend
python -m app.evaluation.cli validate
```

默认运行器会拒绝任何包含`pending`题目的数据集。`--allow-unreviewed`只用于调试，生成的报告会明确标记为
`DRAFT - UNREVIEWED DATASET`，不能写入简历或作为项目正式结论。

## 指标口径

- `Hit@K`：Top K是否命中至少一个相关来源，对所有可回答题取平均。
- `Recall@K`：Top K命中的不同相关来源数除以该题相关来源总数，再对所有可回答题取平均。
- `MRR`：第一个相关来源排名的倒数；未命中为0，再对所有可回答题取平均。
- `Success rate`：Search API返回并通过响应结构校验的题数占全部题数的比例。
- `Average latency`：成功请求的平均端到端耗时。
- `P95 latency`：成功请求端到端耗时的最近秩95百分位数。
- `Rerank tokens`：Search API报告的Rerank Token总量。

请求失败的可回答题在Hit@K、Recall@K和MRR中按0计算，不能从分母中删除。无答案题参与请求成功率和延迟统计，
但不参与上述三个相关性指标；后续由拒答评测单独统计。

## 运行步骤

先启动PostgreSQL、Redis和FastAPI，并确认`.env`使用真实的百炼Embedding和Rerank配置。使用`local_hash`或
`local_overlap`产生的结果只能用于工程调试，不能作为正式指标。

创建一个全新的评测知识库并上传6份合成制度：

先登录评测账号并把JWT放入当前终端；运行器也支持显式`--api-token`，但不会把Token写入任何评测产物：

```powershell
$login = Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/auth/login `
  -ContentType "application/x-www-form-urlencoded" `
  -Body @{ username = "evaluation"; password = "replace-with-your-password" }
$env:EVALUATION_API_TOKEN = $login.access_token
```

```powershell
cd backend
python -m app.evaluation.cli prepare `
  --base-url http://127.0.0.1:8000
```

记录命令输出的`knowledge_base_id`。上传会调用真实Embedding并产生费用。不要复用由其他Embedding模型建立的旧索引。
异步摄取启用时，`prepare`会轮询每个任务直到`COMPLETED`；失败或超时会终止实验，不会对未完成索引开始评测。

人工审核未完成前，只能运行草稿实验：

```powershell
python -m app.evaluation.cli run `
  --base-url http://127.0.0.1:8000 `
  --knowledge-base-id <UUID> `
  --allow-unreviewed
```

全部题目审批后，删除`--allow-unreviewed`运行正式实验：

```powershell
python -m app.evaluation.cli run `
  --base-url http://127.0.0.1:8000 `
  --knowledge-base-id <UUID>
```

默认`top_k=10`，统计K为1、3、5、10。一次四模式实验最多执行200次Search API请求，包含多次真实Query Embedding
和Rerank调用；运行前应确认额度，运行中不要修改模型、索引或检索配置。

## 结果与复现

每次运行在`evaluation-results/<UTC运行时间>`下生成：

- `config.json`：知识库ID、模式、Top K、题集SHA-256和运行时间。
- `raw_results.jsonl`：每道题的逐模式响应、命中来源、分数、排名、错误和耗时。
- `summary.json`：机器可读的汇总指标。
- `report.md`：便于GitHub展示的对比表格。

日常运行产物由`.gitignore`排除，防止调试结果污染仓库。正式实验完成后，应先检查原始失败案例和报告状态，
再有选择地提交一组可复现的正式结果。所有简历指标必须与正式报告及原始结果一致，不能手工修改或预先编造。

## 第一轮正式小规模基线

2026-07-20完成第一轮真实百炼实验，运行ID为`20260720T120738_290045Z`。50题均已人工审批，
200次Search API请求全部成功。实验使用`text-embedding-v4`和`gte-rerank-v2`，详细指标、逐题结果和
限制分析保存在`evaluation-results/20260720T120738_290045Z`。

本次运行发现6份制度在`CHUNK_SIZE=800`时各自只有一个分块，整个候选空间只有6个分块。因此它适合证明
真实Provider、数据库和评测产物已经闭环，但不能证明系统在真实长文档和困难负例下仍有相同效果。
下一轮需要扩充语料、增加相似制度条款和跨分块问题，并比较不同分块长度。

## V2困难检索集

V2位于`data/evaluation/v2`，与首轮已经归档的数据和结果分离。语料包含6份核心长制度和4份相似干扰制度，
覆盖费用与财务、采购与合同、信息安全与客户数据、IT运维、考勤和培训等容易混淆的主题。

离线分块检查结果：

| Chunk size | Overlap | Chunks |
|---:|---:|---:|
| 300 | 45 | 73 |
| 500 | 75 | 42 |
| 800 | 120 | 26 |

V2仍为50题，其中包含11道自然语言改写、11道数字边界、9道多证据、2道跨文档和5道难无答案题。
机器校验确认全部56条相关证据在三种分块方案下都完整落入至少一个分块，避免把Ground Truth被切断误判为
检索失败。所有题已经针对V2语料重新完成逐题人工审批。

为了控制模型调用量，实验采用两阶段设计：先固定`hybrid`比较三种分块长度，再只在最佳分块方案上比较
四种检索模式。受保护的`scripts/run-v2-chunk-ablation.ps1`可以在单个VS Code终端中顺序完成第一阶段，
但必须显式传入`-ConfirmPaidRun`并通过题集审批门禁。

正式消融选择300字符和45字符重叠：Hit@1为93.33%、Recall@1为91.11%、MRR为0.9630，三项均优于
500和800字符方案。在300字符知识库上的模式对比显示Hybrid优于单路检索；Rerank虽改善2题，但排坏3题，
最终Hit@1下降2.22个百分点并使用252336 Token。因此当前默认采用Hybrid，完整证据见`evaluation-results`。
