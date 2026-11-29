"""Xunyin's six-layer projection and multilevel Louvain partition on one Pilot result set."""

import math
import re
from collections import Counter, defaultdict
from itertools import combinations

LAYER_WEIGHTS = (1, .6, .6, .9, .4, .45)
LAYER_NAMES = ("引用", "共被引", "文献耦合", "文本相似", "共享作者", "共享主题")
STOP = set("the this that and for how from with than their which based using used through are our can into its more also have we study paper research model models method methods results approach these those data".split())


def words(text):
    tokens = [w for w in re.findall(r"[a-z][a-z0-9]{2,}", text.lower()) if w not in STOP]
    for chunk in re.findall(r"[\u3400-\u9fff]+", text):
        tokens.extend([chunk] if len(chunk) == 1 else [chunk[i:i+2] for i in range(len(chunk)-1)])
    return tokens


def partition(adj):
    """Local moves alternate traversal order, then communities are contracted as in live-graph.js."""
    labels = list(range(len(adj)))
    while adj:
        local = list(range(len(adj)))
        degrees = [sum(row.values()) for row in adj]
        volume = degrees.copy()
        total = sum(volume) or 1
        for step in range(50):
            moved = False
            for i in (range(len(adj)) if step % 2 == 0 else reversed(range(len(adj)))):
                old = local[i]
                mass = Counter()
                for j, weight in adj[i].items():
                    if j != i:
                        mass[local[j]] += weight
                volume[old] -= degrees[i]
                best = old
                score = mass[old] - degrees[i] * volume[old] / total
                for group, weight in mass.items():
                    candidate = weight - degrees[i] * volume[group] / total
                    if candidate > score + 1e-12:
                        best, score = group, candidate
                volume[best] += degrees[i]
                local[i] = best
                moved |= old != best
            if not moved:
                break
        ids = {v: k for k, v in enumerate(dict.fromkeys(local))}
        local = [ids[v] for v in local]
        labels = [local[v] for v in labels]
        if len(ids) == len(adj):
            break
        compressed = [Counter() for _ in ids]
        for i, row in enumerate(adj):
            for j, w in row.items():
                compressed[local[i]][local[j]] += w
        adj = compressed
    return labels


def network(papers, paths=(), aliases=None):
    n = len(papers)
    index = {p.id: i for i, p in enumerate(papers)}
    aliases = aliases or {}
    layers = [Counter() for _ in LAYER_NAMES]
    refs = defaultdict(set)

    def groups(rows):
        by_value = defaultdict(list)
        for i, row in enumerate(rows):
            for key in sorted(set(row)):
                by_value[key].append(i)
        return by_value

    def project(layer, collections):
        for members in collections:
            if 1 < len(members) <= max(5, n * .7):
                for i, j in combinations(sorted(members), 2):
                    layers[layer][i, j] += 1 / (len(members)-1)

    for path in paths:
        a, b = (aliases.get(x, x) for x in (path.anchor_id, path.candidate_id))
        if a == b:
            continue
        if path.relation == "references":
            refs[a].add(b)
        elif path.relation == "cited_by":
            refs[b].add(a)
    for source, cited in refs.items():
        if source in index:
            for dest in sorted(cited.intersection(index)):
                layers[0][tuple(sorted((index[source], index[dest])))] += 1
    project(1, ([index[x] for x in dests if x in index] for dests in refs.values()))
    project(2, groups([refs.get(p.id, ()) for p in papers]).values())
    project(4, groups([p.author_ids or [a.strip().casefold() for a in p.authors if a.strip()] for p in papers]).values())
    project(5, groups([p.topic_ids for p in papers]).values())

    counts = [Counter(words(p.title + " " + p.title + " " + (p.abstract or ""))) for p in papers]
    df = groups(counts)
    vectors = []
    for row in counts:
        vec = {t: (1+math.log(f))*(1+math.log((n+1)/(len(df[t])+1))) for t, f in row.items()}
        norm = math.sqrt(sum(w*w for w in vec.values())) or 1
        vectors.append({t: w/norm for t, w in vec.items()})
    for term, ids in df.items():
        if 2 <= len(ids) <= max(3, n*.65):
            for i, j in combinations(ids, 2):
                layers[3][i, j] += vectors[i][term]*vectors[j][term]

    adj = [Counter() for _ in papers]
    edges = defaultdict(list)
    for layer, pairs in enumerate(layers):
        rows = [dict() for _ in papers]
        for (i, j), w in pairs.items():
            rows[i][j] = rows[j][i] = w
        keep = {tuple(sorted((i, j))) for i, row in enumerate(rows)
                for j in sorted(row, key=lambda k: (-row[k], k))[:8]}
        degree = Counter()
        for i, j in sorted(keep):
            degree[i] += pairs[i, j]
            degree[j] += pairs[i, j]
        for i, j in sorted(keep):
            w = pairs[i, j] * LAYER_WEIGHTS[layer] / math.sqrt(degree[i]*degree[j])
            adj[i][j] += w
            adj[j][i] += w
            edges[i, j].append(LAYER_NAMES[layer])

    labels = partition(adj)
    clusters = []
    for label in sorted(set(labels)):
        members = [i for i in range(n) if labels[i] == label]
        terms = Counter()
        for i in members:
            for t in sorted(set(words(papers[i].title))):
                terms[t] += .05 + math.log((n+1)/(1+len(df[t])))
        clusters.append(dict(id=label, size=len(members), keywords=sorted(terms, key=lambda t: (-terms[t], t))[:3]))
    nodes = []
    for i, p in enumerate(papers):
        weights = Counter()
        if adj[i]:
            weights[labels[i]] = .75
            total = sum(adj[i].values())
            for j, w in adj[i].items():
                weights[labels[j]] += .25*w/total
        nodes.append(dict(id=p.id, title=p.title, group=labels[i], mass=dict(weights), strength=sum(adj[i].values())))
    return dict(nodes=nodes, clusters=clusters, edges=[dict(a=i,b=j,kinds=kinds) for (i,j),kinds in sorted(edges.items())])
