import math
import tempfile
import unittest
from pathlib import Path

from scripts.retrieval_benchmark.evaluate import checkpoint_status, metric_at_k, rank_scores, summarize


class RetrievalBenchmarkTests(unittest.TestCase):
    def test_metrics_count_known_positive_labels_with_rank_and_cutoff(self):
        qrels = {"a": {"grade": 2}, "b": {"grade": 1}}
        result = metric_at_k(["unjudged", "b", "a"], qrels, cutoff=2)
        self.assertEqual(result["Recall@2"], 0.5)
        self.assertEqual(result["Hit@2"], 1)
        self.assertEqual(result["MRR@2"], 0.5)
        self.assertAlmostEqual(result["nDCG@2"], 1 / (3 * math.log2(3) + 1))

    def test_baseline_report_preserves_frozen_order_and_language_groups(self):
        qrels = {"a": {"grade": 2}}
        queries = [{"query_id": "x-en", "qrels": qrels}, {"query_id": "x-zh", "qrels": qrels}]
        results = summarize(queries, [[("b", None), ("a", None)], [("a", None), ("b", None)]])
        self.assertEqual(results["queries"][0]["ranking"][0]["paper_id"], "b")
        self.assertEqual(results["macro"]["en"]["MRR@10"], 0.5)
        self.assertEqual(results["macro"]["zh"]["MRR@10"], 1)
        self.assertEqual(results["macro"]["all"]["MRR@10"], 0.75)

    def test_model_scores_are_finite_and_ties_use_canonical_paper_id(self):
        self.assertEqual(rank_scores(["b", "a", "c"], [0.9, 0.9, 0.3]), [
            ("a", 0.9), ("b", 0.9), ("c", 0.3),
        ])
        with self.assertRaises(ValueError):
            rank_scores(["b"], [float("nan")])

    def test_checkpoint_report_distinguishes_partial_from_pending_evaluation(self):
        spec = {"role": "embedding", "weight": "model.safetensors", "weight_bytes": 4}
        with tempfile.TemporaryDirectory() as temp:
            checkpoints = Path(temp)
            model = checkpoints / "demo"
            model.mkdir()
            (model / "model.safetensors.partial").write_bytes(b"abc")
            before = checkpoint_status(checkpoints, "demo", spec)
            self.assertEqual(before["status"], "pending_checkpoint")
            self.assertEqual(before["downloaded_checkpoint_bytes"], 3)
            (model / "model.safetensors").write_bytes(b"abcd")
            self.assertEqual(checkpoint_status(checkpoints, "demo", spec)["status"], "pending_evaluation")


if __name__ == "__main__":
    unittest.main()
