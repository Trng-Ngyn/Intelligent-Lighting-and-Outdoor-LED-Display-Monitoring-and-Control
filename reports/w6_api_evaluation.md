# W6 API evaluation

> Dataset bundled with W3 is synthetic. Results do not establish real-pilot or Staging accuracy.

- Samples: **16800**
- Binary accuracy: **95.04%**
- Binary precision / recall / F1: **73.16% / 100.00% / 84.50%**
- Exact primary fault-code accuracy: **95.04%**
- F01-F04-only Macro F1 (excludes NORMAL/ANOMALY): **100.00%**
- Known-class Macro F1 (NORMAL + F01-F04): **99.41%**
- NORMAL precision / recall / F1: **100.00% / 94.27% / 97.05%**

## Counterfactual: require IF + Autoencoder agreement for generic ANOMALY

This is a comparison only; it does not change the live API.
- Accuracy: **99.89%**
- Precision / recall / F1: **99.17% / 100.00% / 99.58%**
- FP / FN: **19 / 0**

## Latency (batch 50 target)

- Mean: **34.04 ms**
- P50: **26.83 ms**
- P95: **49.07 ms**
- Max: **1034.72 ms**
- P95 below 150 ms: **True**
- Max below 150 ms: **False**

## Per-fault metrics

| Fault | Support | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| F01 | 74 | 100.00% | 100.00% | 100.00% |
| F02 | 2048 | 100.00% | 100.00% | 100.00% |
| F03 | 101 | 100.00% | 100.00% | 100.00% |
| F04 | 48 | 100.00% | 100.00% | 100.00% |

JSON details: `reports/w6_api_evaluation.json`
