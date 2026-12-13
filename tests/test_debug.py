"""调试面板：开关、内容行、绘制不崩。"""

from __future__ import annotations

from types import SimpleNamespace

import pygame
import pytest

from src.core.debug import DebugOverlay
from src.core.i18n import get_i18n
from src.core.text import TextRenderer


class FakeScene:
    name = "demo"
    entity_count = 7


class FakeScenes:
    def __init__(self, scene=None) -> None:
        self.current = scene
        self.depth = 1 if scene is not None else 0


class FakeGame:
    def __init__(self, scene=None) -> None:
        self.scenes = FakeScenes(scene)
        self.update_ms = 0.5
        self.draw_ms = 1.5
        self.measured_fps = 59.9
        self.measured_tps = 30.0
        self.tps = 30
        self.frame_count = 100
        self.tick_count = 50
        self.renderer_name = "software"
        self.i18n = SimpleNamespace(locale="zh_CN")
        self.text = TextRenderer()
        self._font = pygame.font.Font(None, 15)

    def ui_font(self, size: int) -> pygame.font.Font:
        return self._font


@pytest.fixture(scope="module", autouse=True)
def init_font() -> None:
    pygame.font.init()
    yield


@pytest.fixture(autouse=True)
def chinese_ui() -> None:
    """面板文案走 i18n；固定成中文再断言，避免受全局语言状态影响。"""
    i18n = get_i18n()
    previous = i18n.locale
    i18n.set_locale("zh_CN", save=False)
    yield
    i18n.set_locale(previous, save=False)


def test_toggle() -> None:
    overlay = DebugOverlay(FakeGame())
    assert overlay.visible is False
    assert overlay.toggle() is True
    assert overlay.toggle() is False
    overlay.show(True)
    assert overlay.visible is True


def test_lines_report_runtime_state() -> None:
    overlay = DebugOverlay(FakeGame(FakeScene()))
    rows = overlay.lines()
    text = "\n".join(rows)

    assert len(rows) == 6
    assert "59.9" in text          # FPS
    assert "30.0" in text          # TPS
    assert "2.00ms" in text        # 总耗时 = 0.5 + 1.5
    assert "demo" in text          # 场景名
    assert "实体 7" in text
    assert "software" in text


def test_lines_handle_missing_scene() -> None:
    rows = DebugOverlay(FakeGame(None)).lines()
    text = "\n".join(rows)
    assert "—" in text
    assert "深度 0" in text


def test_draw_is_noop_when_hidden() -> None:
    overlay = DebugOverlay(FakeGame(FakeScene()))
    surface = pygame.Surface((320, 200))
    surface.fill((0, 0, 0))
    overlay.draw(surface)
    assert surface.get_at((20, 40))[:3] == (0, 0, 0)


def test_draw_paints_panel_when_visible() -> None:
    overlay = DebugOverlay(FakeGame(FakeScene()))
    overlay.show()
    surface = pygame.Surface((320, 240))
    surface.fill((0, 0, 0))
    overlay.draw(surface)

    # 面板左上角应被半透明深色底盖住（从全黑变成略带透明的色块）
    assert surface.get_at((12, 32))[:3] != (0, 0, 0)


def test_repr() -> None:
    assert "visible=False" in repr(DebugOverlay(FakeGame()))
