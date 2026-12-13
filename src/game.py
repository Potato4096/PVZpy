"""Game：游戏初始化与主循环。

初始化顺序（不可颠倒）：

1. ``_init_managers``  —— 按注册顺序启动各管理器，ConfigManager 在此加载全部 JSON
2. ``_apply_constants``—— 从 ``configs/constants.json`` 取出常量写进实例属性
3. ``_init_display``    —— 建窗口、时钟、字体、音频

之后 :meth:`run` 进入主循环：``tick → pump_events → update → render → flip``。
"""

from __future__ import annotations

import os
import platform
from pathlib import Path
from typing import Final

import pygame

from src.core.config import ConfigError
from src.core.config_manager import ConfigManager
from src.core.logger import get_logger
from src.core.manager import Manager

log = get_logger(__name__)

DEFAULT_WIDTH: Final = 800
DEFAULT_HEIGHT: Final = 600
DEFAULT_BACKGROUND: Final = (22, 24, 26)
_TEXT_COLOR: Final = (190, 194, 198)


class Game:
    """游戏主体：持有管理器、窗口与主循环。"""

    def __init__(self, config_dir: Path | str | None = None) -> None:
        self._managers: list[Manager] = []
        self._running = False
        self._shutdown_done = False

        # --- 运行参数（先给默认值，_apply_constants 后才是配置文件里的值）---
        self.app_name: str = "PVZpy"
        self.title: str = "PVZpy"
        self.version: str = "0.1.0"
        self.width: int = DEFAULT_WIDTH
        self.height: int = DEFAULT_HEIGHT
        self.target_fps: int = 60
        self.dt_max: float = 1.0 / 30.0
        self.background: tuple[int, int, int] = DEFAULT_BACKGROUND
        self.resizable: bool = False
        self.centered: bool = True
        self.fullscreen: bool = False
        self.vsync: bool = False
        self.show_fps: bool = True

        # --- 运行期对象 ---
        self.configs: ConfigManager
        self.screen: pygame.Surface | None = None
        self.clock: pygame.time.Clock | None = None
        self._hud_font: pygame.font.Font | None = None

        log.info("booting %s", self.app_name)
        log.debug("working directory: %s", Path.cwd())

        self._init_managers(config_dir)
        self._apply_constants()
        self._init_display()

        log.info("game ready (%dx%d @ %d fps)", self.width, self.height, self.target_fps)

    # ================================================================ 初始化
    def _init_managers(self, config_dir: Path | str | None) -> None:
        """按顺序注册并启动管理器。新管理器在这里加一行即可。"""
        self.configs = ConfigManager(config_dir)
        self._register_manager(self.configs)

        log.info("starting %d manager(s)", len(self._managers))
        for manager in self._managers:
            manager.startup(self)

    def _register_manager(self, manager: Manager) -> None:
        if any(m.name == manager.name for m in self._managers):
            raise RuntimeError(f"manager '{manager.name}' is already registered")
        self._managers.append(manager)
        log.debug("manager '%s' registered", manager.name)

    def get_manager(self, name: str) -> Manager:
        for manager in self._managers:
            if manager.name == name:
                return manager
        raise KeyError(f"no manager named '{name}'")

    def _apply_constants(self) -> None:
        """把 constants.json 的常量落到实例属性上。"""
        constants = self.configs.get_config("constants")

        self.app_name = constants.require_str("app.name")
        self.title = constants.require_str("app.title")
        self.version = constants.get_str("app.version", self.version)

        width = constants.require_int("window.width")
        height = constants.require_int("window.height")
        if width <= 0 or height <= 0:
            raise ConfigError(f"invalid window size in constants.json: {width}x{height}")
        self.width, self.height = width, height

        self.resizable = constants.get_bool("window.resizable", False)
        self.centered = constants.get_bool("window.centered", True)
        self.vsync = constants.get_bool("window.vsync", False)

        self.target_fps = constants.require_int("render.fps")
        if self.target_fps <= 0:
            raise ConfigError(f"render.fps must be positive, got {self.target_fps}")
        self.dt_max = constants.get_float("render.dt_max", 1.0 / 30.0)
        background = constants.get_list("render.background", list(DEFAULT_BACKGROUND))
        if len(background) != 3 or not all(isinstance(c, int) and 0 <= c <= 255 for c in background):
            raise ConfigError(f"render.background must be [r, g, b] in 0..255, got {background!r}")
        self.background = (background[0], background[1], background[2])

        # 用户偏好（可选文件，缺失就用默认）
        settings = self.configs.try_get_config("settings")
        if settings is not None:
            self.show_fps = settings.get_bool("display.show_fps", self.show_fps)
            self.fullscreen = settings.get_bool("display.fullscreen", self.fullscreen)

        log.info("constants applied: %dx%d, fps=%d, dt_max=%.4f", self.width, self.height, self.target_fps, self.dt_max)

    def _init_display(self) -> None:
        """建窗口。SDL 环境变量必须在 display.init 之前设置才生效。"""
        if self.centered:
            os.environ.setdefault("SDL_VIDEO_CENTERED", "1")

        pygame.display.init()
        pygame.font.init()
        self._init_audio()

        flags = 0
        if self.resizable:
            flags |= pygame.RESIZABLE
        if self.fullscreen:
            flags |= pygame.FULLSCREEN
        size = (self.width, self.height)

        try:
            self.screen = pygame.display.set_mode(size, flags, vsync=1 if self.vsync else 0)
        except pygame.error as exc:
            log.warning("vsync request failed (%s), retrying without", exc)
            self.screen = pygame.display.set_mode(size, flags)

        pygame.display.set_caption(self.title)
        self.clock = pygame.time.Clock()
        self._hud_font = pygame.font.Font(None, 20)

        log.info(
            "display ready | pygame %s | SDL %s | python %s",
            pygame.version.ver,
            ".".join(str(v) for v in pygame.version.SDL),
            platform.python_version(),
        )

    def _init_audio(self) -> None:
        """音频失败不该阻塞游戏（无头环境/无声卡机器）。"""
        try:
            pygame.mixer.pre_init(44100, -16, 2, 512)
            pygame.mixer.init()
            log.debug("mixer ready: %s", pygame.mixer.get_init())
        except pygame.error as exc:
            log.warning("audio disabled: %s", exc)

    # ================================================================ 主循环
    def run(self) -> None:
        """进入主循环，直到收到退出请求。"""
        if self.screen is None or self.clock is None:
            raise RuntimeError("display is not initialised")
        self._running = True
        log.info("main loop started")
        try:
            while self._running:
                dt = self.clock.tick(self.target_fps) / 1000.0
                self.step(dt)
        except Exception:
            log.exception("unhandled exception in main loop")
            raise
        finally:
            self._running = False
            log.info("main loop stopped")

    def step(self, dt: float) -> None:
        """推进一帧。抽出来是为了无头测试与后续回放/录制。"""
        if not self._running:
            return
        dt = min(max(dt, 0.0), self.dt_max)  # 卡顿时不让逻辑一次跳太远
        self.pump_events()
        if not self._running:
            return
        for manager in self._managers:
            if manager.started:
                manager.update(dt)
        self.update(dt)
        self.render()
        pygame.display.flip()

    def pump_events(self) -> None:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                log.info("quit event received")
                self.quit()
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                log.info("ESC pressed")
                self.quit()
            # P1 起事件转交给场景栈处理

    def update(self, dt: float) -> None:
        """逻辑更新。P1 起由场景栈接管，目前留空。"""

    def render(self) -> None:
        if self.screen is None:
            return
        self.screen.fill(self.background)
        if self._hud_font is not None:
            if self.show_fps and self.clock is not None:
                text = f"{self.clock.get_fps():5.1f} FPS"
                surface = self._hud_font.render(text, True, _TEXT_COLOR)
                self.screen.blit(surface, (self.width - surface.get_width() - 10, 8))
            hint = f"{self.app_name} {self.version}  |  ESC to quit"
            surface = self._hud_font.render(hint, True, _TEXT_COLOR)
            self.screen.blit(surface, (10, self.height - surface.get_height() - 8))

    # ================================================================ 退出
    def quit(self) -> None:
        """请求退出；真正收尾在 :meth:`shutdown`。"""
        if self._running:
            log.info("shutdown requested")
        self._running = False

    def shutdown(self) -> None:
        """逆序关闭管理器并释放 pygame。可重复调用。"""
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._running = False

        for manager in reversed(self._managers):
            manager.shutdown()
        self._managers.clear()

        pygame.quit()
        self.screen = None
        self.clock = None
        log.info("shutdown complete")

    @property
    def fps(self) -> float:
        """实测帧率。"""
        return self.clock.get_fps() if self.clock is not None else 0.0

    def __repr__(self) -> str:
        return (
            f"<Game {self.app_name} {self.version} {self.width}x{self.height} "
            f"managers={[m.name for m in self._managers]}>"
        )
