import hashlib
import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class SubmissionDocsTests(unittest.TestCase):
    def test_submission_graph_payload_matches_published_checksums(self):
        snapshot = ROOT / "data" / "semopenalex"
        manifest = json.loads((snapshot / "manifest.json").read_bytes())
        results = json.loads((snapshot / "topic" / "results.json").read_bytes())
        checksums = {name: manifest["files"][name] for name in ("graph.json", "papers.json")}
        checksums["topic/embeddings.json"] = results["artifact_sha256"]
        for name, expected in checksums.items():
            self.assertEqual(hashlib.sha256((snapshot / name).read_bytes()).hexdigest(), expected, name)

    def test_ai_report_records_two_interactions_per_course_item(self):
        report = (ROOT / "AI使用说明报告.md").read_text(encoding="utf-8")
        sections = re.split(r"^## \d+\. ", report, flags=re.MULTILINE)[1:]
        self.assertEqual(len(sections), 9)
        for section in sections:
            with self.subTest(section=section.splitlines()[0]):
                self.assertIn("**交互摘录。**", section)
                self.assertIn("**另一组问答：", section)
                if "**同题下还问过：**" in section:
                    self.assertRegex(section, r"\*\*同题下还问过：\*\*.*；")
                self.assertNotRegex(section, r"\bsk-[A-Za-z0-9_-]{16,}")

    def test_readme_links_to_the_maintained_walkthrough(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        current = readme.split("<!-- CONSOLIDATED_REFERENCE_ARCHIVE -->", 1)[0]
        self.assertIn("(提交导览.md#2-按场景验收)", current)
        self.assertIn("(提交导览.md#h-选下一篇读什么)", current)

    def test_guide_has_setup_before_demo_and_demo_before_architecture(self):
        guide = (ROOT / "提交导览.md").read_text(encoding="utf-8")
        setup, demo, flow = (guide.index(f"## {n}.") for n in (1, 2, 3))
        self.assertIn("--setup-only", guide[setup:demo])
        self.assertIn("--models bge-m3", guide[setup:demo])
        self.assertEqual(re.findall(r"^### ([A-H])\. ", guide[demo:flow], re.MULTILINE), list("ABCDEFGH"))
        self.assertIn("只问入选论文", guide[demo:flow])
        self.assertIn("```mermaid", guide[flow:])
