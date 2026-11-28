import csv
import unittest
from collections import Counter

from pilot_search.planning.methods import METHODS_CSV
from scripts.build_cskg_subset import CATALOG, collect_records, read_catalog


class ExpandedCorpusTests(unittest.TestCase):
    def test_served_csv_contains_distinct_supported_pairs_from_the_four_shards(self):
        with METHODS_CSV.open(encoding="utf-8", newline="") as source:
            rows = list(csv.DictReader(source))
        self.assertGreaterEqual(len({row["task_id"] for row in rows}), 100)
        self.assertGreaterEqual(len(rows), 1000)
        self.assertEqual(len(rows), len({(row["task_id"], row["method_id"]) for row in rows}))
        self.assertEqual(len(rows), len({row["statement_id"] for row in rows}))
        self.assertEqual({row["source_member"] for row in rows}, {
            f"csv_release/cskg_data_{shard}.csv" for shard in (14, 15, 28, 29)
        })
        self.assertLessEqual(max(Counter(row["task_id"] for row in rows).values()), 12)
        catalog = read_catalog(CATALOG)
        for row in rows:
            self.assertEqual(catalog[row["source_task_id"]], (row["task_id"], row["task_family"]))
            self.assertRegex(row["paper_id"], r"^W\d+$")
            self.assertIn(row["relation"], ("usesMethod", "solvesTask"))

    def test_extractor_uses_predicate_direction_and_keeps_a_witness(self):
        def row(subj, relation, obj, statement, refs, support="2"):
            return dict(subj=subj, obj_prop=relation, obj=obj, triple_id=statement,
                        wasDerivedFrom=refs, support=support)

        rows = [
            row("lstm_network", "solvesTask", "time_series_prediction", "98", "{'W11', 'W9'}"),
            row("time_series_forecasting", "usesMethod", "lstm_network", "99", "{'W12'}", "1"),
            row("time_series_forecasting", "usesMethod", "cnn", "100", "{}"),
            row("time_series_forecasting", "usesMethod", "static_schedule", "101", "{'W13'}"),
        ]
        self.assertEqual(collect_records([("member.csv", rows)], read_catalog(CATALOG)), ((
            "time_series_forecasting", "time_series", "time_series_prediction",
            "lstm_network", "solvesTask", "98", "W11", 2, "member.csv",
        ),))
