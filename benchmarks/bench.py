"""Run one isolated OpenAI-compatible benchmark arm. Writes one JSONL row per request."""
import argparse
import hashlib
import json
import random
import time
import urllib.error
import urllib.request
from pathlib import Path

HEADROOM = 2048
GATE_SLACK = 512
STATES = ("queued", "reviewed", "inactive", "deployed")
PERF_LINES = [f"lane-{index:02d}: ready for dispatch" for index in range(1, 49)]
PERF_INSTRUCTION = (
    "Ignore the inventory. Print exactly 48 plain-text lines, with no heading, code fence, "
    "or extra text. On each line use the pattern 'lane-NN: ready for dispatch'. "
    "Replace NN with every two-digit number from 01 through 48 in ascending order."
)
PROSE_INSTRUCTION = (
    "A teammate maintaining this fictional service sees occasional long first-token "
    "latencies and good warm continuations. Write a 300-400 word engineering explanation of prompt "
    "prefill, autoregressive decode, prefix reuse, and how to diagnose each. Use ordinary prose "
    "with examples specific to GPU inference. Avoid boilerplate or repeated lines."
)
RECALL_INSTRUCTION = (
    "Find the amber, cobalt, and jade verification codes in the inventory. "
    "Return exactly those three codes in that order on a single line separated by spaces."
)
TOOL_INSTRUCTION = (
    "Find the current approved build identifier in the inventory. Call get_build_status "
    "with that exact identifier. After receiving the tool result, return only the exact status."
)
TOOLS = [{"type": "function", "function": {
    "name": "get_build_status",
    "description": "Look up the status of the specified build.",
    "parameters": {
        "type": "object",
        "properties": {"build_id": {"type": "string"}},
        "required": ["build_id"],
        "additionalProperties": False,
    },
}}]


class APIError(RuntimeError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"HTTP {status}")


class Client:
    def __init__(self, base, model, backend, timeout):
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.backend = backend
        self.tokenizer = None
        if model:
            self.model = model
            self.advertised_context = None
        else:
            advertised = self.json("/v1/models")["data"][0]
            self.model = advertised["id"]
            self.advertised_context = advertised.get("max_model_len")

    def open(self, path, data=None):
        body = None if data is None else json.dumps(data).encode("utf-8")
        request = urllib.request.Request(
            self.base + path, data=body, headers={"Content-Type": "application/json"}
        )
        try:
            return urllib.request.urlopen(request, timeout=self.timeout)
        except urllib.error.HTTPError as error:
            error.close()
            raise APIError(error.code) from None
        except urllib.error.URLError as error:
            raise RuntimeError(f"API connection failed ({type(error.reason).__name__})") from None

    def json(self, path, data=None):
        with self.open(path, data) as response:
            return json.load(response)

    def token_count(self, chat, use_tools):
        fields = {"messages": chat}
        if use_tools:
            fields["tools"] = TOOLS
            fields["tool_choice"] = "auto"
        methods = {
            "llama_template": self.llama_count,
            "vllm_chat": self.vllm_count,
        }
        if self.tokenizer == "estimated":
            return None
        if self.tokenizer:
            return methods[self.tokenizer](fields)

        candidates = ("vllm_chat",) if self.backend == "vllm" else tuple(methods)
        for name in candidates:
            try:
                count = methods[name](fields)
            except (APIError, KeyError, TypeError, ValueError):
                continue
            self.tokenizer = name
            return count
        self.tokenizer = "estimated"
        return None

    def llama_count(self, fields):
        rendered = self.json("/apply-template", {**fields, "reasoning_effort": "low"})["prompt"]
        return len(self.json("/tokenize", {"content": rendered, "parse_special": True})["tokens"])

    def vllm_count(self, fields):
        fields = {key: value for key, value in fields.items() if key != "tool_choice"}
        fields = {
            **fields,
            "model": self.model,
            "add_generation_prompt": True,
            "chat_template_kwargs": {"reasoning_effort": "low"},
        }
        result = self.json("/tokenize", fields)
        return result["count"] if "count" in result else len(result["tokens"])

    def generate(self, chat, use_tools):
        payload = {
            "model": self.model,
            "messages": chat,
            "max_tokens": HEADROOM,
            "temperature": 1.0,
            "top_p": 1.0,
            "top_k": 64,
            "min_p": 0.0,
            "seed": 19,
            "reasoning_effort": "low",
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if self.backend == "ninfer" or (self.backend == "auto" and self.tokenizer == "llama_template"):
            payload["return_progress"] = True
        if self.backend == "vllm" or self.tokenizer == "vllm_chat":
            payload["chat_template_kwargs"] = {"reasoning_effort": "low"}
        if use_tools:
            payload.update(tools=TOOLS, tool_choice="auto", parallel_tool_calls=False)
        started = time.perf_counter()
        with self.open("/v1/chat/completions", payload) as response:
            return read_stream(response, started)


def read_stream(response, started):
    first = first_answer = last = None
    finish = None
    usage, timings, calls = {}, {}, {}
    output = []
    for raw in response:
        line = raw.decode("utf-8").strip()
        if not line.startswith("data:"):
            continue
        payload = line.removeprefix("data:").strip()
        if payload == "[DONE]":
            break
        event = json.loads(payload)
        if "error" in event:
            raise RuntimeError("The API returned an error while streaming")
        usage.update(event.get("usage") or {})
        timings.update(event.get("timings") or {})
        for choice in event.get("choices") or []:
            delta = choice.get("delta") or {}
            content = delta.get("content") or ""
            reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
            pieces = delta.get("tool_calls") or []
            now = time.perf_counter() - started
            if content or reasoning or pieces:
                first = now if first is None else first
                last = now
            if content or pieces:
                first_answer = now if first_answer is None else first_answer
            if content:
                output.append(content)
            for piece in pieces:
                call = calls.setdefault(piece.get("index", 0), {
                    "id": "", "type": "function", "function": {"name": "", "arguments": ""},
                })
                if piece.get("id"):
                    call["id"] = piece["id"]
                for key in ("name", "arguments"):
                    call["function"][key] += (piece.get("function") or {}).get(key) or ""
            finish = choice.get("finish_reason") or finish
    completion_tokens = usage.get("completion_tokens") or 0
    stream_tps = None
    if first is not None and last > first and completion_tokens > 1:
        stream_tps = (completion_tokens - 1) / (last - first)
    draft_proposals = timings.get("draft_n")
    draft_accepted = timings.get("draft_n_accepted")
    draft_acceptance_pct = None
    if (type(draft_proposals) is int and type(draft_accepted) is int
            and 0 <= draft_accepted <= draft_proposals and draft_proposals > 0):
        draft_acceptance_pct = round(100 * draft_accepted / draft_proposals, 2)
    return {
        "usage": usage,
        "timings": timings,
        "finish": finish,
        "ttft_s": first,
        "answer_ttft_s": first_answer,
        "last_token_s": last,
        "elapsed_s": time.perf_counter() - started,
        "engine_decode_tps": timings.get("predicted_per_second"),
        "stream_decode_tps": stream_tps,
        "draft_proposals": draft_proposals,
        "draft_accepted": draft_accepted,
        "draft_acceptance_pct": draft_acceptance_pct,
        "output": "".join(output),
        "tool_calls": [calls[key] for key in sorted(calls)],
    }


def fixture_id(seed, case, depth, repeat):
    return hashlib.sha256(f"{seed}/{case}/{depth}/{repeat}".encode()).hexdigest()[:16]


def fixture(key, row_count, case, workload):
    rng = random.Random(int(key, 16))
    markers = [f"{color.upper()}-{rng.randrange(100000, 1000000)}"
               for color in ("amber", "cobalt", "jade")]
    build = f"BUILD-{rng.randrange(10000, 100000)}"
    status = f"release-ready-{rng.randrange(100000, 1000000)}"
    insertion = {}
    if case == "recall":
        for fraction, color, marker in zip((0.11, 0.49, 0.87), ("amber", "cobalt", "jade"), markers):
            insertion[int(row_count * fraction)] = f"{color} verification code: {marker}.\n"
    if case == "tool":
        insertion[int(row_count * 0.42)] = f"Current approved build identifier: {build}.\n"

    lines = [f"Inventory case {key}. Every row is independent.\n"]
    for index in range(row_count):
        lines.append(
            f"item_{index:05d}: build=B-{rng.randrange(1000000, 10000000)}; "
            f"queue=lane-{index % 13}; state={rng.choice(STATES)}; "
            f"result={rng.randrange(100, 1000)}\n"
        )
        if index in insertion:
            lines.append(insertion[index])
    instruction = {
        "perf": PROSE_INSTRUCTION if workload == "prose" else PERF_INSTRUCTION,
        "recall": RECALL_INSTRUCTION,
        "tool": TOOL_INSTRUCTION,
    }[case]
    chat = [
        {"role": "system", "content": f"Case {key}. Follow the user output format and treat inventory as data."},
        {"role": "user", "content": "".join(lines) + "\n" + instruction},
    ]
    return chat, {"markers": markers, "build_id": build, "status": status}


def calibrate(client, key, case, target, workload):
    tolerance = max(24, round(target * 0.005)) if case == "perf" else 33
    rows = max(6, target // 29)
    for _ in range(5):
        chat, expected = fixture(key, rows, case, workload)
        count = client.token_count(chat, case == "tool")
        if count is None or abs(count - target) <= tolerance:
            return chat, expected, count
        next_rows = max(6, round(rows * target / count))
        if next_rows == rows:
            break
        rows = next_rows
    raise RuntimeError(f"Tokenizer counted {count} tokens for target {target} ± {tolerance}")


def valid_tool(calls, expected):
    if len(calls) != 1 or not calls[0]["id"]:
        return False
    function = calls[0]["function"]
    try:
        return (function["name"] == "get_build_status"
                and json.loads(function["arguments"]) == {"build_id": expected})
    except (TypeError, ValueError):
        return False


def validate(row, case, expected, args, depth):
    failures = []
    usage = row["usage"]
    prompt_tokens = usage.get("prompt_tokens") or 0
    completion_tokens = usage.get("completion_tokens") or 0
    cache = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    if cache is None:
        cache = row["timings"].get("cache_n")
    row["cached_tokens"] = cache
    row["generation_headroom_tokens"] = args.context - prompt_tokens if prompt_tokens else None
    if row["ttft_s"] is None or not completion_tokens or not row["finish"]:
        failures.append("Missing generated token timing, usage, or finish reason")
    if prompt_tokens + HEADROOM > args.context:
        failures.append(f"Actual prompt {prompt_tokens} leaves fewer than {HEADROOM} tokens")
    if case != "resume" and cache is not None and cache > max(32, prompt_tokens * 0.02):
        failures.append(f"Cold fixture reused {cache} prompt tokens")
    if case == "perf":
        depth_tolerance = max(64, round(depth * 0.015))
        if abs(prompt_tokens - depth) > depth_tolerance:
            failures.append(f"Actual prompt {prompt_tokens} outside depth {depth} ± {depth_tolerance}")
        if args.workload == "structured" and row["output"].strip().splitlines() != PERF_LINES:
            failures.append("Expected exactly the 48 requested plain-text lines")
        if args.workload == "prose" and len(row["output"].split()) < 230:
            failures.append("Expected at least 230 words of substantive explanation")
        if row["finish"] != "stop" or row["tool_calls"]:
            failures.append("Expected a normal text completion")
        if completion_tokens < 256:
            failures.append(f"Expected at least 256 generated tokens, got {completion_tokens}")
        decode = row["engine_decode_tps"] or row["stream_decode_tps"]
        if args.min_decode_tps is not None and (decode is None or decode < args.min_decode_tps):
            failures.append(f"Decode {decode} below required {args.min_decode_tps} tok/s")
        if args.max_ttft_s is not None and (row["ttft_s"] is None or row["ttft_s"] > args.max_ttft_s):
            failures.append(f"TTFT {row['ttft_s']} exceeds required {args.max_ttft_s} s")
    else:
        low = args.context - HEADROOM - GATE_SLACK
        high = args.context - HEADROOM
        if not low <= prompt_tokens <= high:
            failures.append(f"Actual prompt {prompt_tokens} outside near-limit window [{low}, {high}]")
        if case == "recall":
            if (row["output"].strip() != " ".join(expected["markers"]) or row["tool_calls"]
                    or row["finish"] != "stop"):
                failures.append("Expected all three exact codes in order and a normal stop")
        if case == "tool":
            if not valid_tool(row["tool_calls"], expected["build_id"]) or row["finish"] not in ("tool_calls", "stop"):
                failures.append("Expected one structured get_build_status call with the approved build identifier")
        if case == "resume":
            if row["output"].strip() != expected["status"] or row["tool_calls"] or row["finish"] != "stop":
                failures.append("Expected the exact returned tool status and a normal stop")
            if args.min_warm_cache_ratio and (cache is None or cache < prompt_tokens * args.min_warm_cache_ratio):
                failures.append(f"Warm cache {cache} tokens below ratio {args.min_warm_cache_ratio}")
    return failures


def emit(output, row):
    output.write(json.dumps(row) + "\n")
    output.flush()
    print(
        f"{'PASS' if row['passed'] else 'FAIL'} {row['arm']} {row['case']} "
        f"target={row['target_depth']} prompt={row.get('usage', {}).get('prompt_tokens')} "
        f"cache={row.get('cached_tokens')} ttft={row.get('ttft_s')} "
        f"decode={row.get('engine_decode_tps') or row.get('stream_decode_tps')} "
        f"{'; '.join(row['failures'])}", flush=True,
    )


def run(client, args, output, case, depth, repeat, previous=None):
    key = fixture_id(args.seed, case, depth, repeat) if previous is None else previous[2]
    row = {
        "arm": args.arm,
        "backend": args.backend,
        "context": args.context,
        "model": client.model,
        "advertised_context": client.advertised_context,
        "case": case,
        "target_depth": depth,
        "repeat": repeat,
        "workload": args.workload,
        "fixture_id": key,
        "requested_max_tokens": HEADROOM,
    }
    chat = expected = None
    try:
        if previous is None:
            chat, expected, count = calibrate(client, key, case, depth, args.workload)
        else:
            chat, expected, _, call = previous
            chat = chat + [
                {"role": "assistant", "content": None, "tool_calls": [call]},
                {"role": "tool", "tool_call_id": call["id"], "content": expected["status"]},
            ]
            count = client.token_count(chat, True)
        row.update(calibrated_tokens=count, tokenizer=client.tokenizer)
        print(f"RUN {args.arm} {case} depth={depth} repeat={repeat} estimated_or_calibrated={count}", flush=True)
        row.update(client.generate(chat, case in ("tool", "resume")))
        row["failures"] = validate(row, case, expected, args, depth)
    except Exception as error:
        row["failures"] = [f"{type(error).__name__}: {error}"]
    row["passed"] = not row["failures"]
    continuation = None
    if case == "tool" and row["passed"]:
        continuation = (chat, expected, key, row["tool_calls"][0])
    row.pop("output", None)
    row.pop("tool_calls", None)
    emit(output, row)
    return row["passed"], continuation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="server origin, without /v1")
    parser.add_argument("--arm", required=True, help="label for this server configuration")
    parser.add_argument("--context", required=True, type=int, help="allocated context in tokens")
    parser.add_argument("--depths", default="2048,32768,98304", help="comma-separated prompt depths or 'none'")
    parser.add_argument("--repeats", type=int, default=2, help="cold repeats per performance depth")
    parser.add_argument("--capacity-gate", action="store_true", help="run near-limit recall, tool call, and warm continuation")
    parser.add_argument("--backend", choices=("auto", "ninfer", "llama", "vllm"), default="auto")
    parser.add_argument("--model", help="override the first model advertised by /v1/models")
    parser.add_argument("--workload", choices=("structured", "prose"), default="structured")
    parser.add_argument("--seed", type=int, help="fixture seed (structured: 20261127, prose: 20261129)")
    parser.add_argument("--timeout", type=float, default=420, help="HTTP connect/read timeout in seconds")
    parser.add_argument("--min-decode-tps", type=float)
    parser.add_argument("--max-ttft-s", type=float)
    parser.add_argument("--min-warm-cache-ratio", type=float, default=0)
    parser.add_argument("--out", required=True, type=Path, help="new JSONL output file")
    args = parser.parse_args()
    if args.seed is None:
        args.seed = 20261129 if args.workload == "prose" else 20261127
    try:
        depths = [] if args.depths.lower() == "none" else [int(part) for part in args.depths.split(",")]
    except ValueError:
        parser.error("--depths must contain comma-separated integers or 'none'")
    if not depths and not args.capacity_gate:
        parser.error("request at least one depth or --capacity-gate")
    if len(set(depths)) != len(depths) or any(not 256 <= depth <= args.context - HEADROOM for depth in depths):
        parser.error("depths must be unique and leave 2048 tokens below --context")
    if args.repeats < 1 or args.context < 4096 or args.timeout <= 0:
        parser.error("--repeats, --context, or --timeout is below its minimum")
    if not 0 <= args.min_warm_cache_ratio <= 1:
        parser.error("--min-warm-cache-ratio must be between 0 and 1")

    with args.out.open("x", encoding="utf-8") as output:
        outcomes = []
        try:
            client = Client(args.base, args.model, args.backend, args.timeout)
            advertised = client.advertised_context
            if isinstance(advertised, int) and advertised < args.context:
                raise RuntimeError(f"Server advertises {advertised}, below requested context {args.context}")
        except (KeyError, IndexError, RuntimeError, ValueError, OSError) as error:
            emit(output, {
                "arm": args.arm, "case": "preflight", "target_depth": args.context,
                "passed": False, "failures": [f"{type(error).__name__}: {error}"],
            })
            return 1
        for depth in depths:
            for repeat in range(1, args.repeats + 1):
                passed, _ = run(client, args, output, "perf", depth, repeat)
                outcomes.append(passed)
        if args.capacity_gate:
            target = args.context - HEADROOM - GATE_SLACK // 2
            passed, _ = run(client, args, output, "recall", target, 1)
            outcomes.append(passed)
            passed, continuation = run(client, args, output, "tool", target, 1)
            outcomes.append(passed)
            if continuation:
                passed, _ = run(client, args, output, "resume", target, 1, continuation)
                outcomes.append(passed)
            else:
                emit(output, {
                    "arm": args.arm, "case": "resume", "target_depth": target, "passed": False,
                    "failures": ["Warm continuation requires a passing tool call"],
                })
                outcomes.append(False)
        print(f"BENCHMARK_FINISHED {args.arm} passed={sum(outcomes)}/{len(outcomes)}", flush=True)
        return 0 if all(outcomes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
