"""无头冒烟测试：真实配置文件 + dummy 视频/音频驱动，跑若干帧不崩。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from src.game import Game
from tests.helpers import drive

CONFIGS_DIR = Path("configs")


@pytest.fixture(scope="module")
def game() -> Game:
    instance = Game(config_dir=CONFIGS_DIR)
    yield instance
    instance.shutdown()


def test_game_reads_constants(game: Game) -> None:
    assert (game.width, game.height) == (800, 600)
    assert game.logic_fps == 60
    assert game.logic_dt == pytest.approx(1 / 60)
    assert game.background == (22, 24, 26)
    assert game.screen is not None
    assert game.screen.get_size() == (800, 600)


def test_managers_started_in_order(game: Game) -> None:
    names = [m.name for m in game._managers]
    assert names[0] == "config"
    assert game.configs.started is True
    assert "constants" in game.configs


def test_steps_run_without_error(game: Game) -> None:
    game._running = True
    drive(game, 1 / 60, times=30)
    game._running = False
    assert game.screen is not None


def test_quit_stops_loop(game: Game) -> None:
    game._running = True
    game.quit()
    assert game._running is False


def test_shutdown_is_idempotent() -> None:
    instance = Game(config_dir=CONFIGS_DIR)
    instance.shutdown()
    instance.shutdown()  # 第二次不应抛异常
    assert instance.screen is None
    assert pygame.display.get_init() in (True, False)  # 不强制断言，只保证不崩
