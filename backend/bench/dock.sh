#!/bin/sh
# Run a Python script from backend/ inside the backend image, on the GPU, as
# the calling user (so caches and renders stay editable from the host).
#   bench/dock.sh bench/stem_bench.py eval
B=$(cd "$(dirname "$0")/.." && pwd)
exec docker run --rm --gpus all --user "$(id -u):$(id -g)" -e HOME=/tmp \
    -e NUMBA_CACHE_DIR=/tmp -e MPLCONFIGDIR=/tmp \
    -e SPOTIFY_CLIENT_ID=bench -e SPOTIFY_CLIENT_SECRET=bench \
    -e TORCH_HOME=/torch -v compose_maketabs_torch_cache:/torch:ro \
    -v "$B":/app -w /app --entrypoint python compose-maketabs-backend "$@"
