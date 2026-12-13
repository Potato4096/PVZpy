"""Game：游戏初始化与主循环。

初始化顺序（不可颠倒）：

1. ``_init_managers``  —— 按注册顺序启动各管理器，ConfigManager 在此加载全部 JSON
2. ``_apply_constants``—— 取 ``configs/constants.json`` 的常量 + ``settings.json`` 的偏好
3. ``_init_display``    —— 按 ``display.renderer`` 选后端建窗口，再建时钟与字体

主循环由三个明确步骤组成：``handle_event → update → draw``。

渲染后端可切换（``configs/settings.json`` 的 ``display.renderer``）：
``software`` / ``opengl``，未来可扩 ``vulkan`` 等。
所有绘制代码只操作后端暴露的 ``Surface``，换后端不改逻辑。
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
from src.core.render import (
    DEFAULT_RENDERER,
    Renderer,
    RendererError,
    SoftwareRenderer,
    available_renderers,
    create_renderer,
)

log = get_logger(__name__)

DEFAULT_WIDTH: Final = 800
DEFAULT_HEIGHT: Final = 600
DEFAULT_BACKGROUND: Final = (22, 24, 26)
_TEXT_COLOR: Final = (190, 194, 198)


class Game:
    """游戏主体：持有管理器、渲染后端与主循环。"""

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
        #: 配置里请求的后端名
        self.requested_renderer: str = DEFAULT_RENDERER
        #: 实际生效的后端名（请求失败会回退成 software）
        self.renderer_name: str = DEFAULT_RENDERER

        # --- 运行期对象 ---
        self.configs: ConfigManager
        self.renderer: Renderer | None = None
        self.clock: pygame.time.Clock | None = None
        self._hud_font: pygame.font.Font | None = None

        log.info("booting %s", self.app_name)
        log.debug("working directory: %s", Path.cwd())

        self._init_managers(config_dir)
        self._apply_constants()
        self._init_display()

        log.info(
            "game ready (%dx%d @ %d fps, renderer=%s)",
            self.width,
            self.height,
            self.target_fps,
            self.renderer_name,
        )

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
        """把 constants.json 的常量、settings.json 的偏好落到实例属性上。"""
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
            self.requested_renderer = settings.get_str("display.renderer", DEFAULT_RENDERER)

        log.info(
            "constants applied: %dx%d, fps=%d, dt_max=%.4f, renderer=%s",
            self.width,
            self.height,
            self.target_fps,
            self.dt_max,
            self.requested_renderer,
        )

    def _init_display(self) -> None:
        """建窗口。SDL 环境变量必须在 display.init 之前设置才生效。

        窗口创建下放给渲染后端：不同后端走不同的 ``set_mode`` 参数，
        这里只负责挑后端、兜底，以及建时钟与字体。
        """
        if self.centered:
            os.environ.setdefault("SDL_VIDEO_CENTERED", "1")

        pygame.display.init()
        pygame.font.init()
        self._init_audio()

        self.renderer = self._create_renderer(self.requested_renderer)
        self.renderer_name = self.renderer.name

        self.clock = pygame.time.Clock()
        self._hud_font = pygame.font.Font(None, 20)

        log.info(
            "display ready | pygame %s | SDL %s | python %s",
            pygame.version.ver,
            ".".join(str(v) for v in pygame.version.SDL),
            platform.python_version(),
        )

    def _create_renderer(self, name: str) -> Renderer:
        """按名字建后端；起不来就退回软件渲染，而不是让游戏挂掉。"""
        renderer = create_renderer(name)
        try:
            renderer.init(
                self.width,
                self.height,
                title=self.title,
                vsync=self.vsync,
                resizable=self.resizable,
                fullscreen=self.fullscreen,
            )
            return renderer
        except RendererError as exc:
            log.warning(
                "renderer '%s' unavailable (%s), falling back to '%s'",
                renderer.name,
                exc,
                DEFAULT_RENDERER,
            )

        # 失败的后端可能留下半初始化的显示状态，先彻底重置再开软件窗口
        renderer.shutdown()
        pygame.display.quit()
        pygame.display.init()

        fallback = SoftwareRenderer()
        try:
            fallback.init(
                self.width,
                self.height,
                title=self.title,
                vsync=self.vsync,
                resizable=self.resizable,
                fullscreen=self.fullscreen,
            )
        except RendererError as exc:
            available = ", ".join(available_renderers())
            raise SystemExit(f"cannot initialise any renderer ({available}): {exc}") from exc
        return fallback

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
        if self.renderer is None or self.clock is None:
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
        """一帧 = 处理输入 → 更新逻辑 → 绘制。抽出来便于无头测试与回放。"""
        if not self._running:
            return
        dt = min(max(dt, 0.0), self.dt_max)  # 卡顿时不让逻辑一次跳太远

        self.handle_event()
        if not self._running:
            return
        self.update(dt)
        self.draw()

    # ------------------------------------------------------------- 步骤 1
    def handle_event(self) -> None:
        """处理本帧全部输入事件。"""
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                log.info("quit event received")
                self.quit()
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                log.info("ESC pressed")
                self.quit()
            else:
                self.on_event(event)

    def on_event(self, event: pygame.event.Event) -> None:
        """未处理事件的钩子。P1 起交给场景栈分发。"""

    # ------------------------------------------------------------- 步骤 2
    def update(self, dt: float) -> None:
        """推进游戏逻辑：管理器 → 场景（P1 接入）。"""
        for manager in self._managers:
            if manager.started:
                manager.update(dt)

    # ------------------------------------------------------------- 步骤 3
    def draw(self) -> None:
        """绘制一帧，再交给后端呈现。"""
        renderer = self.renderer
        if renderer is None:
            return
        self.draw_scene(renderer.surface)
        renderer.present()

    def draw_scene(self, surface: pygame.Surface) -> None:
        """唯一的通用绘制入口——换渲染后端时这段代码不变。"""
        surface.fill(self.background)
        if self._hud_font is None:
            return

        if self.show_fps and self.clock is not None:
            text = f"{self.clock.get_fps():5.1f} FPS"
            label = self._hud_font.render(text, True, _TEXT_COLOR)
            surface.blit(label, (self.width - label.get_width() - 10, 8))

        hint = f"{self.app_name} {self.version}  |  {self.renderer_name}  |  ESC to quit"
        label = self._hud_font.render(hint, True, _TEXT_COLOR)
        surface.blit(label, (10, self.height - label.get_height() - 8))

    # ================================================================ 退出
    def quit(self) -> None:
        """请求退出；真正收尾在 :meth:`shutdown`。"""
        if self._running:
            log.info("shutdown requested")
        self._running = False

    def shutdown(self) -> None:
        """逆序关闭管理器、释放渲染后端与 pygame。可重复调用。"""
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._running = False

        for manager in reversed(self._managers):
            manager.shutdown()
        self._managers.clear()

        if self.renderer is not None:
            self.renderer.shutdown()
            self.renderer = None

        pygame.quit()
        self.clock = None
        log.info("shutdown complete")

    # ================================================================ 属性
    @property
    def screen(self) -> pygame.Surface | None:
        """当前后端的绘制目标。所有绘制都往这里画。"""
        return self.renderer.surface if self.renderer is not None else None

    @property
    def fps(self) -> float:
        """实测帧率。"""
        return self.clock.get_fps() if self.clock is not None else 0.0

    def __repr__(self) -> str:
        return (
            f"<Game {self.app_name} {self.version} {self.width}x{self.height} "
            f"renderer={self.renderer_name} managers={[m.name for m in self._managers]}>"
        )
