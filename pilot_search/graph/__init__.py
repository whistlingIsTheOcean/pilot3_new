import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from pilot_search.identity import doi_url, normalize_doi
from pilot_search.models import Candidate, GraphResult, Paper, PathEvidence
from pilot_search.results.constraints import publication_span
from pilot_search.transport import DataSourceError, get_json


ENDPOINT = "https://semopenalex.org/sparql"
CANDIDATES_PER_ANCHOR = 30
WORK_ID = re.compile(r"https://semopenalex\.org/work/W[0-9]+")
PREFIXES = """
PREFIX soa: <https://semopenalex.org/ontology/>
PREFIX datacite: <http://purl.org/spar/datacite/>
PREFIX dcterms: <http://purl.org/dc/terms/>
PREFIX prism: <http://prismstandard.org/namespaces/basic/2.0/>
PREFIX foaf: <http://xmlns.com/foaf/0.1/>
"""


class SemOpenAlexClient:
    def __init__(self, endpoint=ENDPOINT, timeout=12):
        self.endpoint = endpoint
        self.timeout = timeout

    def enhance(self, papers: tuple[Paper, ...], anchor_limit: int) -> GraphResult:
        dois = tuple(dict.fromkeys(paper.doi for paper in papers if paper.doi))
        if not dois:
            return GraphResult((), "no_anchors")
        try:
            linked = self._link_dois(dois)
        except DataSourceError:
            return GraphResult((), "unavailable")

        unique_anchors = {}
        for paper in papers:
            if paper.doi in linked:
                unique_anchors.setdefault(linked[paper.doi], paper)
        anchors = tuple(unique_anchors.items())[:anchor_limit]
        if not anchors:
            return GraphResult((), "no_anchors")

        excluded = tuple(unique_anchors)
        candidates = []
        successful_anchors = 0
        with ThreadPoolExecutor(max_workers=len(anchors)) as pool:
            requests = [
                pool.submit(self._neighbors, work, paper, excluded)
                for work, paper in anchors
            ]
            for request in requests:
                try:
                    candidates.extend(request.result())
                    successful_anchors += 1
                except DataSourceError:
                    continue
        if not successful_anchors:
            return GraphResult((), "unavailable")
        status = "ok" if successful_anchors == len(anchors) else "partial"
        return GraphResult(tuple(candidates), status)

    def _link_dois(self, dois):
        literals = " ".join(
            json.dumps(form, ensure_ascii=False)
            for doi in dois
            for form in dict.fromkeys((doi_url(doi), f"https://doi.org/{doi}", doi))
        )
        rows = self._select(
            f"SELECT DISTINCT ?doi ?work WHERE {{ VALUES ?doi {{ {literals} }} "
            "?work a soa:Work ; datacite:doi ?doi . }",
            required=("doi", "work"),
        )
        matches = {doi: set() for doi in dois}
        for row in rows:
            doi = normalize_doi(row["doi"])
            if doi in matches and WORK_ID.fullmatch(row["work"]):
                matches[doi].add(row["work"])
        return {doi: next(iter(works)) for doi, works in matches.items() if len(works) == 1}

    def _neighbors(self, anchor_id, anchor, excluded, *, date_range=(None, None)):
        excluded_iris = ", ".join(f"<{work}>" for work in excluded)
        path = f"""
            <{anchor_id}> soa:hasAuthorship/soa:hasAuthor ?author ;
                soa:hasTopic ?topic .
            ?work soa:hasAuthorship/soa:hasAuthor ?author ;
                soa:hasTopic ?topic .
        """
        rows = self._select(
            f"""SELECT DISTINCT ?work ?title ?doi ?date ?abstract ?author ?authorName ?topic WHERE {{
                {{
                    SELECT ?work WHERE {{
                        {path}
                        FILTER (?work NOT IN ({excluded_iris}))
                        {publication_filter(date_range)}
                    }}
                    GROUP BY ?work
                    ORDER BY DESC(COUNT(DISTINCT ?topic)) DESC(COUNT(DISTINCT ?author)) ?work
                    LIMIT {CANDIDATES_PER_ANCHOR}
                }}
                {path}
                ?work dcterms:title ?title .
                OPTIONAL {{ ?work datacite:doi ?doi . }}
                OPTIONAL {{ ?work prism:publicationDate ?date . }}
                OPTIONAL {{ ?work dcterms:abstract ?abstract . }}
                OPTIONAL {{ ?author foaf:name ?authorName . }}
            }}
            ORDER BY ?work ?author ?topic ?title ?doi ?date ?authorName
            """,
            required=("work", "title", "author", "topic"),
        )

        papers = {}
        evidence = {}
        for row in rows:
            work = row["work"]
            doi = normalize_doi(row.get("doi"))
            papers.setdefault(work, Paper(
                id=work,
                title=row["title"],
                doi=doi,
                publication_date=row.get("date"),
                abstract=row.get("abstract"),
                url=doi_url(doi) if doi else work,
            ))
            author_name = row.get("authorName") or row["author"].rsplit("/", 1)[-1]
            evidence.setdefault(work, []).append(PathEvidence(
                anchor_title=anchor.title,
                anchor_graph_id=anchor_id,
                author_name=author_name,
                author_id=row["author"],
                topic_id=row["topic"],
                candidate_graph_id=work,
            ))

        candidates = []
        for work, paper in papers.items():
            paths = tuple(dict.fromkeys(evidence[work]))
            authors = tuple(dict.fromkeys(path.author_name for path in paths))
            candidates.append(Candidate(replace(paper, authors=authors), paths))
        return tuple(candidates)

    def _select(self, query, *, required):
        data = get_json(
            self.endpoint,
            {"query": PREFIXES + query},
            accept="application/sparql-results+json",
            timeout=self.timeout,
            source="SemOpenAlex",
        )
        try:
            bindings = data["results"]["bindings"]
            if not isinstance(bindings, list):
                raise TypeError("bindings")
            rows = [{key: item["value"] for key, item in row.items()} for row in bindings]
            if any(not isinstance(row.get(key), str) for row in rows for key in required):
                raise TypeError("binding value")
        except (AttributeError, KeyError, TypeError) as error:
            raise DataSourceError("SemOpenAlex 返回了无法识别的查询结果") from error
        return rows


def publication_filter(date_range):
    lower, upper = date_range
    comparisons = []
    for boundary, operator in ((lower, ">="), (upper, "<=")):
        if boundary is not None:
            span = publication_span(boundary)
            if span is None or span != (boundary, boundary):
                raise ValueError("图谱查询需要 ISO 日期边界")
            comparisons.append(f"SUBSTR(STR(?candidateDate), 1, 10) {operator} {json.dumps(boundary)}")
    if not comparisons:
        return ""
    return "?work prism:publicationDate ?candidateDate . FILTER (" + " && ".join(comparisons) + ")"
