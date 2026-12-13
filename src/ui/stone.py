"""用内置素材拼出 PVZ 风格的界面部件。

主菜单是「墓碑上刻着几块石板」的版式，副本只有两张按钮原图
（``adventure_button`` / ``littlegame_button``），缺「解谜」「生存」两块，
选项面板的墓碑框也没有单张素材。

这里的做法是**拿现成素材二次加工**，不引入任何新文件：

1. 把石板中间的字擦掉——用重模糊重建低频底色（模糊前先把透明像素填成石头色，
   否则透明区的黑会把石板拉暗）；
2. 从 ``bg_right`` 的墓碑正面裁一块干净石面，色调对齐后填进擦除区，
   石板于是重新有了颗粒感；
3. 用黑体重新刻字，字下沿补 2px 亮边——石头凹刻的光照方向。

所有像素都来自 ``assets/``，效果和原版石板同一套质感。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pygame

from src.core.logger import get_logger

if TYPE_CHECKING:
    from src.game import Game

log = get_logger(__name__)

__all__ = [
    "blank_plaque",
    "clear_cache",
    "plaque",
    "stone_panel",
]

#: 刻字字体候选。黑体最接近原版那种粗方手写感，实在没有就退雅黑
_ENGRAVE_FONTS = "simhei,simsun,microsoftyahei,notosanscjksc,sourcehansanssc"

#: 擦字区域，按石板尺寸的比例给（左, 上, 宽, 高）。
#: 上下各留一点边：石板的高光和破损边缘要保住，只换中间写字的地方
_ERASE_RATIO = (0.042, 0.100, 0.916, 0.833)

#: 墓碑正面上取石材的区域（``bg_right`` 坐标）。这块没有花瓶、没有泥土
_STONE_REGION = (390, 60, 300, 110)

#: 石板默认色（用于色调对齐的容差下限）
_STONE_MIN_LUMA = 55

#: 生成过的部件（键里带文案，切语言自然就换了）
_CACHE: dict[tuple, pygame.Surface] = {}

_DARK = (26, 24, 32)
_GLINT = (126, 124, 140)


# ====================================================================== 公共
def clear_cache() -> None:
    """丢掉全部缓存。切语言后刻字要重画，调它一次即可。"""
    _CACHE.clear()


def plaque(
    game: Game,
    text: str,
    *,
    base: str = "adventure_button",
    size: tuple[int, int] | None = None,
    font_size: int | None = None,
) -> pygame.Surface:
    """一块刻着 ``text`` 的石板。

    ``base`` 是要借形的石板素材（缺字的那两块借 ``adventure_button`` 的形）；
    ``size`` 给了就缩放成这个尺寸，``font_size`` 不给则按石板高度推算。
    """
    key = ("plaque", base, text, size, font_size)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    plate = blank_plaque(game, base, size=size)
    if text:
        width, height = plate.get_size()
        size_px = font_size or max(18, int(height * 0.56))
        plate = _engrave(plate, text, _engrave_font(size_px, game))

    _CACHE[key] = plate
    return plate


def blank_plaque(
    game: Game,
    base: str = "adventure_button",
    *,
    size: tuple[int, int] | None = None,
) -> pygame.Surface:
    """借 ``base`` 的形、但上面没有字的石板。

    石材来自墓碑正面；边框、裂纹、破损边缘仍是原素材的——
    只把中间写字的那块换掉。
    """
    key = ("blank", base, size)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    source = game.assets.image(base).convert_alpha()
    if _is_placeholder(source):
        # 素材缺失：给一块深灰板子，至少布局看得见
        plate = pygame.Surface(size or (330, 120), pygame.SRCALPHA)
        plate.fill((92, 92, 104, 255))
        _CACHE[key] = plate
        return plate

    plate = _rebuild_face(source, game)
    if size is not None and plate.get_size() != size:
        plate = pygame.transform.smoothscale(plate, size)
    _CACHE[key] = plate
    return plate


def stone_panel(
    game: Game,
    size: tuple[int, int],
    *,
    source: str = "bg_right",
    arch: int = 96,
    border: int = 3,
) -> pygame.Surface:
    """一块墓碑形的石面板（对话框底板）。

    顶部 ``arch`` 半径的圆角做出拱顶，四边压暗、内侧描一道亮线，
    看起来是从整块石头上凿出来的凹槽。
    """
    key = ("panel", source, size, arch, border)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    width, height = size
    texture = _stone_texture(game, source, size)
    panel = pygame.Surface(size, pygame.SRCALPHA)

    # 先在 alpha 上凿出碑形，再把石面按这个 alpha 贴上去
    shape = pygame.Surface(size, pygame.SRCALPHA)
    pygame.draw.rect(
        shape,
        (255, 255, 255, 255),
        shape.get_rect(),
        border_bottom_left_radius=10,
        border_bottom_right_radius=10,
        border_top_left_radius=arch,
        border_top_right_radius=arch,
    )
    panel.blit(texture, (0, 0))
    panel.blit(shape, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)

    # 外沿压暗：石头的厚度感
    pygame.draw.rect(
        panel,
        (26, 24, 34, 255),
        panel.get_rect(),
        border,
        border_bottom_left_radius=10,
        border_bottom_right_radius=10,
        border_top_left_radius=arch,
        border_top_right_radius=arch,
    )
    # 内沿提亮一条：受光的凿边
    inner = panel.get_rect().inflate(-border * 2, -border * 2)
    pygame.draw.rect(
        panel,
        (188, 190, 206, 90),
        inner,
        1,
        border_bottom_left_radius=10,
        border_bottom_right_radius=10,
        border_top_left_radius=arch - border,
        border_top_right_radius=arch - border,
    )

    _CACHE[key] = panel
    return panel


# ====================================================================== 内部
def _is_placeholder(surface: pygame.Surface) -> bool:
    """AssetManager 缺图时给的是固定 32x32 的品红占位图。"""
    return surface.get_size() == (32, 32)


def _engrave_font(size_px: int, game: Game) -> pygame.font.Font:
    """刻字字体。有黑体用黑体，没有就退回界面字体。"""
    path = pygame.font.match_font(_ENGRAVE_FONTS)
    if path is None:
        return game.ui_font(size_px)
    return pygame.font.Font(path, size_px)


def _engrave(surface: pygame.Surface, text: str, font: pygame.font.Font) -> pygame.Surface:
    """在 ``surface`` 中央刻字。

    凹刻的视觉要点：字本身压暗，字下沿露一道亮边（光从上方来，
    凹槽的底边受光）。只补下沿，别四面描边——那样会变成发光的字。
    """
    out = surface.copy()
    width, height = out.get_size()
    image = font.render(text, True, _DARK)
    glint = font.render(text, True, _GLINT)
    x = (width - image.get_width()) // 2
    y = (height - image.get_height()) // 2 - max(2, height // 30)
    out.blit(glint, (x, y + 2))
    out.blit(image, (x, y))
    return out


def _stone_texture(game: Game, source: str, size: tuple[int, int]) -> pygame.Surface:
    """从素材里裁一块石面并缩放到 ``size``。"""
    image = game.assets.image(source)
    if _is_placeholder(image):
        flat = pygame.Surface(size)
        flat.fill((96, 96, 110))
        return flat

    region = image.get_rect().clip(pygame.Rect(_STONE_REGION))
    if region.width < 10 or region.height < 10:
        region = image.get_rect()
    sample = image.subsurface(region).copy()
    scaled = pygame.transform.smoothscale(sample, size)

    # 石面本来是半透明的（素材按 alpha 边界导出过），面板要压实
    flat = pygame.Surface(size)
    flat.fill((96, 96, 110))
    flat.blit(scaled, (0, 0))
    return flat


def _rebuild_face(source: pygame.Surface, game: Game) -> pygame.Surface:
    """把石板中间的字擦掉，换成墓碑正面的石面。"""
    width, height = source.get_size()
    left, top, w, h = _ERASE_RATIO
    erase = pygame.Rect(
        int(width * left), int(height * top), int(width * w), int(height * h)
    )

    # 1) 底座：把字糊掉。透明像素先填成石头色，否则模糊会把四周拉黑
    filled, mean = _fill_transparent(source)
    low = _blur(_blur(filled, 9), 5)
    mask = pygame.Surface((width, height), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), erase, border_radius=8)
    mask = _blur(mask, 7)  # 羽化，避免贴片边缘出现硬接缝

    patch = low.copy()
    patch.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)

    plate = source.copy()
    plate.blit(patch, (0, 0))

    # 2) 贴片：真实石面，色调对齐到这块石板
    texture = _stone_texture(game, "bg_right", erase.size)
    texture = _tone_match(texture, _stone_mean(texture), mean)
    cut = pygame.Surface((width, height), pygame.SRCALPHA)
    cut.blit(texture, erase.topleft)
    cut.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)

    # 石板自身的凹凸用原图的 alpha 裁一遍，别糊到石板外面去
    cut.blit(_alpha_of(source), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    plate.blit(cut, (0, 0))
    return plate


def _alpha_of(surface: pygame.Surface) -> pygame.Surface:
    """只保留 alpha 通道的白色蒙版。"""
    mask = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    mask.blit(surface, (0, 0))
    mask.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGBA_MULT)
    # 上面把 alpha 也乘掉了，改成按原 alpha 重填白色
    out = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    out.blit(surface, (0, 0))
    out.fill((255, 255, 255), special_flags=pygame.BLEND_RGB_MAX)
    return out


def _fill_transparent(surface: pygame.Surface) -> tuple[pygame.Surface, tuple[float, float, float]]:
    """把全透明像素填成石头均色，返回 (新表面, 均色)。"""
    width, height = surface.get_size()
    buffer = bytearray(pygame.image.tobytes(surface, "RGBA"))

    total = [0, 0, 0]
    count = 0
    for index in range(0, len(buffer), 4):
        if buffer[index + 3] > 200:
            total[0] += buffer[index]
            total[1] += buffer[index + 1]
            total[2] += buffer[index + 2]
            count += 1
    mean = tuple(value / count for value in total) if count else (110.0, 110.0, 122.0)

    red, green, blue = (int(value) for value in mean)
    for index in range(0, len(buffer), 4):
        if buffer[index + 3] == 0:
            buffer[index] = red
            buffer[index + 1] = green
            buffer[index + 2] = blue

    return pygame.image.frombytes(bytes(buffer), (width, height), "RGBA"), mean


def _stone_mean(surface: pygame.Surface, *, min_luma: int = _STONE_MIN_LUMA) -> tuple[float, float, float]:
    """石头基色（忽略暗刻的字和描边）。"""
    total = [0, 0, 0]
    count = 0
    width, height = surface.get_size()
    for y in range(0, height, 2):
        for x in range(0, width, 2):
            color = surface.get_at((x, y))
            if color.a > 200 and (color.r + color.g + color.b) / 3 > min_luma:
                total[0] += color.r
                total[1] += color.g
                total[2] += color.b
                count += 1
    if not count:
        return (110.0, 110.0, 122.0)
    return tuple(value / count for value in total)


def _tone_match(
    surface: pygame.Surface,
    source: tuple[float, float, float],
    target: tuple[float, float, float],
) -> pygame.Surface:
    """把 ``surface`` 的基色从 ``source`` 挪到 ``target``（逐通道比例）。"""
    width, height = surface.get_size()
    buffer = bytearray(pygame.image.tobytes(surface, "RGBA"))
    gain = tuple(target[i] / max(source[i], 1.0) for i in range(3))
    for index in range(0, len(buffer), 4):
        if buffer[index + 3] == 0:
            continue
        for channel in range(3):
            buffer[index + channel] = max(
                0, min(255, int(buffer[index + channel] * gain[channel]))
            )
    return pygame.image.frombytes(bytes(buffer), (width, height), "RGBA")


def _blur(surface: pygame.Surface, factor: int) -> pygame.Surface:
    """缩小再放大 = 廉价模糊（不用 numpy，也不需要卷积核）。"""
    width, height = surface.get_size()
    small = pygame.transform.smoothscale(
        surface, (max(2, width // factor), max(2, height // factor))
    )
    return pygame.transform.smoothscale(small, (width, height))
