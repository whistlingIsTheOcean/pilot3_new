import importlib.util
import unittest
from dataclasses import replace

from pilot_search.graph.expansion import Anchor, Expansion, GraphPath
from pilot_search.models import Paper
from pilot_search.planning.paper_relations import relation_request, resolve_paper, same_author_papers
from pilot_search.workflow import ResearchService
from pilot_search.workflow.session import ResearchSession


PI0 = Paper("pi0", r"$\pi_0$: A Vision-Language-Action Flow Model for General Robot Control",
            publication_date="2024-10-31", author_ids=("author-one",), authors=("A. Author",),
            url="https://example.org/pi0", abstract="The paper models robot actions using flow matching.",
            topic_ids=("robotics",))
PUBLISHED = replace(PI0, id="published", title="π₀: A Vision-Language-Action Flow Model for General Robot Control",
                    publication_date="2025-06-21")
OLD = Paper("old", "Prior VLA work for robots from the same author", publication_date="2023-01-01", author_ids=("author-one",))
LATER = Paper("later", "New VLA work for robots from the same author", publication_date="2025-01-01", author_ids=("author-one",),
              topic_ids=("robotics",))
UNRELATED = Paper("unrelated", "A similar VLA paper", publication_date="2025-01-01", author_ids=("other-author",))
OTHER_TOPIC = Paper("other-topic", "Astronomy from the same author", publication_date="2025-01-01",
                    author_ids=("author-one",), topic_ids=("astronomy",))
LATER_VERSION = replace(LATER, id="later-version", doi="10.1234/version", publication_date="2025-05-03")
CITING = Paper("citing", "A later paper", publication_date="2025-07-01")
OPENVLA = Paper("openvla", "OpenVLA: A Vision-Language-Action Model", publication_date="2024-06-13")
OCTO = Paper("octo", "Octo: An Open-Source Generalist Robot Policy", publication_date="2024-05-20")
MENTION = Paper("mention", "VLA robot representations in OpenVLA", publication_date="2025-08-01")
MIRAGE = replace(PI0, id="mirage", title="MIRAGE: An Imaging Method", publication_date="2024-01-01",
                 topic_ids=("imaging",))
IMAGING = Paper("imaging", "A later imaging method", publication_date="2025-01-01",
                author_ids=("author-one",), topic_ids=("imaging",))
OTHER_MIRAGE = Paper("different", "MIRAGE: A Networking Dataset", publication_date="2025-01-01")


class ResearchAcemap:
    def __init__(self):
        self.calls = []

    def search(self, query, limit, **filters):
        self.calls.append((query, filters))
        if filters.get("author_ids"):
            return (UNRELATED, OLD, LATER, LATER_VERSION, OTHER_TOPIC, PUBLISHED, IMAGING)
        if "Flow Model" in query or query == "pi0":
            return (UNRELATED, PUBLISHED, PI0)
        if query.casefold() in ("mirage", MIRAGE.title.casefold()):
            return (MIRAGE, OTHER_MIRAGE)
        if query.startswith("OpenVLA"):
            return (OPENVLA, UNRELATED, MENTION)
        if query.casefold().startswith("octo"):
            return (OCTO, UNRELATED)
        return (UNRELATED,)


class ResearchGraph:
    def link(self, hits, limit):
        return tuple(Anchor(paper, f"https://semopenalex.org/work/W{index}", terms, index)
                     for index, (paper, terms) in enumerate(hits[:limit], 1))

    def expand(self, anchors, relations, **filters):
        if not anchors or "cited_by" not in relations:
            return Expansion()
        return Expansion((CITING,), (GraphPath(anchors[0].work_uri, CITING.id, "cited_by"),))


class PaperLookupTests(unittest.TestCase):
    def test_conference_version_wins_after_identity_resolution_but_explicit_doi_is_exact(self):
        from unittest.mock import Mock

        conference = Paper("conference", "Example Network", doi="10.1234/conf.11", publication_date="2024-08-01",
                           authors=("Same Author",), publication_kind="conference")
        preprint = replace(conference, id="preprint", doi="10.48550/arxiv.2311.00001",
                           publication_date="2023-11-01", publication_kind="preprint")
        acemap = Mock()
        acemap.search.return_value = (preprint, conference)
        for query, paper in (("《Example Network》", conference), (preprint.doi, preprint)):
            self.assertEqual(resolve_paper(acemap, None, relation_request(query), query, ()), paper)
    def test_combined_chinese_request_resolves_pi0_and_its_relation(self):
        query = "给我vla领域pi0以及其作者们的后续工作，时间不早于pi0"
        request = relation_request(query)
        self.assertEqual((request.name, request.relation, request.after_anchor), ("pi0", "shared_author", True))
        self.assertEqual(resolve_paper(ResearchAcemap(), None, request, query, ()), PI0)

    def test_author_candidates_are_checked_even_if_api_got_an_author_filter(self):
        acemap = ResearchAcemap()
        result = same_author_papers(acemap, PI0, earliest="2024-10-31")
        self.assertEqual({paper.id for paper in result.papers},
                         {OLD.id, LATER.id, LATER_VERSION.id, OTHER_TOPIC.id, IMAGING.id})
        self.assertEqual({path.via for path in result.paths}, {"author-one"})
        self.assertEqual(acemap.calls[0][1]["author_ids"], ("author-one",))

    def test_ambiguous_short_name_does_not_select_any_paper(self):
        query = "给我一篇论文比如mirage和他同作者的后续论文"
        request = relation_request(query)
        self.assertEqual(request.name, "mirage")
        self.assertTrue(request.same_topic)
        self.assertIsNone(resolve_paper(ResearchAcemap(), None, request, query, ()))


@unittest.skipUnless(importlib.util.find_spec("langgraph"), "research LangGraph dependency")
class FocusedWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.service = ResearchService(acemap=ResearchAcemap(), graph=ResearchGraph())
        self.session = ResearchSession(self.service)
        self.base = {"user_id": "a" * 32, "session_id": "b" * 32}

    def test_only_verified_shared_authors_after_the_anchor_are_returned(self):
        query = "给我vla领域pi0以及其作者们的后续工作，时间不早于pi0"
        result = self.session.request("chat", {**self.base, "query": query})
        run = result["run"]
        self.assertEqual([paper["id"] for paper in run["acemap_results"]], [PI0.id])
        self.assertEqual([paper["id"] for paper in run["multi_hop_results"]], [LATER.id])
        self.assertEqual(run["plan"]["date_from"], PI0.publication_date)
        self.assertEqual({(path["candidate_id"], path["relation"]) for path in run["pool"]["paths"]},
                         {(LATER.id, "shared_author_topic")})
        self.assertEqual(run["pool"]["paths"][0]["topic_phrase"], "vision-language-action")

    def test_ordinal_author_follow_up_uses_topic_ids_and_keeps_explicit_date(self):
        first = self.session.request("chat", {**self.base, "query": "pi0这篇论文呢"})["run"]
        found = self.session.request("chat", {
            **self.base, "run_id": first["run_id"], "query": "第一篇的作者们有哪些后续工作？2025年以后",
        })["run"]
        self.assertEqual(found["plan"]["date_from"], "2025-01-01")
        self.assertEqual([paper["id"] for paper in found["multi_hop_results"]], [LATER.id])
        self.assertEqual(found["pool"]["paths"][0]["topic_id"], "robotics")
        reranked = self.session.request("rerank", {**self.base, "run_id": found["run_id"]})["run"]
        self.assertEqual([paper["id"] for paper in reranked["acemap_results"]], [PI0.id])


    def test_ordinal_can_request_summary_and_citation_expansion_in_one_turn(self):
        first = self.session.request("chat", {**self.base, "query": "pi0这篇论文呢"})["run"]
        result = self.session.request("chat", {
            **self.base, "run_id": first["run_id"], "query": "第一篇讲了什么 有哪些后续工作？",
        })
        self.assertEqual(result["run"]["parent_run_id"], first["run_id"])
        self.assertEqual([paper["id"] for paper in result["run"]["multi_hop_results"]], [CITING.id])
        self.assertEqual({source["paper_id"] for source in result["answer"]["citations"]}, {PI0.id})
        answer = self.session.request("chat", {
            **self.base, "run_id": result["run"]["run_id"], "query": "第一篇讲了什么？",
        })
        self.assertNotIn("run", answer)
        self.assertEqual({source["paper_id"] for source in answer["answer"]["citations"]}, {PI0.id})

    def test_failed_lookup_preserves_the_current_result(self):
        result = self.session.request("chat", {
            **self.base, "query": "给我SHADOW这篇vla领域论文，以及和他共享作者的论文",
        })
        self.assertNotIn("run", result)
        self.assertIn("未能唯一确认", result["reply"])

    def test_mentions_are_only_returned_for_a_mention_request(self):
        citations = self.session.request("chat", {**self.base, "query": "OpenVLA的后续工作的VLA有哪些"})
        self.assertEqual(citations["run"]["multi_hop_results"], ())
        found = self.session.request("chat", {**self.base, "query": "给我提到《OpenVLA》的VLA论文"})
        self.assertEqual([paper["id"] for paper in found["run"]["multi_hop_results"]], [MENTION.id])
        self.assertEqual([path["relation"] for path in found["run"]["pool"]["paths"]], ["mentions_work"])
        self.assertIn("引用关系未核实", found["reply"])

    def test_named_anchor_remains_visible_without_verified_relations(self):
        for entrypoint in ("search", "chat"):
            for query in ("帮我找Octo和后续的vla论文", "找《Octo》以及后续的vision language action论文"):
                with self.subTest(entrypoint=entrypoint, query=query):
                    found = self.session.request(entrypoint, {**self.base, "query": query})
                    run = found["run"]
                    self.assertEqual([paper["id"] for paper in run["acemap_results"]], [OCTO.id])
                    self.assertEqual(run["plan"]["date_from"], OCTO.publication_date)
                    self.assertEqual(run["multi_hop_results"], ())
                    self.assertEqual(run["pool"]["paths"], ())

    def test_full_title_continues_author_topic_and_date_request_after_clarification(self):
        result = self.session.request("chat", {
            **self.base, "query": "给我一篇论文比如mirage和他同作者的后续论文，2025年以后",
        })
        self.assertNotIn("run", result)
        found = self.session.request("chat", {**self.base, "query": f"《{MIRAGE.title}》"})["run"]
        self.assertEqual(found["plan"]["date_from"], "2025-01-01")
        self.assertEqual([paper["id"] for paper in found["acemap_results"]], [MIRAGE.id])
        self.assertEqual([paper["id"] for paper in found["multi_hop_results"]], [IMAGING.id])
