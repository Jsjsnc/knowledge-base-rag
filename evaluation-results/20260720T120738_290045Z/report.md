# Retrieval Evaluation Report

> Status: **OFFICIAL**

- Run: `20260720T120738_290045Z`
- Dataset SHA-256: `8d62e1ea486fbe03c07b300b5b9ec101531846325132b3b450b11a22433094ed`
- Questions: 50
- Approved: 50
- Answerable: 45

| Mode | Success | Hit@1 | Hit@3 | Hit@5 | Hit@10 | Recall@1 | Recall@3 | Recall@5 | Recall@10 | MRR | Avg ms | P95 ms | Rerank tokens |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| vector | 100.00% | 93.33% | 100.00% | 100.00% | 100.00% | 91.11% | 100.00% | 100.00% | 100.00% | 0.9630 | 824.60 | 1305 | 0 |
| keyword | 100.00% | 97.78% | 100.00% | 100.00% | 100.00% | 96.67% | 100.00% | 100.00% | 100.00% | 0.9889 | 13.32 | 20 | 0 |
| hybrid | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | 97.78% | 100.00% | 100.00% | 100.00% | 1.0000 | 741.66 | 811 | 0 |
| hybrid_rerank | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | 97.78% | 100.00% | 100.00% | 100.00% | 1.0000 | 1419.08 | 1594 | 131162 |

This report measures retrieval only. It is not an answer-quality report.
