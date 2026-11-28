# Inkling 2 Mini on one RTX 3090

Run stock Inkling 2 Mini with NInfer, one CUDA device and one active sequence. **Fast** serves up to **262,144 tokens** with MXFP8 KV. **Max** serves up to **393,216 tokens** with RK4V4 KV. Both use the same stock IQ4_XS artifact and fixed DFlash2 K7.

On an ASUS RTX 3090 capped at 320 W, Max processed a 225K cold prompt at **1,778 tokens/s** and decoded structured output at **128 tokens/s**. The previous FP16-KV llama.cpp deployment measured **656** and **32 tokens/s** on the same fixture. Max passed exact recall, structured tool use and a warm continuation with up to **390,964 input tokens**. At 32K, a prose sample decoded at **93 tokens/s** on ASUS and **73 tokens/s** on a Zotac capped at 220 W. [Runtime internals and measurements](docs/runtime-and-results.md) · [Benchmark harness and data](benchmarks/)

## Set up one GPU

Use a Linux Docker host with an RTX 3090, the NVIDIA container runtime and Docker Compose v2. The measured host ran Unraid with NVIDIA driver 595.71.05. Plan for the model file, which is about 17.2 GB, and the separate container image.

Download the pinned stock model and verify its SHA-256. The artifact includes the DFlash2 weights. Both recipes run text only.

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

Use the GPU UUID reported by `nvidia-smi`. Copy `.env.example` to `.env` and replace the model path with the absolute path to the file you downloaded. Set `INKLING_PROFILE` to `max` or `fast`.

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

The model ID is `inkling2-mini`. Check `max_model_len` in `/v1/models` and `capacity.max_concurrency` in `/v1/load`. Expect **262144** for Fast or **393216** for Max, and a concurrency of **1**. To change profiles, update `.env` and run `docker compose up -d` again. The endpoint binds to localhost by default. Use a trusted network or an authenticated proxy if serving remote clients.

## What the profiles set

| Setting | Fast | Max |
|---|---|---|
| Context allocation | 262,144 | 393,216 |
| KV cache | MXFP8 | RK4V4 |
| Drafting | Fixed DFlash2 K7 | Fixed DFlash2 K7 |
| Draft minimum probability | 0.5 | 0.5 |
| Experts | Device resident | Device resident |
| Loop KV | Per pass | Per pass |
| Host cache | 256 MiB | 256 MiB |
| Default reasoning effort | Low (0.2) | Low (0.2) |

The Compose file pins the [NInfer CUDA 12.9 image](https://github.com/iamwavecut/ninfer-all/pkgs/container/ninfer-all) to digest `sha256:8edc033b20cfdb8fe7640b5033059596b24c3a5b7a191d2b220139722f205256`. The image corresponds to [NInfer commit `5d2358f`](https://github.com/iamwavecut/ninfer-all/tree/5d2358f43798034e8bafa3babbc73c6380ad2cfe). It loads the model from the read-only mount. The example leaves GPU power management on the host. The benchmark caps were **320 W on ASUS** and **220 W on Zotac**. [Pinned model and upstream notices](https://huggingface.co/WaveCut/Inkling-2-Mini-UD-IQ4_XS-NInfer-v3/tree/80df41f75a86789efac6606af5cdc2efa0c30397)

## Use two independent GPUs

Make two copies of `.env.example` and give each a distinct `INKLING_GPU_UUID` and `INKLING_PORT`. They can use the same read-only model file. Start each deployment with its own Compose project name.

```sh
docker compose --env-file asus.env -p inkling-asus up -d
docker compose --env-file zotac.env -p inkling-zotac up -d
```

Each endpoint has its own context window and one active sequence. Point Hermes or another OpenAI-compatible client at the URL for the card you want. Its configured context should match the value returned by `/v1/models`.

## Optional metrics adapter

Apply the overlay when a controller expects the older `ninfer_requests_running` and `ninfer_requests_waiting` metric names. It moves the host port to an Nginx sidecar and forwards inference requests with buffering disabled. On `/metrics`, it maps the engine's admitted and deferred counters to the controller's expected names. Admitted includes queued requests, which lets the controller distinguish a fully drained endpoint.

```sh
docker compose -f compose.yaml -f compose.metrics.yaml config --quiet
docker compose -f compose.yaml -f compose.metrics.yaml up -d
curl -fsS http://127.0.0.1:18022/metrics | grep '^ninfer_requests_'
```

Use the same Compose file list for later updates and shutdown. The overlay uses Compose's `!reset` tag to clear the engine's published port. [Compose merge reference](https://docs.docker.com/reference/compose-file/merge/#reset-value)

## Reproduce the numbers

The [benchmark harness](benchmarks/) uses fixed synthetic prompts and runs from a separate client process. It records actual input tokens, cold time to first token, prefill and streamed decode, and includes a near-limit recall and tool continuation check. The [runtime comparison](docs/runtime-and-results.md) explains the split between the runtime, KV and draft gains and the differences from published recipes.
