"""逻辑帧 / 渲染帧解耦的定时测试。

要验证的核心不变量：

- 逻辑永远按固定步长 ``logic_dt`` 推进，与 ``frame_dt`` 大小无关
- 渲染帧可以任意快（推进 0 步）或任意慢（补多步）
- 补帧有上限，且累加器保留亚步长余量（供渲染插值）
"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pytest

from src.game import Game

CONFIGS_DIR = Path("configs")


@pytest.fixture
def game() -> Game:
    instance = Game(config_dir=CONFIGS_DIR)
    instance._running = True
    instance.reset_clock()
    yield instance
    instance.shutdown()


def ticks_after(game: Game, frame_dt: float, times: int = 1) -> int:
    before = game.logic_ticks
    for _ in range(times):
        game.step(frame_dt)
    return game.logic_ticks - before


def test_logic_rate_comes_from_constants(game: Game) -> None:
    assert game.logic_fps == 60
    assert game.logic_dt == pytest.approx(1 / 60)


def test_fast_render_advances_no_logic(game: Game) -> None:
    """渲染远快于逻辑时，一帧不足一个逻辑步，不应推进逻辑。"""
    assert ticks_after(game, game.logic_dt / 10, times=9) == 0


def test_leftover_time_accumulates(game: Game) -> None:
    """不足一步的时间留在累加器里，凑满一步后立刻推进。"""
    assert ticks_after(game, game.logic_dt / 10, times=9) == 0
    assert ticks_after(game, game.logic_dt * 0.2) == 1


def test_slow_frame_catches_up(game: Game) -> None:
    """渲染掉帧时，用积压时间补齐逻辑步。"""
    assert ticks_after(game, game.logic_dt * 3) == 3


def test_catch_up_is_capped(game: Game) -> None:
    """超长帧不会一次性补几十步，避免追帧雪崩。"""
    steps = ticks_after(game, game.logic_dt * 500)
    assert steps == game.max_updates_per_frame


def test_long_stall_is_clamped(game: Game) -> None:
    """单帧时长先被 max_frame_time 夹住，早于补帧上限生效。"""
    game.max_frame_time = game.logic_dt * 2.5
    assert ticks_after(game, 10.0) == 2


def test_render_frames_count_independently(game: Game) -> None:
    """渲染帧计数与逻辑步计数互不影响。"""
    frames_before, ticks_before = game.frame_count, game.logic_ticks
    for _ in range(30):
        game.step(game.logic_dt / 30)
    assert game.frame_count - frames_before == 30
    assert game.logic_ticks - ticks_before == 1


def test_interpolation_alpha_tracks_fraction(game: Game) -> None:
    """渲染插值系数等于累加器里的亚步长占比。"""
    game.step(game.logic_dt * 0.5)
    assert game.interpolation_alpha == pytest.approx(0.5, abs=1e-6)

    game.step(game.logic_dt * 0.6)  # 累计 1.1 步 → 推进 1 步，余 0.1
    assert game.interpolation_alpha == pytest.approx(0.1, abs=1e-6)


def test_logic_progress_is_frame_rate_independent(game: Game) -> None:
    """同样 1 秒真实时间，无论切成多少帧，逻辑步数都一致（浮点留 1 步容差）。"""
    one_second = 1.0
    assert ticks_after(game, one_second / 240, times=240) == pytest.approx(60, abs=1)

    game.reset_clock()
    assert ticks_after(game, one_second / 12, times=12) == pytest.approx(60, abs=1)
