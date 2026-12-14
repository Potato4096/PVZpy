"""主菜单：SelectorScreen 那块墓碑。

原版主菜单是**一整个 reanim**（``SelectorScreen``）：树、房子、墓碑、四块石板、
木牌、花瓶、草、云都在同一份动画里，坐标已经排好。所以这里不自己摆位置，直接按
轨道路径取图。

这份 reanim 被切成了若干**互不重叠的动作段**，每段开头都有 ``<f>-1</f>``
把不属于它的图层藏起来，所以同一时刻只会画出该段自己那几层：

===========  =============  ========================================
帧区间        层             内容
===========  =============  ========================================
0 ~ 40       全部           开场：整块版面从下方升上来落位（20fps，两秒）
41 ~ 77      woodsign1-3    木牌纵向拉伸（**本作不播**，见 :data:`SIGN_FRAMES`）
78 ~ 102     leaf1-5 等     墓碑脚下的草叶左右摆
103 ~ 160    flower2        花被风吹弯（首尾差 116px，见下）
161 ~ 178    flower3        同上
179 ~ 197    flower1        同上
198 ~ 705    Cloud1-7       六朵云依次从右上方斜着飘向左下
===========  =============  ========================================

取用方式：

- 40 帧是**落位**那一帧，整版静止，合成成一张底图缓存起来，之后每帧只需
  一次 blit，省掉二十多次贴图；
- 待机时把「草 / 云」两组各自**并行循环**（见 :data:`IDLE_CLIPS`）。
  每组首尾帧位置相同——云是例外，它首尾都在屏幕外，所以接缝也看不见。

三处 reanim 里没有、需要自己补：

1. 石板是**动画的一部分**，所以命中判定与高亮走 :class:`ImageButton`，
   底图合成时把这几个轨道路径剔掉，避免同一块石板画两遍。
   另外原版**没被选中的石板只有一半亮度**（截图逐像素比，正好差一倍），
   只有「开始冒险吧」那块亮着当焦点，所以常态图要压暗（见 :data:`_SLAB_DIM`）；
2. 三只花瓶上的「选项 / 帮助 / 退出」用素材里现成的字图（``options_button`` 等，
   悬停换 ``*_light``）——**字烘焙在图里，所以不随语言变**；
3. 木牌上那行玩家名**先不做**（凹槽留空），见模块末尾说明。

顺序也有讲究：原版轨道是 天空 → 云 → 树/墓碑 → 石板 → 草 → **花** → 木牌，
花在最下面那块石板的边角上搭着，所以花必须**在石板之后**画
（烘进底图会被石板切掉一条边，见 :meth:`MenuScene._compose_flowers`）。
开场与待机是两套底图来源，但**顺序必须是同一套**，见 :meth:`MenuScene.draw`。

素材坑：副本里 ``SelectorScreen_BG_Left/Center/Right`` 是**黑底铺满**的 JPG
（没有 alpha，直接画会把天空盖成黑的），真正带 alpha 的版本在
``assets/images/`` 下叫 ``bg_left`` / ``bg_center`` / ``bg_right``。
名字和 reanim 里的图片 ID 对不上，所以下面挂一张别名表。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pygame

from src.core.animation import ReanimPlayer
from src.core.assets import AssetKind
from src.core.reanim import PoseItem, ReanimError, draw_pose, transform_image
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
#: 待机：草叶左右摆
GRASS_FRAMES = (78, 102)
#: 待机：六朵云依次飘过。**必须整串播**——每朵的起点位置是接着上一朵的，
#: 单独循环会让云在半空里瞬移回起点
CLOUD_FRAMES = (198, 705)
#: 落位后的帧号——所有静态坐标都从这一帧量
SETTLED_FRAME = INTRO_FRAMES[1]

#: reanim 里 41~77 段是木牌（woodsign1-3）在铁链上「轻轻晃」：三块牌子各按
#: 不同相位做纵向拉伸（sy 1.0→1.088）叠几像素上下位移。**这段有意不播。**
#:
#: 一是原版就没在晃。拿原版录像逐像素比：待机 4 秒里木牌区域的 1D 亮度剖面
#: 与首帧几乎完全一致（SSD < 0.2，只剩视频压缩噪声），纵向位移量测出来是 0px。
#: 也就是说原版停在这一段之外，木牌是静的，晃是我们自己多出来的动作。
#:
#: 二是这段的幅度本来就撑不住播放：sy 全程只变 8.8%，12 fps 下每帧 0.2px、
#: 每档缩放 1px，被整像素量化（``transform_image`` 与 ``blit`` 都只吃整数）
#: 之后就成了「隔十几帧跳一格」的爬行——插值算得再连续也画不出来，比静止还刺眼。
#:
#: 所以木牌和花一样钉在落位姿态，跟着底图一次 blit 画掉。帧号留着：哪天要复刻
#: 原版的晃，得先给这几层配上亚像素渲染，再把它塞回 IDLE_CLIPS。
SIGN_FRAMES = (41, 77)

#: 待机时**并行**循环的几组动画。两组同时播、各自计时，所以草在摆的同时
#: 云也在飘——这才是原版主菜单的样子。
IDLE_CLIPS: dict[str, tuple[int, int]] = {
    "grass": GRASS_FRAMES,
    "clouds": CLOUD_FRAMES,
}

#: 各组的播放倍率（乘在 reanim 声明的 20fps 之上）。
#:
#: 原版这两段**不是一个节奏**：对着原版录像逐帧比对，草叶轻抖 ≈3Hz，
#: 而云几乎是不动的（12s 里只挪几个像素，一朵云穿过天空要二十几秒）。
#: 用同一个倍率播就全错：草太快、云像被快进过。所以按组分别压速度，
#: 见 ``docs/HANDOFF.md`` 的录制比对记录。
IDLE_SPEEDS: dict[str, float] = {
    "grass": 0.6,
    "clouds": 0.2,
}

#: 花不参与待机：三段花的首尾位移 100px 上下（还被旋转了几十度），
#: 循环回去会在半空中跳一下。宁可让它们静止在落位姿态里。
FLOWER_FRAMES = ((103, 160), (161, 178), (179, 197))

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

    ``lit`` 是「默认就亮着」。原版主菜单把冒险那块点亮当焦点，
    另外三块压暗——不是四块一样亮，截图逐像素比出来的。
    """

    track: str
    normal: str
    hover: str
    mode: str
    lit: bool = False


#: 没被选中的石板压暗多少。原版截图实测是**正好一半**：
#: 同一像素 ``(72,76,97)`` vs ``(36,38,48)``，RGB 三个通道都除以 2。
_SLAB_DIM = 0.5


_SLABS: tuple[_Slab, ...] = (
    _Slab(
        "SelectorScreen_StartAdventure_button",
        "SelectorScreen_StartAdventure_Button1",
        "SelectorScreen_StartAdventure_Highlight",
        "adventure",
        lit=True,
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

#: 云飘在天上，**先于**墓碑画；草、花在墓前，**后于**石板画。
#: 云要单独拎出来，是因为它们埋在待机动画里，而待机动画整体要在石板之后画。
#: （木牌不参与待机，跟着底图走，位置和石板不重叠，不必单独排序。）
_CLOUD_TRACKS = frozenset(
    {"Cloud1", "Cloud2", "Cloud4", "Cloud5", "Cloud6", "Cloud7"}
)

#: 花。**必须画在石板之后**：原版轨道顺序是 石板 → 草 → 花 → 木牌，
#: 花的顶端正好搭在最下面那块石板的右下角上。烘进底图的话石板会反过来
#: 把花瓣切掉一块（截图里看得很清楚，斜着一条刀口）。
#: 它们不参与待机（见 FLOWER_FRAMES），所以固定用落位帧的姿态。
_FLOWER_TRACKS = frozenset({"flower1", "flower2", "flower3"})

#: 天空底板：一张 100×75 的小图放大 8 倍铺满（原版就这么省的）。
#: 它得单独一层——云夹在它和树之间，盖住天空又不挡树。
_SKY_TRACKS = frozenset({"SelectorScreen_BG"})

#: 量版面位移用的参考轨道：开场时整块版面分三层上升（左/中/右各走各的），
#: 石板和花瓶都挂在**右层**上——实测 f0 到落位差 559px，和 ``BG_Right`` 完全同步。
_INTRO_REF_TRACK = "SelectorScreen_BG_Right"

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
        self._sky: pygame.Surface | None = None
        self._backdrop: pygame.Surface | None = None
        self._intro_running = False
        self._buttons: list[ImageButton] = []
        self._vases: list[ImageButton] = []
        self._dialog: Dialog | None = None
        self._idle_tracks: frozenset[str] = frozenset()
        #: 石板**之后**才画的轨道（草叶 + 花）。开场要把它们从「整份 reanim 直出」
        #: 里扣出来，等石板画完再补——否则石板会压住花瓣（见 :meth:`draw`）
        self._front_tracks: frozenset[str] = frozenset()
        self._flowers: tuple[PoseItem, ...] = ()
        self._flower_layer: tuple[pygame.Surface, tuple[int, int]] | None = None
        self._settled: dict[str, PoseItem] = {}
        self._info_key = "menu.minigames"

        if self._anim is not None:
            self._player = ReanimPlayer(
                self._anim,
                {"open": [INTRO_FRAMES], **{name: [win] for name, win in IDLE_CLIPS.items()}},
                get_image=self._image,
            )
            # 待机会自己重画这些轨道，底图里必须留白（见 _compose_backdrop）
            self._idle_tracks = self._tracks_in(*IDLE_CLIPS.values())
            # 石板之上还有草和花，两条绘制路径都得按同一顺序补画
            self._front_tracks = self._tracks_in(GRASS_FRAMES) | _FLOWER_TRACKS
            self._settled = {item.track: item for item in self._anim.pose(SETTLED_FRAME)}
            # 花不动，但也得单独拎出来：它们要压在石板上面
            self._flowers = tuple(
                item for item in self._anim.pose(SETTLED_FRAME) if item.track in _FLOWER_TRACKS
            )
            self._flower_layer = self._compose_flowers()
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

    def _tracks_in(self, *windows: tuple[int, int]) -> frozenset[str]:
        """这些区间里会出现哪些图层轨道（取并集）。

        待机 clip 自己会逐帧重画这些轨道，所以底图里必须留白，
        否则烘死的静态版本会和动起来的那份叠影。
        """
        assert self._anim is not None
        hit: set[str] = set()
        for track in self._anim.tracks:
            if track.is_action:
                continue
            for start, end in track.visible_ranges():
                if any(start <= win_end and win_start <= end for win_start, win_end in windows):
                    hit.add(track.name)
                    break
        return frozenset(hit)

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
                    # 没被选中的石板是半亮的；悬停换成高亮图，一压一亮对比才够
                    dim=1.0 if slab.lit else _SLAB_DIM,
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
    def _compose_flowers(self) -> tuple[pygame.Surface, tuple[int, int]] | None:
        """把三丛花烘成一张小图，返回 (图, 左上角落点)。

        花是静物（见 :data:`FLOWER_FRAMES`），但它得**压在石板上面**，
        所以不能烘进底图。三朵花每帧现画要 0.2ms，索性照落位姿态烘成一张
        只覆盖花所在的矩形——每帧一次 blit，比底图那两次还便宜。
        """
        pieces: list[tuple[pygame.Surface, pygame.Rect]] = []
        for item in self._flowers:
            image = self._image(item.image)
            if image is None:
                continue
            transformed, dx, dy = transform_image(image, item.sx, item.sy, item.kx, item.alpha)
            width, height = transformed.get_size()
            pieces.append(
                (
                    transformed,
                    pygame.Rect(
                        round(item.x + dx - width / 2),
                        round(item.y + dy - height / 2),
                        width,
                        height,
                    ),
                )
            )
        if not pieces:
            return None
        union = pieces[0][1].unionall([rect for _, rect in pieces[1:]])
        layer = pygame.Surface(union.size, pygame.SRCALPHA)
        for image, rect in pieces:
            layer.blit(image, (rect.left - union.left, rect.top - union.top))
        return layer, union.topleft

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
        self._sky = None
        self._backdrop = None
        self._player.play("open", loop=False, on_end=self._finish_intro)

    def _finish_intro(self, _player: ReanimPlayer | None = None) -> None:
        """开场结束（或玩家点了跳过）：换成静态底图 + 两组待机动画一起播。"""
        if not self._intro_running:
            return
        self._intro_running = False
        if self._player is None:
            return
        self._player.stop("open")
        for name in IDLE_CLIPS:
            self._player.play(name, loop=True, speed=IDLE_SPEEDS[name])
        self._sky, self._backdrop = self._compose_backdrop()

    def _compose_backdrop(self) -> tuple[pygame.Surface, pygame.Surface]:
        """把落位那一帧拆成前后两层底图。

        云夹在中间（原版的轨道顺序就是 天空 → 云 → 树/房子/墓碑），
        所以天空要单独一张，否则云要么被天空盖住、要么压在树上。

        两层里都剔掉「有人自己画」的轨道：

        - 石板：交给 :class:`ImageButton`（要悬停换图、还要压暗一半）；
        - 待机动画里的轨道（草叶、云）：那两个 clip 每帧会重画它们。
          不剔就会和底图里烘死的那一份叠在一起——草叶摆幅只有几像素，
          边缘会糊出双层重影；
        - 花：它们要**压在石板上面**（原版轨道顺序是 石板 → 草 → 花），
          所以得等石板画完再画，见 :meth:`draw`。

        木牌（woodsign1-3）**留在这张底图里**：它不参与待机（见 :data:`SIGN_FRAMES`），
        而且位置在墓碑左边、和石板不重叠，烘死不会压到谁。
        """
        assert self._anim is not None
        size = self.game.screen.get_size() if self.game.screen else (800, 600)
        sky = pygame.Surface(size)
        sky.fill(_COLOR_FALLBACK_BG)
        near = pygame.Surface(size, pygame.SRCALPHA)
        skip = _SLAB_TRACKS | self._idle_tracks | _FLOWER_TRACKS
        for item in self._anim.pose(SETTLED_FRAME):
            if item.track in skip:
                continue
            image = self._image(item.image)
            if image is None:
                continue
            transformed, dx, dy = transform_image(image, item.sx, item.sy, item.kx, item.alpha)
            w, h = transformed.get_size()
            target = sky if item.track in _SKY_TRACKS else near
            target.blit(transformed, (item.x + dx - w / 2, item.y + dy - h / 2))
        return sky, near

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
    def _intro_shift(self, layers: tuple[PoseItem, ...]) -> tuple[int, int]:
        """版面离落位还差多少像素（开场用，落位后是 ``(0, 0)``）。

        以 :data:`_INTRO_REF_TRACK` 为基准：石板和花瓶跟着右层走，所以这个位移
        对它们仨都成立。开场第 12 帧版面就收住了，之后恒为 0。
        """
        settled = self._settled.get(_INTRO_REF_TRACK)
        if settled is None:
            return (0, 0)
        for item in layers:
            if item.track == _INTRO_REF_TRACK:
                return round(item.x - settled.x), round(item.y - settled.y)
        return (0, 0)

    def draw(self, surface: pygame.Surface) -> None:
        """整屏按**一套**顺序画；开场与待机只差「底图从哪儿来」。

        顺序照抄原版轨道：天空 → 云 → 树/房子/墓碑/木牌 → **石板** → 草 → **花** → 花瓶。

        - 开场：``open`` clip 逐层直出，但石板（换成可点的压暗按钮）与草/花先扣住，
          等石板画完再补上去；石板和花瓶按版面位移平移着画；
        - 待机：天空/云/底图三张缓存 + clip 里的草 + 烘好的花图。

        两条路径**必须逐项同序**：落位那一帧是从开场切到待机的，顺序差一项，
        画面就当场跳一下——花瓣会从石板底下「弹」到上面来。
        """
        player = self._player
        intro = player is not None and self._intro_running
        # 按渲染帧取过渡帧：12 fps 的云/草在高刷屏上才不涩
        layers = player.pose(self.game.interpolation_alpha) if player is not None else ()
        shift = self._intro_shift(layers) if intro else (0, 0)

        # ① 天空 → 云 → 版面主体
        if intro:
            draw_pose(
                surface,
                (
                    item
                    for item in layers
                    if item.track not in _SLAB_TRACKS and item.track not in self._front_tracks
                ),
                (0, 0),
                self._image,
            )
        else:
            if self._sky is not None:
                surface.blit(self._sky, (0, 0))
            else:
                surface.fill(_COLOR_FALLBACK_BG)
            # 云在天空之上、树和墓碑之下——原版轨道顺序就是这么排的
            draw_pose(
                surface,
                (item for item in layers if item.track in _CLOUD_TRACKS),
                (0, 0),
                self._image,
            )
            if self._backdrop is not None:
                surface.blit(self._backdrop, (0, 0))

        # ② 石板：四块可点的按钮（开场跟着版面上移）
        for button in self._buttons:
            button.draw(surface, offset=shift)

        # ③ 草 → 花：**永远**压在石板上面。花开场取自 reanim（跟着版面走），
        #    待机用烘好的那张——但都在石板之后，顺序不随阶段变。
        draw_pose(
            surface,
            (item for item in layers if item.track in self._front_tracks),
            (0, 0),
            self._image,
        )
        if not intro and self._flower_layer is not None:
            layer, topleft = self._flower_layer
            surface.blit(layer, topleft)

        # ④ 花瓶最后画：它上面的字是细笔画，被石头压住一角就认不出来了
        for vase in self._vases:
            vase.draw(surface, offset=shift)

        if self._dialog is not None:
            self._dialog.draw(surface)

    # ---------------------------------------------------------------- 待办
    # 木牌第一块下方的凹槽是留给玩家名的（原版写「WELCOME BACK, <name>」）。
    # 这一版先空着：名字得跟着牌子一起晃，还要处理换名与超宽截断，
    # 等石碑那几块石板画完再补。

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
