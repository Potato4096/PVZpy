"""文本渲染缓存。

``font.render`` 每次都要走一遍字形光栅化，价格不便宜。HUD 里「阳光 25」
「第 2 / 5 波」这类文字每帧都在变数字，但重复值极多，缓存命中率很高。

缓存键是 ``(字体, 文本, 颜色, 抗锯齿)``，字体用 ``id()``——``AssetManager``
会缓存字体对象，同一 ``(key, size)`` 永远拿到同一个实例，``id`` 稳定。
容量满了就淘汰最久未用的条目（LRU），避免关不掉的关卡把内存吃满。
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Final

import pygame

__all__ = ["TextRenderer"]

DEFAULT_CACHE_LIMIT: Final = 256
#: 量尺寸用的颜色，只影响缓存键，不影响结果尺寸
_MEASURE_COLOR: Final = (0, 0, 0)
Color = tuple[int, int, int] | tuple[int, int, int, int]


class TextRenderer:
    """带 LRU 的文本渲染器。纯 CPU 操作，不依赖显示表面。"""

    __slots__ = ("_cache", "_limit", "hits", "misses")

    def __init__(self, limit: int = DEFAULT_CACHE_LIMIT) -> None:
        if limit < 1:
            raise ValueError(f"cache limit must be >= 1, got {limit!r}")
        self._limit = limit
        self._cache: OrderedDict[tuple[int, str, Color, bool], pygame.Surface] = OrderedDict()
        self.hits = 0
        self.misses = 0

    # ---------------------------------------------------------------- 取图
    def surface(
        self,
        font: pygame.font.Font,
        text: str,
        color: Color,
        *,
        antialias: bool = True,
    ) -> pygame.Surface:
        """渲染（或取缓存）一段文字。"""
        key = (id(font), text, color, antialias)
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            self.hits += 1
            return cached

        self.misses += 1
        surface = font.render(text, antialias, color)
        self._cache[key] = surface
        if len(self._cache) > self._limit:
            self._cache.popitem(last=False)
        return surface

    def size(self, font: pygame.font.Font, text: str) -> tuple[int, int]:
        """文字实际占用的像素尺寸。

        不用 ``font.size()``：它和 ``render()`` 在高度上可能差 1 像素，
        拿它算居中会让文字看起来偏一格。这里直接量渲染结果。
        """
        return self.surface(font, text, _MEASURE_COLOR).get_size()

    # ---------------------------------------------------------------- 绘制
    def draw(
        self,
        target: pygame.Surface,
        font: pygame.font.Font,
        text: str,
        pos: tuple[int, int],
        color: Color,
        *,
        anchor: str = "topleft",
        antialias: bool = True,
    ) -> pygame.Rect:
        """把文字画到 ``target`` 上，返回占用的矩形。

        ``anchor`` 是 ``Rect`` 的属性名：``topleft`` / ``center`` / ``midtop`` 等。
        """
        surface = self.surface(font, text, color, antialias=antialias)
        rect = surface.get_rect(**{anchor: pos})
        target.blit(surface, rect)
        return rect

    # ---------------------------------------------------------------- 状态
    @property
    def cached(self) -> int:
        return len(self._cache)

    @property
    def limit(self) -> int:
        return self._limit

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total else 0.0

    def clear(self) -> None:
        """切场景或换语言后清空（字体实例变化，旧条目再也命中不了）。"""
        self._cache.clear()

    def __repr__(self) -> str:
        return (
            f"<TextRenderer cached={self.cached}/{self._limit} "
            f"hit_rate={self.hit_rate:.0%}>"
        )
