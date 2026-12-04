from dataclasses import dataclass, replace
from datetime import date

from pilot_search.identity import normalize_doi
from pilot_search.models import Paper
from pilot_search.query.experiments import ModelUnavailable
from pilot_search.query.research import paper_matches_method, paper_matches_subject, paper_matches_topic
from pilot_search.results.constraints import author_status, date_status
from pilot_search.transport import DataSourceError


@dataclass(frozen=True)
class CandidatePool:
    papers: tuple[Paper, ...]
    channels: dict[str, tuple[str, ...]]
    paths: tuple = ()
    notices: tuple[str, ...] = ()


def matches_search_scope(paper, plan):
    return (paper_matches_topic(paper, plan.topic_scope) and paper_matches_method(paper, plan.required_method)
            and paper_matches_subject(paper, plan.subject_term))


def acemap_filters(plan):
    filters = {}
    if plan.date_from or plan.date_to:
        filters["years"] = (
            int(plan.date_from[:4]) if plan.date_from else 1,
            int(plan.date_to[:4]) if plan.date_to else max(date.today().year + 1, int(plan.date_from[:4])),
        )
    if plan.include_ids:
        filters["author_ids"] = plan.include_ids
    if plan.sort == "latest":
        filters["latest"] = True
    return filters


def retrieve(acemap, plan, expansion, *, local_index=None, arxiv=None, online_limit=24, max_pages=3):
    online_runs, notices = {}, list(expansion.notices)
    filters = acemap_filters(plan)
    matched_online = set()
    for terms in plan.queries:
        try:
            papers = []
            for page in range(1, max_pages + 1):
                page_papers = acemap.search(terms, online_limit, page=page, **filters)
                papers.extend(page_papers)
                known = {paper.id for paper in papers if date_status(paper, plan) and author_status(paper, plan)
                         and matches_search_scope(paper, plan)}
                if len(known) >= online_limit or len(page_papers) < online_limit:
                    break
            matched_online.update(known)
            online_runs[f"acemap:{terms}"] = tuple(papers)
        except DataSourceError:
            notices.append(f"Acemap 的「{terms}」检索未能完成。")
    sources = {**online_runs, "semopenalex": expansion.papers, "structure": expansion.structural_papers}
    if arxiv and plan.topic_scope and plan.date_from and plan.date_to and not (plan.include_ids or plan.exclude_ids):
        if not matched_online:
            try:
                papers = arxiv.search(plan.topic_scope, plan.date_from, plan.date_to, online_limit)
                sources["arxiv"] = tuple(paper for paper in papers if date_status(paper, plan)
                                         and matches_search_scope(paper, plan))
                if sources["arxiv"]:
                    notices.append("Acemap 暂无符合主题和日期的论文，已从 arXiv 补查预印本。")
            except DataSourceError as error:
                notices.append(str(error))
    if local_index is not None:
        local = {}
        for terms in plan.queries:
            if terms:
                try:
                    results = local_index.search(terms, online_limit)
                except ModelUnavailable:
                    notices.append("本地语义索引暂不可用。")
                    break
                for paper in results:
                    local.setdefault(paper.id, paper)
        sources["local_vector"] = tuple(local.values())
    return merge_candidates(sources, expansion.paths, plan, notices)


def merge_candidates(sources, paths, plan, notices=(), *, version_key=None):
    papers, channels, unique_keys, sources_by_id, versions = {}, {}, {}, {}, {}
    unverifiable = set()
    graph_scope_rejected = set()
    for source, batch in sources.items():
        channel_ids = []
        for paper in batch:
            if not matches_search_scope(paper, plan):
                if source == "semopenalex":
                    graph_scope_rejected.add(paper.id)
                continue
            statuses = (date_status(paper, plan), author_status(paper, plan))
            if False in statuses:
                continue
            if None in statuses:
                unverifiable.add(paper.id)
                continue
            doi = normalize_doi(paper.doi)
            key = ("doi", doi) if doi else ("id", paper.id)
            version = version_key(paper) if version_key else None
            stable_id = unique_keys.setdefault(key, versions.get(version, paper.id))
            if version is not None:
                versions.setdefault(version, stable_id)
            papers.setdefault(stable_id, paper)
            sources_by_id[paper.id] = stable_id
            channel_ids.append(stable_id)
        channels[source] = tuple(dict.fromkeys(channel_ids))
    # A graph-only representation can lack metadata even when its Acemap DOI match is verified.
    for graph_paper in sources.get("semopenalex", ()):
        doi = normalize_doi(graph_paper.doi)
        matched = unique_keys.get(("doi", doi)) if doi else None
        if matched:
            sources_by_id.setdefault(graph_paper.id, matched)
            channels["semopenalex"] = tuple(dict.fromkeys((*channels["semopenalex"], matched)))
            unverifiable.discard(graph_paper.id)
            graph_scope_rejected.discard(graph_paper.id)
    linked_paths = tuple(dict.fromkeys(
        replace(path, candidate_id=sources_by_id[path.candidate_id])
        for path in paths if path.candidate_id in sources_by_id
    ))
    if unverifiable:
        notices = (*notices, f"{len(unverifiable)} 篇候选缺少可核验的日期或作者信息。")
    if channels.get("semopenalex"):
        notices = tuple(note for note in notices if not note.startswith("图谱返回了候选，其中 "))
    elif graph_scope_rejected:
        notices = (*notices, f"图谱返回了候选，其中 {len(graph_scope_rejected)} 篇未通过主题或方法核对，暂无可展示的多跳论文。")
    return CandidatePool(tuple(papers.values()), channels, linked_paths, tuple(dict.fromkeys(notices)))
