# W6 API evaluation

- Environment — local-native
- Taxonomy — w3-ml-v1
- Dataset — pilot_50_led_labeled.csv (demo)
- Samples — 16800 (16800 with model features)
- Generic model signals on NORMAL labels — 833
- Binary accuracy / precision / recall — 95.04% / 73.16% / 100.00%
- Exact fault-code accuracy — 95.04%
- Full batches of 50 — 336
- P95 / P99 / max — 41.75 / 53.36 / 54.91 ms
- Batches at or above 150 ms — 0

| Label | Support | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| NORMAL | 14529 | 100.00% | 94.27% | 97.05% |
| F01 | 74 | 100.00% | 100.00% | 100.00% |
| F02 | 2048 | 100.00% | 100.00% | 100.00% |
| F03 | 101 | 100.00% | 100.00% | 100.00% |
| F04 | 48 | 100.00% | 100.00% | 100.00% |

Demo data validates the packaged flow under test conditions.
