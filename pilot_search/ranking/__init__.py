from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from math import fsum, isfinite

from .embeddings import GraphEmbeddingIndex
from .pagerank import GraphEdge, WorkingGraph, _normalize_graph, _run_pagerank, personalized_pagerank


__all__ = (
    "GraphEdge", "WorkingGraph", "GraphEmbeddingIndex", "RankingFocus", "RankedCandidate",
    "RankedPool", "personalized_pagerank", "rank",
)


@dataclass(frozen=True)
class RankingFocus:
    """Caller-verified relevance, query graph seeds and ranked candidate IDs by text channel."""

    query_seeds: Mapping[str, float] = field(default_factory=dict)
    text_rankings: Mapping[str, Sequence[str]] = field(default_factory=dict)
    paper_nodes: Mapping[str, str] = field(default_factory=dict)
    relevant_ids: frozenset[str] = frozenset()


@dataclass(frozen=True)
class RankedCandidate:
    candidate_id: str
    rank: int
    query_ppr_score: float
    interest_ppr_score: float
    base_score: float
    interest_boost: float
    final_score: float
    channel_ranks: dict[str, int]


@dataclass(frozen=True)
class RankedPool:
    entries: tuple[RankedCandidate, ...]
    graph_version: str | None = None
    embedding_version: str | None = None

    @property
    def candidate_ids(self) -> tuple[str, ...]:
        return tuple(entry.candidate_id for entry in self.entries)


def _rank_scores(scores: Mapping[str, float]) -> dict[str, int]:
    ranks = {}
    previous_score = None
    for position, (candidate_id, score) in enumerate(
        sorted(scores.items(), key=lambda item: (-item[1], item[0])), 1
    ):
        if score != previous_score:
            rank = position
            previous_score = score
        ranks[candidate_id] = rank
    return ranks


def rank(
    pool: Sequence[str],
    focus: RankingFocus,
    graph: WorkingGraph,
    interests: Mapping[str, float] | None = None,
    *,
    embedding_index: GraphEmbeddingIndex | None = None,
    rrf_k: float = 60,
    interest_boost_limit: float = 0.2,
) -> RankedPool:
    """Fuse query-related channels and boost only eligible candidates within a fixed pool.

    Supplied channel positions are one-based and retain their original gaps. Missing graph
    nodes contribute no graph rank. Equal final scores keep the order in the candidate pool.
    """
    if not isfinite(rrf_k) or rrf_k < 0 or not 0 <= interest_boost_limit <= 1:
        raise ValueError("Invalid ranking parameters")
    if {"query_ppr", "graph_embedding"} & focus.text_rankings.keys():
        raise ValueError("query_ppr and graph_embedding are reserved ranking channels")

    candidate_ids = tuple(dict.fromkeys(pool))
    candidate_set = set(candidate_ids)
    paper_nodes = {candidate: focus.paper_nodes.get(candidate, candidate) for candidate in candidate_ids}
    adjacency = _normalize_graph(graph)
    query_ppr = _run_pagerank(adjacency, focus.query_seeds)
    interest_ppr = _run_pagerank(adjacency, interests or {})
    query_scores = {candidate: query_ppr.get(node, 0.0) for candidate, node in paper_nodes.items()}
    interest_scores = {candidate: interest_ppr.get(node, 0.0) for candidate, node in paper_nodes.items()}

    channel_ranks: dict[str, dict[str, int]] = {candidate: {} for candidate in candidate_ids}
    for channel, ordering in sorted(focus.text_rankings.items()):
        for position, candidate in enumerate(ordering, 1):
            if candidate in candidate_set:
                channel_ranks[candidate].setdefault(channel, position)
    positive_query_scores = {candidate: score for candidate, score in query_scores.items() if score > 0}
    for candidate, position in _rank_scores(positive_query_scores).items():
        channel_ranks[candidate]["query_ppr"] = position
    if embedding_index is not None:
        seed_ids = (node for node, weight in focus.query_seeds.items() if weight > 0)
        embedding_scores = embedding_index.score(seed_ids, paper_nodes.values())
        candidate_scores = {candidate: embedding_scores[node] for candidate, node in paper_nodes.items()
                            if node in embedding_scores}
        for candidate, position in _rank_scores(candidate_scores).items():
            channel_ranks[candidate]["graph_embedding"] = position

    base_scores = {
        candidate: fsum(1 / (rrf_k + position) for position in ranks.values())
        for candidate, ranks in channel_ranks.items()
    }
    eligible = {candidate for candidate in candidate_ids if base_scores[candidate] > 0
                and candidate in focus.relevant_ids}
    max_interest = max((interest_scores[candidate] for candidate in eligible), default=0.0)
    boosts = dict.fromkeys(candidate_ids, 0.0)
    if max_interest:
        for candidate in eligible:
            boosts[candidate] = (
                base_scores[candidate] * interest_boost_limit * (interest_scores[candidate] / max_interest)
            )
    final_scores = {candidate: base_scores[candidate] + boosts[candidate] for candidate in candidate_ids}
    ordered = sorted(candidate_ids, key=final_scores.__getitem__, reverse=True)
    entries = tuple(
        RankedCandidate(candidate, position, query_scores[candidate], interest_scores[candidate],
                        base_scores[candidate], boosts[candidate], final_scores[candidate], channel_ranks[candidate])
        for position, candidate in enumerate(ordered, 1)
    )
    return RankedPool(entries, graph.version, embedding_index.version if embedding_index is not None else None)
