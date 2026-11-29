"""Traceable Acemap concept mentions and Xunyin-style marginal coverage over Pilot results."""

import json
import re
import sqlite3
from collections import Counter
from functools import lru_cache
from pathlib import Path

from pilot_search.evidence import _PASSAGE_BREAK
from pilot_search.evidence.community import network
from pilot_search.identity import normalize_doi
from pilot_search.results.constraints import author_status, date_status


VOCABULARY = json.loads(Path(__file__).with_name("reading_concepts.json").read_text(encoding="utf-8"))
LABELS = {c["concept_id"]: c["zh"][0] for c in VOCABULARY}
PATTERNS = []
for concept in VOCABULARY:
    terms = sorted(set(concept["aliases"] + concept["zh"]), key=len, reverse=True)
    parts = []
    for term in terms:
        token = re.escape(term)
        if term.isascii():
            if not (term.isalpha() and term.isupper() and len(term) <= 4):
                token = "(?i:" + token + ")"
            token = r"(?<![A-Za-z0-9_])" + token + r"(?![A-Za-z0-9_])"
        parts.append(token)
    PATTERNS.append((concept["concept_id"], re.compile("|".join(parts))))


@lru_cache(maxsize=512)
def concept_sentences(title, abstract):
    rows = []
    for field, text in (("title", title), ("abstract", abstract or "")):
        start = 0
        boundaries = [(m.start(), m.end()) for m in _PASSAGE_BREAK.finditer(text)]
        for end, following in [*boundaries, (len(text), len(text))]:
            sentence = text[start:end]
            hits = []
            for concept, pattern in PATTERNS:
                for match in pattern.finditer(sentence):
                    hits.append(dict(concept=concept, label=LABELS[concept], quote=match[0],
                                     start=start + match.start(), end=start + match.end()))
            if hits:
                rows.append(dict(field=field, text=sentence, start=start, end=end,
                                 mentions=sorted(hits, key=lambda h: (h["start"], h["end"]))))
            start = following
    return rows


def paper_key(paper):
    doi = normalize_doi(paper.doi)
    return "doi:" + doi if doi else paper.id


def features(paper):
    terms = {h["concept"] for row in concept_sentences(paper.title, paper.abstract) for h in row["mentions"]}
    return terms | {"topic:" + t for t in paper.topic_ids}


def displayed(run):
    return {p.id: p for p in (*run.acemap_results, *run.multi_hop_results)}


def eligible(paper, plan):
    return date_status(paper, plan) is True and author_status(paper, plan) is True


class ReadingHistory:
    """Independent of favorites and hosted model credentials. Session lock serializes calls."""

    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS reading (user TEXT, paper TEXT, features TEXT,"
                        " PRIMARY KEY (user, paper))")

    def records(self, user):
        return {key: json.loads(data) for key, data in self.db.execute(
            "SELECT paper,features FROM reading WHERE user=?", (user,))}

    def mark(self, user, paper, enabled):
        key = paper_key(paper)
        if enabled:
            self.db.execute("INSERT OR REPLACE INTO reading VALUES (?,?,?)",
                            (user, key, json.dumps(sorted(features(paper)))))
        else:
            self.db.execute("DELETE FROM reading WHERE user=? AND paper=?", (user, key))


def reading_view(run, history):
    return {p.id: dict(read=paper_key(p) in history, sentences=concept_sentences(p.title, p.abstract))
            for p in displayed(run).values()}


def reader_graph(run, history):
    unique = {}
    for p in displayed(run).values():
        if eligible(p, run.plan):
            unique.setdefault(paper_key(p), p)
    aliases = {p.id: unique[paper_key(p)].id for p in displayed(run).values() if paper_key(p) in unique}
    for a in getattr(getattr(run, "anchors", None), "seeds", ()):
        if paper_key(a.paper) in unique:
            aliases[a.work_uri] = unique[paper_key(a.paper)].id
    paths = getattr(getattr(run, "pool", None), "paths", ())
    graph = network(list(unique.values()), paths, aliases)
    remaining = [1.0] * len(graph["clusters"])
    for node, (key, paper) in zip(graph["nodes"], unique.items()):
        node["read"] = key in history
        if node["read"]:
            for group, weight in node["mass"].items():
                remaining[group] *= 1 - min(1.0, weight)
    for cluster in graph["clusters"]:
        cluster["before"] = 1 - remaining[cluster["id"]]
    return graph


def recommend(run, history, count):
    if type(count) is not int or count not in (1, 4):
        raise ValueError("请选择 1 篇或 4 篇。")
    scores = {r.candidate_id: r.final_score for r in run.ranking}
    papers = [p for p in displayed(run).values() if eligible(p, run.plan)]
    papers.sort(key=lambda p: scores.get(p.id, 0), reverse=True)
    if not papers:
        return []
    best = max((scores.get(p.id, 0) for p in papers), default=0)
    relevance = {p.id: scores.get(p.id, 0) / best if best else 1 / (i + 1) for i, p in enumerate(papers)}
    graph = reader_graph(run, history)
    mass = {node["id"]: node["mass"] for node in graph["nodes"]}
    communities = {f"group:{c['id']}": f"社群 {c['id']+1}" for c in graph["clusters"]}
    papers = [p for p in papers if p.id in mass]
    vectors = {}
    target = Counter()
    for p in papers:
        vec = {t: .7 for t in sorted(features(p))}
        vec.update({f"group:{g}": min(1.0, w) for g, w in mass[p.id].items()})
        vectors[p.id] = vec
        for t, w in vec.items():
            target[t] += relevance[p.id] * w
    # Community IDs belong only to this graph. Persistent history stores portable concepts/topics.
    counts = Counter(t for terms in history.values() for t in terms)
    remaining = {t: .3 ** counts[t] for t in target}
    remaining.update({f"group:{c['id']}": 1-c["before"] for c in graph["clusters"]})
    available = [p for p in papers if paper_key(p) not in history]
    scale = max((sum(target[t]*w for t,w in vectors[p.id].items()) for p in available), default=0) or 1
    chosen = []
    while available and len(chosen) < count:
        def contributions(p):
            return {t: target[t]*remaining[t]*w for t,w in vectors[p.id].items()}

        def score(p):
            return .72 * relevance[p.id] + .28 * sum(contributions(p).values()) / scale

        pick = max(available, key=score)
        parts = contributions(pick)
        fresh = sorted((t for t in parts if remaining[t] == 1), key=lambda t: (-parts[t], t))
        labels = [communities.get(t) or LABELS.get(t) or "图谱主题 " + t.removeprefix("topic:").rsplit("/", 1)[-1]
                  for t in fresh]
        chosen.append(dict(id=pick.id, new_topics=labels, gain=sum(parts.values())/scale,
                           community_gain=sum(v for t,v in parts.items() if t in communities)/scale))
        for t, w in vectors[pick.id].items():
            remaining[t] *= 1-w
        available.remove(pick)
    return chosen
