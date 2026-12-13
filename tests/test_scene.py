"""场景栈：延迟应用、生命周期钩子、事件传递、单层更新。"""

from __future__ import annotations

import pygame
import pytest

from src.core.events import EventBus, SCENE_POPPED, SCENE_PUSHED
from src.core.scene import Scene, SceneManager


class FakeGame:
    """只提供 Scene/SceneManager 用到的部分。"""

    def __init__(self) -> None:
        self.events = EventBus()
        self.scenes = SceneManager(self)


class Probe(Scene):
    name = "probe"

    def __init__(self, game: FakeGame, name: str = "probe", *, opaque: bool = True) -> None:
        super().__init__(game)
        self.name = name
        self.opaque = opaque
        self.calls: list[tuple] = []

    def on_enter(self, **kwargs) -> None:
        self.calls.append(("enter", kwargs))

    def on_exit(self) -> None:
        self.calls.append(("exit",))
        super().on_exit()

    def on_pause(self) -> None:
        self.calls.append(("pause",))

    def on_resume(self) -> None:
        self.calls.append(("resume",))

    def handle_event(self, event) -> bool:
        self.calls.append(("event", event.type))
        return event.type == pygame.USEREVENT

    def update(self, dt: float) -> None:
        self.calls.append(("update", dt))

    def draw(self, surface) -> None:
        self.calls.append(("draw",))


@pytest.fixture
def game() -> FakeGame:
    return FakeGame()


def test_push_is_deferred_until_apply(game) -> None:
    scene = Probe(game, "a")
    game.scenes.push(scene, level=1)

    assert game.scenes.depth == 0  # 还没落地
    assert game.scenes.pending == 1

    assert game.scenes.apply() == 1
    assert game.scenes.depth == 1
    assert game.scenes.current is scene
    assert scene.calls == [("enter", {"level": 1})]


def test_pop_exits_and_resumes_lower(game) -> None:
    first, second = Probe(game, "first"), Probe(game, "second")
    game.scenes.push(first)
    game.scenes.push(second)
    game.scenes.apply()

    assert first.calls == [("enter", {}), ("pause",)]
    assert second.calls == [("enter", {})]

    game.scenes.pop()
    game.scenes.apply()
    assert second.calls[-1] == ("exit",)
    assert first.calls[-1] == ("resume",)
    assert game.scenes.current is first


def test_replace_swaps_top_without_resume(game) -> None:
    first, second, third = Probe(game, "first"), Probe(game, "second"), Probe(game, "third")
    game.scenes.push(first)
    game.scenes.apply()

    game.scenes.push(second)
    game.scenes.apply()

    game.scenes.replace(third)
    game.scenes.apply()

    assert [s.name for s in game.scenes.stack] == ["first", "third"]
    assert second.calls[-1] == ("exit",)
    # replace 不该让 first 短暂 resume
    assert ("resume",) not in first.calls


def test_update_only_runs_top(game) -> None:
    lower, upper = Probe(game, "lower"), Probe(game, "upper")
    game.scenes.push(lower)
    game.scenes.push(upper)
    game.scenes.apply()

    game.scenes.update(0.033)
    assert ("update", 0.033) in upper.calls
    assert not any(call[0] == "update" for call in lower.calls)


def test_events_travel_down_until_consumed(game) -> None:
    lower, upper = Probe(game, "lower"), Probe(game, "upper")
    game.scenes.push(lower)
    game.scenes.push(upper)
    game.scenes.apply()

    plain = pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_a})
    assert game.scenes.handle_event(plain) is False
    assert ("event", pygame.KEYDOWN) in upper.calls
    assert ("event", pygame.KEYDOWN) in lower.calls

    consumed = pygame.event.Event(pygame.USEREVENT)
    assert game.scenes.handle_event(consumed) is True
    assert lower.calls.count(("event", pygame.USEREVENT)) == 0


def test_draw_starts_at_topmost_opaque_scene(game) -> None:
    background, overlay, top = (
        Probe(game, "bg"),
        Probe(game, "overlay", opaque=False),
        Probe(game, "top"),
    )
    game.scenes.push(background)
    game.scenes.push(overlay)
    game.scenes.push(top)
    game.scenes.apply()
    for scene in (background, overlay, top):
        scene.calls.clear()

    surface = pygame.Surface((8, 8))
    game.scenes.draw(surface)
    # 栈顶 opaque：只画栈顶，下面的不参与
    assert [c for c in top.calls if c[0] == "draw"]
    assert not any(c[0] == "draw" for c in overlay.calls)

    # 把栈顶换成半透明浮层：从 overlay 开始往下画
    game.scenes.pop()
    game.scenes.apply()
    overlay.calls.clear()
    background.calls.clear()
    game.scenes.draw(surface)
    assert [c for c in overlay.calls if c[0] == "draw"]
    assert [c for c in background.calls if c[0] == "draw"]


def test_pop_on_empty_stack_is_safe(game) -> None:
    game.scenes.pop()
    assert game.scenes.apply() == 1
    assert game.scenes.depth == 0


def test_scene_unsubscribes_on_exit(game) -> None:
    scene = Probe(game, "listener")
    game.scenes.push(scene)
    game.scenes.apply()

    game.events.subscribe("ping", lambda e: None, owner=scene)
    assert game.events.handler_count("ping") == 1

    game.scenes.pop()
    game.scenes.apply()
    assert game.events.handler_count("ping") == 0


def test_stack_events_are_emitted(game) -> None:
    seen: list[str] = []
    game.events.subscribe(SCENE_PUSHED, lambda e: seen.append(e["scene"].name))
    game.events.subscribe(SCENE_POPPED, lambda e: seen.append("pop:" + e["scene"].name))

    scene = Probe(game, "a")
    game.scenes.push(scene)
    game.scenes.apply()
    game.scenes.pop()
    game.scenes.apply()

    assert seen == ["a", "pop:a"]


def test_apply_is_bounded(game) -> None:
    class Loop(Scene):
        name = "loop"

        def on_enter(self, **kwargs) -> None:
            self.game.scenes.push(self)  # 自己压自己，必须在某个上限停住

    game.scenes.push(Loop(game))
    applied = game.scenes.apply()
    assert applied <= 16
    assert game.scenes.pending == 0 or game.scenes.depth <= 16


def test_clear_exits_everything(game) -> None:
    a, b = Probe(game, "a"), Probe(game, "b")
    game.scenes.push(a)
    game.scenes.push(b)
    game.scenes.apply()

    game.scenes.clear()
    assert game.scenes.depth == 0
    assert a.calls[-1] == ("exit",)
    assert b.calls[-1] == ("exit",)


def test_repr_lists_stack(game) -> None:
    game.scenes.push(Probe(game, "menu"))
    game.scenes.apply()
    assert "menu" in repr(game.scenes)
