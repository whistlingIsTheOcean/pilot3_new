import csv
import gzip
import io
import json
import unittest
import zipfile
from pathlib import Path


REPOSITORY = Path(__file__).resolve().parents[1]


class RepositoryTests(unittest.TestCase):
    def test_assignment_requirements_are_present(self):
        requirements = (REPOSITORY / "pilot_project.md").read_text(encoding="utf-8")
        self.assertIn("# AI 3602 Pilot Project 期末项目先导作业", requirements)

    def test_project_plan_records_agreed_search_limits_and_date_boundary(self):
        plan = (REPOSITORY / "PLAN.md").read_text(encoding="utf-8")
        for decision in (
            "Acemap 前 10 条",
            "最多 4 篇",
            "最多 8 条",
            "`after 2024` 从 2024-01-01 起，包含当天",
            "`before 2024` 到 2024-12-31 截止，包含当天",
            "改动编写后用户认为有效可行时更新 PDF",
        ):
            with self.subTest(decision=decision):
                self.assertIn(decision, plan)

    def test_conceptnet_archive_contains_assertions_and_passes_integrity_check(self):
        archive_path = REPOSITORY / "conceptnet-assertions-5.7.0.csv.gz"
        with gzip.open(archive_path, "rb") as archive:
            assertion, relation, start, end, metadata = (
                archive.readline().decode("utf-8").split("\t")
            )
            self.assertTrue(assertion.startswith("/a/"))
            self.assertTrue(relation.startswith("/r/"))
            self.assertTrue(start.startswith("/c/"))
            self.assertTrue(end.startswith("/c/"))
            self.assertIsInstance(json.loads(metadata), dict)

            # Reading to EOF verifies the gzip checksum without extracting the archive.
            while archive.read(1024 * 1024):
                pass

    def test_cso_archive_contains_triples_and_passes_integrity_check(self):
        with zipfile.ZipFile(REPOSITORY / "CSO.3.5.csv.zip") as archive:
            self.assertIsNone(archive.testzip())
            with archive.open("CSO.3.5.csv") as member:
                with io.TextIOWrapper(member, encoding="utf-8", newline="") as data:
                    subject, predicate, obj = next(csv.reader(data))

        self.assertTrue(subject.startswith("<https://cso.kmi.open.ac.uk/topics/"))
        self.assertTrue(predicate.startswith("<http://cso.kmi.open.ac.uk/schema/cso#"))
        self.assertTrue(obj.startswith("<https://cso.kmi.open.ac.uk/topics/"))
