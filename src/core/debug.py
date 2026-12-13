"""F1 调试面板：一屏看完「跑得正不正常」。

只读 ``Game`` 上的公开统计，不参与任何逻辑。默认关闭，F1 切换。
P2 会在 :meth:`DebugOverlay.lines` 里追加网格与鼠标格坐标。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pygame

from src.core.i18n import tr

if TYPE_CHECKING:
    from src.game import Game

__all__ = ["DebugOverlay"]

FONT_SIZE = 15
LINE_HEIGHT = 19
PADDING = 9
#: 避开顶部 HUD 压条
TOP_OFFSET = 30

_COLOR_PANEL = (8, 10, 8, 236)
_COLOR_TITLE = (250, 214, 92)
_COLOR_TEXT = (206, 212, 200)
_COLOR_DIM = (150, 158, 146)


class DebugOverlay:
    """开关 + 内容 + 绘制。``lines()`` 单独抽出来是为了能直接断言。"""

    __slots__ = ("game", "visible")

    def __init__(self, game: Game) -> None:
        self.game = game
        self.visible = False

    def toggle(self) -> bool:
        """切换显示，返回切换后的状态。"""
        self.visible = not self.visible
        return self.visible

    def show(self, visible: bool = True) -> None:
        self.visible = visible

    # ---------------------------------------------------------------- 内容
    def lines(self) -> list[str]:
        game = self.game
        scenes = getattr(game, "scenes", None)
        scene = scenes.current if scenes is not None else None
        depth = scenes.depth if scenes is not None else 0
        name = "—" if scene is None else (scene.name or type(scene).__name__)
        entities = getattr(scene, "entity_count", 0) if scene is not None else 0

        total = game.update_ms + game.draw_ms
        return [
            tr("debug.title"),
            tr(
                "debug.rates",
                fps=getattr(game, "measured_fps", 0.0),
                tps=getattr(game, "measured_tps", 0.0),
                target=getattr(game, "tps", 0),
            ),
            tr("debug.cost", total=total, logic=game.update_ms, draw=game.draw_ms),
            tr("debug.scene", name=name, depth=depth),
            tr("debug.entities", count=entities),
            tr(
                "debug.misc",
                frames=getattr(game, "frame_count", 0),
                ticks=getattr(game, "tick_count", 0),
                renderer=getattr(game, "renderer_name", "?"),
                locale=getattr(getattr(game, "i18n", None), "locale", "?"),
            ),
        ]

    # ---------------------------------------------------------------- 绘制
    def draw(self, surface: pygame.Surface) -> None:
        if not self.visible:
            return
        font = self.game.ui_font(FONT_SIZE)
        rows = self.lines()
        width = max(font.size(row)[0] for row in rows) + PADDING * 2
        height = len(rows) * LINE_HEIGHT + PADDING * 2

        panel = pygame.Surface((width, height), pygame.SRCALPHA)
        panel.fill(_COLOR_PANEL)
        origin = (PADDING, TOP_OFFSET + PADDING)
        surface.blit(panel, (PADDING, TOP_OFFSET))

        for index, row in enumerate(rows):
            color = _COLOR_TITLE if index == 0 else (_COLOR_DIM if index == len(rows) - 1 else _COLOR_TEXT)
            self.game.text.draw(
                surface,
                font,
                row,
                (origin[0] + PADDING, origin[1] + index * LINE_HEIGHT),
                color,
            )

    def __repr__(self) -> str:
        return f"<DebugOverlay visible={self.visible}>"
