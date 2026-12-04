from dataclasses import dataclass, replace
from typing import TypedDict
from uuid import uuid4

from pilot_search.acemap import AcemapClient
from pilot_search.answer import generate
from pilot_search.evidence import EvidenceBundle, asks_for_full_text, asks_for_method, check_conditions, get_paper_evidence
from pilot_search.graph.expansion import Anchor, Expansion, ResearchGraph
from pilot_search.identity import normalize_doi, text_words
from pilot_search.models import AuthorMention, SearchPlan
from pilot_search.planning import matching_author_name
from pilot_search.query.experiments import ModelUnavailable
from pilot_search.planning.research import (
    AnchorCandidates, allowed_relations, combine_expansions, compile_plan, link,
    new_refinement_terms, plan_terms, refine,
)
from pilot_search.planning.paper_relations import (
    papers_mentioning_anchor, resolve_paper, same_author_papers, same_work, version_title,
)
from pilot_search.query.research import (
    IntentDraft, LATER_WORKS, NAMED_CITATION_ANCHOR, author_alias, author_publication_request, explicit_topic, parse,
)
from pilot_search.ranking import GraphEdge, RankingFocus, WorkingGraph, personalized_pagerank, rank
from pilot_search.results.constraints import publication_order, publication_span
from pilot_search.retrieval import CandidatePool, merge_candidates, retrieve
from pilot_search.transport import DataSourceError


PRIMARY_RESULT_LIMITS = (10, 20, 30, 40)
RELATED_RESULT_LIMIT = 8


class DiscoveryState(TypedDict, total=False):
    draft: IntentDraft
    terms: tuple[str, ...]
    attempted: tuple[str, ...]
    anchors: AnchorCandidates
    evidence: Expansion
    new_anchors: tuple[Anchor, ...]
    decision: dict
    round: int
    refinements: tuple[str, ...]


@dataclass(frozen=True)
class SearchRun:
    run_id: str
    parent_run_id: str | None
    query: str
    plan: SearchPlan
    anchors: AnchorCandidates
    pool: CandidatePool
    acemap_results: tuple
    multi_hop_results: tuple
    ranking: tuple
    assessments: tuple
    conditions: tuple[str, ...]
    attempted_terms: tuple[str, ...]
    notices: tuple[str, ...] = ()
    interest_sources: tuple[str, ...] = ()
    recall_model: str | None = None
    primary_limit: int = PRIMARY_RESULT_LIMITS[0]
    ranked_primary_ids: tuple[str, ...] = ()
    ranked_related_ids: tuple[str, ...] = ()

    def with_primary_limit(self, limit):
        if limit == self.primary_limit:
            return self
        papers = {paper.id: paper for paper in self.pool.papers}
        primary_ids = self.ranked_primary_ids[:limit]
        shown = set(primary_ids)
        related_ids = tuple(paper_id for paper_id in self.ranked_related_ids if paper_id not in shown)
        return replace(self, primary_limit=limit,
                       acemap_results=tuple(papers[paper_id] for paper_id in primary_ids),
                       multi_hop_results=tuple(papers[paper_id] for paper_id in related_ids[:RELATED_RESULT_LIMIT]))


class ResearchService:
    def __init__(
        self, *, acemap=None, graph=None, complete=None, local_index=None, semantic_rank=None,
        embedding_index=None, graph_snapshot=None, fetch_content=None, setup_notices=(), arxiv=None, paper_tools=None,
    ):
        self.acemap = acemap or AcemapClient()
        self.graph = graph or ResearchGraph()
        self.complete = complete
        self.local_index = local_index
        self.arxiv = arxiv
        self.semantic_rank = semantic_rank
        self.embedding_index = embedding_index
        self.graph_snapshot = graph_snapshot
        self.fetch_content = fetch_content
        self.paper_tools = paper_tools
        self.setup_notices = setup_notices
        self.discover = self._discovery_graph()

    def _discovery_graph(self):
        from langgraph.graph import END, START, StateGraph

        workflow = StateGraph(DiscoveryState)
        workflow.add_node("link", self._link)
        workflow.add_node("expand", self._discover_paths)
        workflow.add_node("review", self._review)
        workflow.add_edge(START, "link")
        workflow.add_edge("link", "expand")
        workflow.add_edge("expand", "review")
        workflow.add_conditional_edges("review", lambda state: "link" if state["terms"] else END,
                                       {"link": "link", END: END})
        return workflow.compile()

    def _link(self, state: DiscoveryState):
        found = link(state["draft"], state["terms"], self.acemap, self.graph, local_index=self.local_index)
        previous = state.get("anchors", AnchorCandidates())
        combined = {anchor.work_uri: anchor for anchor in previous.seeds}
        for anchor in found.seeds:
            combined.setdefault(anchor.work_uri, anchor)
        return {
            "anchors": AnchorCandidates(
                tuple(combined.values()), tuple(dict.fromkeys(previous.method_paths + found.method_paths)),
                tuple(dict.fromkeys(previous.notices + found.notices)),
            ),
            "attempted": tuple(dict.fromkeys(state.get("attempted", ()) + state["terms"])),
            "round": state.get("round", 0) + 1,
            "new_anchors": tuple(
                anchor for anchor in found.seeds if anchor.work_uri not in {prior.work_uri for prior in previous.seeds}
            ),
        }

    def _discover_paths(self, state: DiscoveryState):
        text = state["draft"].intent.raw
        follow_up = LATER_WORKS.search(text)
        anchors = state["new_anchors"]
        named = NAMED_CITATION_ANCHOR.search(text)
        if named:
            title_words = set(text_words(named[1]))
            anchors = tuple(anchor for anchor in anchors if title_words.issubset(text_words(anchor.paper.title)))
        expansion = self.graph.expand(anchors, ("cited_by",) if follow_up else ("shared_author_topic",))
        if self.embedding_index is not None:
            try:
                vectors = self.embedding_index.neighbors((anchor.work_uri for anchor in anchors), 8)
                structural = self.graph.structural_candidates(tuple(work for work, _ in vectors))
                expansion = replace(expansion, structural_papers=structural)
            except DataSourceError:
                expansion = replace(expansion, notices=(*expansion.notices, "图向量近邻暂时无法核验。"))
        combined = combine_expansions(state.get("evidence", Expansion()), expansion)
        pool = CandidatePool(combined.papers, {}, combined.paths)
        graph, seeds, _ = working_graph(pool, state["anchors"].seeds, self.graph_snapshot)
        scores = personalized_pagerank(graph, seeds)
        return {"evidence": replace(
            combined,
            papers=tuple(sorted(combined.papers, key=lambda paper: scores.get(paper.id, 0), reverse=True)),
            paths=tuple(sorted(combined.paths, key=lambda path: scores.get(path.candidate_id, 0), reverse=True)),
        )}

    def _review(self, state: DiscoveryState):
        can_refine = state["round"] == 1
        decision = refine(
            state["draft"], state["anchors"], state["evidence"], state["attempted"],
            self.complete, can_refine=can_refine,
        )
        terms = new_refinement_terms(decision, state["draft"], state["attempted"]) if can_refine else ()
        return {"terms": terms, "decision": decision, "refinements": terms or state.get("refinements", ())}

    def search(self, text, *, context=None, author_choices=None, parent=None, interests=None, requested_relations=()):
        request = author_publication_request(text)
        if request and (request.explicit or any(
            matching_author_name(text_words(request.name), text_words(option.name))
            for option in self.acemap.find_authors(request.name)
        )):
            name = author_alias(request.name) or request.name
            scope = explicit_topic(text)
            intent = replace(parse(text).intent, topic=scope or "", task=None, method_hint=None, kind="author_works",
                             authors=(AuthorMention("include", name),))
            anchors = AnchorCandidates()
            plan = compile_plan(IntentDraft(intent), anchors, {}, self.acemap, author_choices or {})
            pool = CandidatePool((), {})
            if not plan.author_selections:
                if scope:
                    plan = replace(plan, queries=(*plan.queries, ""))
                pool = retrieve(self.acemap, plan, Expansion(), online_limit=PRIMARY_RESULT_LIMITS[-1])
                if not pool.papers:
                    pool = replace(pool, notices=(*pool.notices, "未找到同时符合所选作者、日期与指定主题的论文。"))
            return self._rank_run(text, plan, anchors, pool, (), (), parent, self.setup_notices, interests,
                                  report_empty_paths=False)
        draft = parse(text, self.complete, context=context)
        if (request and draft.notices and not draft.intent.authors) or (
                draft.intent.kind == "author_works" and not any(author.role == "include" for author in draft.intent.authors)):
            note = (f"暂时无法确认「{request.name}」是作者还是主题。请补充完整姓名或明确主题。"
                    if request else "请提供作者姓名，才能按作者身份检索论文。")
            plan = SearchPlan((), draft.intent.date_from, draft.intent.date_to, (), (), "relevance",
                              notices=(note,))
            return self._snapshot(text, plan, AnchorCandidates(), CandidatePool((), {}), (), (), (), (), parent, draft.notices)
        discovered = self.discover.invoke({"draft": draft, "terms": plan_terms(draft)})
        anchors = discovered["anchors"]
        plan = compile_plan(draft, anchors, discovered["decision"], self.acemap, author_choices or {},
                            refinements=discovered.get("refinements", ()))
        if plan.author_selections:
            return self._snapshot(
                text, plan, anchors, CandidatePool((), {}), (), (), draft.conditions,
                discovered["attempted"], parent, draft.notices + anchors.notices,
            )
        follow_up = LATER_WORKS.search(text)
        relations = ("cited_by",) if follow_up else allowed_relations(discovered["decision"], selected=requested_relations or None)
        if follow_up:
            expansion = discovered["evidence"]
        else:
            remaining_relations = tuple(relation for relation in relations if relation != "shared_author_topic")
            expansion = combine_expansions(
                discovered["evidence"], self.graph.expand(anchors.seeds[:3], remaining_relations),
            )
        pool = retrieve(self.acemap, plan, expansion, local_index=self.local_index, arxiv=self.arxiv,
                        online_limit=PRIMARY_RESULT_LIMITS[-1])
        if (plan.date_from or plan.date_to) and not pool.channels.get("semopenalex") and not follow_up:
            online = {paper_id for channel, ids in pool.channels.items() if channel.startswith("acemap:") for paper_id in ids}
            hits = tuple((paper, plan.queries[0]) for paper in pool.papers if paper.id in online)[:12]
            try:
                fresh = self.graph.link(hits, limit=4) if hits else ()
            except DataSourceError:
                fresh = ()
            new_seeds = tuple(anchor for anchor in fresh if anchor.work_uri not in {seed.work_uri for seed in anchors.seeds})
            if new_seeds:
                extra = self.graph.expand(new_seeds, ("shared_author_topic", "cited_by"))
                anchors = replace(anchors, seeds=anchors.seeds + new_seeds)
                papers = {paper.id: paper for paper in pool.papers}
                sources = {channel: tuple(papers[paper_id] for paper_id in ids) for channel, ids in pool.channels.items()}
                sources["semopenalex"] += extra.papers
                pool = merge_candidates(sources, pool.paths + extra.paths, plan, pool.notices + extra.notices)
        if self.local_index is not None:
            try:
                self.local_index.remember(tuple(paper for paper in pool.papers if paper.abstract))
            except ModelUnavailable:
                draft = IntentDraft(draft.intent, draft.alternatives, draft.conditions,
                                    (*draft.notices, "本轮未能更新本地语义索引。"))
        return self._rank_run(
            text, plan, anchors, pool, draft.conditions, discovered["attempted"], parent,
            self.setup_notices + draft.notices + anchors.notices, interests,
        )

    def expand(self, run, paper_ids, relations, *, interests=None):
        papers = {paper.id: paper for paper in run.pool.papers}
        if not paper_ids or any(paper_id not in papers for paper_id in paper_ids):
            raise ValueError("请选择当前结果中的论文作为锚点。")
        seeds = self.graph.link(tuple((papers[paper_id], run.query) for paper_id in paper_ids), limit=4)
        expansion = self.graph.expand(seeds, allowed_relations({}, selected=relations))
        sources = {channel: tuple(papers[paper_id] for paper_id in ids) for channel, ids in run.pool.channels.items()}
        sources["semopenalex"] += expansion.papers
        pool = merge_candidates(sources, run.pool.paths + expansion.paths, run.plan, expansion.notices)
        anchors = AnchorCandidates(run.anchors.seeds + seeds, run.anchors.method_paths, run.anchors.notices)
        return self._rank_run(
            run.query, run.plan, anchors, pool, run.conditions, run.attempted_terms, run.run_id, (), interests,
            preserve_main=run.ranked_primary_ids or tuple(paper.id for paper in run.acemap_results),
        )

    def paper_relations(self, text, request, displayed, *, parent=None, interests=None):
        anchor = resolve_paper(self.acemap, self.complete, request, text, displayed)
        if anchor is None:
            return None
        span = publication_span(anchor.publication_date)
        intent = parse(text).intent
        earliest = max(filter(None, (span[1] if request.after_anchor and span else None, intent.date_from)), default=None)
        plan = SearchPlan((anchor.title,), earliest, intent.date_to, (), (), intent.sort, topic_scope=request.topic)
        expansion = Expansion()
        notices = []
        try:
            seeds = self.graph.link(((anchor, anchor.title),), limit=1) if request.relation not in (None, "mentions_work") else ()
        except DataSourceError:
            seeds = ()
            notices.append("SemOpenAlex 锚点查询暂不可用。")
        if request.after_anchor and not span:
            notices.append("未能核验指定论文的发表日期，暂不列出受该日期限制的后续论文。")
        elif earliest and plan.date_to and earliest > plan.date_to:
            notices.append("指定的日期范围和锚点发表时间没有交集。")
        elif request.relation == "mentions_work":
            expansion = papers_mentioning_anchor(self.acemap, anchor, request.name, topic=request.topic,
                                                earliest=earliest, latest=plan.date_to)
        elif request.relation:
            graph_relation = "shared_author_topic" if request.same_topic else request.relation
            expansion = self.graph.expand(seeds, (graph_relation,), date_range=(earliest, plan.date_to))
            if request.relation == "shared_author":
                author_hits = same_author_papers(self.acemap, anchor, earliest=earliest, latest=plan.date_to,
                                               same_topic=request.same_topic, topic=request.topic)
                expansion = combine_expansions(author_hits, expansion)
        related = tuple(paper for paper in expansion.papers if not same_work(paper, anchor))
        # The date floor applies only to related papers. The confirmed target always stays in the main pane.
        pool = merge_candidates({"semopenalex": related}, expansion.paths, plan, expansion.notices,
                                version_key=version_title)
        pool = _with_selected_work(pool, anchor)
        return self._rank_run(
            request.topic or anchor.title, plan, AnchorCandidates(seeds), pool, (), (), parent,
            (*self.setup_notices, *notices), interests,
            preserve_main=(anchor.id,), report_empty_paths=bool(request.relation),
        )

    def rerank(self, run, focus, *, plan=None, conditions=(), interests=None):
        plan = plan or run.plan
        papers = {paper.id: paper for paper in run.pool.papers}
        sources = {channel: tuple(papers[paper_id] for paper_id in ids) for channel, ids in run.pool.channels.items()}
        pool = merge_candidates(sources, run.pool.paths, plan, run.pool.notices)
        selected = sources.get("selected_work", ())
        if selected and not conditions:
            pool = _with_selected_work(pool, selected[0])
        return self._rank_run(
            focus, plan, run.anchors, pool, tuple(dict.fromkeys((*run.conditions, *conditions))),
            run.attempted_terms, run.run_id, self.setup_notices, interests,
        )

    def answer(self, run, question, paper_ids=()):
        papers = {paper.id: paper for paper in run.pool.papers}
        if paper_ids and any(paper_id not in papers for paper_id in paper_ids):
            raise ValueError("回答范围必须属于当前结果快照。")
        selected = tuple(papers[paper_id] for paper_id in paper_ids) if paper_ids else run.acemap_results + run.multi_hop_results
        paper_context = {paper.id: {"title": paper.title} for paper in selected[:5]}
        for pane, displayed in (("primary", run.acemap_results), ("multi_hop", run.multi_hop_results)):
            for position, paper in enumerate(displayed, 1):
                if paper.id in paper_context:
                    paper_context[paper.id].update(pane=pane, position=position)
        evidence = get_paper_evidence(selected[:5], question)
        if self.paper_tools is not None:
            body = self.paper_tools.retrieve(selected[:5], question, self.complete)
            if body.snippets:
                covered = {snippet.paper_id for snippet in body.snippets}
                evidence = EvidenceBundle(evidence.paper_ids,
                    body.snippets + tuple(s for s in evidence.snippets if s.kind == "abstract" or s.paper_id not in covered),
                    body.unavailable)
            result = generate(question, evidence, complete=self.complete, paper_context=paper_context)
            notes = tuple(item.reason for item in body.unavailable)
            if notes:
                result = replace(result, text=result.text + '\n\n原文检索提示：' + '；'.join(dict.fromkeys(notes)),
                                 missing_evidence=tuple(dict.fromkeys((*result.missing_evidence, *notes))))
            return replace(result, tool_trace=tuple(self.paper_tools.trace))
        answer = generate(question, evidence, complete=self.complete, paper_context=paper_context)
        method_focus = asks_for_method(question)
        explicit_body = asks_for_full_text(question)
        needs_method_evidence = method_focus and (answer.extractive or not answer.claims or bool(answer.missing_evidence))
        refinement = answer.refinement
        if self.fetch_content is not None and (refinement or explicit_body or needs_method_evidence):
            requested = set(refinement.paper_ids) if refinement and not explicit_body else set()
            related = tuple(paper for paper in selected if not requested or paper.id in requested)[:3]
            extra = get_paper_evidence(
                selected[:5], refinement.query if refinement else question,
                fetch_content=lambda paper: self.fetch_content(paper) if paper in related else (),
                snippets_per_paper=6 if method_focus else 3,
                prefer_full_text=explicit_body or method_focus, method_focus=method_focus,
            )
            has_full_text = any(snippet.kind == "full_text" for snippet in extra.snippets)
            combined = EvidenceBundle(evidence.paper_ids, tuple(dict.fromkeys((*extra.snippets, *evidence.snippets))),
                                      extra.unavailable)
            if has_full_text or (not (explicit_body or method_focus) and set(combined.snippets) != set(evidence.snippets)):
                refined = generate(question, combined, complete=self.complete, paper_context=paper_context)
                if ({snippet.paper_id for snippet in refined.citations} >= {snippet.paper_id for snippet in answer.citations}
                        and (not refined.extractive or answer.extractive)):
                    answer = refined
            elif explicit_body or needs_method_evidence:
                note = "本轮未能读取可核验的开放正文，以下回答或摘录基于现有证据。"
                answer = replace(answer, text=f"{note}\n\n{answer.text}", missing_evidence=(*answer.missing_evidence, note))
        return answer

    def _rank_run(self, text, plan, anchors, pool, conditions, attempted, parent, notices, interests, *,
                  preserve_main=None, report_empty_paths=True):
        papers = {paper.id: paper for paper in pool.papers}
        graph, query_seeds, paper_nodes = working_graph(pool, anchors.seeds, self.graph_snapshot)
        words = set(text_words(text))
        lexical = {paper.id: len(words.intersection(text_words(paper.title))) for paper in pool.papers}
        channels = {name: ids for name, ids in pool.channels.items() if name != "semopenalex"}
        channels["title"] = tuple(sorted((key for key in lexical if lexical[key]), key=lexical.get, reverse=True))
        if self.semantic_rank is not None:
            try:
                channels.update(self.semantic_rank(text, pool.papers))
            except DataSourceError:
                notices = (*notices, "文本相似度模型不可用，本轮保留词项与图排序。")
        relevant = frozenset((*channels["title"], *channels.get("text_similarity", ())[:10]))
        interest_nodes, interest_sources = interest_seeds(interests, papers, paper_nodes, relevant)
        scores = rank(
            tuple(papers), RankingFocus(query_seeds, channels, paper_nodes, relevant), graph,
            interest_nodes, embedding_index=self.embedding_index,
        )
        ordered = [papers[paper_id] for paper_id in scores.candidate_ids]
        if plan.sort == "latest":
            ordered.sort(key=publication_order, reverse=True)
        assessments = check_conditions(
            ordered[:16], conditions, complete=self.complete, fetch_content=self.fetch_content,
        ) if conditions else ()
        if conditions:
            satisfied = {paper.id for paper in ordered if all(
                any(assessment.paper_id == paper.id and assessment.condition == condition
                    and assessment.status == "satisfied" for assessment in assessments)
                for condition in conditions
            )}
            ordered = [paper for paper in ordered if paper.id in satisfied]
        primary_ids = set().union(*(set(ids) for name, ids in pool.channels.items() if name != "semopenalex"))
        main = tuple(paper for paper in ordered if paper.id in primary_ids)
        if preserve_main is not None:
            eligible_main = {paper.id: paper for paper in main}
            main = tuple(eligible_main[paper_id] for paper_id in preserve_main if paper_id in eligible_main)
        shown_main = main[:PRIMARY_RESULT_LIMITS[0]]
        main_ids = {paper.id for paper in shown_main}
        graph_ids = set(pool.channels.get("semopenalex", ()))
        related = tuple(paper for paper in ordered if paper.id in graph_ids)
        shown_related = tuple(paper for paper in related if paper.id not in main_ids)[:RELATED_RESULT_LIMIT]
        if not shown_related and report_empty_paths:
            if plan.include_ids and not anchors.seeds:
                notices = (*notices, "指定作者的作品清单未执行图谱扩展。")
            elif not any(note.startswith("图谱返回了候选，其中 ") for note in pool.notices):
                notices = (*notices, "本轮没有找到符合检索条件的关联论文。" if anchors.seeds or "selected_work" in pool.channels
                           else "未能将候选论文链接到 SemOpenAlex，多跳结果暂为空。")
        return self._snapshot(text, plan, anchors, pool, scores.entries, assessments, conditions,
                              attempted, parent, notices, main=shown_main, related=shown_related,
                              interest_sources=interest_sources, ranked_primary_ids=tuple(paper.id for paper in main),
                              ranked_related_ids=tuple(paper.id for paper in related),
                              recall_model=getattr(self.local_index, "model_id", None) if pool.channels.get("local_vector") else None)

    @staticmethod
    def _snapshot(text, plan, anchors, pool, ranking, assessments, conditions, attempted,
                  parent, notices, *, main=(), related=(), interest_sources=(), recall_model=None,
                  ranked_primary_ids=(), ranked_related_ids=()):
        return SearchRun(
            uuid4().hex, parent, text, plan, anchors, pool, main, related, ranking, assessments,
            conditions, attempted, tuple(dict.fromkeys((*notices, *plan.notices, *pool.notices))), interest_sources,
            recall_model, ranked_primary_ids=ranked_primary_ids, ranked_related_ids=ranked_related_ids,
        )


def _with_selected_work(pool, anchor):
    return replace(pool, papers=(anchor, *(paper for paper in pool.papers if paper.id != anchor.id)),
                   channels={**pool.channels, "selected_work": (anchor.id,)})


def interest_seeds(interests, papers, paper_nodes, relevant):
    seeds = {}
    reasons = []
    doi_papers = {f"doi:{doi}": paper for paper in papers.values() if (doi := normalize_doi(paper.doi))}
    for interest_id, weight in (getattr(interests, "seeds", interests) or {}).items():
        paper = papers.get(interest_id) or doi_papers.get(interest_id)
        node = paper_nodes.get(paper.id if paper else interest_id, interest_id)
        seeds[node] = seeds.get(node, 0.0) + weight
        if paper:
            reasons.append(f"已收藏《{paper.title}》")
    for preference in getattr(interests, "preferences", ()):
        keywords = set(text_words(preference.value or "")) - {"the", "with", "for", "papers", "models"}
        if not keywords:
            continue
        scores = {
            paper.id: len(keywords.intersection(text_words(paper.title + " " + (paper.abstract or ""))))
            for paper in papers.values() if paper.id in relevant
        }
        matches = [paper_id for paper_id, score in sorted(scores.items(), key=lambda item: -item[1]) if score]
        for paper_id in matches[:3]:
            node = paper_nodes[paper_id]
            seeds[node] = seeds.get(node, 0.0) + 0.5
        if matches:
            reasons.append(f"偏好「{preference.value}」匹配 {min(3, len(matches))} 篇相关候选")
    return seeds, tuple(dict.fromkeys(reasons))


def working_graph(pool, anchors, snapshot=None):
    node_by_paper = {paper.id: snapshot.work_id(paper) if snapshot is not None else paper.id for paper in pool.papers}
    node_by_paper.update({anchor.paper.id: anchor.work_uri for anchor in anchors})
    seeds = {anchor.work_uri: 1 / (index + 1) for index, anchor in enumerate(anchors)}
    if not seeds:
        seeds = {node_by_paper[paper_id]: 1.0 for paper_id in pool.channels.get("selected_work", ())}
    edges = set()

    def connect(first, second, weight=1.0):
        if first and second and first != second:
            edges.update((GraphEdge(first, second, weight), GraphEdge(second, first, weight)))

    for paper in pool.papers:
        for topic in paper.topic_ids:
            connect(node_by_paper[paper.id], topic)
    for path in pool.paths:
        source = node_by_paper.get(path.anchor_id, path.anchor_id)
        destination = node_by_paper.get(path.candidate_id, path.candidate_id)
        if path.relation == "references":
            edges.add(GraphEdge(source, destination))
        elif path.relation == "cited_by":
            edges.add(GraphEdge(destination, source))
        else:
            connect(source, path.topic_id)
            connect(path.topic_id, destination)
            if path.relation in ("shared_author", "shared_author_topic"):
                connect(source, path.via, 0.6)
                connect(path.via, destination, 0.6)
    nodes = tuple(sorted(set(node_by_paper.values()) | seeds.keys()))
    if snapshot is not None:
        edges.update(snapshot.edges_for(nodes))
    graph = WorkingGraph(
        tuple(sorted(edges, key=lambda edge: (edge.source, edge.target, edge.weight))),
        nodes, snapshot.version if snapshot is not None else None,
    )
    return graph, seeds, node_by_paper
