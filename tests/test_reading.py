import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from pilot_search.evidence.reading import ReadingHistory, concept_sentences, paper_key, reader_graph, recommend
from pilot_search.models import Paper, SearchPlan
from pilot_search.workflow.session import ResearchSession


def run_for(*papers):
    plan = SearchPlan((), None, None, (), (), "relevance")
    ranks = tuple(SimpleNamespace(candidate_id=p.id, final_score=1.0) for p in papers)
    return SimpleNamespace(run_id="r", plan=plan, acemap_results=papers, multi_hop_results=(), ranking=ranks)


class ReadingTests(unittest.TestCase):
    def test_literal_unicode_offsets_acronyms_and_missing_abstract(self):
        title = "🤖 VLA uses tactile feedback"
        abstract = "rag is a word. RAG is a method. 机器人依赖触觉反馈。之后使用模仿学习。"
        rows = concept_sentences(title, abstract)
        self.assertNotIn("rag is a word.", [r["text"] for r in rows])
        self.assertIn("RAG is a method.", [r["text"] for r in rows])
        for row in rows:
            text = title if row["field"] == "title" else abstract
            self.assertEqual(text[row["start"]:row["end"]], row["text"])
            for h in row["mentions"]:
                self.assertEqual(text[h["start"]:h["end"]], h["quote"])
                self.assertLessEqual(row["start"], h["start"])
                self.assertLessEqual(h["end"], row["end"])
        self.assertEqual(concept_sentences("Unmatched title", None), [])

    def test_recomputes_marginal_gain_for_each_pick_and_uses_prior_reading(self):
        a, b, c = (Paper("a", "Study A", topic_ids=("language",)),
                   Paper("b", "Study B", topic_ids=("language",)),
                   Paper("c", "Vision", topic_ids=("vision",)))
        run = run_for(a, b, c)
        self.assertEqual([x["id"] for x in recommend(run, {}, 4)], ["a", "c", "b"])
        self.assertEqual(recommend(run_for(a, c), {"earlier": ["topic:language"]}, 1)[0]["id"], "c")
        self.assertEqual(recommend(run, {p.id: [] for p in (a, b, c)}, 4), [])

    def test_community_alone_changes_picks_and_graph_coverage(self):
        papers = [Paper(k,k,author_ids=(group,)) for k, group in zip("abcd", ("u","u","v","v"))]
        run = run_for(*papers)
        graph = reader_graph(run, {"a":[]})
        self.assertEqual([p["group"] for p in graph["nodes"]], [0,0,1,1])
        self.assertEqual([c["before"] for c in graph["clusters"]], [1,0])
        picks = recommend(run, {"a":[]}, 4)
        self.assertEqual(picks[0]["id"], "c")
        self.assertEqual(picks[0]["gain"], picks[0]["community_gain"])
        self.assertGreater(picks[0]["community_gain"], 0)
        self.assertEqual(recommend(run, {"elsewhere":[]}, 1)[0]["id"], "a")

    def test_citation_layers_and_singleton(self):
        from pilot_search.evidence.community import network
        from pilot_search.graph.expansion import GraphPath
        papers = [Paper(i,i) for i in "abcde"]
        paths = [GraphPath(i,j,"references") for i in "ab" for j in "cd"]
        graph = network(papers, paths)
        edges = {(e["a"],e["b"]):e["kinds"] for e in graph["edges"]}
        self.assertIn("引用", edges[0,2])
        self.assertIn("共被引", edges[2,3])
        self.assertIn("文献耦合", edges[0,1])
        self.assertEqual(graph["nodes"][4]["mass"], {})

    def test_identity_and_strict_filters(self):
        a = Paper("source-A", "A", doi="https://doi.org/10.1234/X", author_ids=("wanted",), publication_date="2025")
        duplicate = replace(a, id="source-B", doi="10.1234/x")
        excluded = replace(a, id="other", doi=None, author_ids=("other",))
        old = replace(a, id="old", doi=None, publication_date="2020")
        run = run_for(a, duplicate, excluded, old)
        run.plan = replace(run.plan, include_ids=("wanted",), date_from="2024-01-01")
        self.assertEqual([x["id"] for x in recommend(run, {}, 4)], [a.id])
        self.assertEqual(recommend(run, {paper_key(duplicate): []}, 1), [])
        for k in (False, 0, 3, "4"):
            with self.assertRaises(ValueError):
                recommend(run, {}, k)

    def test_persistent_idempotent_user_scoped_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reading.sqlite"
            p = Paper("paper", "Learning with tactile feedback")
            first = ReadingHistory(path)
            with closing(first.db):
                first.mark("u", p, True)
                first.mark("u", p, True)
            second = ReadingHistory(path)
            with closing(second.db):
                self.assertIn("tactile", second.records("u")["paper"])
                self.assertEqual(second.records("different"), {})
                second.mark("u", p, False)
                self.assertEqual(second.records("u"), {})

    def test_api_rejects_foreign_snapshot_and_undisplayed_paper(self):
        session = ResearchSession(None)
        self.addCleanup(session.reading.db.close)
        a = Paper("p", "Example")
        run = run_for(a)
        user, sid = "a" * 32, "b" * 32
        session.users[user] = {sid: {"runs": {"r": run}, "history": []}}
        req = dict(user_id=user, session_id=sid, run_id="r", query="Read these")
        for ids in ([], "p", ["hidden"], ["p", "p"], [None]):
            with self.assertRaises(ValueError):
                session.request("answer_selection", dict(req, paper_ids=ids))
        with self.assertRaises(ValueError):
            session.request("mark_read", dict(req, user_id="c"*32, paper_id="p", enabled=True))
        self.assertTrue(session.request("mark_read", dict(req, paper_id="p", enabled=True))["reading"]["p"]["read"])
        self.assertEqual(session.request("recommend", dict(req, count=1))["picks"], [])
