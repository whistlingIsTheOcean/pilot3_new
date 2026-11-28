import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from pilot_search.ranking import (
    GraphEdge,
    GraphEmbeddingIndex,
    RankingFocus,
    WorkingGraph,
    personalized_pagerank,
    rank,
)


class PageRankTests(unittest.TestCase):
    def test_weighted_directed_walk_and_dangling_restart(self):
        graph = WorkingGraph(
            edges=(GraphEdge("q", "a", 2), GraphEdge("q", "a"), GraphEdge("q", "b")),
            nodes=("disconnected",),
        )
        scores = personalized_pagerank(graph, {"q": 1, "not_in_graph": 99})
        root_mass = 1 / 1.85
        self.assertAlmostEqual(scores["q"], root_mass, places=9)
        self.assertAlmostEqual(scores["a"], 0.85 * 0.75 * root_mass, places=9)
        self.assertAlmostEqual(scores["b"], 0.85 * 0.25 * root_mass, places=9)
        self.assertEqual(scores["disconnected"], 0)
        self.assertAlmostEqual(sum(scores.values()), 1.0)
        self.assertEqual(personalized_pagerank(graph, {"a": 1}), {"a": 1, "b": 0, "disconnected": 0, "q": 0})

    def test_edge_order_and_multiple_seed_weights(self):
        edges = (GraphEdge("q", "bridge"), GraphEdge("bridge", "paper"))
        graph = WorkingGraph(edges=edges, nodes=("favorite",))
        seeds = {"q": 3, "favorite": 1}
        scores = personalized_pagerank(graph, seeds)
        self.assertGreater(scores["paper"], 0)
        self.assertAlmostEqual(scores["q"], 3 * scores["favorite"])
        reversed_graph = WorkingGraph(edges=edges[::-1], nodes=("favorite",))
        self.assertEqual(scores, personalized_pagerank(reversed_graph, dict(reversed(tuple(seeds.items())))))
        self.assertEqual(personalized_pagerank(graph, {"q": 0, "missing": 1}), {})

    def test_invalid_weights_fail_at_the_boundary(self):
        with self.assertRaises(ValueError):
            GraphEdge("q", "a", float("inf"))
        with self.assertRaises(ValueError):
            personalized_pagerank(WorkingGraph(nodes=("a",)), {"a": -1})


class RankingTests(unittest.TestCase):
    def test_rrf_preserves_original_positions_and_stable_ties(self):
        focus = RankingFocus(text_rankings={
            "dense": ("outside", "b", "a", "b"),
            "cross_encoder": ("a",),
        })
        ranked = rank(("z", "y", "b", "a", "b"), focus, WorkingGraph(), rrf_k=10)
        self.assertEqual(ranked.candidate_ids, ("a", "b", "z", "y"))
        best, second, *unscored = ranked.entries
        self.assertEqual(best.channel_ranks, {"cross_encoder": 1, "dense": 3})
        self.assertAlmostEqual(best.base_score, 1 / 11 + 1 / 13)
        self.assertEqual(second.channel_ranks, {"dense": 2})
        self.assertEqual(second.final_score, 1 / 12)
        self.assertTrue(all(entry.final_score == 0 for entry in unscored))

    def test_interest_walk_promotes_only_relevant_candidates_in_same_pool(self):
        graph = WorkingGraph(
            edges=(
                GraphEdge("query", "graph_a"), GraphEdge("query", "graph_b"),
                GraphEdge("favorite", "graph_b"), GraphEdge("favorite", "graph_outside", 3),
            ),
            nodes=("graph_unranked",),
            version="frozen-graph",
        )
        focus = RankingFocus(
            query_seeds={"query": 1},
            text_rankings={"lexical": ("a", "b", "outside")},
            paper_nodes={candidate: f"graph_{candidate}" for candidate in ("a", "b", "outside", "unranked")},
            relevant_ids=frozenset({"a", "b", "unranked"}),
        )
        pool = ("a", "b", "outside", "unranked")
        plain = rank(pool, focus, graph)
        personal = rank(pool, focus, graph, {"favorite": 1, "graph_unranked": 1})
        self.assertEqual(plain.candidate_ids, pool)
        self.assertEqual(personal.candidate_ids, ("b", "a", "outside", "unranked"))
        self.assertEqual(personal.graph_version, "frozen-graph")
        self.assertEqual(rank(pool, focus, graph, {"missing": 1}), plain)
        personal_by_id = {entry.candidate_id: entry for entry in personal.entries}
        for entry in plain.entries:
            updated = personal_by_id[entry.candidate_id]
            self.assertEqual(updated.query_ppr_score, entry.query_ppr_score)
            self.assertEqual(updated.base_score, entry.base_score)
            self.assertEqual(updated.channel_ranks, entry.channel_ranks)
        preferred = personal_by_id["b"]
        self.assertEqual(preferred.channel_ranks["query_ppr"], personal_by_id["a"].channel_ranks["query_ppr"])
        self.assertAlmostEqual(preferred.interest_boost, preferred.base_score * 0.2)
        self.assertGreater(personal_by_id["outside"].interest_ppr_score, preferred.interest_ppr_score)
        self.assertEqual(personal_by_id["outside"].interest_boost, 0)
        self.assertGreater(personal_by_id["unranked"].interest_ppr_score, 0)
        self.assertEqual(personal_by_id["unranked"].final_score, 0)

    def test_optional_graph_embeddings_keep_uncovered_results(self):
        index = GraphEmbeddingIndex({"q": [1, 0], "graph_a": [3, 0], "graph_b": [0, 1]}, version="train-1")
        focus = RankingFocus(
            query_seeds={"q": 1},
            text_rankings={"dense": ("b", "a", "uncovered")},
            paper_nodes={"a": "graph_a", "b": "graph_b"},
        )
        ranked = rank(("b", "a", "uncovered"), focus, WorkingGraph(), embedding_index=index)
        self.assertEqual(ranked.candidate_ids, ("b", "a", "uncovered"))
        self.assertEqual(ranked.embedding_version, "train-1")
        self.assertEqual(ranked.entries[1].channel_ranks, {"dense": 2, "graph_embedding": 1})
        self.assertEqual(ranked.entries[2].channel_ranks, {"dense": 3})


class GraphEmbeddingIndexTests(unittest.TestCase):
    def test_invalid_graph_export_reports_a_value_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "embeddings.json")
            path.write_text(json.dumps({"version": "bad", "vectors": {"q": None}}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "finite numbers"):
                GraphEmbeddingIndex.from_json(path)
            path.write_text(json.dumps({
                "version": "bad", "vectors": {"q": [1, 0]}, "node_types": {"different": "work"},
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "node types"):
                GraphEmbeddingIndex.from_json(path)

    def test_json_import_validates_checksum_and_scores_covered_nodes(self):
        payload = {
            "version": "train-1", "dimension": 2,
            "vectors": {"q": [1, 0], "paper-b": [2, 0], "paper-a": [1, 0], "opposite": [-1, 0]},
        }
        data = json.dumps(payload).encode()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "embeddings.json")
            path.write_bytes(data)
            index = GraphEmbeddingIndex.from_json(path, expected_sha256=hashlib.sha256(data).hexdigest())
            with self.assertRaises(ValueError):
                GraphEmbeddingIndex.from_json(path, expected_sha256="0" * 64)
        self.assertEqual(index.dimension, 2)
        self.assertEqual(index.neighbors(("q", "unknown"), limit=2), (("paper-a", 1.0), ("paper-b", 1.0)))
        self.assertEqual(index.score(("q",), ("opposite", "unknown")), {"opposite": -1.0})
        self.assertEqual(index.score(("unknown",), ("paper-a",)), {})


if __name__ == "__main__":
    unittest.main()
