"""输入快照：把 pygame 的事件流转成「这一逻辑步能直接问」的状态。

渲染帧率不设上限、逻辑固定 30 tps，两者不是一回事：一帧内可能发生 0 个逻辑步，
也可能补 3 个。输入必须**按逻辑步消费**，否则一次点击会被 3 个 tick 各算一次。

用法：

```python
game.input.handle_event(event)   # 渲染帧内：只累积
...
game.input.begin_tick()          # 每个逻辑步开始时：边沿状态生效
scene.handle_event()             # 或直接读
game.input.end_tick()            # 逻辑步结束时：清掉边沿
```

跨帧的按键由 ``_pending_*`` 暂存，``begin_tick`` 才并进 ``just_*``：
一帧 0 步时输入不会丢，一帧多步时也只算一次。
"""

from __future__ import annotations

from typing import Final

import pygame

__all__ = ["InputState"]

_MOUSE_BUTTONS: Final = (1, 2, 3, 4, 5)


class InputState:
    """鼠标与键盘的当前状态。单线程，事件驱动。"""

    __slots__ = (
        "_buttons_down",
        "_keys_down",
        "_mouse_pos",
        "_pending_buttons_down",
        "_pending_buttons_up",
        "_pending_keys_down",
        "_pending_keys_up",
        "_prev_mouse_pos",
        "_wheel_x",
        "_wheel_y",
        "_just_buttons_down",
        "_just_buttons_up",
        "_just_keys_down",
        "_just_keys_up",
    )

    def __init__(self) -> None:
        self._keys_down: set[int] = set()
        self._buttons_down: set[int] = set()
        #: 渲染帧内累积的边沿，等下一个逻辑步认领
        self._pending_keys_down: set[int] = set()
        self._pending_keys_up: set[int] = set()
        self._pending_buttons_down: set[int] = set()
        self._pending_buttons_up: set[int] = set()
        #: 本逻辑步的边沿
        self._just_keys_down: set[int] = set()
        self._just_keys_up: set[int] = set()
        self._just_buttons_down: set[int] = set()
        self._just_buttons_up: set[int] = set()

        self._mouse_pos: tuple[int, int] = (0, 0)
        self._prev_mouse_pos: tuple[int, int] = (0, 0)
        self._wheel_x: int = 0
        self._wheel_y: int = 0

    # ------------------------------------------------------------ 事件入口
    def handle_event(self, event: pygame.event.Event) -> bool:
        """吃一个 pygame 事件并更新状态，返回是否与输入相关。"""
        kind = event.type

        if kind == pygame.KEYDOWN:
            self._pending_keys_down.add(event.key)
            self._pending_keys_up.discard(event.key)
            self._keys_down.add(event.key)
            return True

        if kind == pygame.KEYUP:
            self._pending_keys_up.add(event.key)
            self._pending_keys_down.discard(event.key)
            self._keys_down.discard(event.key)
            return True

        if kind == pygame.MOUSEMOTION:
            self._mouse_pos = event.pos
            return True

        if kind == pygame.MOUSEBUTTONDOWN:
            self._mouse_pos = event.pos
            if event.button in _MOUSE_BUTTONS:
                self._buttons_down.add(event.button)
                self._pending_buttons_down.add(event.button)
                self._pending_buttons_up.discard(event.button)
            return True

        if kind == pygame.MOUSEBUTTONUP:
            self._mouse_pos = event.pos
            self._buttons_down.discard(event.button)
            self._pending_buttons_up.add(event.button)
            self._pending_buttons_down.discard(event.button)
            return True

        if kind == pygame.MOUSEWHEEL:
            self._wheel_x += getattr(event, "x", 0)
            self._wheel_y += event.y
            return True

        if kind == pygame.WINDOWFOCUSLOST:
            # 失焦时收不到 KEYUP，不清会留下「一直按住」的幽灵按键
            self._keys_down.clear()
            self._buttons_down.clear()
            return True

        return False

    # ------------------------------------------------------------ 逻辑步边界
    def begin_tick(self) -> None:
        """逻辑步开始：把渲染帧内累积的边沿交给本步。"""
        self._just_keys_down = self._pending_keys_down
        self._just_keys_up = self._pending_keys_up
        self._just_buttons_down = self._pending_buttons_down
        self._just_buttons_up = self._pending_buttons_up
        self._pending_keys_down = set()
        self._pending_keys_up = set()
        self._pending_buttons_down = set()
        self._pending_buttons_up = set()

    def end_tick(self) -> None:
        """逻辑步结束：清掉边沿与滚轮增量，持续状态保留。"""
        self._just_keys_down.clear()
        self._just_keys_up.clear()
        self._just_buttons_down.clear()
        self._just_buttons_up.clear()
        self._prev_mouse_pos = self._mouse_pos
        self._wheel_x = 0
        self._wheel_y = 0

    # ---------------------------------------------------------------- 键盘
    def key_down(self, key: int) -> bool:
        """按键当前是否按住。"""
        return key in self._keys_down

    def key_pressed(self, key: int) -> bool:
        """本逻辑步内是否刚按下。"""
        return key in self._just_keys_down

    def key_released(self, key: int) -> bool:
        """本逻辑步内是否刚松开。"""
        return key in self._just_keys_up

    @property
    def keys_down(self) -> frozenset[int]:
        return frozenset(self._keys_down)

    # ---------------------------------------------------------------- 鼠标
    def mouse_down(self, button: int = 1) -> bool:
        return button in self._buttons_down

    def mouse_clicked(self, button: int = 1) -> bool:
        """本逻辑步内是否刚按下（点击的起始沿）。"""
        return button in self._just_buttons_down

    def mouse_released(self, button: int = 1) -> bool:
        return button in self._just_buttons_up

    @property
    def buttons_down(self) -> frozenset[int]:
        return frozenset(self._buttons_down)

    @property
    def mouse_pos(self) -> tuple[int, int]:
        return self._mouse_pos

    @property
    def mouse_pos_f(self) -> tuple[float, float]:
        x, y = self._mouse_pos
        return float(x), float(y)

    @property
    def mouse_delta(self) -> tuple[int, int]:
        """自上一个逻辑步以来的位移。"""
        return (
            self._mouse_pos[0] - self._prev_mouse_pos[0],
            self._mouse_pos[1] - self._prev_mouse_pos[1],
        )

    @property
    def wheel_y(self) -> int:
        """本逻辑步的垂直滚轮增量（向上为正）。"""
        return self._wheel_y

    @property
    def wheel_x(self) -> int:
        return self._wheel_x

    # ---------------------------------------------------------------- 其他
    def reset(self) -> None:
        """清空全部状态，切场景时用。"""
        self._keys_down.clear()
        self._buttons_down.clear()
        self._pending_keys_down.clear()
        self._pending_keys_up.clear()
        self._pending_buttons_down.clear()
        self._pending_buttons_up.clear()
        self.end_tick()
        self._prev_mouse_pos = self._mouse_pos

    def __repr__(self) -> str:
        return (
            f"<InputState pos={self._mouse_pos} keys={sorted(self._keys_down)} "
            f"buttons={sorted(self._buttons_down)}>"
        )
