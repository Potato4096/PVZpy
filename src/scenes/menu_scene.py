"""主菜单：SelectorScreen 那块墓碑。

原版主菜单是**一整个 reanim**（``SelectorScreen``）：树、房子、墓碑、四块石板、
木牌、花瓶、云都在同一份动画里，坐标已经排好。所以这里不自己摆位置，直接按
轨道路径取图：

- 第 0~40 帧：**开场**，整块版面从下方升上来落位（20fps，两秒）
- 第 41~77 帧：**待机**，木牌在铁链上轻轻晃（首尾 y 相同，循环接缝不跳）

落位后石板不再动，所以把 40 帧合成成一张底图缓存起来，之后每帧只画
「底图 + 木牌那一层」，省掉二十多次贴图。

三处 reanim 里没有、需要自己补：

1. 石板是**动画的一部分**，所以命中判定与高亮走 :class:`ImageButton`，
   底图合成时把这几个轨道路径剔掉，避免同一块石板画两遍；
2. 三只花瓶上的「选项 / 帮助 / 退出」原版是另外画的字，这里直接写本地化文本；
3. 木牌上「WELCOME BACK.」下面那行是玩家名。

素材坑：副本里 ``SelectorScreen_BG_Left/Center/Right`` 是**黑底铺满**的 JPG
（没有 alpha，直接画会把天空盖成黑的），真正带 alpha 的版本在
``assets/images/images/`` 下叫 ``bg_left`` / ``bg_center`` / ``bg_right``。
名字和 reanim 里的图片 ID 对不上，所以下面挂一张别名表。
"""

from __future__ import annotations

import getpass
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

import pygame

from src.core.animation import ReanimPlayer
from src.core.assets import AssetKind
from src.core.reanim import PoseItem, ReanimError, transform_image
from src.core.scene import Scene
from src.ui.widgets import Dialog, ImageButton

if TYPE_CHECKING:
    from src.game import Game

__all__ = ["MENU_MUSIC", "MENU_REANIM", "MenuScene"]

#: 菜单 BGM（assets/images/audio/bgm 下的文件名）
MENU_MUSIC = "mainmenu"
#: 菜单动画
MENU_REANIM = "SelectorScreen"

#: 开场：版面从下方升上来，落位停在 40 帧
INTRO_FRAMES = (0, 40)
#: 待机：木牌轻晃，循环播放
IDLE_FRAMES = (41, 77)
#: 落位后的帧号——所有静态坐标都从这一帧量
SETTLED_FRAME = INTRO_FRAMES[1]

#: 黑底 JPG → 带 alpha 的 PNG（见模块注释）
_IMAGE_ALIASES = {
    "IMAGE_REANIM_SELECTORSCREEN_BG_LEFT": "bg_left",
    "IMAGE_REANIM_SELECTORSCREEN_BG_CENTER": "bg_center",
    "IMAGE_REANIM_SELECTORSCREEN_BG_RIGHT": "bg_right",
}


@dataclass(frozen=True, slots=True)
class _Slab:
    """墓碑上的一块石板按钮。

    ``mode`` 同时也是 i18n 后缀（``menu.adventure`` 等）。
    注意**轨道名和石板上的字对不上**——副本里的图名整体错位了一格
    （``Survival_button`` 那张画的其实是 MINI-GAMES），所以这里按
    「轨道顺序 = 石板从上到下」排列，以画面上的字为准。
    """

    track: str
    normal: str
    hover: str
    mode: str


_SLABS: tuple[_Slab, ...] = (
    _Slab(
        "SelectorScreen_StartAdventure_button",
        "SelectorScreen_StartAdventure_Button1",
        "SelectorScreen_StartAdventure_Highlight",
        "adventure",
    ),
    _Slab(
        "SelectorScreen_Survival_button",
        "SelectorScreen_Survival_button",
        "SelectorScreen_Survival_highlight",
        "minigames",
    ),
    _Slab(
        "SelectorScreen_Challenges_button",
        "SelectorScreen_Challenges_button",
        "SelectorScreen_Challenges_highlight",
        "puzzle",
    ),
    _Slab(
        "SelectorScreen_ZenGarden_button",
        "SelectorScreen_Vasebreaker_button",
        "SelectorScreen_vasebreaker_highlight",
        "survival",
    ),
)

#: 底图合成时要剔掉的轨道：石板交给 :class:`ImageButton` 画。
#: 后两条是 reanim 里的重复轨道（同一张图、同一个位置），剔掉避免画两遍。
_SLAB_TRACKS = frozenset(
    {slab.track for slab in _SLABS}
    | {"SelectorScreen_Adventure_button", "SelectorScreen_Adventure_shadow"}
)

#: 花瓶上的文字按钮：(i18n 键, 文字中心)。位置按背景图上三只花瓶的瓶身量
_VASES: tuple[tuple[str, tuple[int, int]], ...] = (
    ("menu.options", (600, 512)),
    ("menu.help", (674, 534)),
    ("menu.quit", (754, 522)),
)
_VASE_FONT_SIZE = 24
_COLOR_VASE = (42, 36, 26)
_COLOR_VASE_HOVER = (142, 42, 28)

#: 玩家名写在木牌第二行
_NAME_ANCHOR = (79, 84)
_NAME_FONT_SIZE = 21
_COLOR_NAME = (248, 246, 226)

_COLOR_FALLBACK_BG = (18, 26, 14)


def _rect_of(item: PoseItem, image: pygame.Surface) -> pygame.Rect:
    """图层在屏幕上的落点，算法与 :func:`draw_pose` 一致（含旋转偏移）。"""
    surface, dx, dy = transform_image(image, item.sx, item.sy, item.kx, item.alpha)
    width, height = surface.get_size()
    return pygame.Rect(
        round(item.x + dx - width / 2), round(item.y + dy - height / 2), width, height
    )


class _TextButton:
    """画在底图上的文字按钮（花瓶上的「选项 / 帮助 / 退出」）。

    底图里没有这三个按钮的图，只有花瓶本身，所以常态什么都不画——
    文字就是它唯一的可见部分，悬停时换颜色。
    """

    def __init__(
        self,
        game: Game,
        key: str,
        center: tuple[int, int],
        on_click: Callable[[], None],
        *,
        font_size: int = _VASE_FONT_SIZE,
    ) -> None:
        self.game = game
        self.key = key
        self.center = center
        self.on_click = on_click
        self.font_size = font_size
        self.hovered = False
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.relayout()

    def _text(self) -> str:
        return self.game.i18n.t(self.key)

    def relayout(self) -> None:
        """文案随语言变长短，所以尺寸每次现算。"""
        width, height = self.game.ui_font(self.font_size).size(self._text())
        self.rect.size = (width, height)
        self.rect.center = self.center

    def update(self, input_state) -> bool:
        self.relayout()
        self.hovered = self.rect.collidepoint(input_state.mouse_pos)
        if self.hovered and input_state.mouse_clicked(1):
            self.game.audio.play_sound("buttonclick")
            self.on_click()
            return True
        return False

    def draw(self, surface: pygame.Surface) -> None:
        color = _COLOR_VASE_HOVER if self.hovered else _COLOR_VASE
        self.game.text.draw(
            surface,
            self.game.ui_font(self.font_size),
            self._text(),
            self.rect.center,
            color,
            anchor="center",
        )


class MenuScene(Scene):
    name = "menu"
    #: 整屏都是原版美术，顶部压条会切掉画面上沿，所以不画常驻 HUD（F1 仍可看数字）
    hud = False

    def __init__(self, game: Game) -> None:
        super().__init__(game)
        self._anim = self._load_anim()
        self._player: ReanimPlayer | None = None
        self._backdrop: pygame.Surface | None = None
        self._intro_running = False
        self._buttons: list[ImageButton] = []
        self._vases: list[_TextButton] = []
        self._dialog: Dialog | None = None
        self._info_key = "menu.minigames"

        if self._anim is not None:
            self._player = ReanimPlayer(
                self._anim,
                {"open": [INTRO_FRAMES], "idle": [IDLE_FRAMES]},
                get_image=self._image,
            )
            self._build_slabs()

        self._build_vases()
        self._build_dialogs()

    # ---------------------------------------------------------------- 初始化
    def _load_anim(self):
        """取 reanim；缺素材时返回 ``None``，菜单退回纯色底（不崩）。"""
        try:
            return self.game.assets.reanim(MENU_REANIM)
        except ReanimError:
            return None

    def _build_slabs(self) -> None:
        assert self._anim is not None
        settled = {item.track: item for item in self._anim.pose(SETTLED_FRAME)}
        for slab in _SLABS:
            item = settled.get(slab.track)
            normal = self._image(slab.normal)
            if item is None or normal is None:
                continue
            self._buttons.append(
                ImageButton(
                    self.game,
                    normal,
                    self._image(slab.hover),
                    on_click=lambda mode=slab.mode: self._on_mode(mode),
                )
            )
            self._buttons[-1].rect = _rect_of(item, normal)

    def _build_vases(self) -> None:
        handlers = {
            "menu.options": self._open_settings,
            "menu.help": self._open_help,
            "menu.quit": self._open_quit,
        }
        for key, center in _VASES:
            self._vases.append(_TextButton(self.game, key, center, handlers[key]))

    def _build_dialogs(self) -> None:
        i18n = self.game.i18n

        self._info_dialog = Dialog(
            self.game,
            title=lambda: i18n.t(f"menu.{self._info_key}"),
            message=lambda: i18n.t("menu.soon_hint"),
            width=430,
        )
        self._info_dialog.add_buttons([(lambda: i18n.t("common.ok"), None)])

        self._settings_dialog = Dialog(
            self.game,
            title=lambda: i18n.t("menu.settings"),
            message=lambda: i18n.t("menu.settings_hint"),
            width=430,
        )
        self._settings_dialog.add_buttons([(lambda: i18n.t("common.ok"), None)])

        self._help_dialog = Dialog(
            self.game,
            title=lambda: i18n.t("menu.help"),
            message=lambda: i18n.t("menu.help_text"),
            width=430,
        )
        self._help_dialog.add_buttons([(lambda: i18n.t("common.ok"), None)])

        self._quit_dialog = Dialog(
            self.game,
            title=lambda: i18n.t("menu.quit"),
            message=lambda: i18n.t("menu.quit_confirm"),
            width=390,
        )
        self._quit_dialog.add_buttons(
            [
                (lambda: i18n.t("common.yes"), self.game.quit),
                (lambda: i18n.t("common.no"), None),
            ]
        )

    # ---------------------------------------------------------------- 资源
    def _image(self, key: str) -> pygame.Surface | None:
        """按别名取图；缺失返回 ``None``（``draw_pose`` 会跳过这一层）。"""
        name = _IMAGE_ALIASES.get(key, key)
        if not self.game.assets.has(AssetKind.IMAGE, name):
            return None
        return self.game.assets.image(name)

    # ---------------------------------------------------------------- 生命周期
    def on_enter(self, **kwargs) -> None:
        self._play_music()
        self._start_intro()

    def on_resume(self) -> None:
        # 从战斗退回菜单：重新接管 BGM（切曲要等淡出，见 AudioManager）
        self._play_music()

    def _play_music(self) -> None:
        self.game.audio.play_music(MENU_MUSIC, fade_ms=400)

    # ---------------------------------------------------------------- 开场
    def _start_intro(self) -> None:
        if self._player is None:
            return
        self._intro_running = True
        self._backdrop = None
        self._player.play("open", loop=False, on_end=self._finish_intro)

    def _finish_intro(self, _player: ReanimPlayer | None = None) -> None:
        """开场结束（或玩家点了跳过）：换成静态底图 + 木牌待机。"""
        if not self._intro_running:
            return
        self._intro_running = False
        if self._player is None:
            return
        self._player.stop("open")
        self._player.play("idle", loop=True)
        self._backdrop = self._compose_backdrop()

    def _compose_backdrop(self) -> pygame.Surface:
        """把落位那一帧合成成一张底图，石板轨道剔掉（它们由按钮画）。"""
        assert self._anim is not None
        size = self.game.screen.get_size() if self.game.screen else (800, 600)
        surface = pygame.Surface(size)
        surface.fill(_COLOR_FALLBACK_BG)
        items = [
            item for item in self._anim.pose(SETTLED_FRAME) if item.track not in _SLAB_TRACKS
        ]
        for item in items:
            image = self._image(item.image)
            if image is None:
                continue
            transformed, dx, dy = transform_image(image, item.sx, item.sy, item.kx, item.alpha)
            w, h = transformed.get_size()
            surface.blit(transformed, (item.x + dx - w / 2, item.y + dy - h / 2))
        return surface

    # ---------------------------------------------------------------- 事件
    def handle_event(self, event: pygame.event.Event) -> bool:
        if self._intro_running and event.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
            # 开场两秒太长，任何输入都直接跳到落位
            self._finish_intro()
            return True

        if event.type != pygame.KEYDOWN:
            return False

        if event.key == pygame.K_ESCAPE:
            if self._dialog is not None:
                self._open(None)
            else:
                self._open_quit()
            return True
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and self._dialog is None:
            self._start_battle()
            return True
        return False

    def update(self, dt: float) -> None:
        if self._player is not None:
            self._player.update(dt)

        if self._intro_running:
            return  # 开场期间只认「跳过」，见 handle_event

        if self._dialog is not None:
            # 对话框独占输入：底下的按钮不再响应悬停与点击
            self._dialog.update(self.game.input)
            if not self._dialog.visible:
                self._dialog = None
            return

        for button in self._buttons:
            button.update(self.game.input)
        for vase in self._vases:
            vase.update(self.game.input)

    # ---------------------------------------------------------------- 绘制
    def draw(self, surface: pygame.Surface) -> None:
        if self._player is not None and self._intro_running:
            # 开场：整段动画自己画，石板也还在往上升
            self._player.draw(surface, (0, 0))
        else:
            if self._backdrop is not None:
                surface.blit(self._backdrop, (0, 0))
            else:
                surface.fill(_COLOR_FALLBACK_BG)
            if self._player is not None:
                self._player.draw(surface, (0, 0))  # 只剩木牌待机那一层
            for button in self._buttons:
                button.draw(surface)
            for vase in self._vases:
                vase.draw(surface)
            self._draw_player_name(surface)

        if self._dialog is not None:
            self._dialog.draw(surface)

    def _draw_player_name(self, surface: pygame.Surface) -> None:
        name = self._player_name()
        if not name:
            return
        font = self.game.ui_font(_NAME_FONT_SIZE)
        # 木牌是深色木纹，白字要先垫一层暗影才立得住
        self.game.text.draw(
            surface, font, name, (_NAME_ANCHOR[0] + 1, _NAME_ANCHOR[1] + 1), (26, 20, 10)
        )
        self.game.text.draw(surface, font, name, _NAME_ANCHOR, _COLOR_NAME)

    def _player_name(self) -> str:
        settings = self.game.configs.try_get_config("settings")
        name = settings.get_str("player.name", "") if settings is not None else ""
        if name:
            return name
        try:
            return os.environ.get("USERNAME") or getpass.getuser()
        except Exception:  # 无登录名的环境（容器 / CI）
            return ""

    # ---------------------------------------------------------------- 动作
    def _on_mode(self, mode: str) -> None:
        if mode == "adventure":
            self._start_battle()
            return
        self._info_key = mode
        self._open(self._info_dialog)

    def _start_battle(self) -> None:
        from src.scenes.battle_scene import BattleScene  # 延迟导入：避免场景互引

        self.game.scenes.push(BattleScene(self.game))

    def _open_settings(self) -> None:
        self._open(self._settings_dialog)

    def _open_help(self) -> None:
        self._open(self._help_dialog)

    def _open_quit(self) -> None:
        self._open(self._quit_dialog)

    def _open(self, dialog: Dialog | None) -> None:
        if self._dialog is not None and self._dialog is not dialog:
            self._dialog.close()
        self._dialog = dialog
        if dialog is not None:
            dialog.open()

    # ---------------------------------------------------------------- 杂项
    @property
    def intro_running(self) -> bool:
        return self._intro_running

    @property
    def buttons(self) -> tuple[ImageButton, ...]:
        return tuple(self._buttons)

    def __repr__(self) -> str:
        return (
            f"<MenuScene intro={self._intro_running} "
            f"buttons={len(self._buttons)} dialog={self._dialog is not None}>"
        )
