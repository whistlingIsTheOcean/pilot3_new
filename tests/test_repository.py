import csv
import gzip
import io
import json
import re
import unittest
import zipfile
from pathlib import Path


REPOSITORY = Path(__file__).resolve().parents[1]
WHEELHOUSE = REPOSITORY / ".models" / "wheels"


class RepositoryTests(unittest.TestCase):
    @unittest.skipUnless(
        any(WHEELHOUSE.glob("torch-*.whl")), "offline wheels are included in the submission bundle",
    )
    def test_offline_wheelhouse_has_every_pinned_package(self):
        requirements = (REPOSITORY / "requirements-models.txt").read_text(encoding="utf-8")
        pinned = {
            tuple(line.split("=="))
            for line in requirements.splitlines()
            if line and not line.startswith("#")
        }
        pinned.update({("torch", "2.6.0+cpu"), ("en_core_web_sm", "3.8.0")})
        expected = {
            (re.sub(r"[-_.]+", "-", name.lower()), version) for name, version in pinned
        }
        available = set()
        for wheel in WHEELHOUSE.glob("*.whl"):
            name, version, *_ = wheel.stem.split("-")
            available.add((re.sub(r"[-_.]+", "-", name.lower()), version))
        self.assertLessEqual(expected, available)

    def test_offline_research_lock_includes_all_direct_dependencies(self):
        direct = (REPOSITORY / "requirements-research.txt").read_text(encoding="utf-8").splitlines()
        current = (REPOSITORY / "requirements-research-offline.txt").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(set(filter(None, direct)), set(current))

    @unittest.skipUnless(any(WHEELHOUSE.glob("langgraph-*.whl")), "research wheels are included in the offline bundle")
    def test_offline_wheelhouse_has_every_pinned_research_package(self):
        locked = (REPOSITORY / "requirements-research-offline.txt").read_text(encoding="utf-8")
        expected = {tuple(line.split("==")) for line in locked.splitlines() if line and not line.startswith("#")}
        available = {(parts[0].replace("_", "-"), parts[1]) for wheel in WHEELHOUSE.glob("*.whl")
                     if len(parts := wheel.stem.split("-")) >= 2}
        self.assertLessEqual(expected, available)

    def test_assignment_requirements_are_present(self):
        requirements = (REPOSITORY / "pilot_project.md").read_text(encoding="utf-8")
        self.assertIn("# AI 3602 Pilot Project 期末项目先导作业", requirements)

    @unittest.skipUnless((REPOSITORY / "PLAN.md").is_file(), "development plan is outside the submission")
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

    @unittest.skipUnless((REPOSITORY / "PLAN.md").is_file(), "development plan is outside the submission")
    def test_second_version_plan_records_result_rules_and_experiment_options(self):
        plan = (REPOSITORY / "PLAN.md").read_text(encoding="utf-8")
        _, heading, second_version = plan.partition("## 第二版计划\n")
        self.assertTrue(heading)
        for decision in (
            "| 日期区间 | 执行 | 执行 |",
            "| 包含指定作者 | 只保留该作者署名的论文 | 不应用作者包含条件 |",
            "| 排除指定作者 | 排除该作者署名的论文 | 不应用作者排除条件 |",
            "| `latest` | 按发表日期降序 | 按发表日期降序 |",
            "姓名和一篇关联作品",
            "槽位抽取和意图分类可以独立切换",
            "规则＋spaCy／规则",
            "解析耗时",
            "时序建模和另一个经核实有图谱路径的深度学习任务",
        ):
            with self.subTest(decision=decision):
                self.assertIn(decision, second_version)

    @unittest.skipUnless((REPOSITORY / "PLAN.md").is_file(), "development plan is outside the submission")
    def test_final_plan_records_shared_search_and_graph_workflows(self):
        plan = (REPOSITORY / "PLAN.md").read_text(encoding="utf-8")
        _, heading, final_plan = plan.partition("## 期末项目计划")
        self.assertTrue(heading)
        diagram = re.search(r"```mermaid\n(.*?)\n```", final_plan, re.DOTALL)
        self.assertIsNotNone(diagram)
        flow = diagram.group(1)
        for edge in (
            "LEFT --> S1", "CHAT --> ROUTE", "S3 --> REVIEW", "REQUERY --> S2",
            "PUBLISH --> RESULTS", "MEMORY -->", "EMBED -.-> S6",
        ):
            with self.subTest(edge=edge):
                self.assertIn(edge, flow)
        self.assertEqual(
            re.findall(r'^\| \*\*([1-8]) · ', final_plan, re.MULTILINE),
            list("12345678"),
        )
        for contract in (
            "保留左侧的结果和顺序",
            "优先在线查询 Acemap",
            "阶段 2–3 最多补查一轮",
            "阶段 8 的补查独立计数",
            "保留先导作业的多跳搜索",
            "`rerank_results(run_id, focus, constraints)`",
            "`get_paper_evidence(run_id, paper_ids, question)`",
            "同一张图、同一邻接归一化、边权和重启率",
            "`favorite_added`、`favorite_removed`",
            "`GraphEmbeddingIndex.neighbors(seed_ids, limit)`",
            "`/home/yuxuan/数据挖掘/MetaPath2Vec/`",
            "`/home/yuxuan/数据挖掘/召回-重排/`",
            "`/data/yuxuan/MetaPath2Vec/`",
        ):
            with self.subTest(contract=contract):
                self.assertIn(contract, final_plan)

        self.assertIn("[开发文档](DEVELOPMENT.md)", final_plan)
        development = (REPOSITORY / "DEVELOPMENT.md").read_text(encoding="utf-8")
        for heading in ("变量和函数命名", "模块边界", "接口约定", "验证与提交"):
            with self.subTest(heading=heading):
                self.assertIn(f"## {heading}", development)

    @unittest.skipUnless(
        (REPOSITORY / "conceptnet-assertions-5.7.0.csv.gz").is_file(),
        "optional ConceptNet archive is outside the submission",
    )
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

    @unittest.skipUnless(
        (REPOSITORY / "CSO.3.5.csv.zip").is_file(), "optional CSO archive is outside the submission",
    )
    def test_cso_archive_contains_triples_and_passes_integrity_check(self):
        with zipfile.ZipFile(REPOSITORY / "CSO.3.5.csv.zip") as archive:
            self.assertIsNone(archive.testzip())
            with archive.open("CSO.3.5.csv") as member:
                with io.TextIOWrapper(member, encoding="utf-8", newline="") as data:
                    subject, predicate, obj = next(csv.reader(data))

        self.assertTrue(subject.startswith("<https://cso.kmi.open.ac.uk/topics/"))
        self.assertTrue(predicate.startswith("<http://cso.kmi.open.ac.uk/schema/cso#"))
        self.assertTrue(obj.startswith("<https://cso.kmi.open.ac.uk/topics/"))
