from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class Paper:
    id: str
    title: str
    doi: str | None = None
    publication_date: str | None = None
    authors: tuple[str, ...] = ()
    url: str | None = None
    author_ids: tuple[str, ...] = ()
    authorship_complete: bool = False
    abstract: str | None = None
    topic_ids: tuple[str, ...] = ()
    publication_kind: str | None = None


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
class AuthorMention:
    role: Literal["include", "exclude"]
    name: str


@dataclass(frozen=True)
class QueryIntent:
    raw: str
    kind: Literal["paper_search", "author_works", "method_discovery"]
    topic: str
    date_from: str | None = None
    date_to: str | None = None
    authors: tuple[AuthorMention, ...] = ()
    sort: Literal["relevance", "latest"] = "relevance"
    task: str | None = None
    method_hint: str | None = None


@dataclass(frozen=True)
class Analysis:
    intent: QueryIntent
    slots: str
    router: str
    elapsed_ms: float = 0
    entities: tuple[tuple[str, str], ...] = ()
    notices: tuple[str, ...] = ()
    bart_intent: str | None = None
    bart_scores: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class AuthorOption:
    id: str
    name: str
    work_title: str | None = None
    work_url: str | None = None


@dataclass(frozen=True)
class AuthorSelection:
    index: int
    mention: AuthorMention
    options: tuple[AuthorOption, ...]


@dataclass(frozen=True)
class MethodPath:
    task: str
    task_id: str
    method: str
    method_id: str
    relation: str
    statement_id: str
    paper_url: str


@dataclass(frozen=True)
class SearchPlan:
    queries: tuple[str, ...]
    date_from: str | None
    date_to: str | None
    include_ids: tuple[str, ...]
    exclude_ids: tuple[str, ...]
    sort: Literal["relevance", "latest"]
    author_selections: tuple[AuthorSelection, ...] = ()
    method_paths: tuple[MethodPath, ...] = ()
    notices: tuple[str, ...] = ()
    topic_scope: str | None = None
    required_method: str | None = None
    subject_term: str | None = None


@dataclass(frozen=True)
class SearchResult:
    query: str
    acemap_results: tuple[Paper, ...]
    multi_hop_results: tuple[Candidate, ...]
    enhancement_status: EnhancementStatus
    analysis: Analysis
    plan: SearchPlan
    notices: tuple[str, ...] = ()
