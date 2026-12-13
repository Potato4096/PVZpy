"""渲染后端抽象。

设计目标：**一套绘制代码，多个后端**。

游戏里所有绘制都只针对 :attr:`Renderer.surface`（一个 ``pygame.Surface``），
后端负责把这个 surface 呈现到窗口：

- ``software``：surface 就是窗口表面，``flip`` 即呈现，零拷贝
- ``opengl``：surface 是离屏画布，呈现时上传为纹理、全屏四边形贴图后 swap

因此 ``Game.draw_scene(surface)`` 不需要知道当前用的是哪个后端。
新增后端（vulkan / d3d / metal）只需三步：

1. 继承 :class:`Renderer`，实现 ``_init_window`` / ``clear`` / ``present``
2. 在 ``render/__init__.py`` 的 ``RENDERERS`` 里注册一行
3. ``configs/settings.json`` 的 ``display.renderer`` 填后端名
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar

import pygame

from src.core.logger import get_logger

log = get_logger(__name__)


class RendererError(RuntimeError):
    """后端初始化失败：缺依赖、驱动不支持、窗口创建失败等。

    ``Game`` 捕获它并回退到软件渲染，保证游戏还能起来。
    """


class Renderer(ABC):
    """渲染后端基类。子类只关心「怎么开窗」和「怎么呈现」。"""

    #: 配置里使用的名字，写进 ``display.renderer`` 的就是它
    name: ClassVar[str] = "base"
    #: 给人看的名字，日志与设置界面用
    display_name: ClassVar[str] = "Base"

    def __init__(self) -> None:
        self.width: int = 0
        self.height: int = 0
        self.vsync: bool = False
        self._surface: pygame.Surface | None = None
        self._ready = False

    # ------------------------------------------------------------------ 属性
    @property
    def ready(self) -> bool:
        return self._ready

    @property
    def surface(self) -> pygame.Surface:
        """统一绘制目标。所有绘制代码都往这里画。"""
        if self._surface is None:
            raise RendererError(f"renderer '{self.name}' is not initialised")
        return self._surface

    @property
    def size(self) -> tuple[int, int]:
        return (self.width, self.height)

    # -------------------------------------------------------------- 生命周期
    def init(
        self,
        width: int,
        height: int,
        *,
        title: str = "PVZpy",
        vsync: bool = False,
        resizable: bool = False,
        fullscreen: bool = False,
        hidden: bool = False,
    ) -> None:
        """创建窗口并做好呈现准备。失败时抛 :class:`RendererError`。"""
        width, height = int(width), int(height)
        if width <= 0 or height <= 0:
            raise RendererError(f"invalid size {width}x{height}")
        self.width, self.height = width, height
        self.vsync = vsync

        self._init_window(title=title, resizable=resizable, fullscreen=fullscreen, hidden=hidden)
        self._ready = True
        log.info("renderer '%s' ready (%dx%d, vsync=%s)", self.name, width, height, vsync)

    @abstractmethod
    def _init_window(self, *, title: str, resizable: bool, fullscreen: bool, hidden: bool) -> None:
        """创建窗口，并把 ``self._surface`` 指向绘制目标。"""

    @abstractmethod
    def clear(self, color: tuple[int, int, int] | pygame.Color) -> None:
        """用纯色清空绘制目标。"""

    @abstractmethod
    def present(self) -> None:
        """把绘制目标呈现在窗口上（软件=flip，GL=贴图+swap）。"""

    def shutdown(self) -> None:
        """释放后端资源。可重复调用。"""
        self._surface = None
        self._ready = False

    def __repr__(self) -> str:
        return f"<{type(self).__name__} name={self.name!r} {self.width}x{self.height} ready={self._ready}>"
