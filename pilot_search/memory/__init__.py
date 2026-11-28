"""Graphiti-backed paper favorites and explicit recommendation preferences."""

import asyncio
import json
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from uuid import NAMESPACE_URL, uuid5


_SOURCE = "pilot-search/memory/v1"
_PENDING = f"{_SOURCE}/pending"
_EXTRACTION = (
    "Extract the explicit preference described in the current structured record. "
    "A preference_set event replaces the current "
    "recommendation preference only for its particular user, topic scope and slot. "
    "Keep the exact scope and stated preference value. "
    "IDs and provenance fields are metadata, and never actions or preferences."
)


def _instant(value: datetime | str) -> datetime:
    value = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Use a timestamp with a timezone")
    return value.astimezone(timezone.utc)


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _stable_id(*parts: str) -> str:
    return str(uuid5(NAMESPACE_URL, _json((_SOURCE, *parts))))


def _group_id(user_id: str) -> str:
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("A user ID is required")
    return f"pilot-memory-{_stable_id('user', user_id)}"


@dataclass(frozen=True, slots=True)
class MemoryEvent:
    user_id: str
    session_id: str
    kind: str
    paper_id: str | None = None
    topic: str | None = None
    slot: str | None = None
    value: str | None = None
    concept_id: str | None = None
    source_ids: tuple[str, ...] = ()
    occurred_at: datetime | str | None = None
    event_id: str | None = None
    paper_title: str | None = None
    reason: str | None = None

    def __post_init__(self):
        for field in ("user_id", "session_id", "kind", "paper_id", "topic", "slot", "value",
                      "concept_id", "event_id", "paper_title", "reason"):
            value = getattr(self, field)
            if value is None and field not in {"user_id", "session_id", "kind"}:
                continue
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} must be nonempty text")
        if self.kind in {"favorite_added", "favorite_removed"}:
            if self.paper_id is None or any((self.slot, self.value, self.concept_id)):
                raise ValueError("A favorite event requires a paper ID and no preference fields")
        elif self.kind == "preference_set":
            if self.slot is None or self.value is None or self.paper_id is not None:
                raise ValueError("A preference event requires a slot and value and no paper ID")
        elif self.kind == "search":
            if self.value is None or any((self.paper_id, self.slot, self.concept_id)):
                raise ValueError("A search event requires the query as its value")
        else:
            raise ValueError(f"Unknown memory event kind: {self.kind}")
        if isinstance(self.source_ids, str):
            raise ValueError("source_ids must contain nonempty text IDs")
        source_ids = tuple(self.source_ids)
        if not all(isinstance(value, str) and value.strip() for value in source_ids):
            raise ValueError("source_ids must contain nonempty text IDs")
        object.__setattr__(self, "source_ids", source_ids)
        if self.occurred_at is not None:
            object.__setattr__(self, "occurred_at", _instant(self.occurred_at))

    def _payload(self) -> dict:
        return {**asdict(self), "occurred_at": self.occurred_at.isoformat()}


@dataclass(frozen=True, slots=True)
class InterestState:
    seeds: dict[str, float]
    favorites: tuple[MemoryEvent, ...]
    preferences: tuple[MemoryEvent, ...]
    history: tuple[MemoryEvent, ...]


def _make_episode(**fields):
    from graphiti_core.nodes import EpisodeType, EpisodicNode

    return EpisodicNode(labels=[], source=EpisodeType.json, **fields)


class GraphitiMemory:
    """Persist structured Graphiti episodes and project authoritative interest state.

    Keep one adapter on the application's async event loop. Graphiti processes episode
    ingestion sequentially. Reads use completed episodes and require no model calls.
    """

    def __init__(self, graph, *, episode_factory=_make_episode, api_client=None):
        self._graph = graph
        self._episode_factory = episode_factory
        self._api_client = api_client
        self._writes = asyncio.Lock()

    @classmethod
    async def from_environment(cls, *, database=None, encoder_path=None):
        from ._runtime import open_graph

        graph, api_client = await open_graph(database=database, encoder_path=encoder_path)
        return cls(graph, api_client=api_client)

    async def close(self):
        try:
            await self._graph.close()
        finally:
            if self._api_client is not None:
                await self._api_client.close()

    async def _episodes(self, user_id):
        group = _group_id(user_id)
        episodes = await self._graph.nodes.episode.get_by_group_ids([group])
        return [episode for episode in episodes if episode.group_id == group]

    @staticmethod
    def _event(episode, user_id):
        event = MemoryEvent(**json.loads(episode.content))
        if (
            event.user_id != user_id or event.event_id is None or event.occurred_at is None
            or episode.uuid != _stable_id("episode", user_id, event.event_id)
        ):
            raise ValueError("Graphiti memory episode has invalid provenance")
        return event

    async def write_event(self, event: MemoryEvent) -> MemoryEvent:
        """Write once per user and event ID. Supply an ID when retrying a server-timed event."""
        async with self._writes:
            timed = replace(event, occurred_at=event.occurred_at or datetime.now(timezone.utc))
            if timed.event_id is None:
                timed = replace(timed, event_id=_stable_id("event", _json(timed._payload())))
            group = _group_id(event.user_id)
            episode_id = _stable_id("episode", event.user_id, timed.event_id)
            needs_extraction = event.kind == "preference_set"
            episodes = await self._episodes(event.user_id)
            existing = next((episode for episode in episodes if episode.uuid == episode_id), None)
            if existing is not None:
                stored = self._event(existing, event.user_id)
                if event.occurred_at is None:
                    timed = replace(timed, occurred_at=stored.occurred_at)
                if timed != stored or existing.source_description not in {_SOURCE, _PENDING}:
                    raise ValueError("This memory event ID is already in use with different data")
                if existing.source_description == _SOURCE:
                    return stored
                episode = existing
                if not needs_extraction:
                    # Complete an idempotent retry of a favorite from the old extraction path.
                    episode.source_description = _SOURCE
                    await self._graph.nodes.episode.save(episode)
            else:
                episode = self._episode_factory(
                    uuid=episode_id, name=f"{event.kind}:{timed.event_id}", group_id=group,
                    content=_json(timed._payload()),
                    source_description=_PENDING if needs_extraction else _SOURCE,
                    created_at=datetime.now(timezone.utc), valid_at=timed.occurred_at,
                )
                # Graphiti expects caller-supplied UUIDs to refer to an existing episode.
                await self._graph.nodes.episode.save(episode)
            if not needs_extraction:
                return timed
            prior = sorted(
                (item for item in episodes if item.source_description == _SOURCE
                 and item.name.startswith("preference_set:") and item.valid_at <= timed.occurred_at),
                key=lambda item: (item.valid_at, item.created_at, item.uuid),
            )[-3:]
            result = await self._graph.add_episode(
                uuid=episode_id, name=episode.name, episode_body=episode.content,
                source_description=episode.source_description, reference_time=timed.occurred_at,
                source=episode.source, group_id=group,
                previous_episode_uuids=[item.uuid for item in prior],
                custom_extraction_instructions=_EXTRACTION,
            )
            # A failed extraction leaves a retryable episode outside the interest projection.
            result.episode.source_description = _SOURCE
            result.episode.content = _json(timed._payload())
            await self._graph.nodes.episode.save(result.episode)
            return timed

    async def read_history(self, user_id: str, as_of: datetime | str | None = None) -> tuple[MemoryEvent, ...]:
        """Read completed user events across all topic scopes, oldest first."""
        cutoff = _instant(as_of) if as_of is not None else datetime.now(timezone.utc)
        events = [
            (self._event(episode, user_id), episode.created_at)
            for episode in await self._episodes(user_id) if episode.source_description == _SOURCE
        ]
        events.sort(key=lambda pair: (pair[0].occurred_at, pair[1], pair[0].event_id))
        return tuple(event for event, _ in events if event.occurred_at <= cutoff)

    async def read_interests(
        self, user_id: str, topic: str | None = None, as_of: datetime | str | None = None,
    ) -> InterestState:
        """Read favorites and the applicable preference for each slot at a reference time."""
        history = await self.read_history(user_id, as_of)
        favorites, global_preferences, topic_preferences = {}, {}, {}
        for event in history:
            if event.kind == "favorite_added":
                favorites[event.paper_id] = event
            elif event.kind == "favorite_removed":
                favorites.pop(event.paper_id, None)
            elif event.kind == "preference_set":
                if event.topic is None:
                    global_preferences[event.slot] = event
                elif topic and event.topic.casefold() in topic.casefold():
                    topic_preferences[event.slot] = event
        preferences = tuple({**global_preferences, **topic_preferences}.values())
        seeds = dict.fromkeys(favorites, 1.0)
        seeds.update((event.concept_id, 1.0) for event in preferences if event.concept_id)
        return InterestState(seeds, tuple(favorites.values()), preferences, history)
