"""渲染后端注册表与工厂。

``display.renderer`` 里的字符串在这里映射到具体后端类。
加新后端只改 ``RENDERERS`` 一处，游戏其余代码不动。
"""

from __future__ import annotations

from src.core.i18n import tr
from src.core.logger import get_logger
from src.core.render.base import Renderer, RendererError
from src.core.render.opengl import OpenGLRenderer
from src.core.render.software import SoftwareRenderer

log = get_logger(__name__)

#: 名字 → 后端类。键就是配置里写的字符串
RENDERERS: dict[str, type[Renderer]] = {
    SoftwareRenderer.name: SoftwareRenderer,
    OpenGLRenderer.name: OpenGLRenderer,
}

#: 默认后端：任何机器都能跑
DEFAULT_RENDERER = SoftwareRenderer.name


def available_renderers() -> list[str]:
    return sorted(RENDERERS)


def create_renderer(name: str | None) -> Renderer:
    """按名字创建后端实例（不负责 init）。

    名字未知时**不抛异常**，记一条警告后用默认后端——
    配置写错不该让游戏起不来，但要在日志里说清楚。
    """
    key = (name or "").strip().lower()
    renderer_cls = RENDERERS.get(key)
    if renderer_cls is None:
        log.warning(
            tr(
                "log.render.unknown",
                name=name,
                fallback=DEFAULT_RENDERER,
                available=", ".join(available_renderers()),
            )
        )
        renderer_cls = RENDERERS[DEFAULT_RENDERER]
    return renderer_cls()


__all__ = [
    "DEFAULT_RENDERER",
    "RENDERERS",
    "OpenGLRenderer",
    "Renderer",
    "RendererError",
    "SoftwareRenderer",
    "available_renderers",
    "create_renderer",
]
