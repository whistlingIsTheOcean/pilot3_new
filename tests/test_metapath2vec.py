import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.metapath2vec.collect import ENDPOINT, PREFIXES, SparqlCache, write_json
from scripts.metapath2vec.train import evaluate_citations, prepare_graph, read_graph


GRAPH = {
    "nodes": {"work": ["a", "b", "c", "d"], "topic": ["t1", "t2", "solo"]},
    "edges": {"has_topic": [[0, 0], [0, 2], [1, 0], [2, 1], [3, 1]], "cites": [[0, 1]]},
}


class MetaPath2VecDataTests(unittest.TestCase):
    def test_cache_only_replays_the_recorded_query_without_network(self):
        query = "SELECT ?value WHERE { VALUES ?value { 1 } }"
        full_query = PREFIXES + query
        filename = hashlib.sha256(f"{ENDPOINT}\n{full_query}".encode()).hexdigest() + ".json"
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory, "source")
            source.mkdir()
            write_json(source / filename, {
                "query": full_query, "endpoint": ENDPOINT, "observed_at": "2026-11-28T08:00:00+00:00",
                "response": {"results": {"bindings": [{"value": {"value": "1"}}]}},
            })
            cache = SparqlCache(Path(directory, "raw"), interval=1.5, replay_raw=source)
            with patch("scripts.metapath2vec.collect.urlopen", side_effect=AssertionError("Unexpected network")):
                self.assertEqual(cache.select(query), [{"value": "1"}])
                with self.assertRaises(FileNotFoundError):
                    cache.select(query.replace("{ 1 }", "{ 2 }"))

    def test_graph_checksum_and_compaction(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            graph_sha256 = write_json(path / "graph.json", GRAPH)
            manifest = {"files": {"graph.json": graph_sha256}}
            write_json(path / "manifest.json", manifest)
            self.assertEqual(read_graph(path), (manifest, GRAPH))
            write_json(path / "graph.json", {"different": True})
            with self.assertRaisesRegex(ValueError, "Graph hash"):
                read_graph(path)
        nodes, edges = prepare_graph(GRAPH, "topic", minimum_degree=2)
        self.assertEqual(nodes, {"work": ["a", "b", "c", "d"], "topic": ["t1", "t2"]})
        self.assertEqual(edges, [(0, 0), (1, 0), (2, 1), (3, 1)])

    def test_citation_probe_uses_known_citations_and_covered_unobserved_pairs(self):
        vectors = {"a": [1, 0], "b": [1, 0], "c": [0, 1]}
        metrics = evaluate_citations(GRAPH, vectors, seed=29)
        self.assertEqual(metrics["evaluated_citations"], 1)
        self.assertEqual(metrics["positive_negative_comparisons"], 1)
        self.assertEqual(metrics["embedding_pairwise_accuracy"], 1.0)
        self.assertEqual(metrics["topic_jaccard_pairwise_accuracy"], 1.0)
        self.assertIsNone(evaluate_citations(GRAPH, {"a": [1, 0]}, seed=29)["embedding_pairwise_accuracy"])


if __name__ == "__main__":
    unittest.main()
