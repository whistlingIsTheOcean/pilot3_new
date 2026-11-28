import json
from collections import defaultdict
from pathlib import Path

from pilot_search.identity import normalize_doi
from pilot_search.ranking import GraphEdge


EDGE_TYPES = {
    "has_topic": ("topic", 1.0, True),
    "has_author": ("author", 0.6, True),
    "cites": ("work", 1.0, False),
}


class GraphSnapshot:
    def __init__(self, path):
        path = Path(path)
        graph = json.loads(path.read_text(encoding="utf-8"))
        manifest = path.with_name("manifest.json")
        self.version = json.loads(manifest.read_text(encoding="utf-8")).get("snapshot_id") if manifest.is_file() else None
        outgoing = defaultdict(list)
        works = graph["nodes"]["work"]
        for name, (target_type, weight, symmetric) in EDGE_TYPES.items():
            targets = graph["nodes"][target_type]
            for source_id, target_id in graph["edges"].get(name, ()):
                if not 0 <= source_id < len(works) or not 0 <= target_id < len(targets):
                    raise ValueError("离线图快照的边端点超出节点表")
                source, target = works[source_id], targets[target_id]
                if source != target:
                    outgoing[source].append((target, target_type, weight, symmetric))
        self.outgoing = dict(outgoing)
        metadata = path.with_name("papers.json")
        doi_links = defaultdict(set)
        if metadata.is_file():
            work_ids = set(works)
            for record in json.loads(metadata.read_text(encoding="utf-8")):
                doi = normalize_doi(record.get("doi"))
                if doi and record.get("work") in work_ids:
                    doi_links[doi].add(record["work"])
        self.work_by_doi = {doi: next(iter(ids)) for doi, ids in doi_links.items() if len(ids) == 1}

    def work_id(self, paper):
        return self.work_by_doi.get(normalize_doi(paper.doi), paper.id)

    def edges_for(self, work_ids):
        works = set(work_ids)
        for work in sorted(works):
            for target, kind, weight, symmetric in self.outgoing.get(work, ()):
                if kind == "work" and target not in works:
                    continue
                yield GraphEdge(work, target, weight)
                if symmetric:
                    yield GraphEdge(target, work, weight)
