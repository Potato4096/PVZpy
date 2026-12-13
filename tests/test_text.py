"""文本渲染：缓存命中、LRU 淘汰、anchor 定位。"""

from __future__ import annotations

import pygame
import pytest

from src.core.text import TextRenderer

WHITE = (255, 255, 255)
RED = (220, 40, 40)


@pytest.fixture(scope="module", autouse=True)
def init_font() -> None:
    pygame.font.init()
    yield


@pytest.fixture
def font() -> pygame.font.Font:
    return pygame.font.Font(None, 20)


def test_same_text_returns_cached_surface(font) -> None:
    renderer = TextRenderer()
    first = renderer.surface(font, "阳光 25", WHITE)
    second = renderer.surface(font, "阳光 25", WHITE)

    assert first is second
    assert renderer.hits == 1
    assert renderer.misses == 1
    assert renderer.hit_rate == pytest.approx(0.5)


def test_different_key_renders_separately(font) -> None:
    renderer = TextRenderer()
    a = renderer.surface(font, "25", WHITE)
    b = renderer.surface(font, "25", RED)
    c = renderer.surface(font, "26", WHITE)

    assert len({id(a), id(b), id(c)}) == 3
    assert renderer.misses == 3


def test_size_matches_rendered_surface(font) -> None:
    renderer = TextRenderer()
    surface = renderer.surface(font, "PVZpy", WHITE)
    assert renderer.size(font, "PVZpy") == surface.get_size()


def test_draw_positions_by_anchor(font) -> None:
    renderer = TextRenderer()
    target = pygame.Surface((200, 100))

    rect = renderer.draw(target, font, "abc", (100, 50), WHITE, anchor="center")
    assert rect.center == (100, 50)

    rect = renderer.draw(target, font, "abc", (10, 5), WHITE)
    assert rect.topleft == (10, 5)


def test_lru_evicts_oldest(font) -> None:
    renderer = TextRenderer(limit=2)
    a = renderer.surface(font, "a", WHITE)
    renderer.surface(font, "b", WHITE)
    # 访问 a，让 b 变成最久未用
    assert renderer.surface(font, "a", WHITE) is a

    renderer.surface(font, "c", WHITE)  # 容量 2，淘汰 b
    assert renderer.cached == 2

    before = renderer.misses
    renderer.surface(font, "a", WHITE)  # a 还在
    assert renderer.misses == before
    renderer.surface(font, "b", WHITE)  # b 被淘汰，要重渲染
    assert renderer.misses == before + 1


def test_clear_resets_cache(font) -> None:
    renderer = TextRenderer()
    renderer.surface(font, "x", WHITE)
    renderer.clear()
    assert renderer.cached == 0


def test_bad_limit_rejected() -> None:
    with pytest.raises(ValueError):
        TextRenderer(0)


def test_repr_is_readable(font) -> None:
    renderer = TextRenderer()
    renderer.surface(font, "x", WHITE)
    assert "TextRenderer" in repr(renderer)
