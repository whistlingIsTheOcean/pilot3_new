"""Evaluate dense recall and reranking on one frozen paper snapshot."""

import argparse
import gc
import hashlib
import json
import math
import os
import platform
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path


MANIFEST = Path(__file__).with_name("models.json")
RERANK_INSTRUCTION = "Rank papers by their relevance to the academic research question."
QWEN_PREFIX = (
    "<|im_start|>system\nEvaluate how well the document answers the query and instruction. "
    "Respond only with yes or no.<|im_end|>\n<|im_start|>user\n"
)
QWEN_SUFFIX = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"


def metric_at_k(ranking: list[str], qrels: dict, cutoff: int = 10) -> dict[str, float]:
    grades = {paper_id: details["grade"] for paper_id, details in qrels.items()}
    ideal = sorted(grades.values(), reverse=True)[:cutoff]

    def discounted_gain(values):
        return math.fsum((2**grade - 1) / math.log2(index + 2) for index, grade in enumerate(values))

    seen = set()
    gains = []
    for paper_id in ranking[:cutoff]:
        gains.append(grades.get(paper_id, 0) if paper_id not in seen else 0)
        seen.add(paper_id)
    hits = sum(grade > 0 for grade in gains)
    relevant = sum(grade > 0 for grade in grades.values())
    ideal_gain = discounted_gain(ideal)
    return {
        f"Recall@{cutoff}": hits / relevant if relevant else 0.0,
        f"Hit@{cutoff}": float(hits > 0),
        f"nDCG@{cutoff}": discounted_gain(gains) / ideal_gain if ideal_gain else 0.0,
        f"MRR@{cutoff}": next((1 / index for index, grade in enumerate(gains, 1) if grade > 0), 0.0),
    }


def summarize(queries: list[dict], rankings: list[list[tuple[str, float | None]]]) -> dict:
    rows = []
    for query, ranking in zip(queries, rankings, strict=True):
        rows.append({
            "query_id": query["query_id"],
            "metrics": metric_at_k([paper_id for paper_id, _ in ranking], query["qrels"]),
            "ranking": [{"paper_id": paper_id, "score": score} for paper_id, score in ranking],
        })
    groups = {
        "all": rows,
        "en": [row for row in rows if row["query_id"].endswith("-en")],
        "zh": [row for row in rows if row["query_id"].endswith("-zh")],
    }
    macro = {
        group: {metric: statistics.mean(row["metrics"][metric] for row in members)
                for metric in members[0]["metrics"]}
        for group, members in groups.items() if members
    }
    return {"macro": macro, "queries": rows}


def document_text(paper: dict) -> str:
    return "\n\n".join(value for value in (paper["title"], paper["abstract"]) if value)


def rank_scores(paper_ids: list[str], scores: list[float]) -> list[tuple[str, float]]:
    if any(not math.isfinite(score) for score in scores):
        raise ValueError("The model returned a non-finite score")
    return sorted(zip(paper_ids, scores, strict=True), key=lambda item: (-item[1], item[0]))


def checkpoint_status(checkpoints: Path, label: str, spec: dict) -> dict:
    path = checkpoints / label / spec["weight"]
    partial = path.with_suffix(path.suffix + ".partial")

    def file_size(file):
        try:
            return file.stat().st_size
        except FileNotFoundError:
            return 0

    installed_bytes = file_size(path)
    downloaded_bytes = max(installed_bytes, file_size(partial))
    return {
        "status": "pending_evaluation" if installed_bytes == spec["weight_bytes"] else "pending_checkpoint",
        "role": spec["role"], "checkpoint": spec, "downloaded_checkpoint_bytes": downloaded_bytes,
    }


def load_model(label, spec, args, torch, transformers):
    path = args.checkpoints / label
    checkpoint = path / spec["weight"]
    if not checkpoint.is_file() or checkpoint.stat().st_size != spec["weight_bytes"]:
        raise FileNotFoundError(f"Missing pinned checkpoint {checkpoint}")
    with checkpoint.open("rb") as data:
        if hashlib.file_digest(data, "sha256").hexdigest() != spec["weight_sha256"]:
            raise ValueError(f"Checkpoint SHA-256 does not match manifest: {label}")
    use_last_token = spec.get("pooling") == "last_token" or spec.get("classifier") == "yes_no_next_token"
    tokenizer = transformers.AutoTokenizer.from_pretrained(
        path, padding_side="left" if use_last_token else "right", local_files_only=True,
    )
    if spec["role"] == "embedding":
        loader = transformers.AutoModel
    elif spec["classifier"] == "yes_no_next_token":
        loader = transformers.AutoModelForCausalLM
    else:
        loader = transformers.AutoModelForSequenceClassification
    model = loader.from_pretrained(
        path, dtype=getattr(torch, args.dtype), local_files_only=True,
        use_safetensors=spec["weight"].endswith(".safetensors"),
    ).eval().to(args.device)
    return tokenizer, model


def dense_rankings(tokenizer, model, spec, documents, queries, args, torch):
    def embed(texts):
        embeddings = []
        for start in range(0, len(texts), args.batch_size):
            encoded = tokenizer(
                texts[start:start + args.batch_size], padding=True, truncation=True,
                max_length=args.embedding_length, return_tensors="pt",
            ).to(args.device)
            hidden = model(**encoded).last_hidden_state
            pooled = hidden[:, -1] if spec["pooling"] == "last_token" else hidden[:, 0]
            embeddings.append(torch.nn.functional.normalize(pooled.float(), dim=1))
        return torch.cat(embeddings)

    ids = list(documents)
    vectors = embed(list(documents.values()))
    query_vectors = embed([spec["query_prompt"] + query["text"] for query in queries])
    scores = (query_vectors @ vectors.T).tolist()
    return [rank_scores(ids, query_scores) for query_scores in scores]


def rerank(tokenizer, model, spec, documents, queries, args, torch):
    qwen = spec["classifier"] == "yes_no_next_token"
    if qwen:
        prefix = tokenizer.encode(QWEN_PREFIX, add_special_tokens=False)
        suffix = tokenizer.encode(QWEN_SUFFIX, add_special_tokens=False)
        no_token, yes_token = tokenizer.convert_tokens_to_ids(["no", "yes"])
        if (None in (no_token, yes_token) or no_token == yes_token
                or tokenizer.unk_token_id in (no_token, yes_token)):
            raise ValueError("Qwen tokenizer cannot encode yes and no as distinct known tokens")
        budget = args.reranker_length - len(prefix) - len(suffix)
        if budget < 32:
            raise ValueError("Reranker token budget leaves too little room for the query and document")
    result = []
    for query in queries:
        ids = query["candidate_ids"]
        scores = []
        for start in range(0, len(ids), args.batch_size):
            texts = [documents[paper_id] for paper_id in ids[start:start + args.batch_size]]
            if qwen:
                pairs = [f"<Instruct>: {RERANK_INSTRUCTION}\n<Query>: {query['text']}\n<Document>: {text}"
                         for text in texts]
                encoded = tokenizer(pairs, truncation=True, max_length=budget, add_special_tokens=False)
                tokens = [prefix + row + suffix for row in encoded["input_ids"]]
                inputs = tokenizer.pad({"input_ids": tokens}, padding=True, return_tensors="pt").to(args.device)
                logits = model(**inputs, logits_to_keep=1, use_cache=False).logits[:, -1].float()
                scores.extend((logits[:, yes_token] - logits[:, no_token]).sigmoid().tolist())
            else:
                inputs = tokenizer(
                    [query["text"]] * len(texts), texts, padding=True, truncation="longest_first",
                    max_length=args.reranker_length, return_tensors="pt",
                ).to(args.device)
                logits = model(**inputs).logits
                if logits.ndim != 2 or logits.shape[1] != 1:
                    raise ValueError("Expected one BGE relevance logit for each query/document pair")
                scores.extend(logits[:, 0].float().tolist())
        result.append(rank_scores(ids, scores))
    return result


def write_results(output, report):
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(output)


def main() -> int:
    manifest_bytes = MANIFEST.read_bytes()
    specs = json.loads(manifest_bytes)["models"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--checkpoints", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--models", nargs="*", choices=tuple(specs), default=list(specs))
    parser.add_argument("--prepare-only", action="store_true", help="write checkpoint progress without loading models")
    parser.add_argument("--device", choices=("cuda", "cpu"), default="cuda")
    parser.add_argument("--dtype", choices=("float32", "float16", "bfloat16"), default="bfloat16")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--embedding-length", type=int, default=128)
    parser.add_argument("--reranker-length", type=int, default=256)
    args = parser.parse_args()
    if min(args.batch_size, args.embedding_length, args.reranker_length) < 1:
        parser.error("batch size and length limits must be positive")
    if args.models and not args.prepare_only and args.device == "cuda" and "," in os.environ.get("CUDA_VISIBLE_DEVICES", ""):
        parser.error("expose exactly one GPU for this benchmark")

    snapshot_bytes = args.snapshot.read_bytes()
    snapshot = json.loads(snapshot_bytes)
    queries = snapshot["queries"]
    documents = {paper["paper_id"]: document_text(paper) for paper in snapshot["papers"]}
    baseline = [[(paper_id, None) for paper_id in query["candidate_ids"]] for query in queries]
    model_statuses = {label: checkpoint_status(args.checkpoints, label, specs[label]) for label in args.models}
    report = {
        "scope": snapshot["scope"],
        "created_at": datetime.now(UTC).isoformat(),
        "snapshot_sha256": hashlib.sha256(snapshot_bytes).hexdigest(),
        "model_manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "paper_count": len(documents), "query_count": len(queries),
        "paper_text": "one passage per paper using title followed by available abstract",
        "paper_abstract_count": sum(bool(paper["abstract"]) for paper in snapshot["papers"]),
        "candidate_policy": snapshot["candidate_policy"],
        "unjudged_policy": snapshot["unjudged_policy"],
        "environment": {
            "python": platform.python_version(), "device": args.device,
            "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
            "dtype": args.dtype, "embedding_length": args.embedding_length,
            "reranker_length": args.reranker_length, "batch_size": args.batch_size,
            "reranking_instruction": RERANK_INSTRUCTION,
        },
        "models": {
            "frozen_acemap_order": {"status": "ok", "role": "reranking_baseline", **summarize(queries, baseline)},
            **model_statuses,
        },
    }
    write_results(args.output, report)
    if args.prepare_only or not args.models:
        return 0

    os.environ.setdefault("HF_HOME", str((args.checkpoints / ".runtime").resolve()))
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    import torch
    import transformers

    if args.device == "cuda" and torch.cuda.device_count() != 1:
        parser.error("exactly one CUDA device must be visible")
    gpu = args.device == "cuda"
    report["environment"].update({
        "torch": torch.__version__, "transformers": transformers.__version__, "cuda": torch.version.cuda,
        "gpu": torch.cuda.get_device_name(0) if gpu else None,
    })
    failures = []
    for label in args.models:
        spec = specs[label]
        result = checkpoint_status(args.checkpoints, label, spec)
        if result["status"] == "pending_checkpoint":
            report["models"][label] = result
            failures.append(label)
            print(f"{label}: checkpoint pending", flush=True)
            write_results(args.output, report)
            continue
        result["status"] = "running"
        report["models"][label] = result
        write_results(args.output, report)
        print(f"Running {label}", flush=True)
        model = tokenizer = None
        try:
            if gpu:
                torch.cuda.reset_peak_memory_stats()
            started = time.perf_counter()
            tokenizer, model = load_model(label, spec, args, torch, transformers)
            if gpu:
                torch.cuda.synchronize()
            loaded = time.perf_counter()
            with torch.inference_mode():
                if spec["role"] == "embedding":
                    rankings = dense_rankings(tokenizer, model, spec, documents, queries, args, torch)
                else:
                    rankings = rerank(tokenizer, model, spec, documents, queries, args, torch)
            if gpu:
                torch.cuda.synchronize()
            result.update({
                "status": "ok", "load_seconds_including_hash": round(loaded - started, 3),
                "score_seconds": round(time.perf_counter() - loaded, 3),
                "peak_gpu_bytes": torch.cuda.max_memory_allocated() if gpu else None,
                **summarize(queries, rankings),
            })
            print(f"{label}: {result['macro']['all']}", flush=True)
        except (OSError, ValueError, RuntimeError, ImportError) as error:
            result.update(status="error", error=f"{type(error).__name__}: {error}")
            failures.append(label)
            print(f"{label}: {result['error']}", flush=True)
        finally:
            del model, tokenizer
            gc.collect()
            if gpu:
                torch.cuda.empty_cache()
        report["models"][label] = result
        write_results(args.output, report)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
