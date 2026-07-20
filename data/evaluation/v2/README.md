# Retrieval Evaluation V2

V2用于修正首轮基线只有6个分块、题目过于容易的问题。它与首轮数据完全独立，不修改已经归档的
`20260720T120738_290045Z`结果。

## 语料规模

V2包含10份合成Markdown制度：

- 6份核心制度：费用、休假、采购、信息安全、财务、培训。
- 4份相似干扰制度：办公行政、项目交付、客户数据、IT运维。

按15%重叠进行离线预分块时：

| 分块长度 | 重叠 | 总分块数 | 每份文档最少/最多分块 |
|---:|---:|---:|---:|
| 300 | 45 | 73 | 5 / 9 |
| 500 | 75 | 42 | 3 / 5 |
| 800 | 120 | 26 | 2 / 3 |

## 题集

`retrieval_questions_v2.jsonl`包含50题：45题可回答、5题无答案、9题需要多条证据，其中2题需要跨文档证据。

与首轮相比新增或强化：

- 11道同义或自然语言改写题。
- 11道金额、年限和天数边界题。
- 多条件、多数值及跨文档证据题。
- 主题在文档中出现、但具体答案不存在的难拒答题。
- 费用/财务/采购以及安全/客户数据/IT运维之间的相似干扰条款。

50题已经逐题人工审核并全部标记为`approved`。机器校验确认56条证据存在，并且在300、500和800三种
分块方案中均能完整落入至少一个分块。

## 机器校验

在VS Code终端执行：

```powershell
cd "D:\knowledge base rag\backend"

python -m app.evaluation.cli validate `
  --dataset ..\data\evaluation\v2\retrieval_questions_v2.jsonl `
  --documents-dir ..\data\evaluation\v2\documents `
  --check-chunk-sizes 300 500 800 `
  --overlap-ratio 0.15

python -m app.evaluation.cli inspect-corpus `
  --documents-dir ..\data\evaluation\v2\documents `
  --chunk-sizes 300 500 800 `
  --overlap-ratio 0.15
```

## 实验顺序

为减少百炼调用，不直接运行3种分块乘4种模式的12组全组合。

1. 固定检索模式为`hybrid`，只比较300、500和800三种分块长度。
2. 根据Hit@K、Recall@K、MRR和错误案例选择最佳分块方案。
3. 只在最佳分块知识库上比较`vector`、`keyword`、`hybrid`和`hybrid_rerank`。
4. 根据Rerank增益、延迟和Token决定默认模式。

需要复现实验时，可以从项目根目录运行以下脚本。脚本会依次启动和关闭FastAPI，不需要打开多个终端：

```powershell
.\scripts\run-v2-chunk-ablation.ps1 -ConfirmPaidRun
```

该脚本会执行真实Embedding和检索调用。没有`-ConfirmPaidRun`时会直接拒绝运行；题集中仍有`pending`记录时，
评测运行器也会拒绝正式实验。

## 正式结果

Hybrid分块消融：

| 分块 | Hit@1 | Recall@1 | MRR |
|---:|---:|---:|---:|
| 300/45 | 93.33% | 91.11% | 0.9630 |
| 500/75 | 86.67% | 84.44% | 0.9333 |
| 800/120 | 88.89% | 86.67% | 0.9444 |

项目选择300/45。在该知识库上的四模式比较中，Hybrid取得最高Hit@1和MRR；加入Rerank后Hit@1下降到
91.11%，并使用252336 Token。因此当前默认采用Hybrid，Rerank保留为显式可选模式。
