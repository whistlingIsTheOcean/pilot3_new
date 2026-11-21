from dataclasses import replace

from pilot_search.identity import text_words
from pilot_search.models import Candidate, Paper
from pilot_search.results.constraints import publication_order


STOP_WORDS = frozenset("a an and about for from in of on paper papers the to with".split())
TITLE_VARIANTS = {
    "forecasting": "forecast",
    "forecasts": "forecast",
    "predict": "forecast",
    "predicting": "forecast",
    "prediction": "forecast",
    "predictions": "forecast",
    "models": "model",
    "transformers": "transformer",
}


def _title_terms(text: str) -> set[str]:
    return {
        TITLE_VARIANTS.get(word, word)
        for word in text_words(text)
        if word not in STOP_WORDS
    }


def _same_work(first: Paper, second: Paper) -> bool:
    if first.id == second.id or (first.doi and first.doi == second.doi):
        return True
    if text_words(first.title) != text_words(second.title):
        return False
    names = {tuple(text_words(name)) for name in first.authors}
    return any(tuple(text_words(name)) in names for name in second.authors)


def _merge(first: Candidate, second: Candidate) -> Candidate:
    # A formal publication can share its normalized title and author with a preprint.
    first_is_preprint = (first.paper.doi or "").startswith(("10.48550/arxiv.", "10.2139/ssrn."))
    second_is_preprint = (second.paper.doi or "").startswith(("10.48550/arxiv.", "10.2139/ssrn."))
    paper = first.paper
    if first_is_preprint and second.paper.doi and not second_is_preprint:
        paper = second.paper
    evidence = tuple(dict.fromkeys(first.evidence + second.evidence))
    authors = tuple(dict.fromkeys(path.author_name for path in evidence))
    return Candidate(replace(paper, authors=authors), evidence)


def rank_candidates(
    query: str,
    baseline: tuple[Paper, ...],
    candidates: tuple[Candidate, ...],
    limit: int,
    *,
    latest=False,
) -> tuple[Candidate, ...]:
    grouped: dict[str, Candidate] = {}
    for candidate in candidates:
        work_id = candidate.paper.id
        if work_id in grouped:
            candidate = _merge(grouped[work_id], candidate)
        grouped[work_id] = candidate

    survivors: list[Candidate] = []
    for candidate in grouped.values():
        if any(_same_work(candidate.paper, paper) for paper in baseline):
            continue
        for index, previous in enumerate(survivors):
            if _same_work(candidate.paper, previous.paper):
                survivors[index] = _merge(previous, candidate)
                break
        else:
            survivors.append(candidate)

    query_terms = _title_terms(query)
    survivors.sort(key=lambda candidate: (
        -len(query_terms & _title_terms(candidate.paper.title)),
        candidate.paper.title.casefold(),
        candidate.paper.id,
    ))
    if latest:
        survivors.sort(key=lambda candidate: publication_order(candidate.paper), reverse=True)
    return tuple(survivors[:limit])
