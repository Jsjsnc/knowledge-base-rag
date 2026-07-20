# Evaluation Results

评测运行器会在此目录下按UTC时间创建独立实验目录。日常草稿和本地运行结果默认被Git忽略。

只有满足以下条件的实验结果才应选择性提交：

- 50道Ground Truth已经逐题人工审核并全部标记为`approved`。
- 报告状态为`OFFICIAL`，而不是`DRAFT - UNREVIEWED DATASET`。
- 使用真实且已记录名称的Embedding和Rerank模型，不使用本地测试Provider。
- `config.json`、`raw_results.jsonl`、`summary.json`和`report.md`保持同一批次且未经手工修改。
- README或评测报告清楚记录分块参数、候选数量和当次模型配置。

正式结果产生前，本目录不提供任何预设效果数字。

## 已保留运行

- [`20260720T120738_290045Z`](20260720T120738_290045Z/analysis.md)：首轮真实百炼小规模基线。
  数据集已审批且报告为`OFFICIAL`，但语料只有6个分块，因此保留用于证明端到端链路和暴露评测设计问题，
  不作为最终简历指标。
- [`v2-chunk-ablation`](v2-chunk-ablation/analysis.md)：V2的300、500、800字符Hybrid消融，最终选择300/45。
- [`v2-mode-comparison`](v2-mode-comparison/20260720T125634_241951Z/analysis.md)：在最佳分块上比较四种模式，
  最终选择`hybrid`为默认模式，保留Rerank为可选能力。
