# W6 API evaluation

- Environment — native-latency-demo
- Taxonomy — at06-v1
- Dataset — at06_demo.csv (demo)
- Samples — 500 (500 with model features)
- Generic model signals on NORMAL labels — 100
- Binary accuracy / precision / recall — 100.00% / 100.00% / 100.00%
- Exact fault-code accuracy — 100.00%
- Full batches of 50 — 10
- P95 / P99 / max — 41.88 / 41.88 / 41.88 ms
- Batches at or above 150 ms — 0
- First measured prediction — 36.76 ms

| Label | Support | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| NORMAL | 100 | 100.00% | 100.00% | 100.00% |
| F01 | 100 | 100.00% | 100.00% | 100.00% |
| F02 | 100 | 100.00% | 100.00% | 100.00% |
| F03 | 100 | 100.00% | 100.00% | 100.00% |
| F04 | 100 | 100.00% | 100.00% | 100.00% |

- Readiness GET before predictions — 4.72 ms

- Max inference time reported by AI — 36.12 ms
- Max time inside the API — 40.21 ms
- HTTP connection reuse requested

Demo data validates the packaged flow under test conditions.
