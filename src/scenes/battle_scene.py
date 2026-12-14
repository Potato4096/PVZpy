"""战斗场景雏形：P1 只验证「场景能进能出 + 动画在场景里跑」。

P2 起往这里填草坪、网格、种植；现在保留一块占位草地和一只豌豆射手，
顺便当动画/计时/音频三个模块的实机样例。
"""

from __future__ import annotations

import pygame

from src.core.animation import ReanimPlayer
from src.core.i18n import tr
from src.core.logger import get_logger
from src.core.reanim import ReanimError
from src.core.scene import Scene
from src.core.timer import Ticker

__all__ = ["BattleScene"]

log = get_logger(__name__)

#: 战斗 BGM
BATTLE_MUSIC = "game"
#: 演示用角色；P3 会从 plants.json 读
DEMO_ANIM = "PeaShooter"
#: 豌豆射手的两套动作：身体（4-28）+ 头（29-53 / 54-78）
DEMO_CLIPS = {"idle": [(4, 28), (29, 53)], "shoot": [(4, 28), (54, 78)]}
#: 每隔多久打一发（秒）
SHOOT_INTERVAL = 2.4

_SKY = (26, 38, 24)
_GROUND = (52, 82, 42)
_GROUND_LINE = (36, 56, 30)
_TEXT = (226, 230, 218)


class BattleScene(Scene):
    name = "battle"

    def __init__(self, game) -> None:
        super().__init__(game)
        self._player: ReanimPlayer | None = None
        self._ticker = Ticker(SHOOT_INTERVAL, immediate=True)

    # ---------------------------------------------------------------- 生命周期
    def on_enter(self, **kwargs) -> None:
        self.game.audio.play_music(BATTLE_MUSIC, fade_ms=400)
        self._player = self._make_player()

    def on_exit(self) -> None:
        self._player = None
        super().on_exit()

    def _make_player(self) -> ReanimPlayer | None:
        """素材缺失不该让场景崩：拿不到动画就只显示文字。"""
        try:
            anim = self.game.assets.reanim(DEMO_ANIM)
        except (ReanimError, KeyError) as exc:
            log.warning(tr("log.scene.demo_anim_missing", name=DEMO_ANIM, error=exc))
            return None
        player = ReanimPlayer(anim, DEMO_CLIPS, get_image=self.game.assets.image)
        player.play("idle")
        return player

    # ---------------------------------------------------------------- 事件
    def handle_event(self, event: pygame.event.Event) -> bool:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.game.scenes.pop()
            return True
        return False

    def update(self, dt: float) -> None:
        if self._player is not None:
            self._player.update(dt)
        if self._ticker.update(dt) and self._player is not None:
            # 叠加一层头部射击动作，播完自动移除，身体继续 idle
            self._player.play("shoot", loop=False)

    # ---------------------------------------------------------------- 绘制
    def draw(self, surface: pygame.Surface) -> None:
        width, height = surface.get_size()
        horizon = int(height * 0.62)
        surface.fill(_SKY)
        pygame.draw.rect(surface, _GROUND, (0, horizon, width, height - horizon))
        pygame.draw.line(surface, _GROUND_LINE, (0, horizon), (width, horizon), 3)

        font = self.game.ui_font(22)
        title = font.render(self.game.i18n.t("battle.placeholder"), True, _TEXT)
        surface.blit(title, title.get_rect(center=(width // 2, int(height * 0.18))))

        if self._player is not None:
            self._player.draw(
                surface,
                (width // 2, horizon + 40),
                alpha=self.game.interpolation_alpha,
            )

        hint_font = self.game.ui_font(17)
        hint_text = self.game.i18n.t("battle.back_hint")
        self.game.text.draw(
            surface, hint_font, hint_text, (15, height - 11), (8, 10, 8), anchor="bottomleft"
        )
        self.game.text.draw(
            surface, hint_font, hint_text, (14, height - 12), (196, 202, 188), anchor="bottomleft"
        )

    def __repr__(self) -> str:
        return f"<BattleScene player={'yes' if self._player else 'no'}>"
