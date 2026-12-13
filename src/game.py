"""Game：游戏初始化与主循环。

初始化顺序（不可颠倒）：

1. ``_init_managers``  —— 按注册顺序启动各管理器，ConfigManager 在此加载全部 JSON
2. ``_apply_constants``—— 取 ``configs/constants.json`` 的常量 + ``settings.json`` 的偏好
3. ``_init_display``    —— 按 ``display.renderer`` 选后端建窗口，再建字体

主循环由三个明确步骤组成：``handle_event → update → draw``。

**逻辑帧与渲染帧完全解耦**：逻辑以固定步长 ``logic_dt``（来自
``constants.json`` 的 ``time.logic_fps``）推进，渲染帧率不做任何限制，
能画多快就画多快。两者之间用累加器衔接：

- 一次 ``update`` 可能**推进 0 步**（渲染快于逻辑，常见于高刷屏）
- 也可能**推进多步**（渲染掉帧，用积压时间补上）
- 剩余不足一步的时间留在累加器里，通过 ``interpolation_alpha`` 供渲染插值

这样逻辑结果与机器性能无关：同样的输入序列在任何帧率下都得到同样的结果。

渲染后端可切换（``configs/settings.json`` 的 ``display.renderer``）：
``software`` / ``opengl``，未来可扩 ``vulkan`` 等。
所有绘制代码只操作后端暴露的 ``Surface``，换后端不改逻辑。
"""

from __future__ import annotations

import os
import platform
import time
from pathlib import Path
from typing import Final

import pygame

from src.core.assets import AssetManager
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
DEFAULT_LOGIC_FPS: Final = 60
DEFAULT_MAX_FRAME_TIME: Final = 0.25
DEFAULT_MAX_UPDATES: Final = 5
_TEXT_COLOR: Final = (190, 194, 198)


class _RateMeter:
    """窗口平均速率（次/秒）。

    渲染帧率不设上限后，``Clock.get_fps()`` 这类按固定 tick 采样的接口就不合适了，
    这里直接按真实帧间隔累计，每个窗口结束时刷新 ``value``。
    逻辑帧率复用同一实现：一次 :meth:`add` 可以把 N 个逻辑步算进同一段真实时间。
    """

    __slots__ = ("_count", "_elapsed", "_span", "value")

    def __init__(self, span: float = 0.5) -> None:
        self._span = span
        self._elapsed = 0.0
        self._count = 0
        #: 最近一个完整窗口的平均值，窗口未满时保持上一次的值
        self.value: float = 0.0

    def add(self, count: int, dt: float) -> None:
        """记 count 次事件、耗时 dt 秒。count 为 0 也会推进时间，速率会随之下降。"""
        if dt <= 0.0:
            return
        self._count += max(count, 0)
        self._elapsed += dt
        if self._elapsed >= self._span:
            self.value = self._count / self._elapsed
            self._count = 0
            self._elapsed = 0.0

    def tick(self, dt: float) -> None:
        self.add(1, dt)

    def reset(self) -> None:
        self._elapsed = 0.0
        self._count = 0
        self.value = 0.0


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

        # 逻辑时钟：固定步长，与渲染无关
        self.logic_fps: int = DEFAULT_LOGIC_FPS
        self.logic_dt: float = 1.0 / DEFAULT_LOGIC_FPS
        #: 单帧真实时长上限，超过就丢弃（拖动窗口/断点后不补几十帧）
        self.max_frame_time: float = DEFAULT_MAX_FRAME_TIME
        #: 单次 update 最多补多少个逻辑步，防止追帧雪崩
        self.max_updates_per_frame: int = DEFAULT_MAX_UPDATES
        self._accumulator: float = 0.0
        self._lag_warned: bool = False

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

        # --- 统计 ---
        self.frame_count: int = 0  # 渲染帧计数
        self.logic_ticks: int = 0  # 逻辑步计数（可用于确定性回放/校验）
        self._render_meter = _RateMeter()
        self._logic_meter = _RateMeter()
        self._last_time: float = 0.0
        self._start_time: float = 0.0

        # --- 运行期对象 ---
        self.configs: ConfigManager
        self.assets: AssetManager
        self.renderer: Renderer | None = None
        self._hud_font: pygame.font.Font | None = None

        log.info("booting %s", self.app_name)
        log.debug("working directory: %s", Path.cwd())

        self._init_managers(config_dir)
        self._apply_constants()
        self._init_display()

        log.info(
            "game ready (%dx%d | logic %d Hz @ %.4fs | render unlimited | renderer=%s)",
            self.width,
            self.height,
            self.logic_fps,
            self.logic_dt,
            self.renderer_name,
        )

    # ================================================================ 初始化
    def _init_managers(self, config_dir: Path | str | None) -> None:
        """按顺序注册并启动管理器。新管理器在这里加一行即可。"""
        self.configs = ConfigManager(config_dir)
        self._register_manager(self.configs)

        # 资源索引在 ConfigManager 之后启动：后续要读 constants.json 决定资源根目录
        self.assets = AssetManager()
        self._register_manager(self.assets)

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

        # ---- 逻辑时钟：唯一的「帧率」，渲染不受它约束 ----
        self.logic_fps = constants.require_int("time.logic_fps")
        if self.logic_fps <= 0:
            raise ConfigError(f"time.logic_fps must be positive, got {self.logic_fps}")
        self.logic_dt = 1.0 / self.logic_fps

        self.max_frame_time = constants.get_float("time.max_frame_time", DEFAULT_MAX_FRAME_TIME)
        if self.max_frame_time < self.logic_dt:
            raise ConfigError(
                f"time.max_frame_time ({self.max_frame_time}) must be >= one logic step "
                f"({self.logic_dt:.4f})"
            )

        self.max_updates_per_frame = constants.get_int(
            "time.max_updates_per_frame", DEFAULT_MAX_UPDATES
        )
        if self.max_updates_per_frame < 1:
            raise ConfigError(
                f"time.max_updates_per_frame must be >= 1, got {self.max_updates_per_frame}"
            )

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
            "constants applied: %dx%d | logic_fps=%d (dt=%.4fs) | max_frame_time=%.3fs "
            "| max_updates=%d | renderer=%s",
            self.width,
            self.height,
            self.logic_fps,
            self.logic_dt,
            self.max_frame_time,
            self.max_updates_per_frame,
            self.requested_renderer,
        )

    def _init_display(self) -> None:
        """建窗口。SDL 环境变量必须在 display.init 之前设置才生效。

        窗口创建下放给渲染后端：不同后端走不同的 ``set_mode`` 参数，
        这里只负责挑后端、兜底，以及建字体。
        """
        if self.centered:
            os.environ.setdefault("SDL_VIDEO_CENTERED", "1")

        pygame.display.init()
        pygame.font.init()
        self._init_audio()

        self.renderer = self._create_renderer(self.requested_renderer)
        self.renderer_name = self.renderer.name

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
        """进入主循环，直到收到退出请求。渲染帧率不做限制。"""
        if self.renderer is None:
            raise RuntimeError("display is not initialised")
        self._running = True
        self.reset_clock()
        log.info("main loop started")
        try:
            while self._running:
                now = time.perf_counter()
                frame_dt = now - self._last_time
                self._last_time = now
                self.step(frame_dt)
        except Exception:
            log.exception("unhandled exception in main loop")
            raise
        finally:
            self._running = False
            elapsed = max(time.perf_counter() - self._start_time, 1e-6)
            log.info("main loop stopped")
            log.info(
                "ran %d frames / %d logic ticks in %.2fs (%.1f fps avg, %.1f logic Hz avg)",
                self.frame_count,
                self.logic_ticks,
                elapsed,
                self.frame_count / elapsed,
                self.logic_ticks / elapsed,
            )

    def reset_clock(self) -> None:
        """重置计时基准与统计。启动后、或从卡顿中恢复时调用。"""
        self._last_time = time.perf_counter()
        self._start_time = self._last_time
        self._accumulator = 0.0
        self._render_meter.reset()
        self._logic_meter.reset()

    def step(self, frame_dt: float) -> None:
        """一帧 = 处理输入 → 更新逻辑 → 绘制。

        ``frame_dt`` 是这一帧真实经过的秒数，与逻辑步长无关：
        渲染快时一帧推进 0 步逻辑，渲染慢时一帧补多步。
        抽出来便于无头测试与回放。
        """
        if not self._running:
            return

        self.frame_count += 1
        self._render_meter.tick(frame_dt)

        self.handle_event()
        if not self._running:
            return
        self.update(frame_dt)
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
    def update(self, frame_dt: float) -> None:
        """把真实时间换成固定步长的逻辑帧（累加器 + 补帧）。

        这是「渲染帧率与逻辑帧率解耦」的核心：逻辑永远以 ``logic_dt`` 为步长，
        与这一帧实际花了多久无关。
        """
        # 单帧时长封顶：切后台、拖窗口、加载造成的长间隔不该被完整补帧
        clamped = min(max(frame_dt, 0.0), self.max_frame_time)
        self._accumulator += clamped

        steps = 0
        while self._accumulator >= self.logic_dt:
            self._accumulator -= self.logic_dt
            self.update_logic(self.logic_dt)
            self.logic_ticks += 1
            steps += 1

            if steps >= self.max_updates_per_frame:
                # 追不上：丢掉整步积压，只保留亚步长余量，避免越补越慢的雪崩
                self._accumulator %= self.logic_dt
                if not self._lag_warned:
                    self._lag_warned = True
                    log.warning(
                        "logic fell behind: capped at %d update(s) in one frame "
                        "(%.1f ms), dropping backlog",
                        steps,
                        frame_dt * 1000.0,
                    )
                break
        else:
            self._lag_warned = False

        # 逻辑帧率按真实时间统计：steps=0 也会推进时间，显示值会随之下降
        self._logic_meter.add(steps, frame_dt)

    def update_logic(self, dt: float) -> None:
        """推进一个固定逻辑步。只允许从 :meth:`update` 里按步长调用。"""
        for manager in self._managers:
            if manager.started:
                manager.update(dt)

    # ------------------------------------------------------------- 步骤 3
    def draw(self) -> None:
        """绘制一帧，再交给后端呈现。每帧必画，不受逻辑步影响。"""
        renderer = self.renderer
        if renderer is None:
            return
        self.draw_scene(renderer.surface)
        renderer.present()

    def draw_scene(self, surface: pygame.Surface) -> None:
        """唯一的通用绘制入口——换渲染后端时这段代码不变。

        需要表现「两个逻辑帧之间」的平滑运动时，用 :attr:`interpolation_alpha`
        在实体上一帧与当前帧的位置之间插值。
        """
        surface.fill(self.background)
        if self._hud_font is None:
            return

        if self.show_fps:
            text = (
                f"{self._render_meter.value:5.1f} FPS"
                f"  |  logic {self._logic_meter.value:4.1f} Hz"
            )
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
        log.info("shutdown complete")

    # ================================================================ 属性
    @property
    def screen(self) -> pygame.Surface | None:
        """当前后端的绘制目标。所有绘制都往这里画。"""
        return self.renderer.surface if self.renderer is not None else None

    @property
    def interpolation_alpha(self) -> float:
        """当前渲染时刻在两个逻辑帧之间的位置，范围 [0, 1)。

        渲染一帧时用它做位置插值，就能在逻辑 60 Hz 下得到任意帧率的平滑动画。
        """
        if self.logic_dt <= 0.0:
            return 0.0
        return min(self._accumulator / self.logic_dt, 1.0)

    @property
    def fps(self) -> float:
        """实测渲染帧率（不受限，取决于硬件与后端）。"""
        return self._render_meter.value

    @property
    def logic_rate(self) -> float:
        """实测逻辑帧率，正常应贴近 ``logic_fps``。"""
        return self._logic_meter.value

    def __repr__(self) -> str:
        return (
            f"<Game {self.app_name} {self.version} {self.width}x{self.height} "
            f"logic={self.logic_fps}Hz renderer={self.renderer_name} "
            f"managers={[m.name for m in self._managers]}>"
        )
