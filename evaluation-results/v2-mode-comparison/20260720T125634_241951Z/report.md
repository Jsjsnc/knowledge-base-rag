# Retrieval Evaluation Report

> Status: **OFFICIAL**

- Run: `20260720T125634_241951Z`
- Dataset SHA-256: `025f0ac0652452c0d8e37cf381d7fd3085212af7d004bd5ec1aecc26a28404e9`
- Questions: 50
- Approved: 50
- Answerable: 45

| Mode | Success | Hit@1 | Hit@3 | Hit@5 | Hit@10 | Recall@1 | Recall@3 | Recall@5 | Recall@10 | MRR | Avg ms | P95 ms | Rerank tokens |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| vector | 100.00% | 80.00% | 100.00% | 100.00% | 100.00% | 77.78% | 100.00% | 100.00% | 100.00% | 0.8889 | 757.78 | 932 | 0 |
| keyword | 100.00% | 73.33% | 97.78% | 97.78% | 100.00% | 71.11% | 96.67% | 97.78% | 100.00% | 0.8435 | 18.72 | 24 | 0 |
| hybrid | 100.00% | 93.33% | 100.00% | 100.00% | 100.00% | 91.11% | 100.00% | 100.00% | 100.00% | 0.9630 | 760.04 | 918 | 0 |
| hybrid_rerank | 100.00% | 91.11% | 100.00% | 100.00% | 100.00% | 88.89% | 100.00% | 100.00% | 100.00% | 0.9556 | 1437.62 | 1527 | 252336 |

This report measures retrieval only. It is not an answer-quality report.
