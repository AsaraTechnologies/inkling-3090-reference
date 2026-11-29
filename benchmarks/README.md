# Inkling benchmark

Use Python 3.9 or newer. Start the selected server profile, then run one benchmark arm at a time against an idle endpoint. The server origin in `--base` has no `/v1` suffix. Set `--context` to the server's allocated context. Each `--out` needs a new filename.

```sh
python benchmarks/bench.py --base http://127.0.0.1:18022 --backend ninfer --arm max --context 393216 --depths 2048,32768,98304,225280 --repeats 1 --out max-structured.jsonl
python benchmarks/bench.py --base http://127.0.0.1:18022 --backend ninfer --arm max --context 393216 --depths 32768 --workload prose --repeats 1 --out max-prose.jsonl
python benchmarks/bench.py --base http://127.0.0.1:18022 --backend ninfer --arm max --context 393216 --depths none --capacity-gate --min-warm-cache-ratio 0.9 --out max-capacity.jsonl
```

To reproduce the Fast rows, use `--arm fast --context 262144` and the Fast server profile. The no-draft control used Fast with `--spec none` and no draft-specific arguments. For the draft/prose comparison, use the same `--workload prose --depths 32768,98304,225280 --repeats 1` on both configurations. For the legacy control, use the matching llama.cpp endpoint with `--backend llama --context 237568`.

## Request fixtures

The client makes deterministic synthetic inventories, calibrating against the server's chat template and tokenizer when available. Compare the server-reported actual prompt counts. A requested depth permits a small calibration tolerance. The fixed request settings are low reasoning effort, temperature 1.0, top-p 1.0, top-k 64, min-p 0.0, sampler seed 19 and 2,048 output tokens of headroom. The default inventory seed is 20261127 for structured and capacity runs and 20261129 for prose.

If the server still holds a fixture from a previous run, the cold check flags reused prompt tokens. To measure another cold trial without restarting the server, pass a fresh `--seed` and use that same fixture seed across the configurations you compare.

- **Structured performance** checks 48 exact lines. This predictable text gives the drafter a favorable workload.
- **Prose performance** asks for a 300–400 word engineering explanation and checks a minimum word count, output length and normal completion.
- **Capacity** requires three exact markers, a structured tool call with the expected argument, and an exact answer after a simulated tool result using the streamed call ID. All measured inputs must land 2,048–2,560 tokens below the requested capacity. Pass `--min-warm-cache-ratio 0.9` to require the continuation to reuse at least 90% of its input.

The runner exits nonzero for a failed case. JSONL contains diagnostics and measurements. The prompts, generated text and tool bodies stay in memory for validation.

## Measured sample

[results.csv](results.csv) contains one selected measured run per configuration, workload and depth. Within each performance comparison, the prompt fixtures and actual input token counts match. The capacity rows record actual completed requests near the configured limits. The tool and resume rows used an earlier synthetic build label. Card A and Card B are separate RTX 3090s with different power limits. The 225K Max and card comparison rows came from separate runs. The legacy model is an OpenUncensored GGUF, so differences from it include checkpoint and runtime.

- `engine_prefill_tps` and `engine_decode_tps` are reported by the backend. On a warm continuation, engine prefill measures the uncached work.
- `stream_decode_tps` divides completion tokens minus one by elapsed time between the first and last token-bearing stream events. It includes reasoning when the server counts it in completion usage.
- `ttft_s` is client wall time to the first content, reasoning or tool delta. The structured and prose performance rows recorded zero cache reuse.
- `draft_proposals` and `draft_accepted` come from the request's engine timings. `draft_acceptance_pct` is 100 × accepted ÷ proposed when proposals are positive. The JSONL runner writes these fields when the backend reports them. An undefined rate is null in JSONL and blank in CSV.

[Speculative decode results](speculation.md) compares acceptance with throughput for the width sweep, long prompts and Hermes tasks. [speculation.csv](speculation.csv) includes all 163 requests in the single-card sweep, with the counter source marked per row.

[Max on Hermes](max-hermes.md) compares fixed K7, adaptive DFlash2 and drafting off on two passes of the same task suite. [max-hermes.csv](max-hermes.csv) contains all 18 task runs.

Use repeats to estimate run-to-run variation on your own machine. The fixtures measure speed and the listed format and retrieval checks. Broader model and tool quality need representative tasks.
