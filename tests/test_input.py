"""输入快照：跨帧暂存、按逻辑步消费、失焦清理。"""

from __future__ import annotations

import pygame

from src.core.input import InputState


def key_event(kind: int, key: int) -> pygame.event.Event:
    return pygame.event.Event(kind, {"key": key, "mod": 0, "unicode": "", "scancode": 0})


def mouse_event(kind: int, pos: tuple[int, int], button: int = 1) -> pygame.event.Event:
    return pygame.event.Event(kind, {"pos": pos, "button": button})


def wheel_event(y: int, x: int = 0) -> pygame.event.Event:
    return pygame.event.Event(pygame.MOUSEWHEEL, {"y": y, "x": x, "flipped": False})


def test_key_down_persists_and_pressed_is_edge_only() -> None:
    state = InputState()
    assert state.handle_event(key_event(pygame.KEYDOWN, pygame.K_a)) is True

    state.begin_tick()
    assert state.key_down(pygame.K_a) is True
    assert state.key_pressed(pygame.K_a) is True
    state.end_tick()

    # 下一步：按住仍在，但「刚按下」不再成立
    state.begin_tick()
    assert state.key_down(pygame.K_a) is True
    assert state.key_pressed(pygame.K_a) is False
    state.end_tick()

    state.handle_event(key_event(pygame.KEYUP, pygame.K_a))
    state.begin_tick()
    assert state.key_down(pygame.K_a) is False
    assert state.key_released(pygame.K_a) is True


def test_input_before_first_tick_is_not_lost() -> None:
    state = InputState()
    state.handle_event(key_event(pygame.KEYDOWN, pygame.K_SPACE))
    # 这一帧没有逻辑步：主循环不会调 begin_tick，边沿必须还在队列里
    assert state.key_pressed(pygame.K_SPACE) is False

    state.begin_tick()
    assert state.key_pressed(pygame.K_SPACE) is True


def test_multiple_ticks_consume_click_once() -> None:
    state = InputState()
    state.handle_event(mouse_event(pygame.MOUSEBUTTONDOWN, (100, 120)))

    state.begin_tick()
    assert state.mouse_clicked() is True
    state.end_tick()

    # 同一帧补的第二个逻辑步不该重复触发
    state.begin_tick()
    assert state.mouse_clicked() is False
    assert state.mouse_down() is True
    state.end_tick()

    state.handle_event(mouse_event(pygame.MOUSEBUTTONUP, (100, 120)))
    state.begin_tick()
    assert state.mouse_down() is False
    assert state.mouse_released() is True


def test_mouse_position_and_delta() -> None:
    state = InputState()
    state.handle_event(mouse_event(pygame.MOUSEMOTION, (10, 20)))
    state.begin_tick()
    assert state.mouse_pos == (10, 20)
    assert state.mouse_pos_f == (10.0, 20.0)
    state.end_tick()

    state.handle_event(mouse_event(pygame.MOUSEMOTION, (13, 18)))
    state.begin_tick()
    assert state.mouse_delta == (3, -2)
    state.end_tick()


def test_wheel_accumulates_then_clears() -> None:
    state = InputState()
    state.handle_event(wheel_event(1))
    state.handle_event(wheel_event(1))
    state.begin_tick()
    assert state.wheel_y == 2
    state.end_tick()
    assert state.wheel_y == 0


def test_focus_lost_clears_held_keys() -> None:
    state = InputState()
    state.handle_event(key_event(pygame.KEYDOWN, pygame.K_LSHIFT))
    state.handle_event(mouse_event(pygame.MOUSEBUTTONDOWN, (1, 1)))

    assert state.handle_event(pygame.event.Event(pygame.WINDOWFOCUSLOST)) is True
    assert state.keys_down == frozenset()
    assert state.buttons_down == frozenset()


def test_unrelated_event_is_ignored() -> None:
    state = InputState()
    assert state.handle_event(pygame.event.Event(pygame.USEREVENT)) is False
    assert state.mouse_pos == (0, 0)


def test_reset_clears_everything() -> None:
    state = InputState()
    state.handle_event(key_event(pygame.KEYDOWN, pygame.K_d))
    state.handle_event(mouse_event(pygame.MOUSEMOTION, (5, 5)))
    state.reset()

    state.begin_tick()
    assert state.key_down(pygame.K_d) is False
    assert state.key_pressed(pygame.K_d) is False
    assert state.mouse_pos == (5, 5)  # 位置保留，切场景后鼠标还在原处


def test_repr_is_readable() -> None:
    state = InputState()
    state.handle_event(mouse_event(pygame.MOUSEMOTION, (7, 9)))
    text = repr(state)
    assert "InputState" in text
    assert "(7, 9)" in text
