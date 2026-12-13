"""主菜单：标题 + 两个按钮，验证场景栈与 BGM 切换。

P1 的定位是「能进能出」——按钮只做最朴素的矩形命中，不引入控件库；
P7 会把这里换成真正的菜单（选关、设置、帮助）。
"""

from __future__ import annotations

import pygame

from src.core.scene import Scene

__all__ = ["MenuScene"]

#: 菜单 BGM（assets/images/audio 下的文件名）
MENU_MUSIC = "mainmenu"

_BUTTON_WIDTH = 260
_BUTTON_HEIGHT = 52
_BUTTON_GAP = 16
#: 按钮区相对窗口中心的纵向偏移
_BUTTONS_TOP = -10

_COLOR_TITLE = (238, 238, 230)
_COLOR_TITLE_SHADOW = (18, 24, 16)
_COLOR_BUTTON = (56, 68, 44)
_COLOR_BUTTON_HOVER = (92, 128, 62)
_COLOR_BUTTON_EDGE = (28, 34, 22)
_COLOR_TEXT = (240, 240, 232)


class MenuScene(Scene):
    name = "menu"

    def __init__(self, game) -> None:
        super().__init__(game)
        #: (语言 key, 回调)；文本在绘制时再取，切语言不用重建场景
        self._items = (
            ("menu.start", self._start_battle),
            ("menu.quit", self.game.quit),
        )
        self._hover = -1
        self._background = self._load_background()

    # ---------------------------------------------------------------- 生命周期
    def on_enter(self, **kwargs) -> None:
        self._play_music()

    def on_resume(self) -> None:
        # 从战斗退回菜单：重新接管 BGM（切曲要等淡出，见 AudioManager）
        self._play_music()

    def _play_music(self) -> None:
        self.game.audio.play_music(MENU_MUSIC, fade_ms=400)

    # ---------------------------------------------------------------- 事件
    def handle_event(self, event: pygame.event.Event) -> bool:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.game.quit()
            return True
        if event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._start_battle()
            return True
        return False

    def update(self, dt: float) -> None:
        mouse = self.game.input.mouse_pos
        self._hover = self._hit_test(mouse)
        if self._hover >= 0 and self.game.input.mouse_clicked(1):
            self._items[self._hover][1]()

    # ---------------------------------------------------------------- 绘制
    def draw(self, surface: pygame.Surface) -> None:
        width, height = surface.get_size()
        if self._background is not None:
            surface.blit(self._background, (0, 0))
            veil = pygame.Surface((width, height), pygame.SRCALPHA)
            veil.fill((12, 16, 10, 120))
            surface.blit(veil, (0, 0))

        title_font = self.game.ui_font(44)
        title = self.game.i18n.t("app.title")
        shadow = title_font.render(title, True, _COLOR_TITLE_SHADOW)
        label = title_font.render(title, True, _COLOR_TITLE)
        center_x = width // 2
        title_y = int(height * 0.22)
        surface.blit(shadow, shadow.get_rect(center=(center_x + 2, title_y + 2)))
        surface.blit(label, label.get_rect(center=(center_x, title_y)))

        button_font = self.game.ui_font(26)
        for index, (key, _) in enumerate(self._items):
            rect = self._button_rect(index, surface)
            hovered = index == self._hover
            pygame.draw.rect(surface, _COLOR_BUTTON_HOVER if hovered else _COLOR_BUTTON, rect)
            pygame.draw.rect(surface, _COLOR_BUTTON_EDGE, rect, 2)
            text = button_font.render(self.game.i18n.t(key), True, _COLOR_TEXT)
            surface.blit(text, text.get_rect(center=rect.center))

        hint_font = self.game.ui_font(17)
        hint_text = self.game.i18n.t("hud.quit_hint")
        self.game.text.draw(
            surface, hint_font, hint_text, (15, height - 11), (8, 10, 8), anchor="bottomleft"
        )
        self.game.text.draw(
            surface, hint_font, hint_text, (14, height - 12), (206, 210, 198), anchor="bottomleft"
        )

    # ---------------------------------------------------------------- 内部
    def _start_battle(self) -> None:
        from src.scenes.battle_scene import BattleScene  # 延迟导入：避免场景互引

        self.game.scenes.push(BattleScene(self.game))

    def _button_rect(self, index: int, surface: pygame.Surface) -> pygame.Rect:
        width, height = surface.get_size()
        top = height // 2 + _BUTTONS_TOP + index * (_BUTTON_HEIGHT + _BUTTON_GAP)
        return pygame.Rect(0, 0, _BUTTON_WIDTH, _BUTTON_HEIGHT).move(
            (width - _BUTTON_WIDTH) // 2, top
        )

    def _hit_test(self, pos: tuple[int, int]) -> int:
        surface = self.game.screen
        if surface is None:
            return -1
        for index in range(len(self._items)):
            if self._button_rect(index, surface).collidepoint(pos):
                return index
        return -1

    def _load_background(self) -> pygame.Surface | None:
        """把背景图裁成铺满窗口；资源缺失时返回 ``None``，退回纯色背景。"""
        surface = self.game.screen
        if surface is None:
            return None
        image = self.game.assets.image("background1")
        if image.get_size() == (32, 32):  # 占位图的固定尺寸
            return None

        width, height = surface.get_size()
        iw, ih = image.get_size()
        scale = max(width / iw, height / ih)
        scaled = pygame.transform.smoothscale(image, (round(iw * scale), round(ih * scale)))
        cropped = pygame.Surface((width, height))
        cropped.blit(scaled, ((width - scaled.get_width()) // 2, (height - scaled.get_height()) // 2))
        return cropped

    def __repr__(self) -> str:
        return f"<MenuScene hover={self._hover}>"
