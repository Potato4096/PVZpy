"""AssetManager 测试：索引、归一化、缓存、缺失回退。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from src.core.assets import AssetKind, AssetManager, normalize_key
from src.core.reanim import ReanimError

ASSETS_DIR = Path("assets")


@pytest.fixture(scope="module")
def assets() -> AssetManager:
    pygame.display.init()
    pygame.display.set_mode((64, 64))
    pygame.font.init()
    try:
        pygame.mixer.init()
    except pygame.error:
        pass

    manager = AssetManager(ASSETS_DIR)
    manager.scan()
    yield manager
    manager.clear()


def test_normalize_key_collapses_names() -> None:
    assert normalize_key("IMAGE_REANIM_PEASHOOTER_HEAD") == "peashooterhead"
    assert normalize_key("PeaShooter_Head.png") == "peashooterhead"
    assert normalize_key("PeaShooter-Head") == "peashooterhead"
    assert normalize_key("  SunFlower_ ") == "sunflower"


def test_index_has_all_kinds(assets: AssetManager) -> None:
    stats = assets.stats()
    assert stats["image"] > 1500
    assert stats["reanim"] == 146
    assert stats["sound"] > 20
    assert stats["music"] >= 2
    assert stats["font"] >= 1


def test_names_are_sorted_and_unique(assets: AssetManager) -> None:
    names = assets.names(AssetKind.IMAGE)
    assert names == sorted(names)
    assert len(names) == len(set(names))


def test_image_lookup_is_prefix_insensitive(assets: AssetManager) -> None:
    by_short = assets.image("PeaShooter_Head")
    by_long = assets.image("IMAGE_REANIM_PEASHOOTER_HEAD")
    assert by_short is by_long  # 同一个缓存对象
    assert by_short.get_size() == (70, 65)


def test_image_cache_returns_same_object(assets: AssetManager) -> None:
    assert assets.image("SeedBank") is assets.image("SeedBank.png")


def test_missing_image_falls_back_to_placeholder(assets: AssetManager) -> None:
    surf = assets.image("this_asset_does_not_exist")
    assert surf.get_size() == (32, 32)
    assert assets.has(AssetKind.IMAGE, "this_asset_does_not_exist") is False


def test_reanim_lookup(assets: AssetManager) -> None:
    anim = assets.reanim("PeaShooter")
    assert anim.fps == 12
    assert len(anim.tracks) == 24
    assert assets.reanim("PeaShooter.reanim") is anim


def test_missing_reanim_raises(assets: AssetManager) -> None:
    with pytest.raises(ReanimError):
        assets.reanim("NoSuchPlant")


def test_font_lookup(assets: AssetManager) -> None:
    font = assets.font("pvz2", 20)
    assert isinstance(font, pygame.font.Font)
    assert font.render("PVZpy", True, (255, 255, 255)).get_width() > 0
    # 没有指定字体也要能用内置字体兜底
    assert isinstance(assets.font(None, 16), pygame.font.Font)


def test_sound_lookup(assets: AssetManager) -> None:
    if pygame.mixer.get_init() is None:
        pytest.skip("mixer 不可用")
    sound = assets.sound("plant")
    assert sound is not None
    assert assets.sound("plant") is sound


def test_music_path_points_at_bgm(assets: AssetManager) -> None:
    path = assets.music_path("mainmenu")
    assert path is not None
    assert path.suffix == ".ogg"
    assert "bgm" in path.parts


def test_clear_keeps_index(assets: AssetManager) -> None:
    before = assets.stats()["image"]
    assets.clear()
    assert assets.stats()["image"] == before
    assert assets.image("SeedBank") is not None
