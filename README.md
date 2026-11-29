# Inkling 2 Mini on one RTX 3090

The upstream NInfer example serves Inkling 2 Mini at **65,536 tokens** with DSpark. We use upstream NInfer and the same stock IQ4_XS model, with launch settings that fit a **393,216-token** window on one 24 GiB RTX 3090. [Upstream launch example](https://github.com/iamwavecut/ninfer-all/blob/5d2358f43798034e8bafa3babbc73c6380ad2cfe/docs/inkling2.md#running)

- **Max** uses RK4V4 KV to reach **393,216 tokens**.
- **Fast** keeps MXFP8 KV and raises the window to **262,144 tokens**.
- **DFlash2** replaces DSpark. We run adaptive drafting up to seven tokens per round on Max and fixed K7 on Fast.
- Both serve one text request at a time. Host cache is capped at **256 MiB** and reasoning effort defaults to **low (0.2)**.

Adaptive Max averaged **111.1 seconds** on a three-task Hermes suite, compared with **122.2 seconds** for fixed K7 and **125.9 seconds** with drafting off. That’s **9.1% less time** than fixed K7, with draft acceptance up from **41.85% to 62.19%**. [All 18 Hermes task runs](benchmarks/max-hermes.md)

In a separate fixed-K7 run, Max handled a 225K cold prompt at **1,778 tok/s** and streamed structured output at **128 tok/s**. The FP16-KV llama.cpp baseline reached **656** and **32 tok/s** on the same fixture. Max also passed recall, a tool call and warm continuation at up to **390,964 input tokens**. [Runtime and benchmark details](docs/runtime-and-results.md)

## Set up one GPU

You’ll need a Linux Docker host such as Unraid, the NVIDIA container runtime and the Docker Compose plugin. Leave room for the 17.2 GB model file and the container image.

Clone the repo, download the model and check its SHA-256. The model file includes the DFlash2 weights.

```sh
git clone https://github.com/AsaraTechnologies/inkling-3090-reference.git
cd inkling-3090-reference
mkdir -p weights
cd weights
curl -fL --retry 3 -O 'https://huggingface.co/WaveCut/Inkling-2-Mini-UD-IQ4_XS-NInfer-v3/resolve/80df41f75a86789efac6606af5cdc2efa0c30397/Inkling-2-Mini-UD-IQ4_XS-ninfer-v3.ninfer'
printf '%s  %s\n' \
  '2edfaa1194be24782358867903df5f5d15083e837376c88f7d7dc9c7327caa28' \
  'Inkling-2-Mini-UD-IQ4_XS-ninfer-v3.ninfer' | sha256sum -c -
cd ..
```

Copy `.env.example` to `.env`, then fill in your GPU UUID and the model’s absolute path. Set `INKLING_PROFILE` to `max` or `fast`. The launcher uses fixed K7 as checked in. To match our adaptive Max setting, choose `max` and append `--adaptive-mtp` to the last line of `launch.sh` before starting Compose.

```sh
nvidia-smi --query-gpu=name,uuid,power.limit --format=csv
cp -n .env.example .env
# Set INKLING_GPU_UUID and INKLING_MODEL_FILE in .env before continuing.
docker compose config --quiet
docker compose up -d
curl -fsS --max-time 5 --retry 20 --retry-delay 1 --retry-connrefused http://127.0.0.1:18022/health
docker compose logs --tail 30 inkling
curl -fsS http://127.0.0.1:18022/v1/models
curl -fsS http://127.0.0.1:18022/v1/load
```

Look for `inkling2-mini` in `/v1/models`. The `max_model_len` field should match the selected profile, and `/v1/load` should report `capacity.max_concurrency` of **1**. To switch profiles or reload launcher edits, update your settings and run `docker compose up -d --force-recreate inkling`. The endpoint binds to localhost by default. Use a trusted network or an authenticated proxy for remote clients.

## Profile settings

| Setting | Fast | Max |
|---|---|---|
| Context allocation | 262,144 | 393,216 |
| KV cache | MXFP8 | RK4V4 |
| Drafting in this checkout | Fixed DFlash2 K7 | Fixed DFlash2 K7 |
| Draft minimum probability | 0.5 | 0.5 |
| Experts | Device resident | Device resident |
| Loop KV | Per pass | Per pass |
| Host cache | 256 MiB | 256 MiB |
| Default reasoning effort | Low (0.2) | Low (0.2) |

The Compose file pins the CUDA 12.9 image to digest `sha256:8edc033b20cfdb8fe7640b5033059596b24c3a5b7a191d2b220139722f205256`, built from NInfer commit `5d2358f`. It loads the model from the read-only mount. GPU power management stays with the host. [NInfer image](https://github.com/iamwavecut/ninfer-all/pkgs/container/ninfer-all) · [Pinned NInfer source](https://github.com/iamwavecut/ninfer-all/tree/5d2358f43798034e8bafa3babbc73c6380ad2cfe) · [Pinned model and upstream notices](https://huggingface.co/WaveCut/Inkling-2-Mini-UD-IQ4_XS-NInfer-v3/tree/80df41f75a86789efac6606af5cdc2efa0c30397)

## Use two independent GPUs

Make two copies of `.env.example` and give each a distinct `INKLING_GPU_UUID` and `INKLING_PORT`. They can use the same read-only model file. Start each deployment with its own Compose project name.

```sh
docker compose --env-file asus.env -p inkling-asus up -d
docker compose --env-file zotac.env -p inkling-zotac up -d
```

Each endpoint has its own context window and one active sequence. Point Hermes or another OpenAI-compatible client at the URL for the card you want. Its configured context should match the value returned by `/v1/models`.

## Optional metrics adapter

Use this overlay if your controller reads `ninfer_requests_running` and `ninfer_requests_waiting`. Nginx takes over the host port, forwards traffic without buffering and renames the admitted and deferred counters on `/metrics`. The admitted count includes queued requests, so the controller can tell when the endpoint has drained.

```sh
docker compose -f compose.yaml -f compose.metrics.yaml config --quiet
docker compose -f compose.yaml -f compose.metrics.yaml up -d
curl -fsS http://127.0.0.1:18022/metrics | grep '^ninfer_requests_'
```

Use the same Compose file list for later updates and shutdown. The overlay uses Compose's `!reset` tag to clear the engine's published port. [Compose merge reference](https://docs.docker.com/reference/compose-file/merge/#reset-value)

## Benchmarks

The Python client measures cold prefill, time to first token and streamed decode on repeatable prompts. It also checks recall, tool use and warm continuation near the context limit. [Run the benchmarks](benchmarks/) · [Draft-width sweep](benchmarks/speculation.md) · [Hermes task timings and acceptance](benchmarks/max-hermes.md)
