from pilot_search.acemap import AcemapClient
from pilot_search.graph import SemOpenAlexClient
from pilot_search.models import SearchResult
from pilot_search.query import normalize_query
from pilot_search.results import rank_candidates


ACEMAP_LIMIT = 10
ANCHOR_LIMIT = 4
MULTI_HOP_LIMIT = 8


def search(
    text: str,
    *,
    acemap: AcemapClient | None = None,
    graph: SemOpenAlexClient | None = None,
) -> SearchResult:
    query = normalize_query(text)
    acemap = acemap if acemap is not None else AcemapClient()
    graph = graph if graph is not None else SemOpenAlexClient()
    baseline = acemap.search(query, ACEMAP_LIMIT)
    enhancement = graph.enhance(baseline, ANCHOR_LIMIT)
    return SearchResult(
        query=query,
        acemap_results=baseline,
        multi_hop_results=rank_candidates(
            query, baseline, enhancement.candidates, MULTI_HOP_LIMIT,
        ),
        enhancement_status=enhancement.status,
    )
