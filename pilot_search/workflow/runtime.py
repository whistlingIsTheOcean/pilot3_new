import asyncio
import json
import os
from pathlib import Path
from threading import Thread

from pilot_search.evidence.open_access import fetch_open_access
from pilot_search.graph.snapshot import GraphSnapshot
from pilot_search.query.completion import JsonCompletion
from pilot_search.query.experiments import ModelUnavailable, encode
from pilot_search.ranking import GraphEmbeddingIndex
from pilot_search.retrieval.arxiv import ArxivClient
from pilot_search.retrieval.vectors import LocalCrossEncoder, open_paper_index
from pilot_search.transport import DataSourceError
from pilot_search.workflow import ResearchService
from pilot_search.workflow.query_log import QueryLog
from pilot_search.workflow.session import ResearchSession


class MemoryRuntime:
    """Keep the stateful Graphiti driver on one event loop for the local web server."""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = Thread(target=self.loop.run_forever, name="graphiti-memory", daemon=True)
        self.thread.start()
        self.adapter = None

    async def _open(self):
        from pilot_search.memory import GraphitiMemory

        if self.adapter is None:
            self.adapter = await GraphitiMemory.from_environment()
        return self.adapter

    def _run(self, operation):
        future = asyncio.run_coroutine_threadsafe(operation, self.loop)
        try:
            return future.result(timeout=90)
        except (ValueError, ImportError):
            raise
        except Exception as error:
            future.cancel()
            raise DataSourceError("Graphiti 记忆暂不可用") from error

    def interests(self, user_id, topic):
        async def read():
            adapter = await self._open()
            return await adapter.read_interests(user_id, topic)

        return self._run(read())

    def record(self, user_id, session_id, kind, **fields):
        from pilot_search.memory import MemoryEvent

        async def write():
            adapter = await self._open()
            return await adapter.write_event(MemoryEvent(user_id, session_id, kind, **fields))

        return self._run(write())

    def close(self):
        try:
            if self.adapter is not None:
                self._run(self.adapter.close())
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join()
            self.loop.close()


class TextRanking:
    def __init__(self, reranker=None):
        self.reranker = reranker

    def __call__(self, query, papers):
        if not papers:
            return {}
        try:
            vectors = encode(("Represent this sentence for searching relevant passages: " + query, *(
                paper.title + "\n" + (paper.abstract or "") for paper in papers
            )))
            scores = (vectors[1:] @ vectors[0]).tolist()
        except ModelUnavailable as error:
            raise DataSourceError("本地文本模型未就绪") from error
        ids = tuple(paper.id for _, paper in sorted(zip(scores, papers), key=lambda pair: pair[0], reverse=True))
        channels = {"text_similarity": ids}
        if self.reranker is None:
            return channels
        by_id = {paper.id: paper for paper in papers}
        head = ids[:24]
        try:
            scores = self.reranker.score(query, tuple(by_id[paper_id] for paper_id in head))
        except ModelUnavailable:
            return channels
        channels["cross_encoder"] = tuple(sorted(head, key=scores.__getitem__, reverse=True))
        return channels


def create_research_session():
    from pilot_search.evidence.paper_tools import PaperTools
    complete = JsonCompletion.from_environment()
    storage = Path(os.environ.get("PILOT_SEARCH_DATA", Path.home() / ".pilot-search"))
    storage.mkdir(parents=True, exist_ok=True)
    local_index = open_paper_index(storage, use_bge_m3=os.environ.get("PILOT_SEARCH_RECALL_MODEL") != "bge-small")
    graph_vectors = os.environ.get("PILOT_SEARCH_GRAPH_VECTORS")
    graph_snapshot = os.environ.get("PILOT_SEARCH_GRAPH_SNAPSHOT")
    reranker_path = os.environ.get("PILOT_SEARCH_RERANKER")
    embedding_index, snapshot, notices = None, None, []
    if graph_vectors:
        graph_vectors = Path(graph_vectors)
        try:
            checksum = os.environ.get("PILOT_SEARCH_GRAPH_SHA256")
            sidecar = graph_vectors.with_name("results.json")
            if checksum is None and sidecar.is_file():
                checksum = json.loads(sidecar.read_text(encoding="utf-8")).get("artifact_sha256")
            embedding_index = GraphEmbeddingIndex.from_json(graph_vectors, expected_sha256=checksum)
        except (OSError, AttributeError, ValueError):
            notices.append("图向量文件不可用，本轮保留实际路径和 PPR。")
        if graph_snapshot is None and graph_vectors.with_name("graph.json").is_file():
            graph_snapshot = str(graph_vectors.with_name("graph.json"))
    if graph_snapshot:
        try:
            snapshot = GraphSnapshot(graph_snapshot)
        except (OSError, ValueError, KeyError, TypeError):
            notices.append("离线图快照不可用，本轮使用在线图路径。")
    service = ResearchService(
        complete=complete,
        local_index=local_index,
        semantic_rank=TextRanking(LocalCrossEncoder(reranker_path) if reranker_path else None),
        embedding_index=embedding_index,
        graph_snapshot=snapshot,
        fetch_content=fetch_open_access,
        paper_tools=PaperTools(storage / 'paper-text'),
        setup_notices=tuple(notices),
        arxiv=ArxivClient(),
    )
    memory = MemoryRuntime() if complete and os.environ.get("PILOT_SEARCH_MEMORY", "1") != "0" else None
    return ResearchSession(service, memory=memory, query_log=QueryLog(storage / "query-log.jsonl"),
                           reading_path=storage / "reading.sqlite")
