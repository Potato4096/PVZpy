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
2. 三只花瓶上的「选项 / 帮助 / 退出」用素材里现成的字图（``options_button`` 等，
   悬停换 ``*_light``）——**字烘焙在图里，所以不随语言变**；
3. 木牌上「WELCOME BACK.」下面那行是玩家名。

素材坑：副本里 ``SelectorScreen_BG_Left/Center/Right`` 是**黑底铺满**的 JPG
（没有 alpha，直接画会把天空盖成黑的），真正带 alpha 的版本在
``assets/images/`` 下叫 ``bg_left`` / ``bg_center`` / ``bg_right``。
名字和 reanim 里的图片 ID 对不上，所以下面挂一张别名表。
"""

from __future__ import annotations

import getpass
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pygame

from src.core.animation import ReanimPlayer
from src.core.assets import AssetKind
from src.core.reanim import PoseItem, ReanimError, transform_image
from src.core.scene import Scene
from src.ui.widgets import Dialog, ImageButton

if TYPE_CHECKING:
    from src.game import Game

__all__ = ["MENU_MUSIC", "MENU_REANIM", "MenuScene"]

#: 菜单 BGM（assets/audio/bgm 下的文件名）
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

#: 花瓶上的三张字图：(常态图, 悬停图, 左上角, 动作名)。
#: 坐标是拿原版截图做模板匹配量出来的，误差 ≤2px；字在图里，不随语言变。
_VASES: tuple[tuple[str, str, tuple[int, int], str], ...] = (
    ("options_button", "options_light", (565, 490), "options"),
    ("help_button", "help_light", (647, 529), "help"),
    ("quit_button", "quit_light", (720, 515), "quit"),
)

#: 玩家名写在木牌第二行；名字要跟着这块牌子晃
_NAME_TRACK = "woodsign1"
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
        self._vases: list[ImageButton] = []
        self._dialog: Dialog | None = None
        self._idle_tracks: frozenset[str] = frozenset()
        self._settled: dict[str, PoseItem] = {}
        self._info_key = "menu.minigames"

        if self._anim is not None:
            self._player = ReanimPlayer(
                self._anim,
                {"open": [INTRO_FRAMES], "idle": [IDLE_FRAMES]},
                get_image=self._image,
            )
            self._idle_tracks = self._tracks_in(IDLE_FRAMES)
            self._settled = {item.track: item for item in self._anim.pose(SETTLED_FRAME)}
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

    def _tracks_in(self, window: tuple[int, int]) -> frozenset[str]:
        """这段区间里会出现哪些轨道（取并集）。

        待机 clip 自己会逐帧重画这些轨道，所以底图里必须留白，
        否则烘死的静态版本会和动起来的那份叠影。
        """
        assert self._anim is not None
        start, end = window
        return frozenset(
            item.track for frame in range(start, end + 1) for item in self._anim.pose(frame)
        )

    def _build_slabs(self) -> None:
        assert self._anim is not None
        settled = self._settled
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
            "options": self._open_settings,
            "help": self._open_help,
            "quit": self._open_quit,
        }
        for normal_key, hover_key, topleft, action in _VASES:
            normal = self._image(normal_key)
            if normal is None:
                continue  # 缺素材就不放这个按钮，别留个点不动的空位
            self._vases.append(
                ImageButton(
                    self.game,
                    normal,
                    self._image(hover_key),
                    handlers[action],
                    # 字是细笔画，笔画间全是缝：按掩膜判定会「看着在字上却点不中」
                    alpha_hit=False,
                )
            )
            self._vases[-1].rect.topleft = topleft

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
        """把落位那一帧合成成一张底图。

        剔掉两类轨道，它们**有人自己画**：

        - 石板：交给 :class:`ImageButton`（要悬停换图）；
        - 待机 clip 里的轨道（三块木牌）：``idle`` 每帧会重画它们。
          不剔就会和底图里烘死的那一份叠在一起——木牌摆幅只有 4px，
          边缘和字会糊出双层重影。
        """
        assert self._anim is not None
        size = self.game.screen.get_size() if self.game.screen else (800, 600)
        surface = pygame.Surface(size)
        surface.fill(_COLOR_FALLBACK_BG)
        skip = _SLAB_TRACKS | self._idle_tracks
        items = [item for item in self._anim.pose(SETTLED_FRAME) if item.track not in skip]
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
            self._draw_player_name(surface)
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
        dx, dy = self._name_shift()
        anchor = (round(_NAME_ANCHOR[0] + dx), round(_NAME_ANCHOR[1] + dy))
        font = self.game.ui_font(_NAME_FONT_SIZE)
        # 木牌是深色木纹，白字要先垫一层暗影才立得住
        self.game.text.draw(surface, font, name, (anchor[0] + 1, anchor[1] + 1), (26, 20, 10))
        self.game.text.draw(surface, font, name, anchor, _COLOR_NAME)

    def _name_shift(self) -> tuple[float, float]:
        """名字画在木牌的凹槽里，得跟着木牌一起晃——否则牌一荡字就在槽里滑。

        位移取「当前帧的 ``woodsign1`` 减去落位帧的它」，开场那段也用得上
        （那时整块版面还在往上升，牌子自然带着字一起走）。
        """
        if self._player is None:
            return 0.0, 0.0
        settled = self._settled.get(_NAME_TRACK)
        current = next((item for item in self._player.pose() if item.track == _NAME_TRACK), None)
        if settled is None or current is None:
            return 0.0, 0.0
        return current.x - settled.x, current.y - settled.y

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
