from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Paper:
    id: str
    title: str
    doi: str | None = None
    publication_date: str | None = None
    authors: tuple[str, ...] = ()
    url: str | None = None


@dataclass(frozen=True)
class PathEvidence:
    anchor_title: str
    anchor_graph_id: str
    author_name: str
    author_id: str
    topic_id: str
    candidate_graph_id: str


@dataclass(frozen=True)
class Candidate:
    paper: Paper
    evidence: tuple[PathEvidence, ...]


EnhancementStatus = Literal["ok", "no_anchors", "partial", "unavailable"]


@dataclass(frozen=True)
class GraphResult:
    candidates: tuple[Candidate, ...]
    status: EnhancementStatus


@dataclass(frozen=True)
class SearchResult:
    query: str
    acemap_results: tuple[Paper, ...]
    multi_hop_results: tuple[Candidate, ...]
    enhancement_status: EnhancementStatus
