"""软件渲染后端：直接把窗口表面当画布。

优点：任何机器都能跑、没有额外依赖、调试简单。
缺点：所有合成都在 CPU，元素极多时（上百僵尸 + 特效）容易掉帧。

作为默认后端，同时也是所有后端的兜底——别的后端起不来就退回这里。
"""

from __future__ import annotations

import pygame

from src.core.i18n import tr
from src.core.logger import get_logger
from src.core.render.base import Renderer, RendererError

log = get_logger(__name__)


class SoftwareRenderer(Renderer):
    name = "software"

    def _init_window(self, *, title: str, resizable: bool, fullscreen: bool, hidden: bool) -> None:
        flags = 0
        if resizable:
            flags |= pygame.RESIZABLE
        if fullscreen:
            flags |= pygame.FULLSCREEN
        if hidden:
            flags |= pygame.HIDDEN
        size = (self.width, self.height)

        surface: pygame.Surface | None = None
        if self.vsync:
            try:
                surface = pygame.display.set_mode(size, flags, vsync=1)
            except pygame.error as exc:
                # 部分驱动/远程桌面不支持 vsync，退化为不锁帧
                log.debug(tr("log.render.vsync_retry", error=exc))

        if surface is None:
            try:
                surface = pygame.display.set_mode(size, flags)
            except pygame.error as exc:
                raise RendererError(f"cannot create window: {exc}") from exc

        pygame.display.set_caption(title)
        # 窗口表面本身就是绘制目标，绘制即呈现，没有额外拷贝
        self._surface = surface
        log.debug(
            tr("log.render.sw_surface", size=surface.get_size(), bpp=surface.get_bitsize())
        )

    def clear(self, color: tuple[int, int, int] | pygame.Color) -> None:
        self.surface.fill(color)

    def present(self) -> None:
        pygame.display.flip()
