"""AssetManager：按类型索引并缓存 ``assets/`` 下的全部资源。

原版 PVZ 的资源是散着放的（贴图、ogg、字体、reanim 混在几个目录里），
所以这里**不假设固定子目录**，而是递归扫描整个 ``assets/``，按扩展名归类：

====================  ==========================================
类型                  扩展名
====================  ==========================================
``image``             png / jpg / jpeg / bmp / gif
``sound``             ogg / wav / mp3（路径里带 ``bgm`` 的算 music）
``music``             同上，但归到背景音乐
``font``              ttf / otf
``reanim``            reanim
``data``              json / txt / csv
====================  ==========================================

取名字一律宽松：大小写、下划线、连字符、空格、``IMAGE_REANIM_`` 前缀都不敏感，
所以 reanim 里的 ``IMAGE_REANIM_PEASHOOTER_HEAD`` 能直接取到
``PeaShooter_Head.png``。

所有资源都是**懒加载 + 永久缓存**：第一次访问才读盘，之后同一个对象重复返回。
缺资源不抛异常：图片给占位图、音效给 ``None``、字体退回 pygame 内置字体，
保证美术没到位时游戏照样能跑。
"""

from __future__ import annotations

import json
import re
from enum import StrEnum
from pathlib import Path
from typing import Any

import pygame

from src.core.logger import get_logger
from src.core.manager import Manager
from src.core.reanim import Reanim, ReanimError, load_reanim

log = get_logger(__name__)


class AssetKind(StrEnum):
    """资源类型。字符串枚举，日志和配置里直接可读。"""

    IMAGE = "image"
    SOUND = "sound"
    MUSIC = "music"
    FONT = "font"
    REANIM = "reanim"
    DATA = "data"


_IMAGE_EXT = frozenset({".png", ".jpg", ".jpeg", ".bmp", ".gif"})
_AUDIO_EXT = frozenset({".ogg", ".wav", ".mp3", ".au"})
_FONT_EXT = frozenset({".ttf", ".otf"})
_DATA_EXT = frozenset({".json", ".txt", ".csv"})
_ANIM_EXT = frozenset({".reanim"})
_KNOWN_EXT = _IMAGE_EXT | _AUDIO_EXT | _FONT_EXT | _DATA_EXT | _ANIM_EXT

_KEY_STRIP = re.compile(r"[\s_\-]+")
_PREFIXES = ("imagereanim", "image", "reanim")


def normalize_key(key: str | Path) -> str:
    """把资源名归一化成索引键。

    去掉扩展名、小写、去掉所有 ``_ - 空格``，再剥掉 ``IMAGE_REANIM_`` 这类前缀。
    ``IMAGE_REANIM_PEASHOOTER_HEAD`` 和 ``PeaShooter_Head.png`` 都会变成
    ``peashooterhead``。
    """
    text = str(key).strip()
    suffix = Path(text).suffix.lower()
    if suffix in _KNOWN_EXT:
        text = text[: -len(suffix)]
    text = _KEY_STRIP.sub("", text.lower())
    for prefix in _PREFIXES:
        if text.startswith(prefix) and len(text) > len(prefix):
            return text[len(prefix) :]
    return text


class AssetManager(Manager):
    """资源索引 + 缓存。挂在 ``Game.assets`` 上全局可用。"""

    name = "assets"

    def __init__(self, root: Path | str = "assets") -> None:
        super().__init__("assets")
        self._root = Path(root)
        self._index: dict[AssetKind, dict[str, Path]] = {kind: {} for kind in AssetKind}
        self._cache: dict[tuple[AssetKind, str], Any] = {}
        self._placeholders: dict[str, pygame.Surface] = {}
        self._scanned = False
        self._missing_reported: set[tuple[AssetKind, str]] = set()

    # ---------------------------------------------------------------- 索引
    @property
    def root(self) -> Path:
        return self._root

    def scan(self, root: Path | str | None = None) -> "AssetManager":
        """扫描资源目录建立索引。重复调用会重建索引并保留已加载的缓存。"""
        if root is not None:
            self._root = Path(root)
            self._scanned = False
        if self._scanned:
            return self

        self._index = {kind: {} for kind in AssetKind}
        if not self._root.is_dir():
            log.warning("asset root not found: %s", self._root.resolve())
            self._scanned = True
            return self

        duplicates = 0
        for path in sorted(self._root.rglob("*")):
            if not path.is_file():
                continue
            kind = self._kind_of(path)
            if kind is None:
                continue
            key = normalize_key(path.stem)
            bucket = self._index[kind]
            previous = bucket.get(key)
            if previous is None:
                bucket[key] = path
            else:
                duplicates += 1
                # 浅目录优先：根目录里的规范素材胜过某个子目录里的同名副本
                if len(path.parts) < len(previous.parts):
                    bucket[key] = path

        self._scanned = True
        counts = ", ".join(f"{kind.value}={len(bucket)}" for kind, bucket in self._index.items())
        log.info("assets indexed from %s | %s", self._root, counts)
        if duplicates:
            log.debug("%d duplicate asset name(s) collapsed by depth", duplicates)
        return self

    @staticmethod
    def _kind_of(path: Path) -> AssetKind | None:
        ext = path.suffix.lower()
        if ext in _IMAGE_EXT:
            return AssetKind.IMAGE
        if ext in _AUDIO_EXT:
            # 原版把 bgm 和 sfx 都塞在 images/audio 下，只能靠路径区分
            is_bgm = any(part.lower() == "bgm" for part in path.parts)
            return AssetKind.MUSIC if is_bgm else AssetKind.SOUND
        if ext in _FONT_EXT:
            return AssetKind.FONT
        if ext in _ANIM_EXT:
            return AssetKind.REANIM
        if ext in _DATA_EXT:
            return AssetKind.DATA
        return None

    def _ensure(self) -> None:
        if not self._scanned:
            self.scan()

    def path(self, kind: AssetKind, key: str) -> Path | None:
        """查资源文件路径，不加载。"""
        self._ensure()
        return self._index[kind].get(normalize_key(key))

    def has(self, kind: AssetKind, key: str) -> bool:
        return self.path(kind, key) is not None

    def names(self, kind: AssetKind) -> list[str]:
        """该类型下全部资源键（已归一化），排序后返回。"""
        self._ensure()
        return sorted(self._index[kind])

    def stats(self) -> dict[str, int]:
        self._ensure()
        return {kind.value: len(bucket) for kind, bucket in self._index.items()}

    def _miss(self, kind: AssetKind, key: str, message: str) -> None:
        """缺失资源只提示一次，避免每帧刷日志。"""
        token = (kind, key)
        if token in self._missing_reported:
            return
        self._missing_reported.add(token)
        log.warning(message)

    # ---------------------------------------------------------------- 图片
    def image(self, key: str) -> pygame.Surface:
        """取贴图；缺失时返回品红占位图，不抛异常。"""
        self._ensure()
        norm = normalize_key(key)
        cache_key = (AssetKind.IMAGE, norm)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        path = self._index[AssetKind.IMAGE].get(norm)
        surface: pygame.Surface | None = None
        if path is not None:
            try:
                surface = pygame.image.load(str(path))
                # convert_alpha 需要已建立的显示表面，无头环境下就保持原格式
                if pygame.display.get_surface() is not None:
                    surface = surface.convert_alpha()
            except pygame.error as exc:
                log.warning("failed to load image %s: %s", path, exc)
                surface = None
        else:
            self._miss(AssetKind.IMAGE, norm, f"image '{key}' not found, using placeholder")

        if surface is None:
            surface = self._placeholder(norm)
        self._cache[cache_key] = surface
        return surface

    def _placeholder(self, key: str) -> pygame.Surface:
        cached = self._placeholders.get(key)
        if cached is not None:
            return cached
        surf = pygame.Surface((32, 32), pygame.SRCALPHA)
        surf.fill((196, 32, 196, 200))
        pygame.draw.rect(surf, (255, 255, 255, 230), surf.get_rect(), 1)
        pygame.draw.line(surf, (255, 255, 255, 160), (0, 0), (31, 31))
        pygame.draw.line(surf, (255, 255, 255, 160), (31, 0), (0, 31))
        self._placeholders[key] = surf
        return surf

    # ---------------------------------------------------------------- 音频
    def sound(self, key: str) -> pygame.mixer.Sound | None:
        """取音效。mixer 没起来或文件缺失时返回 ``None``。"""
        self._ensure()
        if pygame.mixer.get_init() is None:
            self._miss(AssetKind.SOUND, normalize_key(key), "mixer not initialised, sound skipped")
            return None

        norm = normalize_key(key)
        cache_key = (AssetKind.SOUND, norm)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        path = self._index[AssetKind.SOUND].get(norm)
        if path is None:
            self._miss(AssetKind.SOUND, norm, f"sound '{key}' not found")
            return None
        try:
            sound = pygame.mixer.Sound(str(path))
        except pygame.error as exc:
            self._miss(AssetKind.SOUND, norm, f"failed to load sound {path}: {exc}")
            return None
        self._cache[cache_key] = sound
        return sound

    def music_path(self, key: str) -> Path | None:
        """背景音乐只返回路径——音乐体积大，交给 AudioManager 按需流式播放。"""
        self._ensure()
        norm = normalize_key(key)
        return self._index[AssetKind.MUSIC].get(norm) or self._index[AssetKind.SOUND].get(norm)

    # ---------------------------------------------------------------- 字体
    def font(self, key: str | None, size: int) -> pygame.font.Font:
        """取字体。``key`` 为 ``None`` 或找不到时退回 pygame 内置字体。"""
        self._ensure()
        if not pygame.font.get_init():
            pygame.font.init()

        norm = normalize_key(key) if key else ""
        cache_key = (AssetKind.FONT, f"{norm}@{size}")
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        path = self._index[AssetKind.FONT].get(norm) if norm else None
        if path is None and norm:
            self._miss(AssetKind.FONT, norm, f"font '{key}' not found, using default")
        try:
            font = pygame.font.Font(str(path) if path else None, size)
        except (OSError, pygame.error) as exc:
            log.warning("failed to load font %s: %s", path, exc)
            font = pygame.font.Font(None, size)
        self._cache[cache_key] = font
        return font

    # -------------------------------------------------------------- 动画
    def reanim(self, key: str) -> Reanim:
        """取并解析 reanim 动画。这是唯一会抛异常的取资源方法——
        动画缺失时没有合理的占位物，必须在开发期暴露出来。"""
        self._ensure()
        norm = normalize_key(key)
        cache_key = (AssetKind.REANIM, norm)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        path = self._index[AssetKind.REANIM].get(norm)
        if path is None:
            raise ReanimError(f"reanim '{key}' not found under {self._root}")
        anim = load_reanim(path)
        self._cache[cache_key] = anim
        log.debug("parsed reanim %s: %d tracks, %d frames", anim.name, len(anim), anim.frame_count)
        return anim

    def has_reanim(self, key: str) -> bool:
        return self.has(AssetKind.REANIM, key)

    # ---------------------------------------------------------------- 数据
    def text(self, key: str, *, default: str | None = None) -> str | None:
        """读文本文件（LawnStrings、关卡脚本等）。"""
        path = self.path(AssetKind.DATA, key)
        if path is None:
            self._miss(AssetKind.DATA, normalize_key(key), f"text '{key}' not found")
            return default
        try:
            return path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError as exc:
            log.warning("failed to read %s: %s", path, exc)
            return default

    def json(self, key: str, *, default: Any = None) -> Any:
        raw = self.text(key)
        if raw is None:
            return default
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            log.error("invalid json in %s: %s", key, exc)
            return default

    # ---------------------------------------------------------------- 维护
    def clear(self) -> None:
        """清空缓存（贴图/音效/动画），索引保留。"""
        self._cache.clear()
        self._placeholders.clear()
        self._missing_reported.clear()

    def on_startup(self) -> None:
        self.scan()

    def on_shutdown(self) -> None:
        self.clear()
        self._index = {kind: {} for kind in AssetKind}
        self._scanned = False

    def __repr__(self) -> str:
        state = "scanned" if self._scanned else "unscanned"
        return f"<AssetManager root={self._root} {state} cached={len(self._cache)}>"
