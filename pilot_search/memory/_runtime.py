"""Optional Graphiti, Relate and local BGE runtime for the memory adapter."""

import asyncio
import os
from pathlib import Path


_PROJECT = Path(__file__).resolve().parents[2]


def _local_embedding_clients(encoder_path):
    import torch
    from graphiti_core.cross_encoder.client import CrossEncoderClient
    from graphiti_core.embedder.client import EmbedderClient
    from transformers import AutoModel, AutoTokenizer

    class LocalBGE(EmbedderClient):
        def __init__(self):
            self.tokenizer = AutoTokenizer.from_pretrained(encoder_path, local_files_only=True)
            self.model = AutoModel.from_pretrained(encoder_path, local_files_only=True).eval()
            if self.model.config.hidden_size != 384:
                raise ValueError("Graphiti memory requires the 384-dimensional BGE-small encoder")

        async def create(self, input_data):
            texts = [input_data] if isinstance(input_data, str) else list(input_data)
            if len(texts) != 1 or not isinstance(texts[0], str):
                raise ValueError("A Graphiti embedding requires one text input")
            return (await self.create_batch(texts))[0]

        async def create_batch(self, input_data_list):
            if not input_data_list:
                return []
            batch = self.tokenizer(
                input_data_list, padding=True, truncation=True, max_length=512, return_tensors="pt",
            )
            with torch.inference_mode():
                vectors = self.model(**batch).last_hidden_state[:, 0]
                return torch.nn.functional.normalize(vectors, dim=1).tolist()

    class LocalCosineRanker(CrossEncoderClient):
        def __init__(self, embedder):
            self.embedder = embedder

        async def rank(self, query, passages):
            if not passages:
                return []
            query_vector, *passage_vectors = await self.embedder.create_batch([query, *passages])
            scores = [
                (passage, sum(x * y for x, y in zip(query_vector, vector, strict=True)))
                for passage, vector in zip(passages, passage_vectors, strict=True)
            ]
            return sorted(scores, key=lambda score: score[1], reverse=True)

    embedder = LocalBGE()
    return embedder, LocalCosineRanker(embedder)


async def open_graph(*, database=None, encoder_path=None):
    from pilot_search.query.campus import DEEPSEEK_BASE_URL, campus_settings

    settings = campus_settings()
    if settings is None:
        raise RuntimeError("Graphiti requires campus model credentials")
    api_key, base_url, model = settings.api_key, settings.base_url, settings.model
    database = database or os.environ.get(
        "PILOT_SEARCH_GRAPHITI_DATABASE", str(Path.home() / ".pilot-search" / "memory.relate"),
    )
    encoder_path = Path(encoder_path or os.environ.get(
        "PILOT_SEARCH_GRAPHITI_EMBEDDER", str(_PROJECT / ".models" / "encoder"),
    )).expanduser()
    if not encoder_path.is_dir():
        raise RuntimeError(f"The local Graphiti BGE encoder directory is missing: {encoder_path}")

    os.environ.setdefault("GRAPHITI_TELEMETRY_ENABLED", "false")
    os.environ.setdefault("EMBEDDING_DIM", "384")
    from graphiti_core import Graphiti
    from graphiti_core.driver.relate_driver import RelateDriver
    from graphiti_core.llm_client.config import LLMConfig
    from graphiti_core.llm_client.openai_generic_client import OpenAIGenericClient
    from openai import AsyncOpenAI

    embedder, ranker = await asyncio.to_thread(_local_embedding_clients, encoder_path)
    if database != ":memory:":
        database = Path(database).expanduser()
        database.parent.mkdir(parents=True, exist_ok=True)
    driver = RelateDriver(database)
    api_client = AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=40, max_retries=0)
    output_mode = "json_object" if base_url.rstrip("/") == DEEPSEEK_BASE_URL else "json_schema"
    try:
        llm = OpenAIGenericClient(
            LLMConfig(api_key=api_key, model=model, small_model=model, base_url=base_url, temperature=0),
            client=api_client, max_tokens=1600,
            structured_output_mode=os.environ.get("PILOT_SEARCH_GRAPHITI_OUTPUT", output_mode),
        )
        graph = Graphiti(
            graph_driver=driver, llm_client=llm, embedder=embedder,
            cross_encoder=ranker, max_coroutines=2,
        )
        await graph.build_indices_and_constraints()
    except BaseException:
        try:
            await driver.close()
        finally:
            await api_client.close()
        raise
    return graph, api_client
