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
198 ~ 705    Cloud1-7       六朵云依次从右上飘进、沉到山后（**只取一帧**，见 :data:`CLOUD_DRIFT`）
===========  =============  ========================================

取用方式：

- 40 帧是**落位**那一帧，整版静止，合成成一张底图缓存起来，之后每帧只需
  一次 blit，省掉二十多次贴图；
- 待机时草叶在循环（见 :data:`IDLE_CLIPS`），云自己按 :data:`CLOUD_DRIFT` 缓缓
  往左漂；木牌和花是静的。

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

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Sequence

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
#: reanim 里 198~705 是六朵云依次「从右上飘进来、沉到山后」的过场：Cloud4 一段
#: 65 帧走 688px 横、227px 竖，折合 **212px/s**（20fps 原速）——这是过场速度。
#:
#: 原版待机时那朵云慢得多，而且**确实在动**：拿原版录像逐帧做归一化互相关，
#: 同一朵云在 0.4 / 1.2 / 2.2 / 4.6 / 12.4 秒时位移 -2 / -6 / -12 / -20 / -68px 横、
#: +0 / 0 / +2 / +2 / +8px 竖，斜率始终不变：**匀速往左 5.5px/s、往下 0.6px/s**。
#:
#: 所以这段不播，取 **Cloud4 第 523 帧**的姿态自己平移（见 :data:`CLOUD_DRIFT`）：
#: 把 508 帧逐一渲染出来跟原版截图比，这一帧的白色掩码与原版云块重合最多
#: （IoU 0.60；剩下的差异主要来自原版里被树干/房子挡掉的那半边）。
#:
#: 为什么不直接播这一段：它的每帧步长 7.4~13.1px，是原版的 ~40 倍，压速压不下来；
#: 压到勉强对得上的倍率时，那点档位差会被拉长成几秒一次的忽快忽慢，而且都是
#: 整像素跳——这就是「抽搐」的两个来源。自走 + 亚像素才能两点都避免。
CLOUD_FRAMES = (198, 705)

#: 云单独成层用的姿态帧（见 ``CLOUD_FRAMES``）。
CLOUD_STILL_FRAME = 523

#: 待机时云的漂移（px/秒），照原版录像实测填。
#:
#: 竖直那 +0.6px/s **不用**：一分钟才 36px，肉眼分不出，但挂久了云会一路沉到
#: 山后、树后不再回来（菜单是会一直开着的）。横向按**屏宽**为周期循环：云滑出
#: 左边那一刻，它的右半边正好从右边进来，像卷轴一样无缝。
CLOUD_DRIFT = (-5.5, 0.0)

#: 云的亚像素档数：把云按 1/P 像素预渲染成 P 个版本，绘制时按位置的小数部分挑。
#:
#: 5.5px/s 在 60fps 下是 0.09px/帧，直接 blit 只能取整，就成了「每 11 帧整跳
#: 1px」的爬行——插值算得再连续，画不出来也没用。8 档等于 0.125px 一档，
#: 大约每 1.4 帧动一下，肉眼就是连续的。
CLOUD_PHASES = 8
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

#: 待机时**并行**循环的动画。原版主菜单待机在动的只有草叶和云：草叶走 clip
#: （:data:`GRASS_FRAMES`），云自己按 :data:`CLOUD_DRIFT` 平移、不走 clip。
IDLE_CLIPS: dict[str, tuple[int, int]] = {
    "grass": GRASS_FRAMES,
}

#: 各组的播放倍率（乘在 reanim 声明的 20fps 之上）。
#:
#: 草：拿原版录像测——0 秒和 2 秒那两帧，整片叶缘的位移合起来只折合 **1px**，
#: 到 5 秒也才 1px 上下（几乎是同幅度的小幅慢摆，不是一路漂走）。
#: 这段 clip 25 帧走 1.7~7.2px，原速是 5.2px/s，播出来 2 秒就挪 2.3px 且
#: 2 秒一个来回——录像里看着就是「抽」。压到 0.05（周期 ≈25s）才落回
#: 「几乎看不出在动、但确实在慢慢呼吸」的原版手感。
#: 云本来也有一档 0.2，但云整段不播了（见 ``CLOUD_FRAMES``）。
IDLE_SPEEDS: dict[str, float] = {
    "grass": 0.05,
}

#: 草叶亚像素档数（见 :func:`_phase_tiles`）。
#:
#: 25 帧里整片草只挪 1.7~7.2px，`sx/sy` 只抖 0.3%、`kx` 恒 0：位移全在 ``x`` 上。
#: 但 ``round`` 一落整像素，0.02~0.26px/帧 的位移就被抹成「隔十几帧跳 1px」，
#: 时快时慢、还只跳到几片叶子上——录像里整片草叶边缘一起轻轻起伏，
#: 我们却只有三片在抽。16 档就是 1/16px 精度，够把这条曲线抹平。
GRASS_PHASES = 16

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

#: 云（``Cloud1/2/4/5/6/7``）。**不播 clip、单独成层**：只取一帧姿态，位置按
#: :data:`CLOUD_DRIFT` 自己走（见 :meth:`MenuScene._compose_clouds`）。
#: 所以底图里必须留白，否则静止那份和漂着那份会叠成两层云。
_CLOUD_TRACKS = frozenset(
    {"Cloud1", "Cloud2", "Cloud4", "Cloud5", "Cloud6", "Cloud7"}
)


@dataclass(frozen=True, slots=True)
class _Cloud:
    """一层能自己平移的云：P 个亚像素版本 + 基准位置。

    必须单独成层——底图是合成好缓存起来的一次 blit，混进去就再也动不了。
    """

    tiles: tuple[pygame.Surface, ...]
    x: float
    y: float
    width: int


@dataclass(frozen=True, slots=True)
class _Grass:
    """一条草叶轨道的亚像素版本（见 :data:`GRASS_PHASES`）。

    待机这段里草的 `sx/sy` 只抖 0.3%、`kx` 恒 0，位移全在 x 上，所以每帧只要
    按 ``x`` 的小数部分挑一档瓦片——比现算 ``transform_image`` 便宜，也不会
    被 ``round`` 抹成整像素台阶。
    """

    track: str
    image: str
    tiles: tuple[pygame.Surface, ...]
    width: int
    height: int
    sx: float
    sy: float
    kx: float


def _phase_tiles(
    surface: pygame.Surface, phases: int = CLOUD_PHASES
) -> tuple[pygame.Surface, ...]:
    """把一张图预渲染成 ``phases`` 个「右移 k/phases 像素」的版本。

    做法是放大 P 倍 → 在左边垫 k 个像素 → 缩回原尺寸，内容就右移了 k/P 像素。
    比每帧 ``smoothscale`` 一整层便宜得多（启动算一次），各档模糊也一致。
    垫进来的 k 像素会把右缘挤掉 k/P：那是草叶/云的透明边，看不出来。
    """
    width, height = surface.get_size()
    p = phases
    big = pygame.transform.smoothscale(surface, (width * p, height * p))
    tiles = []
    for k in range(p):
        canvas = pygame.Surface(big.get_size(), pygame.SRCALPHA)
        canvas.blit(big, (k, 0))
        tiles.append(pygame.transform.smoothscale(canvas, (width, height)))
    return tuple(tiles)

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
        self._clouds: tuple[_Cloud, ...] = ()
        #: 草叶轨道 → 亚像素瓦片（见 :data:`GRASS_PHASES`）。待机时自己画。
        self._grass: dict[str, _Grass] = {}
        #: 云层已经漂了多远（px，往左为负）。只吃 dt，见 :data:`CLOUD_DRIFT`。
        self._cloud_scroll = 0.0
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
            # 草叶要逐帧动，整像素落点会把 0.1px/帧 抹成台阶（见 GRASS_PHASES）
            self._grass = self._compose_grass()
            # 云不播 clip，但也不是死的：单独拎成一层自己平移（见 CLOUD_DRIFT）
            self._clouds = self._compose_clouds()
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

    def _compose_grass(self) -> dict[str, _Grass]:
        """给待机草叶每条轨道烘一套亚像素瓦片（见 :data:`GRASS_PHASES`）。

        取 :data:`GRASS_FRAMES` 起始帧的姿态当基准：这段里 ``sx/sy`` 只抖 0.3%、
        ``kx`` 恒 0、``image`` 不换图，位移全在 ``x`` 上——正好能整套预烘。
        变换抖出容差就不认了（:meth:`_draw_grass` 会退回整像素那条路）。
        """
        assert self._anim is not None
        grass: dict[str, _Grass] = {}
        for item in self._anim.pose(GRASS_FRAMES[0]):
            if item.track not in self._idle_tracks or item.track in _FLOWER_TRACKS:
                continue
            image = self._image(item.image)
            if image is None:
                continue
            transformed, _dx, _dy = transform_image(image, item.sx, item.sy, item.kx, item.alpha)
            width, height = transformed.get_size()
            grass[item.track] = _Grass(
                track=item.track,
                image=item.image,
                tiles=_phase_tiles(transformed, GRASS_PHASES),
                width=width,
                height=height,
                sx=item.sx,
                sy=item.sy,
                kx=item.kx,
            )
        return grass

    def _compose_clouds(self) -> tuple[_Cloud, ...]:
        """把云从 reanim 里拎出来，烘成能自己平移的一层（见 :data:`CLOUD_DRIFT`）。

        只取 :data:`CLOUD_STILL_FRAME` 那一帧的姿态：这段 clip 是「一朵云从右上
        飞进来、沉到山后」的过场，速度 212px/s，比原版待机快约 40 倍；原版
        那朵云是**匀速**慢慢往左 5.5px/s。所以位置不再问 reanim，自己走。
        """
        assert self._anim is not None
        clouds: list[_Cloud] = []
        for item in self._anim.pose(CLOUD_STILL_FRAME):
            if item.track not in _CLOUD_TRACKS:
                continue
            image = self._image(item.image)
            if image is None:
                continue
            transformed, dx, dy = transform_image(image, item.sx, item.sy, item.kx, item.alpha)
            width, height = transformed.get_size()
            clouds.append(
                _Cloud(
                    tiles=_phase_tiles(transformed),
                    x=item.x + dx - width / 2,
                    y=item.y + dy - height / 2,
                    width=width,
                )
            )
        return tuple(clouds)

    def _grass_placement(self, grass: _Grass, item: PoseItem) -> tuple[int, int, int]:
        """草叶这一帧的落点与相位档：``(left, top, phase)``。

        交给 ``left + phase/phases`` 才是真正的亚像素位置——单独看 ``left``
        会以为它一直没动（就是整像素量化吃掉的那部分）。
        """
        x = item.x - grass.width / 2
        left = math.floor(x)
        phase = min(GRASS_PHASES - 1, max(0, int((x - left) * GRASS_PHASES)))
        return left, round(item.y - grass.height / 2), phase

    def _draw_grass(self, surface: pygame.Surface, items: Sequence[PoseItem]) -> None:
        """按 ``x`` 的小数部分挑相位瓦片画草叶（见 :data:`GRASS_PHASES`）。

        预烘过的那几条走亚像素；对不上的（开场变换变了、或换了图）原样交回
        :func:`draw_pose`，保证顺序不乱、也不丢图层。
        """
        leftovers: list[PoseItem] = []
        for item in items:
            grass = self._grass.get(item.track)
            if (
                grass is None
                or item.image != grass.image
                # 这段 sx/sy 本身抖 0.3%（≈0.15px 图差，看不出来），容差要盖住它，
                # 否则一大半帧会掉回整像素、亚像素等于白做
                or abs(item.sx - grass.sx) > 0.004
                or abs(item.sy - grass.sy) > 0.004
                or abs(item.kx - grass.kx) > 0.01
            ):
                leftovers.append(item)
                continue
            left, top, phase = self._grass_placement(grass, item)
            surface.blit(grass.tiles[phase], (left, top))
        if leftovers:
            draw_pose(surface, leftovers, (0, 0), self._image)

    def _draw_clouds(self, surface: pygame.Surface) -> None:
        """按 ``_cloud_scroll`` 画云层：横向循环 + 亚像素（见 :data:`CLOUD_PHASES`）。

        周期取**屏宽**：云滑到左边出画的那一刻，它的右半边正好从右边进来——
        跟卷轴一样无缝，不会出现「一朵走完、下一朵还没到」的空场。画两遍
        就够覆盖全屏。
        """
        screen_width = float(surface.get_width())
        for cloud in self._clouds:
            period = screen_width
            base = (cloud.x + self._cloud_scroll) % period
            for x in (base - period, base):
                if x + cloud.width < 0 or x > screen_width:
                    continue
                left = math.floor(x)
                # 瓦片 k 的内容已经右移了 k/P，落点取整数、零头交给瓦片
                phase = int((x - left) * CLOUD_PHASES)
                surface.blit(cloud.tiles[phase], (left, round(cloud.y)))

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
        """开场结束（或玩家点了跳过）：换成静态底图 + 待机草叶一起播。"""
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
        """把落位那一帧拆成「天空」和「其余」两层静态底图。

        天空单独一张只是图省事：它是一张 100×75 的小图放大 8 倍，独立 blit
        比混在透明层里省。树、房子、墓碑、木牌都在第二层里，按 reanim
        轨道顺序原样叠好，一次 blit 画完。

        两层里都剔掉「有人自己画」的轨道：

        - 石板：交给 :class:`ImageButton`（要悬停换图、还要压暗一半）；
        - 草叶：待机 clip 每帧会重画它们。不剔就会和底图里烘死的那份叠成
          双层——摆幅只有几像素，边缘会糊出重影；
        - 花：它们要**压在石板上面**（原版轨道顺序是 石板 → 草 → 花），
          所以得等石板画完再画，见 :meth:`draw`；
        - 云：待机时要自己平移（见 :data:`CLOUD_DRIFT`），烘死就动不了，
          所以也不在这里，由 :meth:`_draw_clouds` 画在天空和这张底图之间。

        木牌（woodsign1-3）**留在这张底图里**：它不参与待机（见 :data:`SIGN_FRAMES`），
        自己不画就没人画；位置在墓碑左边、不和石板重叠，烘死不会压到谁。
        """
        assert self._anim is not None
        size = self.game.screen.get_size() if self.game.screen else (800, 600)
        sky = pygame.Surface(size)
        sky.fill(_COLOR_FALLBACK_BG)
        near = pygame.Surface(size, pygame.SRCALPHA)
        skip = _SLAB_TRACKS | self._idle_tracks | _FLOWER_TRACKS | _CLOUD_TRACKS
        items = [
            item
            for item in self._anim.pose(SETTLED_FRAME)
            if item.track not in skip
        ]
        order = {name: index for index, name in enumerate(self._anim.track_names)}
        for item in sorted(items, key=lambda it: order[it.track]):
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

        # 云层自己匀速漂（不走 clip）。开场时云还在 198 帧之后、画面上没有，
        # 先漂着也无所谓——它跟别的层不联动。
        self._cloud_scroll += CLOUD_DRIFT[0] * dt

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
        - 待机：天空与近景（含云）两张静态图 + clip 里的草 + 烘好的花图。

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
            # 云夹在天空和树之间：单画一层（它自己平移，见 _draw_clouds），
            # 画在底图之前——底图里树、房子、墓碑会盖住它
            self._draw_clouds(surface)
            if self._backdrop is not None:
                surface.blit(self._backdrop, (0, 0))

        # ② 石板：四块可点的按钮（开场跟着版面上移）
        for button in self._buttons:
            button.draw(surface, offset=shift)

        # ③ 草 → 花：**永远**压在石板上面。花开场取自 reanim（跟着版面走），
        #    待机用烘好的那张——但都在石板之后，顺序不随阶段变。
        #    草叶走亚像素（见 :data:`GRASS_PHASES`），其余轨道照旧整像素直出。
        front = [item for item in layers if item.track in self._front_tracks]
        self._draw_grass(surface, [item for item in front if item.track in self._grass])
        draw_pose(
            surface,
            (item for item in front if item.track not in self._grass),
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
