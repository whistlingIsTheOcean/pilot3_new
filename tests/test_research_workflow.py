import importlib.util
import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from pilot_search.graph.expansion import Anchor, Expansion, GraphPath
from pilot_search.graph.snapshot import GraphSnapshot
from pilot_search.models import Paper, SearchPlan
from pilot_search.query.research import parse
from pilot_search.retrieval import merge_candidates
from pilot_search.workflow import ResearchService, interest_seeds
from pilot_search.workflow.session import ResearchSession


OLDER = Paper("a", "Transformer forecasting", publication_date="2023-04-01",
              url="https://example.org/papers/a", abstract="This Transformer forecasts hourly values.")
RECENT = Paper("b", "Multivariate Transformer forecasting", publication_date="2024-03-01",
               url="https://example.org/papers/b",
               abstract="This Transformer uses patches to forecast multivariate series.")
GRAPH_PAPER = Paper("https://semopenalex.org/work/W30", "Transformer reference",
                    publication_date="2024-06-01")
PATH = GraphPath("https://semopenalex.org/work/W20", GRAPH_PAPER.id, "references")


class FakeAcemap:
    def __init__(self):
        self.queries = []

    def search(self, query, limit, **filters):
        self.queries.append((query, filters))
        if query == "Transformer multivariate series" or "years" in filters:
            return (RECENT,)
        return (OLDER, RECENT)


class FakeGraph:
    def link(self, hits, limit):
        paper, query = hits[0]
        uri = "https://semopenalex.org/work/W20" if paper == RECENT else "https://semopenalex.org/work/W10"
        return (Anchor(paper, uri, query, 1),)

    def expand(self, anchors, relations):
        return Expansion((GRAPH_PAPER,), (PATH,)) if "references" in relations else Expansion()


class ScriptedCompletion:
    def __init__(self):
        self.can_refine = []
        self.action = None

    def __call__(self, system, payload):
        if system.startswith("Paper search intent"):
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
    def test_rejects_web_as_a_method_and_preserves_inclusive_rule_date(self):
        draft = parse("Transformer papers after 2024", lambda *_: {
            "method": "web", "date_from": "2025-01-01", "topic": "transformer"
        })
        self.assertIsNone(draft.intent.method_hint)
        self.assertEqual(draft.intent.date_from, "2024-01-01")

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
    def setUp(self):
        self.completion = ScriptedCompletion()
        self.acemap = FakeAcemap()
        self.service = ResearchService(acemap=self.acemap, graph=FakeGraph(), complete=self.completion)

    def test_online_discovery_refines_once_and_applies_filter_after_graph(self):
        run = self.service.search("Transformer forecasting after 2024")
        self.assertEqual(run.attempted_terms, ("Transformer forecasting", "Transformer multivariate series"))
        self.assertEqual(self.completion.can_refine, [True, False])
        self.assertEqual(self.acemap.queries[0], ("Transformer forecasting", {}))
        self.assertTrue(any("years" in filters for _, filters in self.acemap.queries))
        self.assertEqual(run.acemap_results, (RECENT,))
        self.assertEqual(run.multi_hop_results, (GRAPH_PAPER,))
        self.assertEqual(run.pool.paths[0].relation, "references")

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


if __name__ == "__main__":
    unittest.main()
