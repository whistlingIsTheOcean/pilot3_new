# Acemap retrieval and reranking smoke benchmark

The collector freezes actual Acemap results, query provenance and the title and available abstract for each record. Three topics each have an English and a Chinese query. Positive labels refer to known DOI records and include the source and a relevance rationale. Other records are unjudged and count as zero for this smoke benchmark. The collection includes searches specifically intended to find the known DOI papers. Results measure pipeline execution and recovery of the labeled records on this small corpus.

Dense recall ranks the same full corpus for BGE-small (matching the app's unprompted encoding), BGE-M3 dense and Qwen3 Embedding. Reranking uses exactly the same ordered candidate list per query for both rerankers and the original Acemap-order baseline. Scores include Recall@10, Hit@10, nDCG@10 and MRR@10 with separate English and Chinese means. The report preserves all scored IDs and records the snapshot digest, model revisions and checkpoint digests, token budgets, precision, runtime and peak allocated GPU memory. Timing covers the first scoring batch and checkpoint loading includes verification.

## Run on the lab

Within the project directory, set `python_bin` to the absolute path of a Python installation with CUDA PyTorch. The lab's existing `sam3` environment provided Python 3.12 and CUDA PyTorch. Install the remaining dependencies into the project with `--target`.

```bash
set -euo pipefail
python_bin=/home/yuxuan/miniconda3/envs/sam3/bin/python
mkdir -p deps tmp logs
export TMPDIR="$PWD/tmp" PYTHONPATH="$PWD/deps" HF_HOME="$PWD/models/.runtime"
export PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
"$python_bin" -m pip install --target "$PWD/deps" transformers==4.57.1 huggingface-hub==0.36.0 sentencepiece==0.2.1
"$python_bin" -m pip freeze --path "$PWD/deps" > logs/requirements-resolved.txt
"$python_bin" -B collect.py --output data/acemap_smoke.json
"$python_bin" -B download.py --endpoint https://hf-mirror.com --output models
```

Preserve the downloaded snapshot and reuse it for every comparison. The lab launcher checks that the designated GPU is idle immediately before running. The UUID pins the physical device while presenting one GPU to CUDA. Set `PILOT_BENCHMARK_DEPS` to the project dependency directory if needed.

```bash
nvidia-smi --query-gpu=index,uuid,memory.used,utilization.gpu --format=csv
bash run_lab.sh
```

The checkpoint manifest records the publisher's model ID and immutable Hub revision. The benchmark verifies the checkpoint bytes before inference. The download endpoint can be replaced with the official Hub where reachable. Each model writes its pending, running and terminal states as the report progresses. Run `evaluate.py` with `--prepare-only` and a separate output path to capture download bytes and pending model states without using a GPU. Use `--models bge-small` for a single-model run and `--models` for a baseline-only run.

## First A100 run

The frozen snapshot contains 87 works, 72 with abstracts. The six English and Chinese queries use the same three topics across both languages. The first completed results are below.

| Run | Pool | Recall@10 | nDCG@10 |
| --- | --- | ---: | ---: |
| Acemap order | Fixed pool of 30 per query | 0.7222 | 0.7802 |
| BGE reranker-base | Same fixed pool of 30 per query | 0.8611 | 0.5857 |
| BGE-small dense | All 87 works | 0.5972 | 0.5414 |

The BGE reranker recovered more of the known positives within ten results, with a lower nDCG on this sample. Compare the dense result with the other dense models after they have searched the same full corpus. The lab's `results/` directory holds the completed reports and current preparation status.

- [BGE-small model card](https://huggingface.co/BAAI/bge-small-en-v1.5)
- [BGE-M3 model card](https://huggingface.co/BAAI/bge-m3)
- [Qwen3 Embedding 0.6B model card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)
- [BGE reranker-base model card](https://huggingface.co/BAAI/bge-reranker-base)
- [Qwen3 Reranker 0.6B model card](https://huggingface.co/Qwen/Qwen3-Reranker-0.6B)
