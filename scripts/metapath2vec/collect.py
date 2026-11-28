"""Collect a reproducible primary-topic slice and typed edges from SemOpenAlex."""

import argparse
import hashlib
import json
import re
import time
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ENDPOINT = "https://semopenalex.org/sparql"
NAMESPACE = "https://semopenalex.org/"
TOPIC_GROUPS = {
    "time_series": ("T12205", "T11270", "T12611"),
    "vision": ("T12549", "T10052"),
    "multimodal_robotics": ("T11714", "T10462"),
    "deep_learning_methods": ("T11273", "T10036", "T11689", "T11307", "T12072", "T11206", "T10320", "T12535"),
}
NODE_PATTERNS = {
    kind: re.compile(re.escape(NAMESPACE) + kind + "/" + prefix + r"[0-9]+")
    for kind, prefix in (("work", "W"), ("author", "A"), ("topic", "T"))
}
TARGET_TYPES = {"has_topic": "topic", "has_author": "author", "cites": "work"}
PREFIXES = """PREFIX soa: <https://semopenalex.org/ontology/>
PREFIX dct: <http://purl.org/dc/terms/>
PREFIX prism: <http://prismstandard.org/namespaces/basic/2.0/>
PREFIX datacite: <http://purl.org/spar/datacite/>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
PREFIX cito: <http://purl.org/spar/cito/>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
"""
EDGE_LIMIT = 6000


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_json(path, data):
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8") + b"\n"
    pending = path.with_suffix(path.suffix + ".tmp")
    pending.write_bytes(payload)
    pending.replace(path)
    return hashlib.sha256(payload).hexdigest()


def iri_values(values):
    return " ".join(f"<{value}>" for value in values)


class SparqlCache:
    def __init__(self, directory, interval, replay_raw=None):
        self.directory = directory
        self.directory.mkdir(exist_ok=True)
        self.interval = interval
        self.replay_raw = replay_raw
        self.next_request = 0
        self.request_ids = []
        self.observed_times = []

    def select(self, query):
        query = PREFIXES + query.strip()
        cache_key = hashlib.sha256(f"{ENDPOINT}\n{query}".encode()).hexdigest()
        self.request_ids.append(cache_key)
        path = self.directory / f"{cache_key}.json"
        if path.exists():
            record = json.loads(path.read_bytes())
        elif self.replay_raw is not None:
            record = json.loads((self.replay_raw / path.name).read_bytes())
            if record["query"] != query or record["endpoint"] != ENDPOINT:
                raise ValueError("Cached SemOpenAlex request does not match its query hash")
            write_json(path, record)
        else:
            request = Request(f"{ENDPOINT}?{urlencode({'query': query})}", headers={
                "Accept": "application/sparql-results+json",
                "User-Agent": "pilot3-academic-graph/1.0",
            })
            for attempt in range(4):
                time.sleep(max(0, self.next_request - time.monotonic()))
                try:
                    with urlopen(request, timeout=90) as response:
                        data = json.load(response)
                    record = {"endpoint": ENDPOINT, "query": query, "observed_at": utc_now(), "response": data}
                    break
                except HTTPError as error:
                    if error.code not in (429, 500, 502, 503, 504) or attempt == 3:
                        raise
                    retry_after = error.headers.get("Retry-After", "")
                    time.sleep(max(2 ** (attempt + 2), int(retry_after) if retry_after.isdigit() else 0))
                except (URLError, TimeoutError):
                    if attempt == 3:
                        raise
                    time.sleep(2 ** (attempt + 2))
                finally:
                    self.next_request = time.monotonic() + self.interval
            if not isinstance(record["response"].get("results", {}).get("bindings"), list):
                raise ValueError("SemOpenAlex returned an invalid SPARQL result")
            write_json(path, record)
        self.observed_times.append(record["observed_at"])
        return [
            {key: value["value"] for key, value in row.items()}
            for row in record["response"]["results"]["bindings"]
        ]


def topic_catalog(client):
    topic_ids = sorted({NAMESPACE + "topic/" + topic for topics in TOPIC_GROUPS.values() for topic in topics})
    rows = client.select(f"""
        SELECT DISTINCT ?topic ?label ?subfield ?field ?domain ?modified WHERE {{
            VALUES ?topic {{ {iri_values(topic_ids)} }}
            ?topic a soa:Topic ; skos:prefLabel ?label .
            OPTIONAL {{ ?topic skos:broader ?subfield .
                OPTIONAL {{ ?subfield skos:broader ?field .
                    OPTIONAL {{ ?field skos:broader ?domain . }} }} }}
            OPTIONAL {{ ?topic dct:modified ?modified . }}
        }} ORDER BY ?topic ?label ?subfield ?field ?domain ?modified
    """)
    catalog = {}
    for row in rows:
        catalog.setdefault(row["topic"], row)
    missing = set(topic_ids) - catalog.keys()
    if missing:
        raise ValueError(f"Could not verify SemOpenAlex topics {', '.join(sorted(missing))}")
    return catalog


def fetch_works(client, topic, date_from, date_before, limit):
    return client.select(f"""
        SELECT DISTINCT ?work ?title ?date ?doi ?abstract WHERE {{
            {{ SELECT DISTINCT ?work ?date WHERE {{
                ?work soa:hasPrimaryTopic <{topic}> ; prism:publicationDate ?date ; dct:title ?requiredTitle .
                FILTER(?date >= "{date_from}"^^xsd:date && ?date < "{date_before}"^^xsd:date)
            }} ORDER BY ?work ?date LIMIT {limit} }}
            ?work dct:title ?title .
            OPTIONAL {{ ?work datacite:doi ?doi . }}
            OPTIONAL {{ ?work dct:abstract ?abstract . }}
        }} ORDER BY ?work ?date ?title ?doi DESC(STRLEN(STR(?abstract)))
    """)


def fetch_edges(client, works):
    rows = client.select(f"""
        SELECT DISTINCT ?work ?relation ?target WHERE {{
            VALUES ?work {{ {iri_values(works)} }}
            {{ ?work soa:hasTopic ?target . BIND("has_topic" AS ?relation) }}
            UNION {{ ?work soa:hasPrimaryTopic ?target . BIND("has_topic" AS ?relation) }}
            UNION {{ ?work soa:hasAuthorship/soa:hasAuthor ?target . BIND("has_author" AS ?relation) }}
            UNION {{ ?work cito:cites ?target . BIND("cites" AS ?relation) }}
        }} ORDER BY ?work ?relation ?target LIMIT {EDGE_LIMIT}
    """)
    if len(rows) == EDGE_LIMIT:
        if len(works) == 1:
            raise ValueError(f"Edge response for {works[0]} reached the result limit")
        middle = len(works) // 2
        yield from fetch_edges(client, works[:middle])
        yield from fetch_edges(client, works[middle:])
        return
    yield from rows


def collect(args):
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "manifest.json"
    if manifest_path.exists():
        raise ValueError(f"Completed snapshot already exists at {out}")
    client = SparqlCache(out / "raw", args.interval, args.replay_raw)
    catalog = topic_catalog(client)
    paper_metadata = {}
    paper_ids_by_topic = {}
    for topic, metadata in catalog.items():
        rows = fetch_works(client, topic, args.date_from, args.date_before, args.per_topic)
        selected = set()
        for row in rows:
            work = row["work"]
            if NODE_PATTERNS["work"].fullmatch(work) and row["title"].strip():
                selected.add(work)
                paper_metadata.setdefault(work, row)
        paper_ids_by_topic[topic] = selected
        print(f"{topic.rsplit('/', 1)[-1]} {metadata['label']}: {len(selected)} papers", flush=True)
    paper_ids = sorted(paper_metadata)[:args.max_works]
    if not paper_ids:
        raise ValueError("No papers matched the verified topics and date interval")
    paper_metadata = {work: paper_metadata[work] for work in paper_ids}
    edges_by_relation = {relation: set() for relation in TARGET_TYPES}
    excluded_citations = 0
    for offset in range(0, len(paper_ids), args.batch_size):
        batch = paper_ids[offset:offset + args.batch_size]
        for row in fetch_edges(client, batch):
            relation, work, target = row["relation"], row["work"], row["target"]
            if work not in paper_metadata or not NODE_PATTERNS[TARGET_TYPES[relation]].fullmatch(target):
                continue
            if relation == "cites" and target not in paper_metadata:
                excluded_citations += 1
                continue
            edges_by_relation[relation].add((work, target))
        if offset == 0 or (offset // args.batch_size + 1) % 10 == 0:
            print(f"Collected typed edges for {min(offset + len(batch), len(paper_ids))}/{len(paper_ids)} papers", flush=True)

    nodes = {"work": paper_ids, "topic": [], "author": []}
    for relation, kind in TARGET_TYPES.items():
        if kind != "work":
            nodes[kind] = sorted({target for _, target in edges_by_relation[relation]})
    node_indices = {kind: {uri: idx for idx, uri in enumerate(uris)} for kind, uris in nodes.items()}
    compact_edges = {
        relation: sorted((node_indices["work"][work], node_indices[TARGET_TYPES[relation]][target])
                         for work, target in edges)
        for relation, edges in edges_by_relation.items()
    }
    graph_hash = write_json(out / "graph.json", {"nodes": nodes, "edges": compact_edges})
    catalog_hash = write_json(out / "topic_catalog.json", {"groups": TOPIC_GROUPS, "topics": catalog})
    paper_hash = write_json(out / "papers.json", [paper_metadata[paper] for paper in paper_ids])
    manifest = {
        "schema_version": 1,
        "snapshot_id": f"semopenalex-{graph_hash[:16]}",
        "source": ENDPOINT,
        "observed_from": min(client.observed_times),
        "observed_until": max(client.observed_times),
        "policy": {
            "membership": "hasPrimaryTopic", "paper_order": "ascending URI within each topic",
            "per_topic": args.per_topic, "date_from": str(args.date_from), "date_before": str(args.date_before),
            "max_works": args.max_works, "batch_size": args.batch_size,
            "citation_scope": "both endpoints in the selected work set",
        },
        "request_ids": client.request_ids,
        "files": {"graph.json": graph_hash, "topic_catalog.json": catalog_hash, "papers.json": paper_hash},
        "works_by_topic": {topic: len(works & paper_metadata.keys()) for topic, works in paper_ids_by_topic.items()},
        "nodes": {kind: len(uris) for kind, uris in nodes.items()},
        "edges": {relation: len(edges) for relation, edges in compact_edges.items()},
        "years": dict(Counter(row["date"][:4] for row in paper_metadata.values())),
        "with_doi": sum(bool(row.get("doi")) for row in paper_metadata.values()),
        "with_abstract": sum(bool(row.get("abstract")) for row in paper_metadata.values()),
        "citations_outside_slice": excluded_citations,
        "raw_bytes": sum(path.stat().st_size for path in (out / "raw").glob("*.json")),
    }
    write_json(manifest_path, manifest)
    print(json.dumps(manifest, ensure_ascii=False, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--date-from", type=date.fromisoformat, default=date(2018, 1, 1))
    parser.add_argument("--date-before", type=date.fromisoformat, default=date(2027, 1, 1))
    parser.add_argument("--per-topic", type=int, default=160)
    parser.add_argument("--batch-size", type=int, default=30)
    parser.add_argument("--max-works", type=int, help="Keep the specified number of works in ascending URI order")
    parser.add_argument("--replay-raw", type=Path, help="Read exact cached SPARQL requests offline")
    parser.add_argument("--interval", type=float, default=1.5, help="Minimum seconds between requests")
    args = parser.parse_args()
    if not 1 <= args.per_topic <= 1000 or not 1 <= args.batch_size <= 40 or not 1 <= args.interval <= 90:
        parser.error("Expected per-topic 1–1000, batch size 1–40 and interval 1–90 seconds")
    if args.date_from >= args.date_before:
        parser.error("The date interval must be nonempty")
    if args.max_works is not None and args.max_works < 1:
        parser.error("Maximum works must be positive")
    collect(args)


if __name__ == "__main__":
    main()
