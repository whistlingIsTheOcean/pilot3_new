import asyncio
import os
import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace

from pilot_search.memory import GraphitiMemory, MemoryEvent


def favorite(kind, hour, *, user_id="alice", event_id=None):
    return MemoryEvent(
        user_id, f"session-{hour}", kind, paper_id="work:informer", paper_title="Informer",
        source_ids=("run-1",), occurred_at=f"2026-11-27T{hour:02}:00:00Z", event_id=event_id,
    )


def preference(topic, value, hour, concept_id=None):
    return MemoryEvent(
        "alice", f"session-{hour}", "preference_set", topic=topic, slot="ranking_priority",
        value=value, concept_id=concept_id, occurred_at=f"2026-11-27T{hour:02}:00:00Z",
        source_ids=("message-1",), reason="The user confirmed this standing preference.",
    )


class FakeGraph:
    def __init__(self):
        self.records = {}
        self.calls = []
        self.fail = False
        self.nodes = SimpleNamespace(episode=self)

    async def get_by_group_ids(self, group_ids):
        return deepcopy([record for record in self.records.values() if record.group_id in group_ids])

    async def save(self, episode):
        self.records[episode.uuid] = deepcopy(episode)

    async def add_episode(self, **request):
        self.calls.append(request)
        if self.fail:
            raise OSError("model temporarily unavailable")
        return SimpleNamespace(episode=deepcopy(self.records[request["uuid"]]))

    async def close(self):
        pass


class MemoryTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.graph = FakeGraph()
        self.memory = GraphitiMemory(self.graph, episode_factory=lambda **fields: SimpleNamespace(
            source="json", **fields,
        ))

    async def test_favorite_intervals_isolation_and_out_of_order_history(self):
        add = favorite("favorite_added", 8)
        cancel = favorite("favorite_removed", 9)
        add_again = favorite("favorite_added", 10)
        bob = favorite("favorite_added", 9, user_id="bob")
        for event in (add, add_again, bob, cancel):
            await self.memory.write_event(event)

        active = await self.memory.read_interests("alice", as_of=add.occurred_at)
        self.assertEqual(active.seeds, {"work:informer": 1.0})
        self.assertEqual(active.favorites[0].source_ids, ("run-1",))
        cancelled = await self.memory.read_interests("alice", as_of=cancel.occurred_at)
        self.assertEqual(cancelled.seeds, {})
        self.assertEqual(cancelled.preferences, ())
        self.assertEqual([event.kind for event in cancelled.history], [add.kind, cancel.kind])
        restored = await self.memory.read_interests("alice", as_of=add_again.occurred_at)
        self.assertEqual(restored.favorites[0].session_id, add_again.session_id)
        self.assertEqual(len(await self.memory.read_history("bob")), 1)
        self.assertEqual(len({episode.group_id for episode in self.graph.records.values()}), 2)
        self.assertEqual(self.graph.calls, [])

    async def test_preference_replacement_and_scope(self):
        initial = preference("forecasting", "lightweight models", 8, "concept:efficient")
        corrected = preference("forecasting", "predictive accuracy", 10, "concept:accuracy")
        global_value = preference(None, "reproducible", 7, "concept:open")
        vision = preference("vision", "few-shot models", 9, "concept:fewshot")
        for event in (global_value, initial, vision, corrected):
            await self.memory.write_event(event)

        past = await self.memory.read_interests("alice", "forecasting", initial.occurred_at)
        self.assertEqual(past.seeds, {"concept:efficient": 1.0})
        current = await self.memory.read_interests("alice", "forecasting")
        self.assertEqual(current.seeds, {"concept:accuracy": 1.0})
        self.assertEqual(current.preferences[0].value, "predictive accuracy")
        self.assertEqual(current.preferences[0].source_ids, ("message-1",))
        self.assertIn("lightweight models", [event.value for event in current.history])
        self.assertEqual((await self.memory.read_interests("alice", "vision")).seeds, {"concept:fewshot": 1.0})
        self.assertEqual((await self.memory.read_interests("alice")).seeds, {"concept:open": 1.0})
        self.assertEqual((await self.memory.read_interests("bob", "forecasting")).seeds, {})

    async def test_idempotence_when_retried_concurrently_or_after_ingestion_failure(self):
        event = replace(preference(None, "lightweight models", 8), event_id="stable-key", occurred_at=None)
        self.graph.fail = True
        with self.assertRaises(OSError):
            await self.memory.write_event(event)
        self.assertEqual(await self.memory.read_history("alice"), ())
        self.graph.fail = False

        first, second = await asyncio.gather(self.memory.write_event(event), self.memory.write_event(event))
        self.assertEqual(first, second)
        self.assertEqual(await self.memory.read_history("alice"), (first,))
        self.assertEqual(len(self.graph.records), 1)
        self.assertEqual(len(self.graph.calls), 2)
        self.assertEqual(self.graph.calls[0]["uuid"], self.graph.calls[1]["uuid"])
        with self.assertRaisesRegex(ValueError, "already in use"):
            await self.memory.write_event(replace(event, value="accuracy"))
        self.assertEqual(len(self.graph.calls), 2)

    async def test_search_is_recorded_without_model_calls_or_interest_seeds(self):
        search = MemoryEvent("alice", "session-1", "search", value="Forecasting models", event_id="search-1",
                             occurred_at="2026-11-27T07:00:00Z")
        recorded = await self.memory.write_event(search)
        self.assertEqual(await self.memory.write_event(search), recorded)
        self.assertEqual(self.graph.calls, [])
        state = await self.memory.read_interests("alice")
        self.assertEqual(state.history, (recorded,))
        self.assertEqual(state.seeds, {})
        self.assertEqual(state.preferences, ())
        bookmark = favorite("favorite_added", 8, event_id="bookmark-1")
        self.graph.fail = True
        saved = await self.memory.write_event(bookmark)
        self.assertEqual(await self.memory.write_event(bookmark), saved)
        self.assertEqual(self.graph.calls, [])
        self.graph.fail = False
        await self.memory.write_event(preference(None, "lightweight", 9))
        self.assertEqual(self.graph.calls[0]["previous_episode_uuids"], [])

    async def test_retry_completes_pending_bookmark_from_the_previous_write_path(self):
        event = favorite("favorite_added", 8, event_id="old-bookmark")
        saved = await self.memory.write_event(event)
        episode = next(iter(self.graph.records.values()))
        episode.source_description += "/pending"
        self.assertEqual(await self.memory.read_history("alice"), ())
        self.assertEqual(await self.memory.write_event(event), saved)
        self.assertEqual((await self.memory.read_interests("alice")).favorites, (saved,))
        self.assertEqual(self.graph.calls, [])


@unittest.skipUnless(find_spec("graphiti_core") and find_spec("relate"), "Graphiti Relate is optional")
class RelateIntegrationTest(unittest.IsolatedAsyncioTestCase):
    async def test_reopen_real_graphiti_episodes_and_temporal_projection(self):
        os.environ.setdefault("GRAPHITI_TELEMETRY_ENABLED", "false")
        os.environ.setdefault("EMBEDDING_DIM", "384")
        from graphiti_core import Graphiti
        from graphiti_core.cross_encoder.client import CrossEncoderClient
        from graphiti_core.driver.relate_driver import RelateDriver
        from graphiti_core.embedder.client import EmbedderClient
        from graphiti_core.llm_client.client import LLMClient

        class FakeLLM(LLMClient):
            def __init__(self):
                super().__init__(None)
                self.calls = 0

            async def _generate_response(self, messages, response_model, *args, **kwargs):
                self.calls += 1
                if response_model.__name__ == "ExtractedEntities":
                    return {"extracted_entities": []}
                if response_model.__name__ == "ExtractedEdges":
                    return {"edges": []}
                raise AssertionError(response_model.__name__)

        class FakeEmbedder(EmbedderClient):
            async def create(self, input_data):
                return [1.0] + [0.0] * 383

            async def create_batch(self, input_data_list):
                return [await self.create(item) for item in input_data_list]

        class FakeRanker(CrossEncoderClient):
            async def rank(self, query, passages):
                return [(passage, 1.0) for passage in passages]

        llm = FakeLLM()

        def open_relate(path):
            return GraphitiMemory(Graphiti(
                graph_driver=RelateDriver(path), llm_client=llm,
                embedder=FakeEmbedder(), cross_encoder=FakeRanker(),
            ))

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "interests.relate"
            memory = open_relate(path)
            try:
                await memory._graph.build_indices_and_constraints()
                add = await memory.write_event(favorite("favorite_added", 8))
                cancel = await memory.write_event(favorite("favorite_removed", 9))
                self.assertEqual(llm.calls, 0)
                old_preference = await memory.write_event(preference("forecasting", "lightweight models", 10))
                new_preference = await memory.write_event(preference("forecasting", "predictive accuracy", 11))
                self.assertGreater(llm.calls, 0)
                model_calls = llm.calls
                search = await memory.write_event(MemoryEvent(
                    "alice", "session-1", "search", value="Forecasting", occurred_at="2026-11-27T12:00:00Z",
                ))
                self.assertEqual(llm.calls, model_calls)
            finally:
                await memory.close()

            reopened = open_relate(path)
            try:
                model_calls = llm.calls
                self.assertEqual(await reopened.read_history("alice"), (add, cancel, old_preference, new_preference, search))
                self.assertEqual((await reopened.read_interests("alice", as_of=add.occurred_at)).seeds,
                                 {"work:informer": 1.0})
                self.assertEqual((await reopened.read_interests("alice")).seeds, {})
                past = await reopened.read_interests("alice", "forecasting", old_preference.occurred_at)
                current = await reopened.read_interests("alice", "forecasting")
                self.assertEqual(past.preferences, (old_preference,))
                self.assertEqual(current.preferences, (new_preference,))
                self.assertFalse(await reopened.read_history("bob"))
                self.assertEqual(await reopened.write_event(favorite("favorite_added", 8)), add)
                self.assertEqual(llm.calls, model_calls)
            finally:
                await reopened.close()
