import io
import json
import re
import unittest
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from threading import Thread
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from pilot_search.__main__ import main
from pilot_search.graph import SemOpenAlexClient
from pilot_search.identity import normalize_doi
from pilot_search.models import Candidate, GraphResult, Paper, PathEvidence
from pilot_search.results import rank_candidates
from pilot_search.search import search
from pilot_search.transport import DataSourceError
from pilot_search.web import create_server


FIXTURE = json.loads((Path(__file__).parent / "fixtures/time_series.json").read_text(encoding="utf-8"))
QUERY = FIXTURE["query"]
INFORMER = "https://semopenalex.org/work/W3177318507"
EXPECTED = "10.1016/j.artint.2023.103886"


@contextmanager
def replay_search(*, failing_anchors=(), fail_linking=False):
    def fetch_graph(endpoint, params, **kwargs):
        if endpoint != FIXTURE["graph_endpoint"]:
            raise AssertionError(endpoint)
        sparql = params["query"]
        if "VALUES ?doi" in sparql:
            if fail_linking:
                raise DataSourceError("Graph unavailable")
            return FIXTURE["doi_links"]
        anchor = re.search(r"<(https://semopenalex\.org/work/W\d+)> soa:hasAuthorship", sparql)[1]
        if anchor in failing_anchors:
            raise DataSourceError("Anchor lookup failed")
        return FIXTURE["neighbors"][anchor]

    with (
        patch("pilot_search.acemap.get_json", return_value=FIXTURE["acemap"]) as acemap,
        patch("pilot_search.graph.get_json", side_effect=fetch_graph) as graph,
    ):
        yield acemap, graph


@contextmanager
def local_demo():
    with create_server(0) as server:
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()


def post_search(base, payload):
    request = Request(
        base + "/api/search",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    return urlopen(request, timeout=5)


def candidate(identifier, title, doi=None, *, anchor=INFORMER, name="Shared Author"):
    return Candidate(
        Paper(identifier, title, doi=doi, authors=(name,)),
        (PathEvidence("Anchor", anchor, name, f"author/{name}", "topic/1", identifier),),
    )


class SearchTests(unittest.TestCase):
    def test_live_sample_replays_baseline_and_adds_papers_with_path_evidence(self):
        with replay_search() as (acemap, graph):
            result = search("  " + QUERY + "  ")

        endpoint, params = acemap.call_args.args
        self.assertEqual(endpoint, FIXTURE["acemap_endpoint"])
        self.assertEqual(params, {"keyword": QUERY, "order": "desc", "page": 1, "size": 10})
        self.assertEqual(
            [paper.id for paper in result.acemap_results],
            [row["id"] for row in FIXTURE["acemap"]["results"]],
        )
        self.assertEqual(result.acemap_results[0].doi, "10.1609/aaai.v35i12.17325")
        self.assertEqual(graph.call_count, 5)
        self.assertEqual(result.enhancement_status, "ok")
        related = {record.paper.doi: record for record in result.multi_hop_results}
        self.assertNotIn("10.48550/arxiv.2012.07436", related)
        self.assertIn("10.1016/j.knosys.2024.111463", related)
        self.assertNotIn("10.2139/ssrn.4671158", related)
        paths = related[EXPECTED].evidence
        self.assertTrue(any(
            path.anchor_graph_id == INFORMER
            and path.author_name == "Shanghang Zhang"
            and path.topic_id == "https://semopenalex.org/topic/T12205"
            and path.candidate_graph_id == "https://semopenalex.org/work/W4322588511"
            for path in paths
        ))
        for call in graph.call_args_list[1:]:
            sparql = call.args[1]["query"]
            self.assertIn("FILTER (?work NOT IN", sparql)
            self.assertIn("LIMIT 30", sparql)

    def test_selects_first_four_unique_linked_anchors_skipping_missing_dois(self):
        papers = (Paper("no-doi", "No DOI"),) + tuple(
            Paper(f"p{index}", f"Paper {index}", doi=f"10.1000/{index}")
            for index in range(8)
        )
        links = {paper.doi: f"https://semopenalex.org/work/W{index}"
                 for index, paper in enumerate(papers) if paper.doi}
        links[papers[2].doi] = links[papers[1].doi]
        del links[papers[3].doi]
        graph = SemOpenAlexClient()
        with (
            patch.object(graph, "_link_dois", return_value=links),
            patch.object(graph, "_neighbors", return_value=()) as neighbors,
        ):
            result = graph.enhance(papers, 4)
        self.assertCountEqual(
            [call.args[1].id for call in neighbors.call_args_list], ["p0", "p3", "p4", "p5"],
        )
        self.assertEqual(result, GraphResult((), "ok"))

    def test_skips_ambiguous_doi_links(self):
        doi = "10.1000/example"
        rows = [
            {"doi": {"value": "https://doi.org/" + doi}, "work": {"value": work}}
            for work in (INFORMER, "https://semopenalex.org/work/W2")
        ]
        with patch("pilot_search.graph.get_json", return_value={"results": {"bindings": rows}}) as get:
            result = SemOpenAlexClient().enhance((Paper("source", "Paper", doi),), 4)
        self.assertEqual(result, GraphResult((), "no_anchors"))
        self.assertEqual(get.call_count, 1)

    def test_search_with_no_doi_keeps_acemap_results(self):
        acemap = Mock()
        acemap.search.return_value = (Paper("no-doi", "No DOI"),)
        with patch("pilot_search.graph.get_json") as get:
            result = search(QUERY, acemap=acemap)
        get.assert_not_called()
        self.assertEqual(result.acemap_results, acemap.search.return_value)
        self.assertEqual(result.multi_hop_results, ())
        self.assertEqual(result.enhancement_status, "no_anchors")

    def test_graph_lookup_failure_preserves_baseline(self):
        for failure in (
            {"fail_linking": True},
            {"failing_anchors": FIXTURE["neighbors"]},
        ):
            with self.subTest(failure=failure), replay_search(**failure):
                result = search(QUERY)
            self.assertEqual(len(result.acemap_results), 10)
            self.assertEqual(result.multi_hop_results, ())
            self.assertEqual(result.enhancement_status, "unavailable")

    def test_partial_graph_failure_preserves_successful_paths(self):
        other_anchor = next(work for work in FIXTURE["neighbors"] if work != INFORMER)
        with replay_search(failing_anchors=(other_anchor,)):
            result = search(QUERY)
        self.assertEqual(result.enhancement_status, "partial")
        self.assertTrue(any(row.paper.doi == EXPECTED for row in result.multi_hop_results))

    def test_blank_query_fails_before_retrieval(self):
        acemap = Mock()
        with self.assertRaises(ValueError):
            search(" \t ", acemap=acemap)
        acemap.search.assert_not_called()

    def test_natural_language_is_forwarded_as_typed_and_output_limits_apply(self):
        acemap = Mock()
        graph = Mock()
        graph.enhance.return_value = GraphResult(tuple(
            candidate(f"c{index}", f"Candidate {index}")
            for index in range(12)
        ), "ok")
        acemap.search.return_value = tuple(Paper(f"b{index}", f"Baseline {index}") for index in range(10))
        text = "Transformer models for forecasting"
        result = search(f" {text} ", acemap=acemap, graph=graph)
        acemap.search.assert_called_once_with(text, 10)
        graph.enhance.assert_called_once_with(acemap.search.return_value, 4)
        self.assertEqual(result.acemap_results, acemap.search.return_value)
        self.assertEqual(len(result.multi_hop_results), 8)

    def test_doi_normalization_handles_url_case_and_prefix(self):
        self.assertEqual(normalize_doi(" https://doi.org/10.1000%2FAa "), "10.1000/aa")
        self.assertEqual(normalize_doi("DOI: 10.1000/Aa"), "10.1000/aa")
        self.assertIsNone(normalize_doi("https://other.example/10.1000/Aa"))


class RankingTests(unittest.TestCase):
    def test_title_match_prioritizes_forecasting_over_off_topic_neighbors(self):
        results = rank_candidates(QUERY, (), (
            candidate("anomaly", "Transformer models for anomaly detection"),
            candidate("forecast", "Long-sequence time-series forecasting"),
        ), 1)
        self.assertEqual([result.paper.id for result in results], ["forecast"])

    def test_merges_evidence_across_anchors_and_versions(self):
        preprint = candidate("arxiv", "Forecast with Transformers", "10.48550/arxiv.2001.23456")
        formal = candidate("published", "Forecast with Transformers", "10.1000/formal")
        second_anchor = candidate(
            "published", formal.paper.title, formal.paper.doi,
            anchor="https://semopenalex.org/work/W2", name="Another Author",
        )
        result, = rank_candidates(QUERY, (), (preprint, formal, second_anchor, formal), 8)
        self.assertEqual(result.paper.id, "published")
        self.assertEqual(len(result.evidence), 3)
        self.assertEqual({path.candidate_graph_id for path in result.evidence}, {"arxiv", "published"})


class EntrypointTests(unittest.TestCase):
    def test_cli_and_web_api_return_the_same_papers(self):
        with (
            patch("pilot_search.query.named_entities", return_value=()),
            replay_search(),
            local_demo() as base,
        ):
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(["search", QUERY]), 0)
            with post_search(base, {"query": QUERY}) as response:
                from_web = json.load(response)
            with urlopen(base + "/pilot", timeout=5) as response:
                html = response.read().decode("utf-8")
                self.assertIn("多跳搜索结果", html)
                self.assertRegex(html, r'<select id="slots">\s*<option value="spacy">')
                self.assertRegex(html, r'<select id="router">\s*<option value="rules">')
            for asset in ("/styles.css", "/app.js"):
                with urlopen(base + asset, timeout=5) as response:
                    self.assertTrue(response.read())
        from_cli = json.loads(output.getvalue())
        for result in (from_cli, from_web):
            self.assertGreaterEqual(result["analysis"].pop("elapsed_ms"), 0)
            self.assertEqual((result["analysis"]["slots"], result["analysis"]["router"]),
                             ("spacy", "rules"))
        self.assertEqual(from_cli, from_web)

    def test_default_page_contains_the_research_chat_and_the_pilot_link(self):
        with local_demo() as base:
            with urlopen(base, timeout=5) as response:
                home = response.read().decode("utf-8")
            self.assertIn('id="chat-form"', home)
            self.assertIn('id="search-form"', home)
            self.assertIn('href="/pilot"', home)
            with urlopen(base + "/research", timeout=5) as response:
                self.assertEqual(response.read().decode("utf-8"), home)
            with self.assertRaises(HTTPError) as missing:
                urlopen(base + "/campus-api.local.json", timeout=5)
            self.assertEqual(missing.exception.code, 404)

    def test_web_reports_invalid_input_and_acemap_failure(self):
        with patch("pilot_search.query.named_entities", return_value=()), local_demo() as base:
            for payload in ({"query": " "}, {"query": 123}, []):
                with self.subTest(payload=payload), self.assertRaises(HTTPError) as response:
                    post_search(base, payload)
                with response.exception as error:
                    self.assertEqual(error.code, 400)
                    self.assertIn("error", json.load(error))
            with (
                patch("pilot_search.acemap.get_json", side_effect=DataSourceError("failed")),
                self.assertRaises(HTTPError) as response,
            ):
                post_search(base, {"query": QUERY})
            with response.exception as error:
                self.assertEqual(error.code, 502)
                self.assertIn("Acemap", json.load(error)["error"])
