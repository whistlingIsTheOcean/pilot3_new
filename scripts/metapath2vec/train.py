"""Train PyG MetaPath2Vec on a checksummed SemOpenAlex pilot snapshot."""

import argparse
import hashlib
import json
import random
import time
from collections import Counter, defaultdict
from pathlib import Path

if __package__:
    from .collect import write_json
else:
    from collect import write_json


PATHS = {"topic": "has_topic", "author": "has_author"}


def read_graph(snapshot):
    manifest = json.loads((snapshot / "manifest.json").read_bytes())
    data = (snapshot / "graph.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != manifest["files"]["graph.json"]:
        raise ValueError("Graph hash does not match the collection manifest")
    return manifest, json.loads(data)


def prepare_graph(graph, via, minimum_degree):
    original_edges = graph["edges"][PATHS[via]]
    degrees = Counter(context for _, context in original_edges)
    edges = [(work, context) for work, context in original_edges if degrees[context] >= minimum_degree]
    if not edges:
        raise ValueError(f"No work–{via} edges have the requested context degree")
    paper_ids = sorted({work for work, _ in edges})
    context_ids = sorted({context for _, context in edges})
    nodes = {
        "work": [graph["nodes"]["work"][work] for work in paper_ids],
        via: [graph["nodes"][via][context] for context in context_ids],
    }
    work_index = {original: compact for compact, original in enumerate(paper_ids)}
    context_index = {original: compact for compact, original in enumerate(context_ids)}
    return nodes, [(work_index[work], context_index[context]) for work, context in edges]


def evaluate_citations(graph, work_vectors, seed, negatives_per_citation=10):
    """Compare positives with uniform, unobserved pairs carrying the same source work."""
    work_uris = graph["nodes"]["work"]
    covered = sorted(idx for idx, uri in enumerate(work_uris) if uri in work_vectors)
    covered_set = set(covered)
    citations = graph["edges"]["cites"]
    linked = defaultdict(set)
    for source, target in citations:
        linked[source].add(target)
        linked[target].add(source)
    topics = defaultdict(set)
    for work, topic in graph["edges"]["has_topic"]:
        topics[work].add(topic)
    rng = random.Random(seed)
    pairs = evaluated = 0
    embedding_wins = overlap_wins = 0.0

    def similarities(source, target):
        embedding = sum(a * b for a, b in zip(work_vectors[work_uris[source]], work_vectors[work_uris[target]]))
        union = topics[source] | topics[target]
        overlap = len(topics[source] & topics[target]) / len(union) if union else 0.0
        return embedding, overlap

    def win(positive, negative):
        return 1.0 if positive > negative else 0.5 if positive == negative else 0.0

    for source, target in citations:
        if source == target or source not in covered_set or target not in covered_set:
            continue
        pool = [work for work in covered if work != source and work not in linked[source]]
        negatives = rng.sample(pool, min(len(pool), negatives_per_citation))
        if not negatives:
            continue
        evaluated += 1
        positive_embedding, positive_overlap = similarities(source, target)
        for negative in negatives:
            negative_embedding, negative_overlap = similarities(source, negative)
            embedding_wins += win(positive_embedding, negative_embedding)
            overlap_wins += win(positive_overlap, negative_overlap)
            pairs += 1
    return {
        "citations_in_snapshot": len(citations),
        "evaluated_citations": evaluated,
        "positive_negative_comparisons": pairs,
        "embedding_pairwise_accuracy": embedding_wins / pairs if pairs else None,
        "topic_jaccard_pairwise_accuracy": overlap_wins / pairs if pairs else None,
        "negative_sampler": "uniform covered works excluding self and observed citations in either direction",
        "seed": seed,
    }


def train(args):
    import torch
    import torch_geometric
    from torch_geometric.nn import MetaPath2Vec

    torch.set_num_threads(2)
    torch.manual_seed(args.seed)
    if args.device == "cuda":
        if torch.cuda.device_count() != 1 or "A100" not in torch.cuda.get_device_name(0):
            raise ValueError("Expose exactly one confirmed idle A100 using CUDA_VISIBLE_DEVICES")
        torch.cuda.reset_peak_memory_stats()
    device_name = torch.cuda.get_device_name(0) if args.device == "cuda" else "CPU"

    manifest, graph = read_graph(args.snapshot)
    start = time.perf_counter()
    nodes, edges = prepare_graph(graph, args.via, args.minimum_degree)
    edge_index = torch.tensor(edges, dtype=torch.long).t().contiguous()
    edge_type = ("work", PATHS[args.via], args.via)
    reverse_type = (args.via, f"reverse_{PATHS[args.via]}", "work")
    metapath = [edge_type, reverse_type]
    model = MetaPath2Vec(
        {edge_type: edge_index, reverse_type: edge_index.flip(0)},
        embedding_dim=args.dimension, metapath=metapath, walk_length=args.walk_length,
        context_size=args.context_size, walks_per_node=args.walks_per_node,
        num_negative_samples=args.negative_samples,
        num_nodes_dict={kind: len(uris) for kind, uris in nodes.items()}, sparse=True,
    ).to(args.device)
    loader = model.loader(batch_size=args.batch_size, shuffle=True, num_workers=0)
    optimizer = torch.optim.SparseAdam(model.parameters(), lr=args.learning_rate)
    graph_prep_seconds = time.perf_counter() - start
    config = {
        key: getattr(args, key) for key in (
            "via", "minimum_degree", "dimension", "walk_length", "context_size", "walks_per_node",
            "negative_samples", "batch_size", "learning_rate", "seed", "device",
        )
    }
    config.update({
        "snapshot_id": manifest["snapshot_id"], "graph_sha256": manifest["files"]["graph.json"],
        "metapath": metapath, "torch_version": str(torch.__version__), "pyg_version": torch_geometric.__version__,
        "cuda_version": torch.version.cuda, "device_name": device_name,
    })
    args.out.mkdir(parents=True, exist_ok=True)
    checkpoint = args.out / "checkpoint.pt"
    if args.resume:
        state = torch.load(checkpoint, map_location="cpu", weights_only=True)
        if config != state["config"]:
            raise ValueError("Checkpoint belongs to a different training configuration")
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        torch.random.set_rng_state(state["rng_state"])
        history = state["history"]
    else:
        if checkpoint.exists():
            raise ValueError("Run already exists. Supply --resume or use a new output directory")
        history = []

    write_json(args.out / "config.json", config)
    print(f"{device_name} · {len(nodes['work'])} works · {len(nodes[args.via])} {args.via} nodes · {len(edges)} edges", flush=True)
    for epoch in range(len(history) + 1, args.epochs + 1):
        start = time.perf_counter()
        accumulated_loss = sampling_seconds = 0.0
        windows = 0
        sample_start = start
        for positive, negative in loader:
            sampling_seconds += time.perf_counter() - sample_start
            optimizer.zero_grad(set_to_none=True)
            loss = model.loss(positive.to(args.device), negative.to(args.device))
            loss.backward()
            optimizer.step()
            # Synchronize through item() to separate GPU work from the next CPU sample.
            accumulated_loss += loss.item() * len(positive)
            windows += len(positive)
            sample_start = time.perf_counter()
        elapsed = time.perf_counter() - start
        metrics = {
            "epoch": epoch, "loss": accumulated_loss / windows, "seconds": elapsed,
            "cpu_sampling_seconds": sampling_seconds, "positive_windows": windows,
            "positive_windows_per_second": windows / elapsed,
        }
        history.append(metrics)
        write_start = time.perf_counter()
        pending = checkpoint.with_suffix(".tmp")
        torch.save({
            "model": model.state_dict(), "optimizer": optimizer.state_dict(), "config": config,
            "history": history, "rng_state": torch.random.get_rng_state(),
        }, pending)
        pending.replace(checkpoint)
        print(json.dumps({**metrics, "checkpoint_seconds": time.perf_counter() - write_start}), flush=True)

    with torch.no_grad():
        learned = {kind: model(kind).cpu() for kind in nodes}
        vectors = {uri: row for kind, uris in nodes.items() for uri, row in zip(uris, learned[kind].tolist())}
        normalized = torch.nn.functional.normalize(learned["work"]).tolist()
    config_bytes = (args.out / "config.json").read_bytes()
    version = f"{manifest['snapshot_id']}-mp2v-{args.via}-{hashlib.sha256(config_bytes).hexdigest()[:12]}-e{len(history)}"
    export = {
        "version": version, "dimension": args.dimension, "method": "PyG MetaPath2Vec",
        "metapath": metapath, "snapshot_id": manifest["snapshot_id"],
        "node_types": {uri: kind for kind, uris in nodes.items() for uri in uris}, "vectors": vectors,
    }
    export_path = args.out / "embeddings.json"
    export_sha256 = write_json(export_path, export)
    evaluation = evaluate_citations(graph, dict(zip(nodes["work"], normalized)), args.seed)
    results = {
        "version": version, "nodes": {kind: len(uris) for kind, uris in nodes.items()}, "edges": len(edges),
        "graph_prep_seconds": graph_prep_seconds, "epochs": history, "citation_probe": evaluation,
        "peak_cuda_reserved_bytes": torch.cuda.max_memory_reserved() if args.device == "cuda" else None,
        "artifact_sha256": export_sha256, "artifact_bytes": export_path.stat().st_size,
    }
    write_json(args.out / "results.json", results)
    print(json.dumps({key: value for key, value in results.items() if key != "epochs"}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--via", choices=PATHS, default="topic")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--dimension", type=int, default=64)
    parser.add_argument("--walk-length", type=int, default=8)
    parser.add_argument("--context-size", type=int, default=4)
    parser.add_argument("--walks-per-node", type=int, default=10)
    parser.add_argument("--negative-samples", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--minimum-degree", type=int, default=2)
    parser.add_argument("--learning-rate", type=float, default=0.01)
    parser.add_argument("--seed", type=int, default=29)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.epochs < 1 or not 2 <= args.context_size <= args.walk_length + 1 or min(
        args.dimension, args.walks_per_node, args.negative_samples, args.batch_size, args.minimum_degree
    ) < 1 or not 0 < args.learning_rate <= 1:
        parser.error("Invalid training configuration")
    train(args)


if __name__ == "__main__":
    main()
