"""主菜单：标题 + 按钮 + 一个设置对话框。

用 `ui/widgets` 搭，不再手算按钮矩形——这也是控件套件的实机样例。
P7 会把设置对话框换成真正的音量/全屏/渲染后端面板。
"""

from __future__ import annotations

import pygame

from src.core.scene import Scene
from src.ui.widgets import Button, Dialog, Panel

__all__ = ["MenuScene"]

#: 菜单 BGM（assets/images/audio 下的文件名）
MENU_MUSIC = "mainmenu"

_BUTTON_SIZE = (264, 54)
_PANEL_WIDTH = 300
_BUTTON_FONT = 26

_COLOR_TITLE = (238, 238, 230)
_COLOR_TITLE_SHADOW = (18, 24, 16)
_COLOR_HINT = (206, 210, 198)


class MenuScene(Scene):
    name = "menu"

    def __init__(self, game) -> None:
        super().__init__(game)
        self._background = self._load_background()

        self._panel = Panel(game, padding=16, spacing=12, width=_PANEL_WIDTH)
        self._panel.add(self._button("menu.start", self._start_battle))
        self._panel.add(self._button("menu.settings", self._open_settings))
        self._panel.add(self._button("menu.quit", game.quit))

        self._dialog = Dialog(
            game,
            title=lambda: game.i18n.t("menu.settings"),
            message=lambda: game.i18n.t("menu.settings_hint"),
            width=420,
        )
        self._dialog.add_buttons([(lambda: game.i18n.t("common.ok"), None)])

    def _button(self, key: str, on_click) -> Button:
        # label 传 lambda：切语言后下一次绘制就是新文案，不用重建控件
        return Button(
            self.game,
            lambda: self.game.i18n.t(key),
            on_click,
            size=_BUTTON_SIZE,
            font_size=_BUTTON_FONT,
        )

    # ---------------------------------------------------------------- 生命周期
    def on_enter(self, **kwargs) -> None:
        self._play_music()
        self._place_panel()

    def on_resume(self) -> None:
        # 从战斗退回菜单：重新接管 BGM（切曲要等淡出，见 AudioManager）
        self._play_music()

    def _play_music(self) -> None:
        self.game.audio.play_music(MENU_MUSIC, fade_ms=400)

    # ---------------------------------------------------------------- 事件
    def handle_event(self, event: pygame.event.Event) -> bool:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            if self._dialog.visible:
                self._dialog.close()
            else:
                self.game.quit()
            return True
        if event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self._start_battle()
            return True
        return False

    def update(self, dt: float) -> None:
        # 对话框可见时由它独占输入（模态），底下的按钮不再响应
        if self._dialog.update(self.game.input):
            return
        self._panel.update(self.game.input)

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
        title_y = int(height * 0.22)
        surface.blit(shadow, shadow.get_rect(center=(width // 2 + 2, title_y + 2)))
        surface.blit(label, label.get_rect(center=(width // 2, title_y)))

        self._panel.draw(surface)
        self._draw_hint(surface)

        # 对话框最后画：遮罩要盖住菜单
        self._dialog.draw(surface)

    def _draw_hint(self, surface: pygame.Surface) -> None:
        hint_font = self.game.ui_font(17)
        hint_text = self.game.i18n.t("hud.quit_hint")
        height = surface.get_height()
        for offset, color in ((1, (8, 10, 8)), (0, _COLOR_HINT)):
            self.game.text.draw(
                surface,
                hint_font,
                hint_text,
                (14 + offset, height - 12 + offset),
                color,
                anchor="bottomleft",
            )

    # ---------------------------------------------------------------- 内部
    def _place_panel(self) -> None:
        screen = self.game.screen
        if screen is None:
            return
        width, height = self._panel.measure()
        sw, sh = screen.get_size()
        self._panel.layout(((sw - width) // 2, (sh - height) // 2 + 30))

    def _start_battle(self) -> None:
        from src.scenes.battle_scene import BattleScene  # 延迟导入：避免场景互引

        self.game.scenes.push(BattleScene(self.game))

    def _open_settings(self) -> None:
        self._dialog.open()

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
        return f"<MenuScene dialog={self._dialog.visible}>"
