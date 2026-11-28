"""Freeze an Acemap corpus and positive-only labels for retrieval smoke tests."""

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ENDPOINT = "https://acemap.info/api/v1/work/search"
COLLECTION_TERMS = {
    "forecast": (
        "time series forecasting transformer", "A Time Series is Worth 64 Words Long-term Forecasting",
    ),
    "segmentation": (
        "semantic segmentation", "SegFormer Simple and Efficient Design for Semantic Segmentation",
    ),
    "robotics": (
        "vision language action robotics", "OpenVLA An Open-Source Vision-Language-Action Model",
    ),
    "background": ("world models", "language model alignment", "graph neural networks"),
}
TOPICS = {
    "forecast": {
        "queries": (
            ("forecast-en", "Transformer architectures for multivariate time series forecasting"),
            ("forecast-zh", "用 Transformer 根据传感器的历史观测预测未来多变量时序"),
        ),
        "positives": {
            "10.1609/aaai.v35i12.17325": (2, "Informer applies a Transformer to long-sequence forecasting."),
            "10.48550/arxiv.2211.14730": (2, "PatchTST applies a patch-based Transformer to forecasting."),
            "10.48550/arxiv.1907.00235": (2, "The paper adapts Transformer attention for time-series forecasting."),
        },
    },
    "segmentation": {
        "queries": (
            ("segmentation-en", "Which neural architectures can assign a class to each pixel of a photograph?"),
            ("segmentation-zh", "有哪些神经网络可以给照片的每个像素分配一个语义类别？"),
        ),
        "positives": {
            "10.1109/cvpr.2015.7298965": (2, "FCN predicts semantic classes at pixel level."),
            "10.1109/tpami.2016.2572683": (2, "The journal extension presents pixel-level semantic segmentation."),
            "10.1109/iccv48922.2021.00717": (2, "Segmenter is a Transformer for semantic image segmentation."),
            "10.48550/arxiv.2105.15203": (2, "SegFormer is a Transformer for semantic image segmentation."),
        },
    },
    "robotics": {
        "queries": (
            ("robotics-en", "Vision-language-action models that predict control actions for a robot"),
            ("robotics-zh", "寻找根据视觉和语言指令预测机器人控制动作的 VLA 模型"),
        ),
        "positives": {
            "10.48550/arxiv.2307.15818": (2, "RT-2 uses vision and language to produce robot control actions."),
            "10.48550/arxiv.2406.09246": (2, "OpenVLA predicts robot actions from scene and language inputs."),
        },
    },
}


def collect(term: str, limit: int) -> tuple[dict, list[dict]]:
    params = urlencode({"keyword": term, "page": 1, "size": limit, "order": "desc"})
    url = f"{ENDPOINT}?{params}"
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "AI3602-PilotProject/1.0"})
    with urlopen(request, timeout=15) as response:
        raw = response.read()
    results = json.loads(raw)["results"]
    if not isinstance(results, list):
        raise ValueError("Acemap returned an invalid result list")
    provenance = {
        "url": url, "captured_at": datetime.now(UTC).isoformat(),
        "response_sha256": hashlib.sha256(raw).hexdigest(), "returned": len(results),
    }
    return provenance, results


def build_snapshot(limit: int, candidate_limit: int) -> dict:
    papers, batches = {}, {}
    source_queries = [(topic, term) for topic, terms in COLLECTION_TERMS.items() for term in terms]
    with ThreadPoolExecutor(max_workers=3) as workers:
        futures = [(topic, term, workers.submit(collect, term, limit)) for topic, term in source_queries]
        for topic, term, future in futures:
            provenance, rows = future.result()
            source_ids = []
            for rank, row in enumerate(rows, 1):
                title = row.get("title") or row.get("display_name")
                if not isinstance(title, str) or not title.strip() or not row.get("id"):
                    continue
                doi = row.get("doi") or ""
                doi = doi.strip().lower().removeprefix("https://doi.org/").removeprefix("doi:").strip()
                paper_id = f"doi:{doi}" if doi else f"acemap:{row['id']}"
                abstract = row.get("abstract")
                record = papers.setdefault(paper_id, {
                    "paper_id": paper_id, "title": title.strip(), "doi": doi or None,
                    "publication_date": row.get("publication_date"),
                    "abstract": None, "sources": [],
                })
                if not record["abstract"] and isinstance(abstract, str) and abstract.strip():
                    record["abstract"] = abstract.strip()
                record["sources"].append({"keyword": term, "rank": rank, "acemap_id": str(row["id"])})
                source_ids.append(paper_id)
            batches[term] = {"topic": topic, "paper_ids": list(dict.fromkeys(source_ids)), **provenance}

    queries = []
    for topic, design in TOPICS.items():
        positives = {
            f"doi:{doi}": {"grade": grade, "reason": reason, "source_url": f"https://doi.org/{doi}"}
            for doi, (grade, reason) in design["positives"].items() if f"doi:{doi}" in papers
        }
        if not positives:
            raise ValueError(f"No judged DOI for {topic} was present in the Acemap snapshot")
        # Freeze the source order once and include domain negatives and off-topic records.
        domain_order = (paper for batch in batches.values() if batch["topic"] == topic
                        for paper in batch["paper_ids"])
        candidate_ids = list(dict.fromkeys((*domain_order, *papers)))[:candidate_limit]
        for query_id, text in design["queries"]:
            queries.append({
                "query_id": query_id, "text": text, "topic": topic,
                "qrels": positives, "candidate_ids": candidate_ids,
            })
    return {
        "format_version": 1, "scope": "smoke_positive_labels_only",
        "source": "Acemap online keyword search", "batches": batches,
        "papers": list(papers.values()), "queries": queries,
        "candidate_policy": "topic-specific Acemap result unions followed by globally collected papers",
        "unjudged_policy": "unjudged records score zero for this smoke test",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--per-term", type=int, default=12)
    parser.add_argument("--candidate-limit", type=int, default=30)
    args = parser.parse_args()
    if args.per_term < 1 or args.candidate_limit < 1:
        parser.error("limits must be positive")
    snapshot = build_snapshot(args.per_term, args.candidate_limit)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    coverage = [(row["query_id"], len(set(row["qrels"]) & set(row["candidate_ids"]))) for row in snapshot["queries"]]
    print(f"Acemap records={len(snapshot['papers'])}, candidates with positive qrels={coverage}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
