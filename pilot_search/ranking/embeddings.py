import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from math import fsum, hypot, isfinite
from pathlib import Path


class GraphEmbeddingIndex:
    """Read-only cosine lookup within a single graph training space."""

    def __init__(self, vectors: Mapping[str, Sequence[float]], version: str | None = None):
        self.version = version
        self._unit_vectors = {}
        self.dimension = 0
        for node, vector in vectors.items():
            if not isinstance(node, str) or not node:
                raise ValueError("Graph vectors must be keyed by nonempty node IDs")
            try:
                coordinates = tuple(vector)
                finite = all(isfinite(value) for value in coordinates)
            except (TypeError, OverflowError) as error:
                raise ValueError("Graph vectors must contain finite numbers") from error
            if not coordinates or not finite:
                raise ValueError("Graph vector coordinates must be finite and nonempty")
            self.dimension = self.dimension or len(coordinates)
            if len(coordinates) != self.dimension:
                raise ValueError("Graph vectors must share a dimension")
            scale = max(abs(value) for value in coordinates)
            if scale == 0:
                raise ValueError("Graph vectors must be nonzero")
            scaled = tuple(value / scale for value in coordinates)
            norm = hypot(*scaled)
            self._unit_vectors[node] = tuple(value / norm for value in scaled)

    @classmethod
    def from_json(cls, path: str | Path, *, expected_sha256: str | None = None) -> "GraphEmbeddingIndex":
        """Read a JSON export with a training version and vectors keyed by graph node ID."""
        data = Path(path).read_bytes()
        if expected_sha256 is not None and hashlib.sha256(data).hexdigest() != expected_sha256.lower():
            raise ValueError("Graph embedding export checksum does not match")
        payload = json.loads(data)
        if not isinstance(payload, dict):
            raise ValueError("Graph embedding export must be a JSON object")
        version, vectors = payload.get("version"), payload.get("vectors")
        if not isinstance(version, str) or not version or not isinstance(vectors, dict) or not vectors:
            raise ValueError("Graph embedding export requires a version and vectors")
        node_types = payload.get("node_types")
        if node_types is not None and (
            not isinstance(node_types, dict) or node_types.keys() != vectors.keys()
            or any(not isinstance(kind, str) or not kind for kind in node_types.values())
        ):
            raise ValueError("Graph embedding export node types do not match its vector IDs")
        index = cls(vectors, version)
        if payload.get("dimension", index.dimension) != index.dimension:
            raise ValueError("Graph embedding export dimension does not match its vectors")
        return index

    def score(self, seed_ids: Iterable[str], candidate_ids: Iterable[str]) -> dict[str, float]:
        seed_vectors = [self._unit_vectors[node] for node in sorted(set(seed_ids) & self._unit_vectors.keys())]
        if not seed_vectors:
            return {}
        seed_centroid = tuple(fsum(axis) / len(seed_vectors) for axis in zip(*seed_vectors))
        return {
            node: max(-1.0, min(1.0, fsum(a * b for a, b in zip(seed_centroid, self._unit_vectors[node]))))
            for node in dict.fromkeys(candidate_ids)
            if node in self._unit_vectors
        }

    def neighbors(self, seed_ids: Iterable[str], limit: int = 20) -> tuple[tuple[str, float], ...]:
        if limit < 0:
            raise ValueError("Graph neighbor limit must be nonnegative")
        seeds = set(seed_ids)
        scores = self.score(seeds, self._unit_vectors.keys() - seeds)
        return tuple(sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:limit])
