import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256

from pilot_search.graph import WORK_ID, SemOpenAlexClient, publication_filter
from pilot_search.identity import doi_url, normalize_doi
from pilot_search.models import Paper
from pilot_search.transport import DataSourceError


RELATIONS = ("shared_author_topic", "shared_author", "shared_topic", "references", "cited_by")


@dataclass(frozen=True)
class Anchor:
    paper: Paper
    work_uri: str
    query: str
    rank: int


@dataclass(frozen=True)
class GraphPath:
    anchor_id: str
    candidate_id: str
    relation: str
    via: str | None = None
    label: str | None = None
    topic_id: str | None = None
    evidence_id: str = ""
    topic_phrase: str | None = None
    source: str = "SemOpenAlex"

    def __post_init__(self):
        if not self.evidence_id:
            key = (self.anchor_id, self.candidate_id, self.relation, self.via, self.topic_id)
            identity = json.dumps((*key, self.topic_phrase) if self.topic_phrase else key)
            object.__setattr__(self, "evidence_id", f"kg_{sha256(identity.encode()).hexdigest()[:16]}")


@dataclass(frozen=True)
class Expansion:
    papers: tuple[Paper, ...] = ()
    paths: tuple[GraphPath, ...] = ()
    notices: tuple[str, ...] = ()
    structural_papers: tuple[Paper, ...] = ()


class ResearchGraph(SemOpenAlexClient):
    def link(self, hits, limit=4):
        dois = tuple(dict.fromkeys(paper.doi for paper, _ in hits if paper.doi))
        links = self._link_dois(dois) if dois else {}
        anchors = {}
        for rank, (paper, query) in enumerate(hits, 1):
            uri = paper.id if WORK_ID.fullmatch(paper.id) else links.get(paper.doi)
            if uri:
                anchors.setdefault(uri, Anchor(paper, uri, query, rank))
        return tuple(anchors.values())[:limit]

    def expand(self, anchors, relations, *, limit_per_relation=12, date_range=(None, None)):
        if any(relation not in RELATIONS for relation in relations):
            raise ValueError("图谱关系不在支持列表中")
        papers, paths, notices = {}, [], []
        excluded = tuple(anchor.work_uri for anchor in anchors)
        if any(not WORK_ID.fullmatch(work) for work in excluded):
            raise ValueError("期望已验证的 SemOpenAlex 论文 URI")
        tasks = tuple((anchor, relation) for anchor in anchors for relation in relations)
        if not tasks:
            return Expansion()
        with ThreadPoolExecutor(max_workers=min(3, len(tasks))) as workers:
            requests = tuple(
                (relation, workers.submit(self._collect_paths, anchor, relation, excluded, limit_per_relation, date_range))
                for anchor, relation in tasks
            )
            for relation, request in requests:
                try:
                    for paper, path in request.result():
                        papers.setdefault(paper.id, paper)
                        paths.append(path)
                except DataSourceError:
                    notices.append(f"SemOpenAlex 的 {relation} 扩展暂不可用。")
        return Expansion(tuple(papers.values()), tuple(dict.fromkeys(paths)), tuple(dict.fromkeys(notices)))

    def _collect_paths(self, anchor, relation, excluded, limit, date_range):
        return tuple(self._paths(anchor, relation, excluded, limit, date_range))

    def structural_candidates(self, work_ids):
        """Fetch known Works proposed by the vector index, without inferring a path."""
        work_ids = tuple(work for work in dict.fromkeys(work_ids) if WORK_ID.fullmatch(work))[:20]
        if not work_ids:
            return ()
        values = " ".join(f"<{work}>" for work in work_ids)
        rows = self._select(f"""
            SELECT ?work ?title ?doi ?date WHERE {{
                VALUES ?work {{ {values} }}
                ?work a soa:Work ; dcterms:title ?title .
                OPTIONAL {{ ?work datacite:doi ?doi . }}
                OPTIONAL {{ ?work prism:publicationDate ?date . }}
            }}
        """, required=("work", "title"))
        by_id = {row["work"]: _paper(row) for row in rows if row["work"] in work_ids}
        return tuple(by_id[work] for work in work_ids if work in by_id)

    def _paths(self, anchor, relation, excluded, limit, date_range):
        if relation == "shared_author_topic":
            for candidate in self._neighbors(anchor.work_uri, anchor.paper, excluded, date_range=date_range)[:limit]:
                for path in candidate.evidence:
                    yield candidate.paper, GraphPath(
                        anchor.work_uri, candidate.paper.id, relation, path.author_id,
                        path.author_name, path.topic_id,
                    )
            return
        iri = f"<{anchor.work_uri}>"
        if relation == "references":
            pattern = f"{iri} <http://purl.org/spar/cito/cites> ?work ."
        elif relation == "cited_by":
            pattern = f"?work <http://purl.org/spar/cito/cites> {iri} ."
        elif relation == "shared_author":
            pattern = f"{iri} soa:hasAuthorship/soa:hasAuthor ?via . ?work soa:hasAuthorship/soa:hasAuthor ?via ."
        else:
            pattern = f"{iri} soa:hasPrimaryTopic ?via . ?work soa:hasPrimaryTopic ?via ."
        excluded_iris = ", ".join(f"<{work}>" for work in excluded)
        rows = self._select(f"""
            SELECT DISTINCT ?work ?title ?doi ?date ?abstract ?via ?authorName WHERE {{
                {{ SELECT DISTINCT ?work ?via WHERE {{
                    {pattern}
                    FILTER (?work NOT IN ({excluded_iris}))
                    {publication_filter(date_range)}
                }} ORDER BY ?work LIMIT {max(1, min(30, int(limit)))} }}
                ?work dcterms:title ?title .
                OPTIONAL {{ ?work datacite:doi ?doi . }}
                OPTIONAL {{ ?work prism:publicationDate ?date . }}
                OPTIONAL {{ ?work dcterms:abstract ?abstract . }}
                { 'OPTIONAL { ?via foaf:name ?authorName . }' if relation == "shared_author" else '' }
            }}
        """, required=("work", "title"))
        for row in rows:
            work = row["work"]
            if not WORK_ID.fullmatch(work):
                continue
            paper = _paper(row)
            if relation == "shared_author" and not row.get("via"):
                continue
            yield paper, GraphPath(anchor.work_uri, work, relation, row.get("via"), row.get("authorName"),
                                   topic_id=row.get("via") if relation == "shared_topic" else None)


def _paper(row):
    work, doi = row["work"], normalize_doi(row.get("doi"))
    return Paper(work, row["title"], doi=doi, publication_date=row.get("date"),
                 abstract=row.get("abstract"), url=doi_url(doi) if doi else work)
