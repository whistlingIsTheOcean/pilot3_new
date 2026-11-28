"""Persistent paper embeddings and optional locally loaded text reranking."""

import hashlib
import heapq
import json
import sqlite3
import struct
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import asdict, replace
from functools import lru_cache
from math import fsum, hypot, isfinite
from pathlib import Path

from pilot_search.models import Paper
from pilot_search.query import experiments


Encoder = Callable[[Sequence[str]], Sequence[Sequence[float]]]
BGE_M3_ID = "BAAI/bge-m3"
BGE_M3_WEIGHT = "pytorch_model.bin"
BGE_M3_MAX_LENGTH = 128
_SCHEMA_VERSION = 1
_EXPERIMENT_REVISION_FILES = ("model.safetensors", "config.json", "tokenizer.json")
_BATCH_SIZE = 32


def _document_text(paper: Paper) -> str:
    return "\n\n".join(field.strip() for field in (paper.title, paper.abstract) if field and field.strip())


def _paper_from_json(payload: str) -> Paper:
    fields = json.loads(payload)
    for key in ("authors", "author_ids", "topic_ids"):
        fields[key] = tuple(fields.get(key, ()))
    return Paper(**fields)


def _preserve_known_metadata(paper: Paper, prior: Paper) -> Paper:
    keep_prior_authors = prior.authorship_complete and not paper.authorship_complete
    return replace(
        paper,
        doi=paper.doi or prior.doi,
        publication_date=paper.publication_date or prior.publication_date,
        authors=(prior.authors if keep_prior_authors else paper.authors or prior.authors),
        author_ids=(prior.author_ids if keep_prior_authors else paper.author_ids or prior.author_ids),
        authorship_complete=paper.authorship_complete or prior.authorship_complete,
        url=paper.url or prior.url,
        abstract=(paper.abstract if paper.abstract and paper.abstract.strip() else prior.abstract),
        topic_ids=paper.topic_ids or prior.topic_ids,
    )


def _local_encoder_revision() -> str:
    return _encoder_revision(experiments.MODEL_ROOT / "encoder", _EXPERIMENT_REVISION_FILES)


def _encoder_revision(path, files) -> str:
    assets = tuple(path / name for name in files)
    if any(not asset.is_file() for asset in assets):
        return "local-model-unavailable"
    return _fingerprint_assets(tuple((asset, asset.stat().st_mtime_ns, asset.stat().st_size) for asset in assets))


@lru_cache(maxsize=4)
def _fingerprint_assets(assets: tuple[tuple[Path, int, int], ...]) -> str:
    fingerprint = hashlib.sha256()
    for path, _, _ in assets:
        with path.open("rb") as source:
            fingerprint.update(hashlib.file_digest(source, "sha256").digest())
    return f"sha256:{fingerprint.hexdigest()}"


@lru_cache(maxsize=1)
def _load_bge_m3(path: Path):
    import torch
    from transformers import AutoModel, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model = AutoModel.from_pretrained(path, dtype=torch.bfloat16, local_files_only=True)
    model.eval()
    return torch, tokenizer, model


def bge_m3_dense(path: Path, texts: Sequence[str]) -> list[list[float]]:
    """Use the benchmark's unprompted CLS representation for queries and documents."""
    vectors = []
    try:
        with experiments.MODEL_LOCK:
            torch, tokenizer, model = _load_bge_m3(path)
            with torch.inference_mode():
                for start in range(0, len(texts), 8):
                    tokens = tokenizer(list(texts[start:start + 8]), padding=True, truncation=True,
                                       max_length=BGE_M3_MAX_LENGTH, return_tensors="pt")
                    vectors.extend(model(**tokens).last_hidden_state[:, 0].float().tolist())
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        raise experiments.ModelUnavailable("本地 BGE-M3 向量模型不可用。") from error
    return vectors


def open_paper_index(storage: Path, *, use_bge_m3=True):
    path = experiments.MODEL_ROOT / "bge-m3"
    if use_bge_m3:
        files = (BGE_M3_WEIGHT, "config.json", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json")
        revision = _encoder_revision(path, files)
        if revision != "local-model-unavailable":
            checkpoint_hash = revision.removeprefix("sha256:")
            settings = f"cls-{BGE_M3_MAX_LENGTH}-bf16"
            return LocalVectorIndex(
                storage / f"papers-bge-m3-{checkpoint_hash[:12]}-{settings}.sqlite3", model_id=BGE_M3_ID,
                model_revision=f"{revision}:{settings}", encode=lambda texts: bge_m3_dense(path, texts),
            )
    return LocalVectorIndex(storage / "papers.sqlite3")


def _normalize(values: Sequence[float]) -> tuple[float, ...]:
    vector = tuple(float(value) for value in values)
    if not vector or any(not isfinite(value) for value in vector):
        raise ValueError("Encoder returned an empty or non-finite vector")
    scale = max(abs(value) for value in vector)
    if not scale:
        raise ValueError("Encoder returned a zero vector")
    scaled = tuple(value / scale for value in vector)
    norm = hypot(*scaled)
    return tuple(value / norm for value in scaled)


class LocalVectorIndex:
    """Exact cosine search over a reusable SQLite title and abstract corpus."""

    def __init__(
        self, path: str | Path, *, model_id: str = experiments.ENCODER_ID,
        model_revision: str | None = None, encode: Encoder | None = None,
    ):
        if str(path) == ":memory:":
            raise ValueError("A persistent path is required for the local vector index")
        if not model_id.strip() or (model_revision is not None and not model_revision.strip()):
            raise ValueError("Model identity and explicit revision must be non-empty")
        if encode is None and model_id != experiments.ENCODER_ID:
            raise ValueError("An encoder must be supplied for a different model")
        self.path = Path(path)
        self.model_id = model_id
        self.model_revision = model_revision or (_local_encoder_revision() if encode is None else "injected")
        self._encode = encode if encode is not None else experiments.encode
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as database, database:
            database.executescript("""
                CREATE TABLE IF NOT EXISTS index_settings (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    schema_version INTEGER NOT NULL,
                    model_id TEXT NOT NULL,
                    model_revision TEXT NOT NULL,
                    dimensions INTEGER
                );
                CREATE TABLE IF NOT EXISTS documents (
                    paper_id TEXT PRIMARY KEY,
                    paper_json TEXT NOT NULL,
                    document_text TEXT NOT NULL,
                    embedding BLOB NOT NULL
                );
            """)
            self._dimensions(database)

    @property
    def version(self) -> str:
        return f"sqlite-v{_SCHEMA_VERSION}:{self.model_id}@{self.model_revision}"

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=15)

    def _dimensions(self, database: sqlite3.Connection) -> int | None:
        settings = database.execute("""
            SELECT schema_version, model_id, model_revision, dimensions
            FROM index_settings WHERE singleton = 1
        """).fetchone()
        if settings is None:
            return None
        if settings[:3] != (_SCHEMA_VERSION, self.model_id, self.model_revision):
            raise ValueError("Local vector index was built with a different schema or encoder revision")
        return settings[3]

    def _embeddings(self, texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        raw = self._encode(texts)
        if len(raw) != len(texts):
            raise ValueError("Encoder result count does not match its input batch")
        return tuple(_normalize(vector) for vector in raw)

    def papers(self) -> tuple[Paper, ...]:
        """Return cached source records for re-encoding with another model."""
        with closing(self._connect()) as database:
            rows = database.execute("SELECT paper_json FROM documents ORDER BY paper_id")
            return tuple(_paper_from_json(payload) for payload, in rows)

    def remember(self, papers: Sequence[Paper]) -> int:
        """Insert or refresh papers. Re-encode only when the text changes."""
        if not papers:
            return 0
        updated = 0
        with closing(self._connect()) as database, database:
            database.execute("BEGIN IMMEDIATE")
            dimensions = self._dimensions(database)
            for start in range(0, len(papers), _BATCH_SIZE):
                pending = {}
                for paper in papers[start:start + _BATCH_SIZE]:
                    if not paper.id.strip() or not paper.title.strip():
                        raise ValueError("Indexed papers require a stable ID and title")
                    pending[paper.id] = (
                        _preserve_known_metadata(paper, pending[paper.id]) if paper.id in pending else paper
                    )
                changes = []
                text_changes = []
                for paper_id, paper in pending.items():
                    prior = database.execute("""
                        SELECT paper_json, document_text FROM documents WHERE paper_id = ?
                    """, (paper_id,)).fetchone()
                    if prior:
                        paper = _preserve_known_metadata(paper, _paper_from_json(prior[0]))
                    payload = json.dumps(asdict(paper), ensure_ascii=False)
                    document = _document_text(paper)
                    if prior is None or document != prior[1]:
                        text_changes.append((paper_id, payload, document))
                    elif payload != prior[0]:
                        changes.append((payload, paper_id))
                if text_changes:
                    vectors = self._embeddings(tuple(document for _, _, document in text_changes))
                    dimensions = dimensions or len(vectors[0])
                    if any(len(vector) != dimensions for vector in vectors):
                        raise ValueError("Encoder dimensions do not match the local vector index")
                    database.executemany("""
                        INSERT INTO documents (paper_id, paper_json, document_text, embedding)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(paper_id) DO UPDATE SET paper_json = excluded.paper_json,
                            document_text = excluded.document_text, embedding = excluded.embedding
                    """, (row + (struct.pack(f"<{dimensions}d", *vector),)
                          for row, vector in zip(text_changes, vectors)))
                database.executemany("UPDATE documents SET paper_json = ? WHERE paper_id = ?", changes)
                updated += len(changes) + len(text_changes)
            if dimensions is not None:
                database.execute("""
                    INSERT INTO index_settings VALUES (1, ?, ?, ?, ?)
                    ON CONFLICT(singleton) DO NOTHING
                """, (_SCHEMA_VERSION, self.model_id, self.model_revision, dimensions))
        return updated

    def search(self, query: str, limit: int) -> tuple[Paper, ...]:
        query = query.strip()
        if not query or limit <= 0:
            return ()
        with closing(self._connect()) as database:
            # Freeze settings and documents together while another request may remember papers.
            database.execute("BEGIN")
            dimensions = self._dimensions(database)
            if dimensions is None:
                return ()
            vector, = self._embeddings((query,))
            if len(vector) != dimensions:
                raise ValueError("Query dimensions do not match the local vector index")
            unpack = struct.Struct(f"<{dimensions}d").unpack
            rows = database.execute("SELECT paper_id, embedding FROM documents")
            scores = ((-fsum(a * b for a, b in zip(vector, unpack(embedding))), paper_id)
                      for paper_id, embedding in rows)
            nearest = heapq.nsmallest(limit, scores)
            return tuple(
                _paper_from_json(database.execute(
                    "SELECT paper_json FROM documents WHERE paper_id = ?", (paper_id,),
                ).fetchone()[0]) for _, paper_id in nearest
            )


@lru_cache(maxsize=2)
def _load_cross_encoder(path: Path):
    try:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        model = AutoModelForSequenceClassification.from_pretrained(path, local_files_only=True)
        if model.config.num_labels != 1:
            raise ValueError("Expected a checkpoint with one relevance logit per pair")
        model.eval()
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        raise experiments.ModelUnavailable("本地交叉编码器无法加载。") from error
    return torch, tokenizer, model


class LocalCrossEncoder:
    """Score each query/paper pair with a local single-logit HF checkpoint."""

    def __init__(
        self, model_path: str | Path, *, model_revision: str | None = None,
        batch_size: int = 16, max_length: int = 256,
    ):
        if batch_size < 1 or max_length < 1:
            raise ValueError("Cross-encoder batch size and max length must be positive")
        self.model_path = Path(model_path).resolve()
        self.model_revision = model_revision
        self.batch_size = batch_size
        self.max_length = max_length

    def score(self, query: str, papers: Sequence[Paper]) -> dict[str, float]:
        query = query.strip()
        if not query or not papers:
            return {}
        if not self.model_path.is_dir():
            raise experiments.ModelUnavailable("本地交叉编码器目录不存在。")
        scores = {}
        with experiments.MODEL_LOCK:
            torch, tokenizer, model = _load_cross_encoder(self.model_path)
            with torch.inference_mode():
                for start in range(0, len(papers), self.batch_size):
                    batch = papers[start:start + self.batch_size]
                    encoded = tokenizer(
                        [query] * len(batch), [_document_text(paper) for paper in batch],
                        padding=True, truncation=True, max_length=self.max_length, return_tensors="pt",
                    )
                    logits = model(**encoded).logits[:, 0].tolist()
                    if len(logits) != len(batch) or any(not isfinite(value) for value in logits):
                        raise ValueError("Cross-encoder returned invalid relevance logits")
                    scores.update((paper.id, value) for paper, value in zip(batch, logits))
        return scores
