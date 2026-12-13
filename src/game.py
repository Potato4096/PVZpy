"""Game：游戏初始化与主循环。

初始化顺序（不可颠倒）：

1. ``_init_managers``  —— 按注册顺序启动各管理器：
   ConfigManager 加载全部 JSON → I18n 按 ``settings.json`` 选语言 → AssetManager 索引资源
2. ``_apply_constants``—— 取 ``configs/constants.json`` 的常量 + ``settings.json`` 的偏好
3. ``_init_display``    —— 按 ``display.renderer`` 选后端建窗口，再建字体

主循环由三个明确步骤组成：``handle_event → update → draw``。

**逻辑帧（tps）与渲染帧（fps）完全解耦**：

- ``tps``：每秒逻辑步数，来自 ``constants.json`` 的 ``time.tps``，默认 30。
  逻辑只以固定步长 ``tick_dt`` 推进，与这一帧实际花了多久无关。
- ``fps``：每秒渲染帧数，**不设上限**，能画多快就画多快。

两者之间用累加器衔接：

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
from src.core.audio import AudioManager
from src.core.config import ConfigError
from src.core.config_manager import ConfigManager
from src.core.debug import DebugOverlay
from src.core.events import EventBus
from src.core.i18n import I18n, get_i18n, tr
from src.core.input import InputState
from src.core.logger import get_logger
from src.core.manager import Manager
from src.core.scene import SceneManager
from src.core.text import TextRenderer
from src.core.render import (
    DEFAULT_RENDERER,
    Renderer,
    RendererError,
    SoftwareRenderer,
    available_renderers,
    create_renderer,
)
from src.scenes.menu_scene import MenuScene

log = get_logger(__name__)

DEFAULT_WIDTH: Final = 800
DEFAULT_HEIGHT: Final = 600
DEFAULT_BACKGROUND: Final = (22, 24, 26)
DEFAULT_TPS: Final = 30
DEFAULT_MAX_FRAME_TIME: Final = 0.25
DEFAULT_MAX_UPDATES: Final = 5
_TEXT_COLOR: Final = (190, 194, 198)
_HUD_FONT_SIZE: Final = 20
#: HUD 用的中文字体候选，按顺序取第一个系统里有的（内置字体没有汉字字形）
_CJK_FONTS: Final = (
    "microsoftyahei,msyh,simhei,dengxian,"
    "notosanscjksc,notosanscjk,pingfangsc,wenquanyimicrohei,arialunicodems"
)


class _RateMeter:
    """窗口平均速率（次/秒）。

    渲染帧率不设上限后，``Clock.get_fps()`` 这类按固定 tick 采样的接口就不合适了，
    这里直接按真实帧间隔累计，每个窗口结束时刷新 ``value``。
    逻辑帧率（tps）复用同一实现：一次 :meth:`add` 可以把 N 个逻辑步算进同一段真实时间。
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

        # --- 基础设施：不参与 Manager 生命周期，先建好供各管理器使用 ---
        self.events = EventBus()
        self.input = InputState()
        self.text = TextRenderer()
        self.scenes = SceneManager(self)
        self.debug = DebugOverlay(self)
        self._ui_fonts: dict[int, pygame.font.Font] = {}

        # --- 运行参数（先给默认值，_apply_constants 后才是配置文件里的值）---
        self.app_name: str = "PVZpy"
        self.title: str = "PVZpy"
        self.version: str = "0.1.0"
        self.width: int = DEFAULT_WIDTH
        self.height: int = DEFAULT_HEIGHT

        # 逻辑时钟：固定步长（tps），与渲染帧率无关
        self.tps: int = DEFAULT_TPS
        self.tick_dt: float = 1.0 / DEFAULT_TPS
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
        self.frame_count: int = 0  # 渲染帧计数（fps）
        self.tick_count: int = 0  # 逻辑步计数（tps，可用于确定性回放/校验）
        self._render_meter = _RateMeter()
        self._tick_meter = _RateMeter()
        self._last_time: float = 0.0
        self._start_time: float = 0.0
        #: 最近一帧各阶段耗时（毫秒），给调试面板看
        self.update_ms: float = 0.0
        self.draw_ms: float = 0.0

        # --- 运行期对象 ---
        self.configs: ConfigManager
        self.i18n: I18n
        self.assets: AssetManager
        self.audio: AudioManager
        self.renderer: Renderer | None = None
        self._hud_font: pygame.font.Font | None = None

        log.info(tr("log.game.booting", app=self.app_name))
        log.debug(tr("log.game.working_dir", path=Path.cwd()))

        self._init_managers(config_dir)
        self._apply_constants()
        self._init_display()
        self._start_scenes()

        log.info(
            tr(
                "log.game.ready",
                width=self.width,
                height=self.height,
                tps=self.tps,
                dt=self.tick_dt,
                renderer=self.renderer_name,
            )
        )

    # ================================================================ 初始化
    def _init_managers(self, config_dir: Path | str | None) -> None:
        """按顺序注册并启动管理器。新管理器在这里加一行即可。"""
        self.configs = ConfigManager(config_dir)
        self._register_manager(self.configs)

        # 日志从这里起就要说对语言，所以 I18n 排在 ConfigManager 之后立刻启动
        self.i18n = get_i18n()
        self._register_manager(self.i18n)

        # 资源索引在 ConfigManager 之后启动：后续要读 constants.json 决定资源根目录
        self.assets = AssetManager()
        self._register_manager(self.assets)

        # 音频只读配置，mixer 由 _init_display 初始化后再 bind_mixer
        self.audio = AudioManager()
        self._register_manager(self.audio)

        log.info(tr("log.game.starting_managers", count=len(self._managers)))
        for manager in self._managers:
            manager.startup(self)

    def _register_manager(self, manager: Manager) -> None:
        if any(m.name == manager.name for m in self._managers):
            raise RuntimeError(f"manager '{manager.name}' is already registered")
        self._managers.append(manager)
        log.debug(tr("log.game.manager_registered", name=manager.name))

    def _apply_constants(self) -> None:
        """把 constants.json 的常量、settings.json 的偏好落到实例属性上。"""
        constants = self.configs.get_config("constants")

        self.app_name = constants.require_str("app.name")
        self.title = constants.require_str("app.title")
        self.version = constants.get_str("app.version", self.version)
        # 窗口标题跟着语言走；语言包没写 app.title 就退回 constants 里的
        self.title = self.i18n.t("app.title", default=self.title)

        width = constants.require_int("window.width")
        height = constants.require_int("window.height")
        if width <= 0 or height <= 0:
            raise ConfigError(f"invalid window size in constants.json: {width}x{height}")
        self.width, self.height = width, height

        self.resizable = constants.get_bool("window.resizable", False)
        self.centered = constants.get_bool("window.centered", True)
        self.vsync = constants.get_bool("window.vsync", False)

        # ---- 逻辑时钟：唯一的固定步长，渲染 fps 不受它约束 ----
        self.tps = constants.require_int("time.tps")
        if self.tps <= 0:
            raise ConfigError(f"time.tps must be positive, got {self.tps}")
        self.tick_dt = 1.0 / self.tps

        self.max_frame_time = constants.get_float("time.max_frame_time", DEFAULT_MAX_FRAME_TIME)
        if self.max_frame_time < self.tick_dt:
            raise ConfigError(
                f"time.max_frame_time ({self.max_frame_time}) must be >= one logic tick "
                f"({self.tick_dt:.4f})"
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
            tr(
                "log.game.constants_applied",
                width=self.width,
                height=self.height,
                tps=self.tps,
                dt=self.tick_dt,
                mft=self.max_frame_time,
                mu=self.max_updates_per_frame,
                renderer=self.requested_renderer,
            )
        )

    def _start_scenes(self) -> None:
        """初始场景：主菜单。之后场景切换全部由场景自己发起。"""
        self.scenes.push(MenuScene(self))
        self.scenes.apply()

    def _init_display(self) -> None:
        """建窗口。SDL 环境变量必须在 display.init 之前设置才生效。

        窗口创建下放给渲染后端：不同后端走不同的 ``set_mode`` 参数，
        这里只负责挑后端、兜底，以及建字体。
        """
        if self.centered:
            os.environ.setdefault("SDL_VIDEO_CENTERED", "1")

        pygame.display.init()
        pygame.font.init()

        # 音频失败不该阻塞游戏（无头环境 / 无声卡机器）
        try:
            pygame.mixer.pre_init(44100, -16, 2, 512)
            pygame.mixer.init()
            log.debug(tr("log.game.mixer_ready", info=pygame.mixer.get_init()))
        except pygame.error as exc:
            log.warning(tr("log.game.audio_disabled", error=exc))

        self.renderer = self._create_renderer(self.requested_renderer)
        self.renderer_name = self.renderer.name

        # mixer 到这里才就绪，音量的应用与日志交给 AudioManager 自己
        self.audio.bind_mixer()

        self._init_hud_font()

        log.info(
            tr(
                "log.game.display_ready",
                pygame=pygame.version.ver,
                sdl=".".join(str(v) for v in pygame.version.SDL),
                python=platform.python_version(),
            )
        )

    def _init_hud_font(self) -> None:
        """HUD 字体跟随语言：中文用系统字体，其余用 pvz2。"""
        self._hud_font = self.ui_font(_HUD_FONT_SIZE)

    def ui_font(self, size: int) -> pygame.font.Font:
        """界面字体（带缓存）。切语言时 ``_ui_fonts`` 会清空重建。"""
        cached = self._ui_fonts.get(size)
        if cached is not None:
            return cached
        font = self._make_ui_font(size)
        self._ui_fonts[size] = font
        return font

    def _make_ui_font(self, size: int) -> pygame.font.Font:
        # 内置字形只有拉丁字母；中日韩文必须借系统字体，否则全是方块
        if not self.i18n.locale.lower().startswith(("zh", "ja", "ko")):
            return self.assets.font("pvz2", size)
        path = pygame.font.match_font(_CJK_FONTS)
        if path is None:
            log.warning(tr("log.game.no_cjk_font"))
            return pygame.font.Font(None, size)
        return pygame.font.Font(path, size)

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
                tr(
                    "log.game.renderer_fallback",
                    name=renderer.name,
                    error=exc,
                    fallback=DEFAULT_RENDERER,
                )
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
            raise SystemExit(
                tr("log.game.no_renderer", available=available, error=exc)
            ) from exc
        return fallback

    # ================================================================ 主循环
    def run(self) -> None:
        """进入主循环，直到收到退出请求。渲染帧率不做限制。"""
        if self.renderer is None:
            raise RuntimeError("display is not initialised")
        self._running = True
        self.reset_clock()
        log.info(tr("log.game.loop_started"))
        try:
            while self._running:
                now = time.perf_counter()
                frame_dt = now - self._last_time
                self._last_time = now

                self._render_meter.add(1, frame_dt)

                self.handle_event()  # 步骤 1：事件
                if not self._running:  # 事件里可能已经请求退出
                    break
                self.update(frame_dt)  # 步骤 2：按固定步长补逻辑（0 步或多步）
                self.draw()  # 步骤 3：画一帧并呈现
        except Exception:
            log.exception(tr("log.game.loop_error"))
            raise
        finally:
            self._running = False
            elapsed = max(time.perf_counter() - self._start_time, 1e-6)
            log.info(tr("log.game.loop_stopped"))
            log.info(
                tr(
                    "log.game.loop_stats",
                    frames=self.frame_count,
                    ticks=self.tick_count,
                    seconds=elapsed,
                    fps=self.frame_count / elapsed,
                    tps=self.tick_count / elapsed,
                )
            )

    def reset_clock(self) -> None:
        """重置计时基准与统计。启动后、或从卡顿中恢复时调用。"""
        self._last_time = time.perf_counter()
        self._start_time = self._last_time
        self._accumulator = 0.0
        self._render_meter.reset()
        self._tick_meter.reset()

    # ------------------------------------------------------------- 步骤 1
    def handle_event(self) -> None:
        """处理本帧全部输入事件：进程级按键自己处理，其余交给场景栈。"""
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                log.info(tr("log.game.quit_event"))
                self.quit()
                continue
            if event.type == pygame.KEYDOWN and event.key == pygame.K_F2:
                self._toggle_language()
                continue
            if event.type == pygame.KEYDOWN and event.key == pygame.K_F1:
                self.debug.toggle()
                continue
            # 没有场景时（启动失败等）至少留一条 ESC 退出的兜底
            if (
                event.type == pygame.KEYDOWN
                and event.key == pygame.K_ESCAPE
                and self.scenes.depth == 0
            ):
                log.info(tr("log.game.escape"))
                self.quit()
                continue

            self.input.handle_event(event)
            self.scenes.handle_event(event)

        # 场景在本帧里请求的 push/pop 在这里统一落地
        self.scenes.apply()

    def _toggle_language(self) -> None:
        """F2 临时入口（P7 交给设置界面）：切语言并写回 settings.json。"""
        self.i18n.cycle()
        self.title = self.i18n.t("app.title", default=self.title)
        pygame.display.set_caption(self.title)
        self._ui_fonts.clear()
        self.text.clear()
        self._init_hud_font()

    # ------------------------------------------------------------- 步骤 2
    def update(self, frame_dt: float) -> None:
        """把真实时间换成固定步长的逻辑帧（累加器 + 补帧）。

        这是「fps 与 tps 解耦」的核心：逻辑永远以 ``tick_dt`` 为步长，
        与这一帧实际花了多久无关。
        """
        # 单帧时长封顶：切后台、拖窗口、加载造成的长间隔不该被完整补帧
        clamped = min(max(frame_dt, 0.0), self.max_frame_time)
        self._accumulator += clamped
        started = time.perf_counter()

        ticks = 0
        while self._accumulator >= self.tick_dt:
            self._accumulator -= self.tick_dt
            # 输入边沿按逻辑步生效：一帧 0 步不丢、多步只算一次
            self.input.begin_tick()
            for manager in self._managers:
                if manager.started:
                    manager.update(self.tick_dt)
            self.scenes.update(self.tick_dt)
            self.input.end_tick()
            self.tick_count += 1
            ticks += 1

            if ticks >= self.max_updates_per_frame:
                # 追不上：丢掉整步积压，只保留亚步长余量，避免越补越慢的雪崩
                self._accumulator %= self.tick_dt
                if not self._lag_warned:
                    self._lag_warned = True
                    log.warning(
                        tr(
                            "log.game.lag",
                            ticks=ticks,
                            ms=frame_dt * 1000.0,
                        )
                    )
                break
        else:
            self._lag_warned = False

        # tps 按真实时间统计：ticks=0 也会推进时间，显示值会随之下降
        self._tick_meter.add(ticks, frame_dt)
        self.update_ms = (time.perf_counter() - started) * 1000.0

    # ------------------------------------------------------------- 步骤 3
    def draw(self) -> None:
        """绘制一帧再交给后端呈现。每帧必画，不受逻辑步影响。

        ``frame_count`` 在这里自增：真正画到屏幕上的才叫一帧，
        因此渲染帧计数和逻辑步计数天然不一致。
        这里是唯一的通用绘制入口——换渲染后端时这段代码不变。
        需要表现「两个逻辑帧之间」的平滑运动时，用 :attr:`interpolation_alpha`
        在实体上一帧与当前帧的位置之间插值。
        """
        renderer = self.renderer
        if renderer is None:
            return
        started = time.perf_counter()
        self.frame_count += 1
        surface = renderer.surface
        surface.fill(self.background)

        # 场景在 update 里可能又切了一次（例如战斗结束），画之前再落地一次
        self.scenes.apply()
        self.scenes.draw(surface)
        self._draw_hud(surface)
        self.debug.draw(surface)

        renderer.present()
        self.draw_ms = (time.perf_counter() - started) * 1000.0

    def _draw_hud(self, surface: pygame.Surface) -> None:
        """最上层的常驻信息：右上角帧率、左下角构建信息。

        用 :class:`TextRenderer` 走缓存——这些文本每帧都一样，没必要反复光栅化。
        全屏美术的界面（主菜单）不想要这条压条：它会把画面顶部切掉一块，
        所以由场景用 ``hud = False`` 关掉，需要数字时按 F1。
        """
        current = self.scenes.current
        if current is not None and not current.hud:
            return
        font = self._hud_font
        if font is None:
            return

        # 半透明压条：HUD 会压在任意背景上（菜单是亮草地），不加底会看不清
        width = surface.get_width()
        band_height = font.get_height() + 10
        band = pygame.Surface((width, band_height), pygame.SRCALPHA)
        band.fill((10, 12, 10, 130))
        surface.blit(band, (0, 0))

        if self.show_fps:
            self.text.draw(
                surface,
                font,
                f"{self._render_meter.value:5.1f} FPS  |  {self._tick_meter.value:4.1f} TPS",
                (width - 10, 8),
                _TEXT_COLOR,
                anchor="topright",
            )

        info = f"{self.app_name} {self.version}  |  {self.renderer_name}  |  {self.i18n.label}"
        self.text.draw(
            surface,
            font,
            info,
            (10, 8),
            _TEXT_COLOR,
        )

    # ================================================================ 退出
    def quit(self) -> None:
        """请求退出；真正收尾在 :meth:`shutdown`。"""
        if self._running:
            log.info(tr("log.game.shutdown_requested"))
        self._running = False

    def shutdown(self) -> None:
        """逆序关闭管理器、释放渲染后端与 pygame。可重复调用。"""
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._running = False

        # 场景先退：它们可能持有动画/音频句柄，得在管理器关掉之前放手
        self.scenes.clear()

        for manager in reversed(self._managers):
            manager.shutdown()
        self._managers.clear()

        if self.renderer is not None:
            self.renderer.shutdown()
            self.renderer = None

        pygame.quit()
        log.info(tr("log.game.shutdown_done"))

    # ================================================================ 属性
    @property
    def screen(self) -> pygame.Surface | None:
        """当前后端的绘制目标。所有绘制都往这里画。"""
        return self.renderer.surface if self.renderer is not None else None

    @property
    def interpolation_alpha(self) -> float:
        """当前渲染时刻在两个逻辑步之间的位置，范围 [0, 1)。

        渲染一帧时用它做位置插值，就能在 30 tps 逻辑下得到任意 fps 的平滑动画。
        """
        if self.tick_dt <= 0.0:
            return 0.0
        return min(self._accumulator / self.tick_dt, 1.0)

    @property
    def measured_fps(self) -> float:
        """实测渲染帧率，供调试面板显示。"""
        return self._render_meter.value

    @property
    def measured_tps(self) -> float:
        """实测逻辑帧率，供调试面板显示。"""
        return self._tick_meter.value

    def __repr__(self) -> str:
        return (
            f"<Game {self.app_name} {self.version} {self.width}x{self.height} "
            f"tps={self.tps} renderer={self.renderer_name} locale={self.i18n.locale} "
            f"managers={[m.name for m in self._managers]}>"
        )
