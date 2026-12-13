"""测试辅助：无头驱动游戏帧。

``Game.run()`` 的循环体就是 handle_event → update → draw，
这里按同样顺序驱动，不涉及真实时钟，方便断言逻辑步数。
"""

from __future__ import annotations

from src.game import Game


def drive(game: Game, frame_dt: float, times: int = 1) -> None:
    """推进 times 帧，每帧耗时 frame_dt 秒。"""
    for _ in range(times):
        game.handle_event()
        game.update(frame_dt)
        game.draw()
