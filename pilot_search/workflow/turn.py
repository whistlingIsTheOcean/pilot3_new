"""A shared interpretation for both entrances, before retrieval or evidence lookup."""

import re
from dataclasses import dataclass

from pilot_search.evidence import asks_for_full_text, asks_for_method
from pilot_search.planning.paper_relations import PaperRelationRequest, relation_request
from pilot_search.query.research import AuthorPublicationRequest, author_publication_request, exact_year, explicit_topic


_RESULT_SCOPE = re.compile(
    r"这些(?:论文|结果)|上述|当前(?:列表|结果)|这[几两三]篇|它们|上面|前[两二三]篇|"
    r"\b(?:these papers|both papers|the results|them|the above)\b", re.I,
)
_ORDINAL = re.compile(r"第\s*([一二三四五六七八九十]|\d+)\s*篇|\b(first|second|third|fourth|fifth)\s+paper\b", re.I)
_CONTENT = re.compile(r"讲了|解决了?什么|对比|比较|用了?什么|(?:论文|文献).{0,8}(?:怎么|为何)", re.I)
_CATALOG = re.compile(
    r"(?:论文|文献|成果).{0,12}(?:有哪些|有哪几|推荐)|(?:给我|找|想要|我要|有哪些).{0,48}(?:论文|文献|成果)"
    r"|(?:后续工作|后续研究).{0,12}(?:有哪些|有哪几|推荐)|\b(?:find|show|list|search for)\b.{0,60}\b(?:papers|publications)\b", re.I,
)


@dataclass(frozen=True)
class TurnRequest:
    author: AuthorPublicationRequest | None
    paper: PaperRelationRequest | None
    wants_publications: bool
    references_pane: bool
    ordinals: tuple[int, ...]
    wants_explanation: bool

    def action(self, entrypoint, proposed, *, has_run, has_papers):
        if entrypoint == "search" or self.wants_publications:
            return "search"
        if has_run and has_papers and self.wants_explanation:
            return "answer"
        if proposed in ("search", "chat", "preference"):
            return proposed
        if has_run and proposed == "rerank":
            return "rerank"
        if has_run and (has_papers or (self.references_pane and not self.ordinals)):
            if proposed == "expand":
                return "expand"
            if proposed in (None, "answer"):
                return "answer"
        return "clarify"


def interpret_turn(query):
    author = author_publication_request(query)
    paper = relation_request(query)
    words = "first second third fourth fifth".split()
    ordinals = tuple(
        int(chinese) if chinese.isdecimal() else "一二三四五六七八九十".index(chinese) + 1
        if chinese else words.index(english.lower()) + 1
        for chinese, english in _ORDINAL.findall(query)
    )
    references_pane = bool(_RESULT_SCOPE.search(query))
    wants_publications = bool(author or (
        not (ordinals or references_pane or _CONTENT.search(query)) and (
            _CATALOG.search(query) or (explicit_topic(query) and exact_year(query))
        )
    ))
    wants_explanation = bool(_CONTENT.search(query) or asks_for_method(query) or asks_for_full_text(query))
    return TurnRequest(author, paper, wants_publications, references_pane, ordinals, wants_explanation)
