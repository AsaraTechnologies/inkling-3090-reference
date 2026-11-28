#!/bin/bash
set -euo pipefail

case "${INKLING_PROFILE:-max}" in
    fast)
        context=262144
        kv=mxfp8
        ;;
    max)
        context=393216
        kv=rk4v4
        ;;
    *)
        printf 'INKLING_PROFILE must be fast or max.\n' >&2
        exit 2
        ;;
esac

exec /opt/ninfer/multi/ninfer-serve /models/inkling.ninfer \
    --host 0.0.0.0 --port 8080 --model-id inkling2-mini \
    --max-context "$context" --max-concurrency 1 \
    --kv-dtype "$kv" --expert-residency device --host-cache-mib 256 \
    --loop-kv per-pass --default-reasoning-effort low \
    --spec dflash2 --draft-tokens 7 --draft-min-p 0.5
