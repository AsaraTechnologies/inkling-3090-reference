# Max draft policy on Hermes

On two passes of a three-task Hermes suite, adaptive DFlash2 up to K7 took **111.096 s** on average. It reduced end-to-end task time by **9.1% versus fixed K7** and **11.7% versus drafting off**. Adaptive was fastest in both passes. All arms ran on one RTX 3090 with the same 393,216-token Max configuration, RK4V4 KV, pinned stock model and NInfer image. [Machine-readable results](max-hermes.csv)

## Suite results

Each pass time sums the source audit, coding task and long-context tool task. Draft acceptance divides the total accepted draft tokens by the total proposals across both passes. Calls and output tokens also sum both passes.

| Policy | Pass 1 s | Pass 2 s | Mean s | Accepted / proposed | Acceptance | Calls | Output tokens | Core audits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Adaptive DFlash2 up to K7 | 110.204 | 111.988 | 111.096 | 2,285 / 3,674 | 62.19% | 35 | 5,282 | 2/2 |
| Fixed DFlash2 K7 | 121.496 | 122.912 | 122.204 | 3,579 / 8,551 | 41.85% | 34 | 5,671 | 0/2 |
| Drafting off | 125.316 | 126.429 | 125.873 | — | — | 36 | 5,739 | 1/2 |

## Task results

Each row is one completed task. Max input is the largest single request in that task. Output tokens are summed across its requests. A dash marks an undefined acceptance rate with drafting off.

| Pass | Policy | Task | Wall s | Calls | Max input | Output tokens | Accepted / proposed | Acceptance | Review |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | Adaptive DFlash2 up to K7 | Source audit | 40.618 | 7 | 30,984 | 1,602 | 540 / 1,034 | 52.22% | Core pass, 615 words |
| 1 | Adaptive DFlash2 up to K7 | Coding | 22.867 | 6 | 5,665 | 788 | 455 / 601 | 75.71% | Pass |
| 1 | Adaptive DFlash2 up to K7 | Long-context tool | 46.719 | 2 | 84,174 | 116 | 55 / 89 | 61.80% | Pass |
| 1 | Fixed DFlash2 K7 | Source audit | 47.654 | 8 | 30,052 | 1,853 | 1,065 / 2,927 | 36.39% | Core error, 733 words |
| 1 | Fixed DFlash2 K7 | Coding | 24.261 | 8 | 5,916 | 853 | 646 / 1,114 | 57.99% | Pass |
| 1 | Fixed DFlash2 K7 | Long-context tool | 49.581 | 3 | 84,264 | 291 | 201 / 417 | 48.20% | Pass |
| 1 | Drafting off | Source audit | 52.484 | 10 | 35,815 | 2,121 | — | — | Core error, 753 words |
| 1 | Drafting off | Coding | 26.069 | 8 | 5,854 | 815 | — | — | Pass |
| 1 | Drafting off | Long-context tool | 46.763 | 2 | 84,174 | 128 | — | — | Pass |
| 2 | Adaptive DFlash2 up to K7 | Source audit | 44.397 | 12 | 29,040 | 1,776 | 616 / 1,103 | 55.85% | Core pass, 537 words |
| 2 | Adaptive DFlash2 up to K7 | Coding | 22.419 | 6 | 5,658 | 788 | 511 / 665 | 76.84% | Pass |
| 2 | Adaptive DFlash2 up to K7 | Long-context tool | 45.172 | 2 | 84,174 | 212 | 108 / 182 | 59.34% | Pass |
| 2 | Fixed DFlash2 K7 | Source audit | 44.224 | 7 | 31,671 | 1,629 | 927 / 2,578 | 35.96% | Core error, 594 words |
| 2 | Fixed DFlash2 K7 | Coding | 27.789 | 6 | 5,636 | 842 | 623 / 1,140 | 54.65% | Pass |
| 2 | Fixed DFlash2 K7 | Long-context tool | 50.899 | 2 | 84,174 | 203 | 117 / 375 | 31.20% | Pass |
| 2 | Drafting off | Source audit | 47.250 | 7 | 31,590 | 1,834 | — | — | Core pass, 644 words |
| 2 | Drafting off | Coding | 26.539 | 6 | 5,655 | 668 | — | — | Pass |
| 2 | Drafting off | Long-context tool | 52.640 | 3 | 84,264 | 173 | — | — | Pass |

## Method and correctness

- Hermes 0.21.3 ran the same source audit, Python coding task with unit tests, and long-inventory tool lookup for each policy. The first pass ran fixed, adaptive, then off. The second reversed that order. Each arm started a fresh engine, and Hermes could reuse its cache within a task. The largest single request used 84,264 tokens.
- Fixed used `--spec dflash2 --draft-tokens 7 --draft-min-p 0.5`. Adaptive added `--adaptive-mtp` with the same cap and floor. The off arm used `--spec none` and omitted draft-only options. Every other launch and request setting was held constant.
- Wall time includes Hermes, model requests and tools. It excludes engine startup, fixture preparation and grading. Draft counters were checked against the completed-request log and the request totals were matched to Hermes session records. Output length and tool paths varied by run, so wall time measures the whole task.
- Every coding run passed all three unit tests and every long-context tool run read the correct file and returned the expected answer. Manual source review covered lease handling, drain conditions, timeout and restoration. Adaptive had correct core findings on both audits, off on one, and fixed on neither. All six audits exceeded the 450-word limit, so none met the full audit requirements.
