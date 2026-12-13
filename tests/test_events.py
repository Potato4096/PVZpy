"""事件总线：派发、退订、owner 批量退订、延迟队列。"""

from __future__ import annotations

import pytest

from src.core.events import Event, EventBus, GAME_QUIT


def test_emit_reaches_subscribers_with_payload() -> None:
    bus = EventBus()
    seen: list[Event] = []
    bus.subscribe("zombie:died", seen.append)

    assert bus.emit("zombie:died", row=2, kind="basic") == 1
    event = seen[0]
    assert event.name == "zombie:died"
    assert event["row"] == 2
    assert event.get("kind") == "basic"
    assert event.get("missing", "fallback") == "fallback"
    assert "row" in event and "nope" not in event


def test_emit_without_listener_is_free() -> None:
    bus = EventBus()
    assert bus.emit("nobody:cares", x=1) == 0


def test_subscribe_returns_token_and_unsubscribe_is_idempotent() -> None:
    bus = EventBus()
    calls: list[Event] = []
    sub = bus.subscribe(GAME_QUIT, calls.append)

    assert sub.active is True
    assert sub.unsubscribe() is True
    assert sub.active is False
    assert sub.unsubscribe() is False  # 重复退订不报错

    bus.emit(GAME_QUIT)
    assert calls == []


def test_unsubscribe_owner_removes_only_that_owner() -> None:
    bus = EventBus()
    scene, other = object(), object()
    a = bus.subscribe(GAME_QUIT, lambda e: None, owner=scene)
    b = bus.subscribe(GAME_QUIT, lambda e: None, owner=scene)
    c = bus.subscribe(GAME_QUIT, lambda e: None, owner=other)
    d = bus.subscribe(GAME_QUIT, lambda e: None)  # 无主订阅

    assert bus.unsubscribe_owner(scene) == 2
    assert a.active is False and b.active is False
    assert c.active is True and d.active is True
    # None 不参与批量退订，否则会把无主订阅一起清掉
    assert bus.unsubscribe_owner(None) == 0
    assert d.active is True


def test_unsubscribe_during_emit_does_not_break_iteration() -> None:
    bus = EventBus()
    calls: list[str] = []

    def first(event: Event) -> None:
        calls.append("first")
        second_sub.unsubscribe()

    def second(event: Event) -> None:
        calls.append("second")

    bus.subscribe(GAME_QUIT, first)
    second_sub = bus.subscribe(GAME_QUIT, second)
    bus.emit(GAME_QUIT)
    # 快照遍历：派发中退订的监听者本次不再补调，也不会让遍历提前结束
    assert calls == ["first"]

    calls.clear()
    bus.emit(GAME_QUIT)
    assert calls == ["first"]


def test_subscribe_during_emit_waits_for_next_emit() -> None:
    bus = EventBus()
    calls: list[str] = []

    def adder(event: Event) -> None:
        bus.subscribe(GAME_QUIT, lambda e: calls.append("late"))

    bus.subscribe(GAME_QUIT, adder)
    bus.emit(GAME_QUIT)
    assert calls == []
    bus.emit(GAME_QUIT)
    assert calls == ["late"]


def test_handler_exception_does_not_stop_dispatch() -> None:
    bus = EventBus()
    calls: list[str] = []

    def boom(event: Event) -> None:
        calls.append("boom")
        raise ValueError("listener bug")

    bus.subscribe(GAME_QUIT, boom)
    bus.subscribe(GAME_QUIT, lambda e: calls.append("after"))

    assert bus.emit(GAME_QUIT) == 2
    assert calls == ["boom", "after"]


def test_defer_then_flush() -> None:
    bus = EventBus()
    calls: list[Event] = []
    bus.subscribe("sun:collected", calls.append)

    bus.defer("sun:collected", amount=25)
    assert calls == []
    assert bus.pending == 1

    assert bus.flush() == 1
    assert calls[0]["amount"] == 25
    assert bus.pending == 0


def test_flush_respects_limit_and_keeps_backlog() -> None:
    bus = EventBus()
    calls: list[Event] = []
    bus.subscribe("step", calls.append)
    for i in range(5):
        bus.defer("step", index=i)

    assert bus.flush(limit=2) == 2
    assert [e["index"] for e in calls] == [0, 1]
    assert bus.pending == 3


def test_flush_handles_reentrant_defer() -> None:
    bus = EventBus()

    def chain(event: Event) -> None:
        if event["n"] < 3:
            bus.defer("chain", n=event["n"] + 1)

    bus.subscribe("chain", chain)
    bus.defer("chain", n=0)
    assert bus.flush() == 4  # 0 → 1 → 2 → 3


def test_clear_drops_subscriptions_and_queue() -> None:
    bus = EventBus()
    sub = bus.subscribe(GAME_QUIT, lambda e: None)
    bus.defer(GAME_QUIT)

    bus.clear()
    assert sub.active is False
    assert len(bus) == 0
    assert bus.pending == 0


def test_handler_count_and_len() -> None:
    bus = EventBus()
    a = bus.subscribe("a", lambda e: None)
    bus.subscribe("a", lambda e: None)
    bus.subscribe("b", lambda e: None)

    assert bus.handler_count("a") == 2
    assert bus.handler_count("b") == 1
    assert bus.handler_count("c") == 0
    assert len(bus) == 3

    a.unsubscribe()
    assert bus.handler_count("a") == 1
    assert len(bus) == 2


def test_repr_is_readable() -> None:
    bus = EventBus()
    bus.subscribe("a", lambda e: None)
    assert "a" in repr(bus)
    assert "Event" in repr(Event("a", {"k": 1}))


def test_bus_is_isolated_per_instance() -> None:
    first, second = EventBus(), EventBus()
    calls: list[Event] = []
    first.subscribe("x", calls.append)
    second.emit("x")
    assert calls == []
    with pytest.raises(KeyError):
        Event("x")["missing"]
