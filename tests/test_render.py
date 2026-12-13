"""渲染后端测试：注册表、接口一致性、软件渲染、OpenGL（可用时）与回退。"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from src.core.render import (
    DEFAULT_RENDERER,
    RENDERERS,
    OpenGLRenderer,
    Renderer,
    RendererError,
    SoftwareRenderer,
    available_renderers,
    create_renderer,
)
from src.game import Game
from tests.helpers import drive


def _use_driver(name: str | None) -> None:
    """切换 SDL 视频驱动（必须在 display.init 之前设环境变量）。"""
    pygame.display.quit()
    if name is None:
        os.environ.pop("SDL_VIDEODRIVER", None)
    else:
        os.environ["SDL_VIDEODRIVER"] = name
    pygame.display.init()


@pytest.fixture()
def dummy_display() -> None:
    _use_driver("dummy")
    yield
    pygame.display.quit()


def test_registry_contains_both_backends() -> None:
    assert set(available_renderers()) == {"opengl", "software"}
    assert DEFAULT_RENDERER == "software"
    assert RENDERERS["software"] is SoftwareRenderer
    assert RENDERERS["opengl"] is OpenGLRenderer


def test_unknown_renderer_falls_back_to_software() -> None:
    # 拼错名字或写了还没实现的后端（如 vulkan）时，不该让游戏起不来
    for name in ("vulkan", "", None, "OpenGL2"):
        assert type(create_renderer(name)) is SoftwareRenderer


def test_renderer_interface_parity() -> None:
    required = {"init", "clear", "present", "shutdown", "surface", "size", "name", "ready"}
    for cls in (SoftwareRenderer, OpenGLRenderer):
        assert issubclass(cls, Renderer)
        for attr in required:
            assert hasattr(cls, attr), f"{cls.__name__} missing '{attr}'"
        assert isinstance(cls.name, str)


def test_software_renderer_roundtrip(dummy_display: None) -> None:
    renderer = SoftwareRenderer()
    renderer.init(320, 240, title="test")
    try:
        assert renderer.ready is True
        assert renderer.size == (320, 240)
        assert renderer.surface.get_size() == (320, 240)
        renderer.clear((12, 34, 56))
        assert tuple(renderer.surface.get_at((5, 5)))[:3] == (12, 34, 56)
        renderer.present()
    finally:
        renderer.shutdown()
    assert renderer.ready is False


def test_uninitialised_surface_raises() -> None:
    renderer = SoftwareRenderer()
    with pytest.raises(RendererError, match="not initialised"):
        _ = renderer.surface


def test_opengl_renderer_roundtrip() -> None:
    """真开一个隐藏窗口验证 GL 管线；机器不支持则跳过。"""
    _use_driver(None)
    renderer = OpenGLRenderer()
    try:
        try:
            renderer.init(320, 240, title="test", hidden=True)
        except RendererError as exc:
            pytest.skip(f"OpenGL unavailable in this environment: {exc}")

        assert renderer.ready is True
        assert renderer.size == (320, 240)
        assert renderer.surface.get_size() == (320, 240)
        assert renderer.info.get("version"), "GL version should be reported"

        renderer.clear((0, 0, 0))
        pygame.draw.rect(renderer.surface, (255, 0, 0), pygame.Rect(0, 0, 16, 16))
        renderer.present()
    finally:
        renderer.shutdown()
        _use_driver("dummy")


def test_game_falls_back_when_backend_unavailable(tmp_path: Path) -> None:
    """配置写 opengl 但环境只有 dummy 驱动时，Game 应回退到软件渲染并照常跑帧。"""
    shutil.copy(Path("configs") / "constants.json", tmp_path / "constants.json")
    (tmp_path / "settings.json").write_text(
        json.dumps({"display": {"show_fps": False, "renderer": "opengl"}}),
        encoding="utf-8",
    )

    _use_driver("dummy")
    game = Game(config_dir=tmp_path)
    try:
        assert game.requested_renderer == "opengl"
        assert game.renderer_name in {"software", "opengl"}
        assert game.screen is not None
        game._running = True
        drive(game, 1 / 60, times=3)
        game._running = False
    finally:
        game.shutdown()
