# Speculative decode acceptance

Acceptance is accepted draft tokens divided by proposed draft tokens. Aggregate rates divide the summed counts, so longer responses contribute more proposals. Decode is client stream throughput. Request-level results use the backend's returned timing counters. A dash means a rate is undefined or unavailable for the row.

## Draft width sweep at 32K

These NInfer runs used the same 32,778-token structured fixture, MXFP8 KV and 262,144 configured context. Each row is one sample. The full data also includes the 2K screen, other KV and quantization variants, controls and the capacity checks. [All 163 sweep requests](speculation.csv)

| Draft policy | Accepted / proposed | Acceptance | Decode tok/s |
| --- | ---: | ---: | ---: |
| Off | — | — | 106.03 |
| DSpark fixed 1 | 290 / 315 | 92.06% | 132.23 |
| DSpark fixed 3 | 423 / 498 | 84.94% | 168.92 |
| DSpark fixed 5 | 468 / 557 | 84.02% | 170.26 |
| DSpark fixed 7 | 487 / 599 | 81.30% | 178.88 |
| DSpark adaptive 3 | 422 / 491 | 85.95% | 169.67 |
| DSpark adaptive 7 | 465 / 540 | 86.11% | 179.92 |
| DFlash2 fixed 1 | 282 / 323 | 87.31% | 133.03 |
| DFlash2 fixed 3 | 425 / 494 | 86.03% | 174.25 |
| DFlash2 fixed 5 | 472 / 569 | 82.95% | 173.86 |
| DFlash2 fixed 7 | 497 / 604 | 82.28% | 187.31 |
| DFlash2 adaptive 3 | 423 / 486 | 87.04% | 174.72 |
| DFlash2 adaptive 7 | 467 / 532 | 87.78% | 186.36 |

Width is the configured maximum per round. DSpark fixed 1 accepted the highest fraction in this screen. DFlash2 fixed 7 was fastest.

## Matched 225K structured output

All rows used the same fixture with 225,273 actual input tokens. Backend, weights and KV vary across configurations.

| Runtime and draft policy | Accepted / proposed | Acceptance | Decode tok/s |
| --- | ---: | ---: | ---: |
| NInfer MXFP8, drafting off | — | — | 75.17 |
| NInfer DSpark adaptive 3, 237,568 allocation | 351 / 395 | 88.86% | 102.66 |
| NInfer DSpark adaptive 3, 262,144 allocation | 351 / 395 | 88.86% | 102.70 |
| NInfer DSpark adaptive 7, 262,144 allocation | 393 / 438 | 89.73% | 113.04 |
| NInfer DFlash2 adaptive 3, 262,144 allocation | 348 / 391 | 89.00% | 123.14 |
| NInfer Fast, DFlash2 fixed 7 | 414 / 487 | 85.01% | 131.61 |
| NInfer Max, DFlash2 fixed 7 | 469 / 555 | 84.50% | 128.17 |
| Mainline llama.cpp q8_0, DFlash2 3 | 353 / 411 | 85.89% | 70.31 |
| RelFA q8_0, DSpark 3 | 352 / 432 | 81.48% | 64.79 |
| HyperInkling software FP8, DSpark 7 | — | — | 264.98 |

On the separate 225,276-token prose fixture, NInfer Fast accepted **549 / 1,839 (29.85%)** and streamed **60.84 tok/s**. Drafting off on the same prose fixture reached **74.71 tok/s**. [Profile and workload measurements](results.csv)

## Hermes tasks on Fast

These rates sum engine counters from requests matched to each task. The two arms use DFlash2 fixed 7 with different target quants. Requests and generated output can differ between model runs.

| Task | Fast IQ4 accepted / proposed | Fast acceptance | Q3_K_XL accepted / proposed | Q3_K_XL acceptance |
| --- | ---: | ---: | ---: | ---: |
| Source audit | 737 / 1,435 | 51.36% | 1,150 / 3,184 | 36.12% |
| Coding | 891 / 1,381 | 64.52% | 560 / 913 | 61.34% |
| Long-context tool task | 128 / 272 | 47.06% | 127 / 266 | 47.74% |
| All tasks | 1,756 / 3,088 | 56.87% | 1,837 / 4,363 | 42.10% |

The follow-up used Max at 393,216 configured tokens. Adaptive DFlash2 up to K7 accepted **62.19%** of proposals and averaged **111.096 s** per suite. Fixed K7 accepted **41.85%** and averaged **122.204 s**. Drafting off averaged **125.873 s**. [Max task-level timings and correctness review](max-hermes.md)

## HyperInkling server counters

The 262,144 software-FP8 run recorded **1,789 / 2,342 (76.39%)** cumulatively before the capacity gate. The 131,072 BF16 run recorded **866 / 1,106 (78.30%)** across its saved server log windows. These are DSpark 7 aggregates across requests. The archived responses provided no per-request acceptance counters for the 225K HyperInkling result. The stock vLLM trial has no completed comparison with acceptance data.

The CSV marks per-request counter availability as `response_timings`, `drafting_off`, or `unavailable`. To measure a new vLLM run with a dedicated endpoint, scrape the total proposed and accepted draft token counters before and after the run and divide their deltas.
