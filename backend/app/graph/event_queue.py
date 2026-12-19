import asyncio
from collections import OrderedDict
from typing import Dict, List, Optional, Tuple
import uuid

MAX_RETAINED_HISTORIES = 50


class _RunChannel:
    def __init__(self) -> None:
        self.history: List[dict] = []
        self.subscribers: List[asyncio.Queue] = []
        self.closed: bool = False


_channels: "OrderedDict[uuid.UUID, _RunChannel]" = OrderedDict()


def _prune_old_channels() -> None:
    while len(_channels) > MAX_RETAINED_HISTORIES:
        oldest_id, oldest = next(iter(_channels.items()))
        if oldest.closed and not oldest.subscribers:
            _channels.pop(oldest_id, None)
        else:
            break


def register_queue(run_id: uuid.UUID) -> asyncio.Queue:
    """Create and register an event channel for *run_id* and return a primary queue."""
    channel = _channels.get(run_id)
    if channel is None:
        channel = _RunChannel()
        _channels[run_id] = channel
        _prune_old_channels()
    if not channel.subscribers:
        q: asyncio.Queue = asyncio.Queue()
        channel.subscribers.append(q)
        return q
    return channel.subscribers[0]


def get_queue(run_id: uuid.UUID) -> Optional[asyncio.Queue]:
    """Return the primary subscriber queue for *run_id* or None if not registered."""
    channel = _channels.get(run_id)
    if channel is None or not channel.subscribers:
        return None
    return channel.subscribers[0]


async def emit_event(run_id: uuid.UUID, event_type: str, payload: dict) -> None:
    """Append an event to the run history and broadcast to all subscribers."""
    channel = _channels.get(run_id)
    if channel is None:
        channel = _RunChannel()
        _channels[run_id] = channel
    event = {"type": event_type, "payload": payload}
    channel.history.append(event)
    for q in list(channel.subscribers):
        await q.put(event)


def get_history(run_id: uuid.UUID) -> List[dict]:
    """Return a snapshot of emitted events for *run_id* without subscribing."""
    channel = _channels.get(run_id)
    return list(channel.history) if channel is not None else []


def subscribe(run_id: uuid.UUID) -> Tuple[List[dict], Optional[asyncio.Queue], bool]:
    """Subscribe to events for *run_id*.

    Returns (history_snapshot, subscriber_queue, already_closed).
    If *run_id* has no channel in memory, returns ([], None, False).
    """
    channel = _channels.get(run_id)
    if channel is None:
        return [], None, False
    history_snapshot = list(channel.history)
    if channel.closed:
        return history_snapshot, None, True
    sub_queue: asyncio.Queue = asyncio.Queue()
    channel.subscribers.append(sub_queue)
    return history_snapshot, sub_queue, False


def unsubscribe(run_id: uuid.UUID, sub_queue: asyncio.Queue) -> None:
    """Detach a subscriber queue when an SSE client disconnects."""
    channel = _channels.get(run_id)
    if channel is None:
        return
    if sub_queue in channel.subscribers:
        channel.subscribers.remove(sub_queue)


def is_run_active(run_id: uuid.UUID) -> bool:
    """Return True if *run_id* currently has an open, active event channel."""
    channel = _channels.get(run_id)
    return channel is not None and not channel.closed


def close_queue(run_id: uuid.UUID) -> None:
    """Mark *run_id* as closed and signal end-of-stream to all subscribers."""
    channel = _channels.get(run_id)
    if channel is None:
        return
    channel.closed = True
    for q in list(channel.subscribers):
        try:
            q.put_nowait(None)
        except asyncio.QueueFull:
            pass
    _prune_old_channels()
