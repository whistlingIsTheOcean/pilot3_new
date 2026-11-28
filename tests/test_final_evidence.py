import unittest
from dataclasses import replace

from pilot_search.answer import generate
from pilot_search.evidence import ContentDocument, check_conditions, get_paper_evidence, validate_citations
from pilot_search.evidence.open_access import ArticleParser
from pilot_search.models import Paper
from pilot_search.transport import DataSourceError


def paper(identifier, abstract=None):
    return Paper(identifier, f"Forecasting study {identifier}", doi=f"10.1234/{identifier}", abstract=abstract)


class EvidenceTests(unittest.TestCase):
    def test_body_reader_prefers_method_subsections_and_preserves_source_offsets(self):
        parser = ArticleParser()
        parser.feed("""<article><h1>Robot control</h1><p>Generalization is difficult.</p>
          <h2>III Method</h2><h3>III-A Image encoder</h3><p>We train the encoder with adaptation.</p>
          <h3>III-B Action head</h3><p>We use a diffusion head for the action policy.</p>
          <h2>IV Baselines</h2><h3>Implementation details</h3><p>The baseline learns an unrelated method.</p>
        </article>""")
        body = parser.document("https://arxiv.org/html/2410.14974")
        result = get_paper_evidence((paper("a", "We discuss models and methods."),), "用了什么方法",
                                    fetch_content=lambda _: (body,), prefer_full_text=True, method_focus=True,
                                    snippets_per_paper=2)
        self.assertEqual({snippet.section_title for snippet in result.snippets}, {"III-A Image encoder", "III-B Action head"})
        for snippet in result.snippets:
            self.assertEqual(snippet.kind, "full_text")
            self.assertEqual(snippet.text, body.text[snippet.start:snippet.end])

    def test_abstract_and_full_text_retain_source_offsets_and_stable_ids(self):
        primary = paper("a", "  背景介绍。\nThe benchmark measures accuracy.  ")
        text = "First, the study introduces the method.\n\n  The model was tested with 20% missing values. "
        document = ContentDocument("https://example.org/a.txt", text)

        def fetch(selected):
            self.assertEqual(selected, primary)
            return (document,)

        question = "What are the results with missing values?"
        evidence = get_paper_evidence((primary,), question, fetch_content=fetch)
        best = evidence.snippets[0]
        self.assertEqual(best.kind, "full_text")
        self.assertEqual(best.paper_id, "a")
        self.assertEqual(best.source_url, document.source_url)
        self.assertEqual(best.text, "The model was tested with 20% missing values.")
        self.assertEqual(document.text[best.start:best.end], best.text)
        self.assertEqual(evidence.unavailable, ())
        recited = get_paper_evidence((primary,), "benchmark accuracy", fetch_content=fetch, snippets_per_paper=8)
        self.assertIn(best, recited.snippets)
        for snippet in recited.snippets:
            if snippet.kind == "abstract":
                self.assertEqual(snippet.source_url, "https://doi.org/10.1234/a")
                self.assertEqual(primary.abstract[snippet.start:snippet.end], snippet.text)

    def test_validator_rejects_foreign_citations_and_changed_offsets(self):
        evidence = get_paper_evidence((paper("a", "Forecasting was tested."), paper("b")), "forecasting")
        cited = next(snippet for snippet in evidence.snippets if snippet.paper_id == "a")
        self.assertEqual(validate_citations(evidence, [cited.evidence_id] * 2), (cited,))
        with self.assertRaises(ValueError):
            validate_citations(evidence, [cited.evidence_id], allowed_paper_ids=("b",))
        with self.assertRaises(ValueError):
            validate_citations(evidence, ["a fake citation"])
        edited = replace(cited, start=cited.start + 1, end=cited.end + 1)
        with self.assertRaises(ValueError):
            validate_citations(replace(evidence, snippets=(edited,)), [edited.evidence_id])

    def test_condition_status_requires_paper_local_body_evidence(self):
        trials = (
            paper("a", "We measure robustness by randomly removing 20% of observations."),
            paper("b", "We evaluated complete data only and ran no missing-value evaluation."),
            paper("c", "We preprocess missing values by imputation."),
            paper("d", None),
            paper("e", "The method uses a neural network."),
        )
        condition = "Evaluated robustness to missing values"

        def complete(system, payload):
            self.assertIn("Condition assessment protocol v1", system)
            checks = payload["checks"]
            self.assertEqual([check["check_id"] for check in checks], [0, 1, 2, 4])
            first_ids = [row["evidence"][0]["evidence_id"] for row in checks]
            return {"assessments": [
                {"check_id": 0, "status": "satisfied", "evidence_ids": [first_ids[0]],
                 "reason": "The text documents an experiment on missing observations."},
                {"check_id": 1, "status": "not_satisfied", "evidence_ids": [first_ids[1]],
                 "reason": "The text explicitly excludes missing-value experiments."},
                {"check_id": 2, "status": "insufficient_evidence", "evidence_ids": [first_ids[2]],
                 "reason": "The text describes imputation."},
                {"check_id": 4, "status": "satisfied", "evidence_ids": [first_ids[0]],
                 "reason": "Misattributed evidence."},
            ]}

        results = check_conditions(trials, (condition,), complete=complete)
        self.assertEqual([result.status for result in results], [
            "satisfied", "not_satisfied", "insufficient_evidence", "insufficient_evidence",
            "insufficient_evidence",
        ])
        self.assertEqual(results[0].citations[0].evidence_id, results[0].evidence_ids[0])
        self.assertEqual(results[2].citations[0].paper_id, "c")
        self.assertEqual(results[3].evidence_ids, ())
        self.assertEqual(results[4].evidence_ids, ())

    def test_fetch_failure_preserves_abstract_or_reports_missing_content(self):
        def fetch(_):
            raise DataSourceError("document unavailable")

        evidence = get_paper_evidence((paper("a", "An abstract."), paper("b")), "anything", fetch_content=fetch)
        self.assertEqual([entry.paper_id for entry in evidence.unavailable], ["b"])
        self.assertIn("失败", evidence.unavailable[0].reason)
        self.assertTrue(any(snippet.kind == "abstract" for snippet in evidence.snippets))

    def test_later_condition_batch_failure_preserves_completed_assessments(self):
        calls = []

        def complete(system, payload):
            calls.append(payload)
            if len(calls) > 1:
                raise DataSourceError("condition model unavailable")
            return {"assessments": [{
                "check_id": row["check_id"], "status": "satisfied",
                "evidence_ids": [row["evidence"][0]["evidence_id"]], "reason": "States the test.",
            } for row in payload["checks"]]}

        papers = tuple(paper(str(index), "We test robustness under missing values.") for index in range(8))
        results = check_conditions(papers, ("Tested robustness",), complete=complete)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(results), 8)
        self.assertEqual(results[0].status, "satisfied")
        self.assertEqual(results[-1].status, "insufficient_evidence")
        self.assertIn("模型暂不可用", results[-1].reason)


class AnswerTests(unittest.TestCase):
    def test_answer_validates_citations_and_verifies_claims_against_their_quotes(self):
        evidence = get_paper_evidence((
            paper("a", "A uses four attention heads."),
            paper("b", "B uses two attention heads."),
        ), "How do attention heads compare?")
        source_a, source_b = (snippet for snippet in evidence.snippets if snippet.kind == "abstract")
        claim = "A uses more attention heads than B."
        bad = "A uses sixteen attention heads."
        calls = []

        def complete(system, payload):
            calls.append(system)
            if system.startswith("Evidence answer protocol"):
                return {"claims": [
                    {"text": claim, "citation_ids": [source_a.evidence_id, source_b.evidence_id]},
                    {"text": bad, "citation_ids": [source_a.evidence_id]},
                    {"text": "Paper C is stronger.", "citation_ids": ["ev_fake"]},
                    {"text": "An uncited claim.", "citation_ids": []},
                ]}
            self.assertEqual(system.split(".")[0], "Evidence claim verification protocol v1")
            self.assertEqual([check["claim"] for check in payload["checks"]], [claim, bad])
            self.assertEqual(
                {entry["paper_id"] for entry in payload["checks"][0]["evidence"]}, {"a", "b"},
            )
            return {"verdicts": [
                {"check_id": 0, "supported": True},
                {"check_id": 1, "supported": False},
            ]}

        answer = generate("How do attention heads compare?", evidence, complete=complete)
        self.assertEqual(len(calls), 2)
        self.assertIn(claim, answer.text)
        self.assertNotIn(bad, answer.text)
        self.assertEqual(answer.citations, (source_a, source_b))
        self.assertEqual(len(answer.claims), 1)
        self.assertTrue(answer.missing_evidence)

    def test_answer_returns_scoped_refinement_for_a_real_gap(self):
        evidence = get_paper_evidence((paper("a"),), "Robustness to missing values")

        def complete(system, payload):
            return {"claims": [], "missing_evidence": ["实验细节缺失。"], "refinement": {
                "query": "robustness experiments", "paper_ids": ["a"], "reason": "Find the experiments.",
            }}

        answer = generate("缺失值鲁棒性如何？", evidence, complete=complete)
        self.assertEqual(answer.citations, ())
        self.assertIn("实验细节缺失。", answer.missing_evidence)
        self.assertEqual(answer.refinement.paper_ids, ("a",))
        self.assertEqual(answer.refinement.query, "robustness experiments")

    def test_answer_rejects_refinement_targets_outside_selection(self):
        evidence = get_paper_evidence((paper("a", "We compare benchmark splits."),), "benchmarks")

        def complete(system, payload):
            return {"claims": [], "refinement": {
                "query": "benchmarks", "paper_ids": ["foreign"], "reason": "Find the experiment.",
            }}

        answer = generate("Which benchmark?", evidence, complete=complete)
        self.assertIsNone(answer.refinement)
        self.assertTrue(answer.missing_evidence)

    def test_without_model_fallback_only_displays_verbatim_excerpts(self):
        evidence = get_paper_evidence((paper("a", "The benchmark uses two datasets."), paper("b")), "datasets")
        answer = generate("Which datasets?", evidence)
        self.assertEqual(len(answer.claims), 1)
        self.assertEqual(answer.claims[0].text, answer.citations[0].text)
        self.assertEqual(answer.citations[0].paper_id, "a")
        self.assertTrue(answer.missing_evidence)
        self.assertIn("《b》暂缺可核验的摘要或正文", answer.text)

    def test_model_rejection_preserves_labeled_source_excerpt(self):
        evidence = get_paper_evidence((paper("a", "The method transfers across robots."),), "What does it solve?")

        def complete(system, payload):
            if system.startswith("Evidence answer protocol"):
                self.assertEqual(payload["papers"], [
                    {"paper_id": "a", "title": "Robot learning", "pane": "multi_hop", "position": 1},
                ])
                return {"claims": [{"text": "It works on every robot.",
                                    "citation_ids": [payload["evidence"][0]["evidence_id"]]}]}
            return {"verdicts": [{"check_id": 0, "supported": False}]}

        answer = generate("多跳栏第一篇解决什么问题？", evidence, complete=complete,
                          paper_context={"a": {"title": "Robot learning", "pane": "multi_hop", "position": 1}})
        self.assertTrue(answer.extractive)
        self.assertIn("The method transfers across robots.", answer.text)
        self.assertNotIn("every robot", answer.text)


if __name__ == "__main__":
    unittest.main()
