#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
project="$PWD"
python_bin="${PILOT_BENCHMARK_PYTHON:-/home/yuxuan/miniconda3/envs/sam3/bin/python}"
dependencies="${PILOT_BENCHMARK_DEPS:-$project/deps}"
mkdir -p logs tmp
exec 9>logs/gpu1.lock
flock -n 9 || { echo 'A retrieval benchmark already holds the project GPU lock.' >&2; exit 75; }

export PYTHONPATH="$dependencies" TMPDIR="$project/tmp" HF_HOME="$project/models/.runtime"
export HF_HUB_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=2
export CUDA_VISIBLE_DEVICES="$(nvidia-smi --id=1 --query-gpu=uuid --format=csv,noheader)"
occupancy="$(nvidia-smi --id=1 --query-gpu=memory.used,utilization.gpu --format=csv,noheader,nounits | tr -d '[:space:]')"
printf 'Physical GPU 1 is at %s MiB,%% (%s).\n' "$occupancy" "$CUDA_VISIBLE_DEVICES"
[[ "$occupancy" == 0,0 ]] || { echo 'GPU 1 is occupied.' >&2; exit 75; }

"$python_bin" -B evaluate.py --snapshot data/acemap_smoke.json --checkpoints models --output results/smoke.json "$@"
