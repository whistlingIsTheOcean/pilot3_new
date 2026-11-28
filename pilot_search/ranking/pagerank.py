from collections.abc import Mapping
from dataclasses import dataclass
from math import fsum, isfinite


@dataclass(frozen=True)
class GraphEdge:
    source: str
    target: str
    weight: float = 1.0

    def __post_init__(self):
        if not isfinite(self.weight) or self.weight <= 0:
            raise ValueError("Graph edge weights must be finite and positive")


@dataclass(frozen=True)
class WorkingGraph:
    edges: tuple[GraphEdge, ...] = ()
    nodes: tuple[str, ...] = ()
    version: str | None = None


Adjacency = dict[str, tuple[tuple[str, float], ...]]


def _normalize_graph(graph: WorkingGraph) -> Adjacency:
    outgoing: dict[str, dict[str, list[float]]] = {node: {} for node in graph.nodes}
    for edge in graph.edges:
        outgoing.setdefault(edge.source, {}).setdefault(edge.target, []).append(edge.weight)
        outgoing.setdefault(edge.target, {})

    adjacency = {}
    for source in sorted(outgoing):
        neighbors = outgoing[source]
        if not neighbors:
            adjacency[source] = ()
            continue
        scale = max(max(weights) for weights in neighbors.values())
        target_weights = tuple(
            (target, fsum(weight / scale for weight in sorted(neighbors[target])))
            for target in sorted(neighbors)
        )
        total = fsum(weight for _, weight in target_weights)
        adjacency[source] = tuple((target, weight / total) for target, weight in target_weights)
    return adjacency


def personalized_pagerank(
    graph: WorkingGraph,
    seeds: Mapping[str, float],
    *,
    damping: float = 0.85,
    tolerance: float = 1e-10,
    max_iterations: int = 200,
) -> dict[str, float]:
    """Return node probability mass, or an empty map when no seed is in the graph."""
    if not 0 <= damping < 1 or not isfinite(tolerance) or tolerance <= 0 or max_iterations < 1:
        raise ValueError("Invalid PageRank convergence parameters")
    return _run_pagerank(_normalize_graph(graph), seeds, damping, tolerance, max_iterations)


def _run_pagerank(
    adjacency: Adjacency,
    seeds: Mapping[str, float],
    damping: float = 0.85,
    tolerance: float = 1e-10,
    max_iterations: int = 200,
) -> dict[str, float]:
    if any(not isfinite(weight) or weight < 0 for weight in seeds.values()):
        raise ValueError("PageRank seed weights must be finite and nonnegative")
    positive_seeds = {node: seeds[node] for node in adjacency if seeds.get(node, 0) > 0}
    if not positive_seeds:
        return {}
    scale = max(positive_seeds.values())
    total = fsum(weight / scale for weight in positive_seeds.values())
    restart = {node: (positive_seeds.get(node, 0) / scale) / total for node in adjacency}
    scores = restart
    dangling_nodes = tuple(node for node, neighbors in adjacency.items() if not neighbors)
    for _ in range(max_iterations):
        dangling_mass = fsum(scores[node] for node in dangling_nodes)
        restart_mass = 1 - damping + damping * dangling_mass
        updated = {node: restart_mass * probability for node, probability in restart.items()}
        for source, neighbors in adjacency.items():
            walking_mass = damping * scores[source]
            if walking_mass:
                for target, probability in neighbors:
                    updated[target] += walking_mass * probability
        if fsum(abs(updated[node] - scores[node]) for node in adjacency) <= tolerance:
            return updated
        scores = updated
    return scores
