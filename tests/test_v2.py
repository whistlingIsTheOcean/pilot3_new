import unittest
from unittest.mock import Mock, patch

from pilot_search.models import AuthorOption, Candidate, GraphResult, Paper
from pilot_search.planning.methods import discover, task_records
from pilot_search.query import analyze
from pilot_search.query.experiments import ModelUnavailable
from pilot_search.search import search


def paper(identifier, day=None, *authors, complete=True):
    return Paper(identifier, identifier, publication_date=day,
                 author_ids=authors, authorship_complete=complete)


class ParsingTests(unittest.TestCase):
    def test_extracts_agreed_inclusive_year_boundaries(self):
        parsed = analyze("Find papers on VLA published after 2024 before 2024").intent
        self.assertEqual(parsed.topic, "VLA")
        self.assertEqual((parsed.date_from, parsed.date_to), ("2024-01-01", "2024-12-31"))
        with self.assertRaisesRegex(ValueError, "起点"):
            analyze("VLA after 2025 before 2024")
        with self.assertRaisesRegex(ValueError, "无效"):
            analyze("VLA after 2024-11-31")

    def test_authorship_and_discovery_routes(self):
        latest = analyze("latest works of andreu karparthy").intent
        self.assertEqual((latest.kind, latest.topic, latest.sort), ("author_works", "", "latest"))
        self.assertEqual(latest.authors[0].name, "andreu karparthy")
        exclusion = analyze("world model not from Lecun").intent
        self.assertEqual((exclusion.kind, exclusion.topic), ("paper_search", "world model"))
        self.assertEqual(exclusion.authors[0].role, "exclude")
        method = analyze("How can neural networks deal with temporal information?").intent
        self.assertEqual((method.kind, method.task, method.method_hint),
                         ("method_discovery", "temporal information", "neural networks"))

    def test_topic_can_follow_an_author_before_an_exclusion(self):
        intent = analyze("Papers by Jane Doe on VLA and not by John Smith").intent
        self.assertEqual((intent.kind, intent.topic), ("paper_search", "VLA"))
        self.assertEqual([(author.role, author.name) for author in intent.authors],
                         [("include", "Jane Doe"), ("exclude", "John Smith")])

    def test_slot_assistance_and_router_are_independent(self):
        text = "world models with Yann LeCun as an author"
        start = text.index("Yann LeCun")
        with (
            patch("pilot_search.query.named_entities", return_value=(("PERSON", start, start + len("Yann LeCun")),)),
            patch("pilot_search.query.classify", return_value={"paper_search": 0.9}),
        ):
            rules_only = analyze(text, slots="rules")
            default = analyze(text)
            assisted = analyze(text, slots="spacy", router="bart")
        self.assertFalse(rules_only.intent.authors)
        self.assertEqual((default.slots, default.router), ("spacy", "rules"))
        self.assertEqual(default.intent.authors[0].name, "Yann LeCun")
        self.assertEqual(assisted.intent.authors[0].name, "Yann LeCun")
        self.assertEqual((assisted.slots, assisted.router), ("spacy", "bart"))

    def test_model_fallback_is_explicit(self):
        with patch("pilot_search.query.classify", side_effect=ModelUnavailable("unavailable")):
            result = analyze("VLA papers", slots="rules", router="bart")
        self.assertEqual(result.router, "rules")
        self.assertEqual(result.notices, ("unavailable",))

    def test_bart_cannot_route_a_topic_and_date_to_method_discovery(self):
        scores = {"paper_search": 0.092, "author_works": 0.140, "method_discovery": 0.768}
        with patch("pilot_search.query.classify", return_value=scores):
            result = analyze("VLA models after 2024", router="bart")
        self.assertEqual(result.bart_intent, "method_discovery")
        self.assertEqual(result.bart_scores, scores)
        self.assertEqual(result.intent.kind, "paper_search")
        self.assertEqual(result.intent.date_from, "2024-01-01")
        self.assertIsNone(result.intent.task)
        self.assertTrue(result.notices)

    def test_explicit_paper_goal_has_priority_over_bart(self):
        with patch("pilot_search.query.classify", return_value={"method_discovery": 0.99}):
            result = analyze("Find papers on algorithms for image segmentation", router="bart")
        self.assertEqual(result.intent.kind, "paper_search")

    def test_bart_can_route_an_explicit_method_request_with_a_date(self):
        scores = {"method_discovery": 0.557, "paper_search": 0.440, "author_works": 0.003}
        with patch("pilot_search.query.classify", return_value=scores):
            result = analyze(
                "I need a technique to predict sensor readings after 2024.", router="bart",
            )
        self.assertEqual(result.intent.kind, "method_discovery")
        self.assertEqual(result.intent.date_from, "2024-01-01")
        self.assertNotIn("2024", result.intent.task)

    def test_month_slot_requires_the_date_span_and_its_cue(self):
        text = "transformer papers published March 2024"
        start = text.index("March")
        with patch("pilot_search.query.named_entities", return_value=(("DATE", start, len(text)),)):
            intent = analyze(text, slots="spacy").intent
        self.assertEqual((intent.topic, intent.date_from, intent.date_to),
                         ("transformer papers", "2024-03-01", "2024-03-31"))


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.acemap = Mock()
        self.graph = Mock()
        self.graph.enhance.return_value = GraphResult((), "ok")

    def test_dates_apply_to_both_groups_and_latest_sorts_each(self):
        self.acemap.search.return_value = (
            paper("first-day", "2024-01-01"), paper("last-day", "2024-12-31"),
            paper("old", "2023-12-31"), paper("no-date"), paper("new", "2025-01-01"),
        )
        related = (paper("march", "2024-03-02"), paper("june", "2024-06-21"),
                   paper("unknown"), paper("too-new", "2025-01-01"))
        self.graph.enhance.return_value = GraphResult(tuple(Candidate(item, ()) for item in related), "ok")

        result = search("latest VLA models after 2024 before 2024", acemap=self.acemap, graph=self.graph)

        self.acemap.search.assert_called_once_with(
            "vision-language-action models", 10, page=1, years=(2024, 2024), latest=True,
        )
        self.assertEqual([row.id for row in result.acemap_results], ["last-day", "first-day"])
        self.assertEqual([row.paper.id for row in result.multi_hop_results], ["june", "march"])
        self.assertEqual(self.graph.enhance.call_args.args[0], result.acemap_results)
        self.assertTrue(any("Acemap 主结果" in notice and "日期无法核验" in notice for notice in result.notices))
        self.assertTrue(any("多跳结果" in notice and "日期无法核验" in notice for notice in result.notices))

    def test_vla_keeps_its_topic_when_bart_suggests_method_discovery(self):
        self.acemap.search.return_value = (paper("vla", "2024-01-01"),)
        with (
            patch("pilot_search.query.classify", return_value={"method_discovery": 0.768}),
            patch("pilot_search.planning.discover") as discover,
        ):
            result = search("VLA models after 2024", acemap=self.acemap, graph=self.graph, router="bart")
        discover.assert_not_called()
        self.assertFalse(result.plan.method_paths)
        self.acemap.search.assert_called_once_with(
            "vision-language-action models", 10, page=1, years=(2024, 9999),
        )

    def test_exclusion_checks_all_main_authors_but_allows_them_in_graph(self):
        self.acemap.find_authors.return_value = (AuthorOption("excluded", "Yann LeCun"),)
        self.acemap.search.return_value = (
            paper("excluded-coauthor", None, "first-author", "excluded"),
            paper("valid", None, "first-author"),
            paper("unknown-authors", None, "first-author", complete=False),
        )
        self.graph.enhance.return_value = GraphResult((
            Candidate(paper("graph-excluded", None, "excluded"), ()),
        ), "ok")
        result = search("world model not by Yann LeCun", acemap=self.acemap, graph=self.graph)
        self.assertEqual([item.id for item in result.acemap_results], ["valid"])
        self.assertEqual([item.paper.id for item in result.multi_hop_results], ["graph-excluded"])
        self.assertTrue(any("作者条件无法核验" in notice for notice in result.notices))
        self.assertTrue(any("作者条件仅用于 Acemap 主结果" in notice for notice in result.notices))

    def test_inclusion_limited_to_main_list_and_checks_pagination(self):
        self.acemap.find_authors.return_value = (AuthorOption("required", "Jane Doe"),)
        first_page = tuple(paper(f"imposter{i}", None, "other") for i in range(10))
        self.acemap.search.side_effect = [first_page, (paper("valid", None, "required"),)]
        self.graph.enhance.return_value = GraphResult((Candidate(paper("neighbor", None, "other"), ()),), "ok")
        result = search("world model by Jane Doe", acemap=self.acemap, graph=self.graph)
        self.assertEqual(self.acemap.search.call_args.kwargs["page"], 2)
        self.assertEqual(self.acemap.search.call_args.kwargs["author_ids"], ("required",))
        self.assertEqual(result.acemap_results[0].id, "valid")
        self.assertEqual(result.multi_hop_results[0].paper.id, "neighbor")

    def test_same_name_authors_offer_work_samples_before_search(self):
        self.acemap.find_authors.return_value = (
            AuthorOption("A1", "Andrej Karpathy"), AuthorOption("A2", "Andrej Karpathy")
        )
        self.acemap.search.side_effect = lambda q, limit, **kw: (
            paper("Work of " + kw["author_ids"][0], "2024-12-01", kw["author_ids"][0]),
        )
        text = "latest works of andreu karparthy"
        unresolved = search(text, acemap=self.acemap, graph=self.graph)
        selection, = unresolved.plan.author_selections
        self.assertEqual([(x.id, x.work_title) for x in selection.options],
                         [("A1", "Work of A1"), ("A2", "Work of A2")])
        self.assertFalse(unresolved.acemap_results)
        self.graph.enhance.assert_not_called()
        resolved = search(text, author_choices={"0": "A2"}, acemap=self.acemap, graph=self.graph)
        self.assertEqual(resolved.acemap_results[0].author_ids, ("A2",))
        with self.assertRaisesRegex(ValueError, "不在"):
            search(text, author_choices={"0": "invented"}, acemap=self.acemap, graph=self.graph)


class DiscoveryTests(unittest.TestCase):
    def test_expanded_tasks_have_distinct_provenance(self):
        tasks = task_records()
        self.assertGreaterEqual(len(tasks), 100)
        self.assertGreaterEqual(sum(len(task["methods"]) for task in tasks), 1000)
        self.assertEqual(len(tasks), len({task["id"] for task in tasks}))
        statements = set()
        for task in tasks:
            with self.subTest(task=task["id"]):
                self.assertTrue(task["methods"])
                self.assertEqual(len(task["methods"]), len({edge["id"] for edge in task["methods"]}))
                for edge in task["methods"]:
                    self.assertIn(edge["relation"], ("usesMethod", "solvesTask"))
                    self.assertRegex(edge["statement"], r"^\d+$")
                    self.assertRegex(edge["paper"], r"^W\d+$")
                    self.assertRegex(edge["source_member"], r"^csv_release/cskg_data_\d+\.csv$")
                    self.assertNotIn(edge["statement"], statements)
                    statements.add(edge["statement"])

    def test_semantic_anchoring_rejects_weak_or_ambiguous_matches(self):
        for scores in ((0.584, 0.549, 0.564), (0.68, 0.55, 0.66)):
            scores += (0.45,) * (len(task_records()) - len(scores))
            with (
                self.subTest(scores=scores),
                patch("pilot_search.planning.methods._semantic_scores", return_value=scores),
            ):
                queries, paths, notices = discover("VLA models")
                self.assertEqual(queries, ("VLA models",))
                self.assertEqual(paths, ())
                self.assertIn("子集", notices[-1])

    def test_semantic_anchoring_accepts_a_related_paraphrase(self):
        scores = (0.540, 0.728, 0.686)
        scores += (0.45,) * (len(task_records()) - len(scores))
        with patch(
            "pilot_search.planning.methods._semantic_scores", return_value=scores,
        ):
            _, paths, _ = discover("assign a class to each pixel of a photograph")
        self.assertEqual(paths[0].task_id, "image_segmentation")

    def test_verified_task_paths_have_source_statements_and_works(self):
        for description, task, expected in (
            ("temporal information", "time_series_forecasting", "LSTM"),
            ("image segmentation", "image_segmentation", "U-Net"),
            ("translate between languages", "machine_translation", "Sequence-to-sequence neural model"),
            ("speech to text", "automatic_speech_recognition", "Neural transducer"),
            ("predict missing links", "link_prediction", "Community-driven graph convolutional network"),
        ):
            with self.subTest(task=task):
                terms, paths, notices = discover(description, semantic=False)
                self.assertEqual(paths[0].task_id, task)
                self.assertEqual(paths[0].method, expected)
                self.assertTrue(paths[0].statement_id.isdecimal())
                self.assertTrue(paths[0].paper_url.startswith("https://openalex.org/W"))
                self.assertIn(expected, terms[1])
                self.assertIn("关键词", notices[-1])

    def test_method_queries_expand_end_to_end(self):
        acemap = Mock()
        graph = Mock()
        acemap.search.return_value = ()
        graph.enhance.return_value = GraphResult((), "no_anchors")
        result = search("What methods are effective for image segmentation?", acemap=acemap,
                        graph=graph, semantic=False)
        self.assertEqual(result.analysis.intent.kind, "method_discovery")
        self.assertEqual(result.plan.method_paths[0].method, "U-Net")
        self.assertIn("U-Net image segmentation", [c.args[0] for c in acemap.search.call_args_list])

    def test_expanded_tasks_use_actual_csv_relations(self):
        for task_name, task_id in (
            ("traffic flow prediction", "traffic_flow_prediction"),
            ("visual question answering", "visual_question_answering"),
            ("knowledge graph completion", "knowledge_graph_completion"),
        ):
            with self.subTest(task=task_name):
                _, paths, _ = discover(task_name, semantic=False)
                self.assertTrue(paths)
                self.assertTrue(all(path.task_id == task_id for path in paths))
                self.assertTrue(all(path.paper_url.startswith("https://openalex.org/W") for path in paths))
        _, unsupported, _ = discover("time series imputation", semantic=False)
        self.assertTrue(all(path.task_id != "time_series_forecasting" for path in unsupported))
