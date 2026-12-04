import importlib.util
import json
import unittest
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pilot_search.evidence import ContentDocument
from pilot_search.graph.expansion import Anchor, Expansion, GraphPath
from pilot_search.graph.snapshot import GraphSnapshot
from pilot_search.models import AuthorOption, Paper, SearchPlan
from pilot_search.planning.research import AnchorCandidates, plan_terms
from pilot_search.query.research import parse
from pilot_search.retrieval import merge_candidates
from pilot_search.retrieval.arxiv import ArxivClient
from pilot_search.transport import DataSourceError
from pilot_search.workflow import ResearchService, interest_seeds
from pilot_search.workflow.query_log import QueryLog
from pilot_search.workflow.session import ResearchSession


OLDER = Paper("a", "Transformer forecasting", publication_date="2023-04-01",
              url="https://example.org/papers/a", abstract="This Transformer forecasts hourly values.")
RECENT = Paper("b", "Multivariate Transformer forecasting", publication_date="2024-03-01",
               url="https://example.org/papers/b",
               abstract="This Transformer uses patches to forecast multivariate series.")
GRAPH_PAPER = Paper("https://semopenalex.org/work/W30", "Transformer reference",
                    publication_date="2024-06-01")
PATH = GraphPath("https://semopenalex.org/work/W20", GRAPH_PAPER.id, "references")
OPENVLA = Paper("openvla", "OpenVLA: An Open-Source Vision-Language-Action Model", publication_date="2024-06-13")
VLA_PAPER = Paper("vla-2026", "Vision-Language-Action Model for Robot Control", publication_date="2026-06-01",
                  abstract="We train a vision-language-action robot policy.")
EDUCATION = Paper("education-2026", "VLA in virtual language assessment", publication_date="2026-05-01")


class FakeAcemap:
    def __init__(self):
        self.queries = []

    def search(self, query, limit, **filters):
        self.queries.append((query, filters))
        if query == "OpenVLA":
            return (OPENVLA, OLDER)
        if "vision-language-action" in query or "vision language action" in query:
            return (OPENVLA, EDUCATION)
        if query == "Transformer multivariate series" or "years" in filters:
            return (RECENT,)
        return (OLDER, RECENT)


class FakeGraph:
    def link(self, hits, limit):
        if not hits:
            return ()
        paper, query = hits[0]
        uri = "https://semopenalex.org/work/W20" if paper == RECENT else "https://semopenalex.org/work/W10"
        return (Anchor(paper, uri, query, 1),)

    def expand(self, anchors, relations, **filters):
        if not anchors:
            return Expansion()
        if "cited_by" in relations:
            paper = replace(GRAPH_PAPER, title="VLA robot model citing OpenVLA",
                            publication_date="2024-07-01") if anchors[0].paper == OPENVLA else GRAPH_PAPER
            return Expansion((paper,), (replace(PATH, anchor_id=anchors[0].work_uri,
                                                       relation="cited_by", evidence_id=""),))
        return Expansion((GRAPH_PAPER,), (PATH,)) if "references" in relations else Expansion()


class ScriptedCompletion:
    def __init__(self):
        self.can_refine = []
        self.action = None

    def __call__(self, system, payload):
        if system.startswith("Paper search intent"):
            if "OpenVLA" in payload["query"]:
                return {"topic": "vision-language-action models", "kind": "paper_search",
                        "conditions": ["follow-up or successor work to OpenVLA"]}
            if "VLA" in payload["query"]:
                return {"topic": "vision-language-action models", "kind": "paper_search",
                        "conditions": ["recent VLA results"]}
            return {"topic": "Transformer forecasting", "method": "Transformer", "kind": "paper_search"}
        if system.startswith("Evidence-aware literature"):
            self.can_refine.append(payload["can_refine"])
            return {"action": "refine", "terms": ["multivariate series"], "relations": ["references"],
                    "reason": "Locate the narrower dataset."}
        if system.startswith("Acemap paper assistant"):
            return self.action or {"action": "answer", "positions": [1]}
        if system.startswith("Evidence answer protocol"):
            excerpt = next((item for item in payload["evidence"] if item["source_kind"] == "abstract"), None)
            if excerpt:
                return {"claims": [{"text": excerpt["text"], "citation_ids": [excerpt["evidence_id"]]}]}
        return {}


class ResearchContractsTests(unittest.TestCase):
    def test_arxiv_atom_preprints_preserve_the_original_publication_date(self):
        feed = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
          <id>https://arxiv.org/abs/2603.01234v2</id><title> A VLA
          method </title><published>2026-03-01T00:00:00Z</published><updated>2026-04-01T00:00:00Z</updated>
          <summary>Robot policy.</summary><author><name>A. Author</name></author>
        </entry></feed>"""
        with patch("pilot_search.retrieval.arxiv.urlopen", return_value=BytesIO(feed)) as request:
            paper, = ArxivClient().search("vision-language-action", "2026-01-01", "2026-12-31")
        self.assertEqual((paper.id, paper.title, paper.doi, paper.publication_date, paper.abstract), (
            "arxiv:2603.01234", "A VLA method", "10.48550/arxiv.2603.01234", "2026-03-01", "Robot policy.",
        ))
        self.assertIn("202601010000", request.call_args.args[0].full_url)

    def test_rejects_web_as_a_method_and_preserves_inclusive_rule_date(self):
        draft = parse("Transformer papers after 2024", lambda *_: {
            "method": "web", "date_from": "2025-01-01", "topic": "transformer"
        })
        self.assertIsNone(draft.intent.method_hint)
        self.assertEqual(draft.intent.date_from, "2024-01-01")

    def test_short_chinese_year_has_inclusive_bounds_without_model(self):
        draft = parse("我想要VLA,24年以后的成果")
        self.assertEqual(draft.intent.date_from, "2024-01-01")
        self.assertIsNone(draft.intent.date_to)

    def test_named_follow_up_keeps_the_citation_anchor(self):
        draft = parse("OpenVLA的后续工作的VLA有哪些", lambda *_: {
            "topic": "vision-language-action models", "conditions": ["follow-up or successor work to OpenVLA"],
        })
        self.assertEqual(draft.intent.topic, "OpenVLA")
        self.assertEqual(draft.conditions, ())

    def test_acronym_does_not_duplicate_an_expanded_query_or_method(self):
        draft = parse("我想要VLA,24年以后的成果", lambda *_: {
            "topic": "vision-language-action (VLA) models", "method": "VLA",
            "terms": ["vision language action", "VLA"],
        })
        self.assertEqual(plan_terms(draft)[0], "vision-language-action models")

    def test_explicit_evidence_condition_is_still_a_hard_requirement(self):
        condition = "有缺失值鲁棒性实验"
        draft = parse(f"找论文，必须{condition}", lambda *_: {"topic": "forecasting", "conditions": [condition]})
        self.assertEqual(draft.conditions, (condition,))

    def test_provenance_merges_acemap_publication_and_graph_duplicate(self):
        online = replace(RECENT, doi="10.1000/example")
        duplicate = replace(GRAPH_PAPER, doi=online.doi, publication_date=None)
        plan = SearchPlan(("transformer",), "2024-01-01", None, (), (), "relevance")
        pool = merge_candidates({"acemap:transformer": (online,), "semopenalex": (duplicate,)}, (PATH,), plan)
        self.assertEqual(pool.papers, (online,))
        self.assertEqual(pool.channels["semopenalex"], (online.id,))
        self.assertEqual(pool.paths[0].candidate_id, online.id)
        self.assertEqual(pool.paths[0].evidence_id, PATH.evidence_id)

    def test_work_snapshot_keeps_citation_direction_and_expands_only_requested_work(self):
        with TemporaryDirectory() as temp:
            graph = Path(temp) / "graph.json"
            graph.write_text(json.dumps({
                "nodes": {"work": ["work_a", "work_b"], "topic": ["topic"], "author": ["author"]},
                "edges": {"cites": [[0, 1]], "has_topic": [[0, 0], [1, 0]], "has_author": [[1, 0]]},
            }), encoding="utf-8")
            snapshot = GraphSnapshot(graph)
            self.assertEqual([(edge.source, edge.target) for edge in snapshot.edges_for(["work_a"])],
                             [("work_a", "topic"), ("topic", "work_a")])
            both = {(edge.source, edge.target) for edge in snapshot.edges_for(["work_a", "work_b"])}
            self.assertIn(("work_a", "work_b"), both)
            self.assertNotIn(("work_b", "work_a"), both)

    def test_interest_seed_uses_favorite_doi_and_matches_current_preference(self):
        recent = replace(RECENT, doi="10.1000/recent")
        preferences = SimpleNamespace(seeds={"doi:10.1000/recent": 1.0},
                                      preferences=(SimpleNamespace(value="multivariate"),))
        seeds, reasons = interest_seeds(preferences, {recent.id: recent}, {recent.id: "work_b"}, {recent.id})
        self.assertEqual(seeds, {"work_b": 1.5})
        self.assertEqual(len(reasons), 2)


@unittest.skipUnless(importlib.util.find_spec("langgraph"), "research LangGraph dependency")
class LangGraphWorkflowTests(unittest.TestCase):
    def test_final_search_retains_second_round_keywords_and_filters_explicit_method(self):
        wrong = Paper("wrong", "Image Inpainting with Normalizing Flow", publication_date="2022-01-01")
        right = Paper("right", "Flow-Guided Video Inpainting", abstract="We use optical flow.", publication_date="2022-06-01")
        method_only = Paper("other", "Optical flow for vehicle tracking", publication_date="2023-04-01")
        acemap = Mock()
        acemap.search.return_value = (wrong, method_only, right)

        class SameMethodGraph(FakeGraph):
            def expand(self, *args, **kwargs):
                return Expansion((method_only,), ())

        def complete(prompt, payload):
            if prompt.startswith("Paper search intent"):
                return {"topic": "image inpainting with optical flow", "kind": "paper_search"}
            if payload["can_refine"]:
                return {"action": "refine", "terms": ["flow-guided video inpainting"], "reason": "Need a matching anchor."}
            return {"action": "finish", "terms": []}

        service = ResearchService(acemap=acemap, graph=SameMethodGraph(), complete=complete)
        run = service.search("give me papers about image impaint using optical flow after 2022.")
        self.assertEqual(run.plan.date_from, "2022-01-01")
        self.assertEqual(run.plan.required_method, "optical flow")
        self.assertEqual(run.plan.subject_term, "inpaint")
        self.assertIn("optical flow flow-guided video inpainting", run.attempted_terms)
        self.assertIn("acemap:optical flow flow-guided video inpainting", run.pool.channels)
        self.assertEqual(run.acemap_results, (right,))
        self.assertEqual(run.pool.channels["semopenalex"], ())

    def test_method_subject_check_does_not_depend_on_an_inpainting_example(self):
        from pilot_search.query.research import method_subject_term, paper_matches_subject

        topic = method_subject_term("papers on sentiment classification using transformers after 2023",
                                    "sentiment classification with transformers")
        self.assertEqual(topic, "classification")
        self.assertTrue(paper_matches_subject(Paper("a", "Classifying reviews with transformers",
                                                   abstract="A sentiment classification task."), topic))
        self.assertFalse(paper_matches_subject(Paper("b", "Transformers for next-token prediction"), topic))
        self.assertIsNone(method_subject_term("transformer for time series prediction", "time series forecasting"))

    def test_chat_filters_and_orders_author_results_without_answering(self):
        papers = tuple(Paper(str(year), f"Article {year}", publication_date=f"{year}-06-01",
                             author_ids=("verified",)) for year in (2021, 2022, 2023, 2024, 2025))
        plan = SearchPlan(("",), "2020-01-01", None, ("verified",), (), "relevance")
        service = ResearchService(acemap=Mock(), graph=FakeGraph(), complete=lambda *_: {"action": "answer"})
        pool = merge_candidates({"acemap:": papers, "semopenalex": ()}, (), plan)
        run = service._rank_run("Author papers", plan, AnchorCandidates(), pool, (), (), None, (), None)
        session = ResearchSession(service)
        self.addCleanup(session.reading.db.close)
        user, sid = "a" * 32, "b" * 32
        session.users[user] = {sid: {"runs": {run.run_id: run}, "history": []}}
        browser = {"user_id": user, "session_id": sid, "run_id": run.run_id}
        filtered = session.request("chat", {**browser, "query": "只保留当前结果中 2022 年到 2024 年发表的论文。"})
        ordered = session.request("chat", {**browser, "run_id": filtered["run"]["run_id"],
                                           "query": "将当前结果按发表时间从新到旧排序。"})
        combined = session.request("chat", {**browser,
            "query": "只保留当前列表里 2022 年到 2024 年的论文，并按发表时间从新到旧排序。"})
        for result in (ordered, combined):
            self.assertEqual([p["id"] for p in result["run"]["acemap_results"]], ["2024", "2023", "2022"])
            self.assertEqual(result["run"]["plan"]["include_ids"], ("verified",))
            self.assertIn("从新到旧", result["reply"])
            self.assertNotIn("answer", result)
        service.acemap.search.assert_not_called()

    def test_chat_preference_and_favorite_are_explicit_and_share_favorite_path(self):
        complete = Mock(return_value={"action": "preference", "preference": {"slot": "models", "value": "small models"}})
        service = ResearchService(acemap=Mock(), graph=FakeGraph(), complete=complete)
        memory = Mock()
        memory.interests.return_value.preferences = ()
        session = ResearchSession(service, memory=memory)
        self.addCleanup(session.reading.db.close)
        user, sid = "a" * 32, "b" * 32
        browser = {"user_id": user, "session_id": sid}
        reply = session.request("chat", {**browser, "query": "请记住：以后找论文时优先考虑轻量化模型。"})
        self.assertIn("已保存偏好", reply["reply"])
        self.assertEqual(memory.record.call_args.args[2], "preference_set")
        service.acemap.search.assert_not_called()
        paper = replace(OLDER, doi="10.1234/paper")
        plan = SearchPlan(("",), None, None, (), (), "relevance")
        pool = merge_candidates({"acemap:": (paper,), "semopenalex": ()}, (), plan)
        run = service._rank_run("paper", plan, AnchorCandidates(), pool, (), (), None, (), None)
        session.users[user][sid]["runs"][run.run_id] = run
        for command, kind in (("收藏主结果第一篇", "favorite_added"), ("取消收藏主结果第一篇", "favorite_removed")):
            result = session.request("chat", {**browser, "run_id": run.run_id, "query": command})
            self.assertEqual(result["favorite_change"]["favorite_key"], "doi:10.1234/paper")
            self.assertEqual(memory.record.call_args.args[2], kind)
        calls = memory.record.call_count
        session.request("chat", {**browser, "run_id": run.run_id, "query": "收藏主结果第十八篇"})
        self.assertEqual(memory.record.call_count, calls)
        with patch.object(service, "answer", wraps=service.answer) as answer:
            session.request("chat", {**browser, "run_id": run.run_id, "query": "主结果第一篇和第二篇的方法是什么？"})
            answer.assert_not_called()

    def test_primary_display_limit_grows_current_snapshot_and_keeps_chat_positions(self):
        papers = tuple(Paper(f"p{i:02}", f"Transformer paper {i:02}", abstract="It uses attention.")
                       for i in range(1, 46))
        acemap = Mock()
        acemap.search.side_effect = lambda query, limit, page=1, **filters: papers[(page - 1) * limit:page * limit]
        service = ResearchService(acemap=acemap, graph=FakeGraph())
        session = ResearchSession(service)
        self.addCleanup(session.reading.db.close)
        browser = {"user_id": "a" * 32, "session_id": "b" * 32}

        first = session.request("search", {**browser, "query": "Transformer forecasting"})["run"]
        self.assertEqual(len(first["acemap_results"]), 10)
        self.assertTrue(any(call.args[1] == 40 for call in acemap.search.call_args_list))
        calls = acemap.search.call_count
        resized = first
        for size in (20, 30, 40, 10, 40):
            resized = session.request("display_limit", {
                **browser, "run_id": resized["run_id"], "primary_limit": size,
            })["run"]
            self.assertEqual(len(resized["acemap_results"]), size)
            self.assertEqual(resized["acemap_results"][:10], first["acemap_results"])
        self.assertEqual(acemap.search.call_count, calls)

        target = resized["acemap_results"][19]["id"]
        with patch.object(service, "answer", wraps=service.answer) as answer:
            result = session.request("chat", {
                **browser, "run_id": resized["run_id"], "query": "主结果第二十篇用了什么方法？",
            })
            self.assertIn("answer", result)
            self.assertEqual(answer.call_args.args[2], (target,))
            answer.reset_mock()
            session.request("chat", {
                **browser, "run_id": resized["run_id"], "query": "对比主结果第一篇和第三篇的方法",
            })
            self.assertEqual(answer.call_args.args[2],
                             tuple(resized["acemap_results"][i]["id"] for i in (0, 2)))
            answer.reset_mock()
            result = session.request("chat", {
                **browser, "run_id": first["run_id"], "query": "主结果第20篇用了什么方法？",
            })
            self.assertIn("超出", result["reply"])
            answer.assert_not_called()
        with self.assertRaisesRegex(ValueError, "显示数量"):
            session.request("display_limit", {**browser, "run_id": resized["run_id"], "primary_limit": 11})

        reranked = session.request("rerank", {**browser, "run_id": resized["run_id"]})["run"]
        self.assertEqual(len(reranked["acemap_results"]), 40)

    def test_primary_display_limit_keeps_date_constraints_and_deduplicates_panes(self):
        papers = tuple(Paper(f"p{i:02}", f"Transformer paper {i:02}", publication_date="2025")
                       for i in range(1, 13))
        expired = replace(papers[0], id="expired", publication_date="2023")
        graph_only = replace(papers[0], id="related", title="Related transformer work")
        plan = SearchPlan(("Transformer",), "2024-01-01", None, (), (), "relevance")
        pool = merge_candidates({"acemap:Transformer": (*papers, expired),
                                 "semopenalex": (papers[-1], graph_only)}, (), plan)
        service = ResearchService(acemap=Mock(), graph=FakeGraph())
        run = service._rank_run("Transformer", plan, AnchorCandidates(), pool, (), (), None, (), None)
        expanded = run.with_primary_limit(40)
        self.assertEqual(len(expanded.acemap_results), 12)
        self.assertEqual(expanded.multi_hop_results, (graph_only,))
        self.assertNotIn(expired, expanded.acemap_results)
        self.assertEqual(expanded.with_primary_limit(10).acemap_results, run.acemap_results)
        self.assertEqual(expanded.with_primary_limit(10).multi_hop_results, run.multi_hop_results)

    def setUp(self):
        self.completion = ScriptedCompletion()
        self.acemap = FakeAcemap()
        self.service = ResearchService(acemap=self.acemap, graph=FakeGraph(), complete=self.completion)

    def test_online_discovery_refines_once_and_applies_filter_after_graph(self):
        run = self.service.search("Transformer forecasting after 2024")
        self.assertEqual(run.attempted_terms, ("Transformer forecasting", "Transformer multivariate series"))
        self.assertEqual(self.completion.can_refine, [True, False])
        self.assertEqual(self.acemap.queries[0], ("Transformer forecasting", {"years": (2024, 9999)}))
        self.assertTrue(any("years" in filters for _, filters in self.acemap.queries))
        self.assertEqual(run.acemap_results, (RECENT,))
        self.assertEqual(run.multi_hop_results, (GRAPH_PAPER,))
        self.assertEqual(run.pool.paths[0].relation, "references")

    def test_recall_model_adds_local_candidates_without_relaxing_date_filter(self):
        cached = replace(RECENT, id="cached", title="Patch-based models for multivariate series")
        self.service.local_index = SimpleNamespace(
            model_id="BAAI/bge-m3", search=lambda query, limit: (cached, OLDER), remember=lambda hits: None,
        )
        run = self.service.search("Transformer forecasting after 2024")
        self.assertEqual(run.recall_model, "BAAI/bge-m3")
        self.assertEqual(run.pool.channels["local_vector"], (cached.id,))
        self.assertIn(cached, run.acemap_results)
        self.assertIn(RECENT, run.acemap_results)
        self.assertNotIn(OLDER, run.pool.papers)

    def test_chinese_author_requests_require_verified_id_and_date_without_the_model(self):
        for query, name, floor in (
            ("给我Hongjie Fang2024年以后的论文", "Hongjie Fang", "2024-01-01"),
            ("给我杰弗里辛顿2020以后的论文", "Geoffrey E. Hinton", "2020-01-01"),
        ):
            with self.subTest(query=query):
                name_variant = name.replace(" E.", "")
                self.acemap.find_authors = Mock(return_value=(
                    AuthorOption("a1", name), AuthorOption("a2", name_variant),
                ))
                valid = replace(RECENT, author_ids=("a1",), publication_date=floor)
                old = replace(OLDER, author_ids=("a1",), publication_date="2019-01-01")
                wrong = replace(GRAPH_PAPER, author_ids=("a2",))
                self.acemap.search = Mock(return_value=(valid, old, wrong))
                self.service.complete = None
                ambiguous = self.service.search(query)
                self.assertEqual(ambiguous.acemap_results, ())
                self.assertEqual({option.id for option in ambiguous.plan.author_selections[0].options}, {"a1", "a2"})
                found = self.service.search(query, author_choices={"0": "a1"})
                self.assertEqual(found.plan.queries, ("",))
                self.assertEqual(found.plan.date_from, floor)
                self.assertEqual(found.acemap_results, (valid,))
                self.assertEqual(found.multi_hop_results, ())

    def test_publication_constraints_survive_full_name_surname_and_topic_paraphrases(self):
        wrong_topic = replace(RECENT, id="wrong-topic", author_ids=("a1",))
        wrong_author = replace(VLA_PAPER, id="wrong-author", author_ids=("a2",))
        same_author = replace(VLA_PAPER, author_ids=("a1",))
        too_old = replace(same_author, id="too-old", publication_date="2018-02-12")

        def model_down(*args):
            raise DataSourceError("bad model response")

        for entrypoint in ("search", "chat"):
            for query, name, floor, scoped in (
                ("Hongjie Fang 2022年以后的论文", "Hongjie Fang", "2022-01-01", False),
                ("vla领域，Hongjie Fang 2022年以后的论文", "Hongjie Fang", "2022-01-01", True),
                ("VISION LANGUAGE ACTION 领域, hongjie fang 2022年起的论文", "Hongjie Fang", "2022-01-01", True),
                ("hinton 2020年以后的论文", "Geoffrey E. Hinton", "2020-01-01", False),
                ("作者包含hinton ，2020年以后的论文", "Geoffrey E. Hinton", "2020-01-01", False),
            ):
                with self.subTest(entrypoint=entrypoint, query=query):
                    acemap = Mock()
                    acemap.search.return_value = (same_author, too_old, wrong_author, wrong_topic)
                    acemap.find_authors.return_value = (AuthorOption("a1", name), AuthorOption("a2", name))
                    service = ResearchService(acemap=acemap, graph=FakeGraph(), complete=model_down)
                    session = ResearchSession(service)
                    payload = {"user_id": "a" * 32, "session_id": "b" * 32}
                    first = session.request("search", {**payload, "query": "history papers"})["run"]
                    payload = {**payload, "run_id": first["run_id"], "query": query}
                    ambiguous = session.request(entrypoint, payload)
                    self.assertNotIn("answer", ambiguous)
                    self.assertEqual(len(ambiguous["run"]["plan"]["author_selections"]), 1)
                    self.assertEqual(ambiguous["run"]["acemap_results"], ())
                    selected = session.request(entrypoint, {**payload, "author_choices": {"0": "a1"}})["run"]
                    self.assertEqual(selected["plan"]["include_ids"], ("a1",))
                    self.assertEqual(selected["plan"]["date_from"], floor)
                    expected = {same_author.id} if scoped else {same_author.id, wrong_topic.id}
                    self.assertEqual({paper["id"] for paper in selected["acemap_results"]}, expected)

    def test_router_cannot_use_old_results_without_a_real_reference(self):
        session = ResearchSession(self.service)
        payload = {"user_id": "a" * 32, "session_id": "b" * 32}
        old = session.request("search", {**payload, "query": "Transformer forecasting"})["run"]
        self.completion.action = {"action": "answer", "positions": [1]}
        for query in ("一个完全不同的主题", "多跳结果第九篇讲了什么？", "第99篇是怎样做实验的？"):
            with self.subTest(query=query):
                result = session.request("chat", {**payload, "run_id": old["run_id"], "query": query})
                self.assertNotIn("answer", result)
                self.assertIn("请", result["reply"])

    def test_author_works_without_a_grounded_author_does_not_search_by_keyword(self):
        self.service.complete = lambda *_: {"kind": "author_works", "topic": "unrelated keywords"}
        result = self.service.search("给我那位作者发过的文章")
        self.assertEqual(result.plan.queries, ())
        self.assertEqual(result.acemap_results, ())
        self.assertEqual(self.acemap.queries, [])

    def test_a_single_fuzzy_author_match_requires_confirmation(self):
        self.acemap.find_authors = Mock(return_value=(AuthorOption("h", "Hongjie Fang"),))
        run = self.service.search("作者包含Hongji Fang 2022年以后的论文")
        self.assertEqual(run.plan.include_ids, ())
        self.assertEqual([option.id for option in run.plan.author_selections[0].options], ["h"])
        self.assertEqual(run.acemap_results, ())

    def test_named_paper_and_multi_hop_ordinal_get_labeled_evidence(self):
        run = self.service.search("Transformer forecasting")
        octo = replace(RECENT, id="octo", title="Octo: Robot policy")
        other = replace(OLDER, id="related", title="Open X-Embodiment")
        run = replace(run, acemap_results=(octo,), multi_hop_results=(other,),
                      pool=replace(run.pool, papers=(octo, other)))
        session = ResearchSession(self.service)
        payload = {"user_id": "a" * 32, "session_id": "b" * 32}
        with patch.object(self.service, "search", return_value=run):
            session.request("search", {**payload, "query": "Octo"})

        def complete(prompt, payload):
            if not prompt.startswith("Evidence answer protocol"):
                self.fail("The explicit pane positions should route without a model guess")
            self.assertEqual(payload["papers"], [
                {"paper_id": octo.id, "title": octo.title, "pane": "primary", "position": 1},
                {"paper_id": other.id, "title": other.title, "pane": "multi_hop", "position": 1},
            ])
            return {"claims": [{"text": item["text"], "citation_ids": [item["evidence_id"]]}
                               for item in payload["evidence"] if item["source_kind"] == "abstract"]}

        self.service.complete = complete
        result = session.request("chat", {**payload, "run_id": run.run_id,
                                          "query": "Octo和多跳搜索第一篇各解决了什么问题"})
        self.assertEqual({snippet["paper_id"] for snippet in result["answer"]["citations"]}, {octo.id, other.id})
        self.assertNotIn("run", result)

    def test_method_question_fetches_body_even_without_a_model_refinement_request(self):
        run = self.service.search("Transformer forecasting")
        run = replace(run, acemap_results=(OLDER, RECENT))
        body = ContentDocument("https://example.org/papers/b/body", "We use a diffusion action head.")
        self.service.fetch_content = Mock(return_value=(body,))
        session = ResearchSession(self.service)
        payload = {"user_id": "a" * 32, "session_id": "b" * 32}
        with patch.object(self.service, "search", return_value=run):
            session.request("search", {**payload, "query": "Transformer forecasting"})

        def complete(prompt, payload):
            if prompt.startswith("Acemap paper assistant"):
                return {"action": "search"}
            if prompt.startswith("Evidence answer protocol"):
                excerpt = next(e for e in payload["evidence"] if e["source_kind"] != "title")
                return {"claims": [{"text": excerpt["text"], "citation_ids": [excerpt["evidence_id"]]}]}
            self.assertIn("用了什么方法", payload["question"])
            return {"verdicts": [{"check_id": 0, "supported":
                                 payload["checks"][0]["evidence"][0]["source_kind"] == "full_text"}]}

        self.service.complete = complete
        result = session.request("chat", {**payload, "run_id": run.run_id, "query": "主结果第二篇用了什么方法"})
        answer = result["answer"]
        self.service.fetch_content.assert_called_once_with(RECENT)
        self.assertFalse(answer["extractive"])
        self.assertEqual({citation["source_url"] for citation in answer["citations"]}, {body.source_url})
        self.assertEqual({citation["kind"] for citation in answer["citations"]}, {"full_text"})

    def test_chat_reads_existing_run_without_changing_order_and_can_filter_in_a_new_run(self):
        session = ResearchSession(self.service)
        payload = {"user_id": "a" * 32, "session_id": "b" * 32, "query": "Transformer forecasting"}
        first = session.request("search", payload)["run"]
        payload["run_id"] = first["run_id"]
        payload["query"] = "What did the first paper do?"
        answer = session.request("chat", payload)
        self.assertNotIn("run", answer)
        self.assertEqual(answer["answer_run_id"], first["run_id"])
        self.assertTrue(answer["answer"]["citations"])
        self.completion.action = {"action": "rerank", "query": "Transformer forecasting", "scope": "filtered_top"}
        payload["query"] = "Only after 2024"
        refined = session.request("chat", payload)["run"]
        self.assertEqual(refined["parent_run_id"], first["run_id"])
        self.assertNotEqual(refined["run_id"], first["run_id"])
        self.assertEqual([paper["id"] for paper in refined["acemap_results"]], [RECENT.id])

    def test_new_vla_requests_publish_results_without_forcing_evidence_qa(self):
        session = ResearchSession(self.service)
        payload = {"user_id": "a" * 32, "session_id": "b" * 32, "query": "Transformer forecasting"}
        first = session.request("search", payload)["run"]
        self.completion.action = {"action": "answer", "positions": []}
        payload.update(query="我想要VLA,24年以后的成果", run_id=first["run_id"])
        refreshed = session.request("chat", payload)
        self.assertEqual(refreshed["run"]["plan"]["date_from"], "2024-01-01")
        self.assertIn("篇多跳论文", refreshed["reply"])
        self.assertNotIn("answer", refreshed)
        payload.update(query="OpenVLA的后续工作的VLA有哪些", run_id=refreshed["run"]["run_id"])
        later = session.request("chat", payload)
        self.assertEqual(later["run"]["acemap_results"][0]["title"], OPENVLA.title)
        self.assertIn("cited_by", {path["relation"] for path in later["run"]["pool"]["paths"]})
        self.assertNotIn("answer", later)

    def test_vla_year_and_topic_corrections_requery_and_log_the_executed_route(self):
        self.completion.action = {"action": "answer", "positions": [1], "answer_requested": True}
        self.service.arxiv = SimpleNamespace(search=Mock(return_value=(VLA_PAPER, EDUCATION, OPENVLA)))
        with TemporaryDirectory() as folder:
            path = Path(folder) / "query-log.jsonl"
            session = ResearchSession(self.service, query_log=QueryLog(path))
            payload = {"user_id": "a" * 32, "session_id": "b" * 32}
            queries = (
                "给我2026年的vla领域论文",
                "是vision language action这个vla领域，2026",
                "是vision language action这个vla领域，我要2026年的论文",
            )
            for query in queries:
                result = session.request("chat", {**payload, "query": query})
                self.assertNotIn("answer", result)
                run = result["run"]
                payload["run_id"] = run["run_id"]
                self.assertEqual((run["plan"]["date_from"], run["plan"]["date_to"]), ("2026-01-01", "2026-12-31"))
                self.assertEqual(run["plan"]["topic_scope"], "vision-language-action")
                self.assertEqual([paper["id"] for paper in run["acemap_results"]], [VLA_PAPER.id])
                self.assertEqual(run["pool"]["channels"]["arxiv"], (VLA_PAPER.id,))
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(tuple(row["query"] for row in rows), queries)
        self.assertTrue(all(row["model_route"] == "answer" and row["route"] == "search" for row in rows))
        self.assertEqual(rows[-1]["candidates"]["arxiv"], 1)


if __name__ == "__main__":
    unittest.main()
