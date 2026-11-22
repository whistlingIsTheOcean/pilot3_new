from itertools import zip_longest

from pilot_search.acemap import AcemapClient
from pilot_search.graph import SemOpenAlexClient
from pilot_search.models import SearchResult
from pilot_search.planning import create_plan
from pilot_search.query import DEFAULT_ROUTER, DEFAULT_SLOTS, analyze
from pilot_search.results import rank_candidates
from pilot_search.results.constraints import author_status, date_status, publication_order


ACEMAP_LIMIT = 10
ANCHOR_LIMIT = 4
MULTI_HOP_LIMIT = 8
MAX_ACEMAP_PAGES = 4


def search(
    text: str,
    *,
    acemap: AcemapClient | None = None,
    graph: SemOpenAlexClient | None = None,
    slots: str = DEFAULT_SLOTS,
    router: str = DEFAULT_ROUTER,
    author_choices: dict[str, str] | None = None,
    semantic: bool = True,
) -> SearchResult:
    analysis = analyze(text, slots=slots, router=router)
    acemap = acemap if acemap is not None else AcemapClient()
    graph = graph if graph is not None else SemOpenAlexClient()
    plan = create_plan(analysis.intent, acemap, author_choices or {}, semantic=semantic)
    query = analysis.intent.raw
    if plan.author_selections:
        return SearchResult(query, (), (), "no_anchors", analysis, plan, analysis.notices + plan.notices)

    baseline, notices = _fetch_baseline(acemap, plan)
    enhancement = graph.enhance(baseline, ANCHOR_LIMIT)
    related = []
    unknown_graph_dates = set()
    for candidate in enhancement.candidates:
        status = date_status(candidate.paper, plan)
        if status:
            related.append(candidate)
        elif status is None:
            unknown_graph_dates.add(candidate.paper.id)
    if unknown_graph_dates:
        notices.append(f"多跳结果中有 {len(unknown_graph_dates)} 篇候选的发表日期无法核验，已省略。")
    return SearchResult(
        query=query,
        acemap_results=baseline,
        multi_hop_results=rank_candidates(
            analysis.intent.task or plan.queries[0] or query,
            baseline, tuple(related), MULTI_HOP_LIMIT, latest=plan.sort == "latest",
        ),
        enhancement_status=enhancement.status,
        analysis=analysis,
        plan=plan,
        notices=analysis.notices + plan.notices + tuple(notices),
    )


def _fetch_baseline(acemap, plan):
    filters = {}
    if plan.date_from or plan.date_to:
        filters["years"] = (
            int(plan.date_from[:4]) if plan.date_from else 1,
            int(plan.date_to[:4]) if plan.date_to else 9999,
        )
    if plan.include_ids:
        filters["author_ids"] = plan.include_ids
    if plan.sort == "latest":
        filters["latest"] = True
    if len(plan.queries) == 1 and not (filters or plan.exclude_ids):
        return acemap.search(plan.queries[0], ACEMAP_LIMIT), []

    notices = []
    unknown_dates, unknown_authors = set(), set()
    seen = set()
    matches = []
    active = plan.queries
    for page in range(1, MAX_ACEMAP_PAGES + 1):
        pages = [acemap.search(query, ACEMAP_LIMIT, page=page, **filters) for query in active]
        active = tuple(query for query, papers in zip(active, pages) if len(papers) == ACEMAP_LIMIT)
        added = False
        for batch in zip_longest(*pages):
            for paper in batch:
                if paper is None or paper.id in seen:
                    continue
                added = True
                seen.add(paper.id)
                date_ok, authors_ok = date_status(paper, plan), author_status(paper, plan)
                if False in (date_ok, authors_ok):
                    continue
                if date_ok is None:
                    unknown_dates.add(paper.id)
                if authors_ok is None:
                    unknown_authors.add(paper.id)
                if date_ok and authors_ok:
                    matches.append(paper)
        if len(matches) >= ACEMAP_LIMIT or not active or not added:
            break
    else:
        notices.append(f"Acemap 已检索每个检索词的前 {MAX_ACEMAP_PAGES} 页。")
    if unknown_dates:
        notices.append(f"Acemap 主结果中有 {len(unknown_dates)} 篇候选的发表日期无法核验，已省略。")
    if unknown_authors:
        notices.append(f"Acemap 主结果中有 {len(unknown_authors)} 篇候选的作者条件无法核验，已省略。")
    if plan.sort == "latest":
        matches.sort(key=publication_order, reverse=True)
    return tuple(matches[:ACEMAP_LIMIT]), notices
