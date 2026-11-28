import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pilot_search.models import Paper
from pilot_search.query.experiments import ModelUnavailable
from pilot_search.retrieval.vectors import BGE_M3_ID, LocalCrossEncoder, LocalVectorIndex, open_paper_index


class LocalVectorIndexTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "vectors.sqlite"
        self.vectors = {}
        self.calls = []

    def encode(self, texts):
        self.calls.append(tuple(texts))
        return tuple(self.vectors[text] for text in texts)

    def index(self, revision="experiment-1"):
        return LocalVectorIndex(self.path, model_id="test/encoder", model_revision=revision, encode=self.encode)

    def test_persists_real_dense_rank_and_breaks_equal_scores_by_id(self):
        papers = (
            Paper("z", "Literature note"),
            Paper("b", "A different topic", abstract="Unrelated objective"),
            Paper("a", "Unusual wording", abstract="Relevant experimental evidence"),
        )
        self.vectors.update({
            "Literature note": (30.0, 0.0),
            "A different topic\n\nUnrelated objective": (9.0, 90.0),
            "Unusual wording\n\nRelevant experimental evidence": (1.0, 0.0),
            "user query": (2.0, 0.0),
        })
        index = self.index()
        self.assertEqual(index.search("user query", 3), ())
        self.assertEqual(self.calls, [])
        self.assertEqual(index.remember(papers), 3)
        self.assertEqual(index.remember(papers), 0)
        self.assertEqual(len(self.calls), 1)
        reopened = self.index()
        self.assertIn("experiment-1", reopened.version)
        self.assertEqual(reopened.search("user query", 2), (papers[2], papers[0]))
        self.assertEqual(reopened.search("user query", 99), (papers[2], papers[0], papers[1]))
        with self.assertRaisesRegex(ValueError, "revision"):
            self.index("different-experiment")

    def test_bge_m3_reencodes_cached_papers_into_a_separate_index(self):
        root = Path(self.temporary.name)
        m3 = root / "bge-m3"
        m3.mkdir()
        paper = Paper("a", "Time-series method", abstract="Evaluated on two benchmarks.")
        original_encoder = Mock(return_value=((1.0, 2.0),))
        new_encoder = Mock(return_value=((1.0, 2.0, 3.0),))
        with patch("pilot_search.query.experiments.MODEL_ROOT", root), \
             patch("pilot_search.query.experiments.encode", original_encoder), \
             patch("pilot_search.retrieval.vectors.bge_m3_dense", new_encoder):
            old_index = open_paper_index(root)
            self.assertEqual(old_index.remember((paper,)), 1)
            for asset in ("pytorch_model.bin", "config.json", "tokenizer.json", "tokenizer_config.json",
                          "special_tokens_map.json"):
                (m3 / asset).write_text(asset, encoding="utf-8")
            new_index = open_paper_index(root)
            self.assertEqual(new_index.model_id, BGE_M3_ID)
            self.assertNotEqual(new_index.path, old_index.path)
            self.assertEqual(new_index.remember(old_index.papers()), 1)
            self.assertEqual(open_paper_index(root).search("时序方法", 1), (paper,))
            self.assertEqual(new_encoder.call_args.args, (m3, ("时序方法",)))
            self.assertEqual(open_paper_index(root, use_bge_m3=False).path, old_index.path)
            self.assertEqual(old_index.search("forecasting", 1), (paper,))

    def test_metadata_refresh_preserves_complete_authorship_and_only_embeds_changed_content(self):
        original = Paper(
            "a", "Neural forecasting", authors=("Author A", "Author B"), author_ids=("A", "B"),
            authorship_complete=True, abstract="Evaluated on sample data.",
        )
        self.vectors.update({
            "Neural forecasting\n\nEvaluated on sample data.": (1.0, 1.0),
            "forecasting": (1.0, 1.0),
            "Neural forecasting\n\nEvaluated on two benchmarks.": (3.0, 1.0),
        })
        index = self.index()
        self.assertEqual(index.remember((original,)), 1)
        metadata_only = Paper("a", original.title, publication_date="2025-03-02", authors=("Author A",))
        self.assertEqual(index.remember((metadata_only,)), 1)
        self.assertEqual(len(self.calls), 1)
        paper, = index.search("forecasting", 1)
        self.assertEqual(paper.abstract, original.abstract)
        self.assertEqual(paper.author_ids, ("A", "B"))
        self.assertEqual(paper.authors, ("Author A", "Author B"))
        self.assertTrue(paper.authorship_complete)
        self.assertEqual(paper.publication_date, "2025-03-02")
        updated = Paper("a", original.title, abstract="Evaluated on two benchmarks.")
        self.assertEqual(index.remember((updated,)), 1)
        self.assertEqual(self.calls[-1], ("Neural forecasting\n\nEvaluated on two benchmarks.",))
        self.assertEqual(index.search("forecasting", 1)[0].abstract, updated.abstract)

    def test_bad_embeddings_roll_back_writes_and_wrong_space_rejects_queries(self):
        papers = tuple(Paper(str(position), f"Title {position}") for position in range(33))
        self.vectors.update({paper.title: (2.0, 4.0) for paper in papers})
        self.vectors["Title 32"] = (0.0, 0.0)
        self.vectors["wrong dimension"] = (1.0, 2.0, 3.0)
        index = self.index()
        with self.assertRaisesRegex(ValueError, "zero"):
            index.remember(papers)
        self.assertEqual(index.search("wrong dimension", 2), ())
        self.assertEqual(index.remember(papers[:1]), 1)
        with self.assertRaisesRegex(ValueError, "dimensions"):
            index.search("wrong dimension", 2)


class LocalCrossEncoderTests(unittest.TestCase):
    def test_scores_query_and_document_pairs_in_batches(self):
        class Logits:
            def __getitem__(self, key):
                if key != (slice(None), 0):
                    raise AssertionError(key)
                return SimpleNamespace(tolist=lambda: [2.5])

        with tempfile.TemporaryDirectory() as directory:
            tokenizer = Mock(return_value={"input_ids": "sentinel"})
            model = Mock(return_value=SimpleNamespace(logits=Logits()))
            components = SimpleNamespace(inference_mode=nullcontext), tokenizer, model
            reranker = LocalCrossEncoder(directory, batch_size=1, max_length=128)
            with patch("pilot_search.retrieval.vectors._load_cross_encoder", return_value=components):
                scores = reranker.score(
                    "test query", (Paper("a", "Abstract example", abstract="Evidence"), Paper("b", "Second")),
                )
        self.assertEqual(scores, {"a": 2.5, "b": 2.5})
        self.assertEqual([call.args for call in tokenizer.call_args_list], [
            (["test query"], ["Abstract example\n\nEvidence"]), (["test query"], ["Second"]),
        ])
        self.assertTrue(all(call.kwargs["max_length"] == 128 for call in tokenizer.call_args_list))
        self.assertEqual(model.call_count, 2)

    def test_missing_checkpoint_is_reported_without_loading_any_remote_model(self):
        with tempfile.TemporaryDirectory() as directory:
            reranker = LocalCrossEncoder(Path(directory) / "missing")
            with self.assertRaises(ModelUnavailable):
                reranker.score("test query", (Paper("a", "Example"),))


if __name__ == "__main__":
    unittest.main()
