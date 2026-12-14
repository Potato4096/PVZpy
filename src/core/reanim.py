"""`*.reanim` 动画解析器。

reanim 是 PopCap 的 SexyAppFramework 里 Reanimator 用的关键帧格式，
Plants vs. Zombies 的全部角色动画都是它。文件不是合法 XML（有多个根节点、
标签不闭合），但整体是扁平的标签流，包一层 ``<root>`` 后 ElementTree 就能解析。

格式要点（已用真实资源验证）：

- ``<fps>``            动画帧率，PvZ1 多为 12
- ``<track>``          一条轨道 = 一个可独立运动的图层
- ``<name>``           轨道名，``anim_`` 前缀的是动作轨道
- ``<t>``              一帧，只写「与上一帧不同」的字段，缺省字段沿用上一帧
- ``<x> <y>``          图片**左上角**的落点，y 轴向下
- ``<sx> <sy>``        宽高缩放倍率，以左上角为中心
- ``<kx> <ky>``        旋转，**单位是度**，顺时针为正，绕左上角
- ``<a>``              alpha，0~1，与图片自身 alpha 相乘
- ``<f>``              图片索引，``-1`` 表示本帧不画
- ``<i>``              图片 ID（``IMAGE_REANIM_PEA...``），空或 ``_`` 表示沿用上一帧

绘制顺序就是 ``tracks`` 的顺序：**下标 0 在最底层**。这一点用向日葵验证过——
花瓣轨道在头部之前定义，按顺序绘制时花瓣自然被花脸挡住。

坐标系是「角色局部坐标」，原点由调用方决定（PvZ 里是角色脚底附近）。

多段动作
--------
一个 reanim 的时间轴上串着若干动作段（``anim_idle`` / ``anim_head_idle`` /
``anim_shooting`` / ``anim_full_idle`` ……），它们**不是**互斥的完整姿态。
以豌豆射手为例：

- ``anim_idle``      帧 4-28  只有身体（叶、茎）可见
- ``anim_head_idle`` 帧 29-53 只有头部可见
- ``anim_shooting``  帧 54-78 只有头部可见
- ``anim_full_idle`` 帧 79-103 全身可见

所以「取一帧直接画」只会得到半个角色；正确做法是用 :meth:`Reanim.actions`
拿到各段，分别推进后**叠加**绘制。这套分层是 PopCap 用一套骨骼省内存的做法。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Sequence
import xml.etree.ElementTree as ET

import pygame

#: 解析失败
class ReanimError(Exception):
    """reanim 文件无法读取或结构非法。"""


#: 帧字段的默认值：缺省字段沿用上一帧，所以初值就是「什么都没写」时的样子
_DEFAULTS = {
    "x": 0.0,
    "y": 0.0,
    "sx": 1.0,
    "sy": 1.0,
    "kx": 0.0,
    "ky": 0.0,
    "a": 1.0,
}


@dataclass(frozen=True, slots=True)
class ReanimFrame:
    """某一轨道在某一帧的完整状态（缺省字段已经补齐）。"""

    x: float = 0.0
    y: float = 0.0
    sx: float = 1.0
    sy: float = 1.0
    #: 旋转角，度，顺时针为正
    kx: float = 0.0
    ky: float = 0.0
    alpha: float = 1.0
    #: 图片 ID；``None`` 表示这一帧没有图（纯定位轨道或文字轨道）
    image: str | None = None
    #: 是否可见（``<f>-1</f>`` 为不可见）
    visible: bool = False
    #: 文字轨道的内容与字体（Credits 等动画用，正常角色动画为空）
    text: str | None = None
    font: str | None = None


@dataclass(frozen=True, slots=True)
class PoseItem:
    """一帧中「要画什么、画在哪」——渲染层只需要这些。"""

    track: str
    image: str
    x: float
    y: float
    sx: float
    sy: float
    kx: float
    alpha: float


@dataclass(frozen=True, slots=True)
class ReanimAction:
    """动作段：某个 ``anim_*`` 轨道在 ``[start, end]`` 帧区间内可见。

    PvZ 把多个动作串在同一条时间轴上，一个 reanim 里含 idle / head_idle /
    shooting 等若干段。**这些段不是互斥的完整姿态**——豌豆射手的
    ``anim_idle``（4-28）只管身体，``anim_head_idle``（29-53）只管头，
    真正播完整角色要把两段叠加起来。
    """

    name: str
    start: int
    end: int

    @property
    def length(self) -> int:
        return self.end - self.start + 1

    def contains(self, index: int) -> bool:
        return self.start <= index <= self.end

    def __repr__(self) -> str:
        return f"<ReanimAction {self.name} [{self.start}, {self.end}] {self.length}f>"


@dataclass(frozen=True, slots=True)
class ReanimTrack:
    """一条轨道：一串关键帧 + 它引用过的图片。"""

    name: str
    frames: tuple[ReanimFrame, ...]
    images: tuple[str, ...] = ()

    def __len__(self) -> int:
        return len(self.frames)

    def frame_at(self, index: int) -> ReanimFrame | None:
        """取第 index 帧；越界时夹到首/尾帧（reanim 播放到末尾就是停在最后一帧）。"""
        if not self.frames:
            return None
        if index < 0:
            index = 0
        elif index >= len(self.frames):
            index = len(self.frames) - 1
        return self.frames[index]

    def visible_ranges(self) -> list[tuple[int, int]]:
        """本轨道可见的连续帧区间，闭区间。"""
        ranges: list[tuple[int, int]] = []
        start: int | None = None
        for index, frame in enumerate(self.frames):
            if frame.visible:
                if start is None:
                    start = index
            elif start is not None:
                ranges.append((start, index - 1))
                start = None
        if start is not None:
            ranges.append((start, len(self.frames) - 1))
        return ranges

    @property
    def is_action(self) -> bool:
        """``anim_`` 开头的是动作轨道（控制播放哪一段），不是可见图层。"""
        return self.name.startswith("anim_")


class Reanim:
    """一个完整的 reanim 动画。"""

    __slots__ = ("_by_name", "_actions", "fps", "name", "tracks")

    def __init__(self, fps: float, tracks: Sequence[ReanimTrack], name: str = "") -> None:
        self.fps: float = fps if fps > 0 else 12.0
        self.name: str = name
        self.tracks: tuple[ReanimTrack, ...] = tuple(tracks)
        self._by_name: dict[str, ReanimTrack] = {t.name: t for t in self.tracks}
        self._actions: tuple[ReanimAction, ...] | None = None

    # ---------------------------------------------------------------- 元信息
    @property
    def frame_count(self) -> int:
        """最长轨道的帧数，也就是动画总帧数。"""
        return max((len(t) for t in self.tracks), default=0)

    @property
    def duration(self) -> float:
        """一遍播放的时长（秒）。"""
        return self.frame_count / self.fps

    @property
    def track_names(self) -> tuple[str, ...]:
        return tuple(t.name for t in self.tracks)

    def track(self, name: str) -> ReanimTrack | None:
        return self._by_name.get(name)

    def require_track(self, name: str) -> ReanimTrack:
        track = self._by_name.get(name)
        if track is None:
            raise KeyError(f"reanim '{self.name}' has no track '{name}'")
        return track

    # -------------------------------------------------------------- 动作段
    def actions(self) -> tuple[ReanimAction, ...]:
        """列出所有动作段（``anim_*`` 轨道的可见区间），按轨道顺序返回。"""
        if self._actions is None:
            collected: list[ReanimAction] = []
            for track in self.tracks:
                if not track.is_action:
                    continue
                for start, end in track.visible_ranges():
                    collected.append(ReanimAction(track.name, start, end))
            self._actions = tuple(collected)
        return self._actions

    def action(self, name: str) -> ReanimAction | None:
        """按名字取第一个同名的动作段，没有就返回 ``None``。"""
        for candidate in self.actions():
            if candidate.name == name:
                return candidate
        return None

    def require_action(self, name: str) -> ReanimAction:
        found = self.action(name)
        if found is None:
            raise KeyError(f"reanim '{self.name}' has no action '{name}'")
        return found

    # ------------------------------------------------------------------ 取帧
    def pose(self, index: int) -> tuple[PoseItem, ...]:
        """取第 index 帧要绘制的图层，按**从底到顶**排序。

        严格取关键帧、不做补间；要两帧之间的过渡帧用 :meth:`tween`。
        """
        items: list[PoseItem] = []
        for track in self.tracks:
            frame = track.frame_at(index)
            if frame is None or not frame.visible or frame.image is None:
                continue
            items.append(
                PoseItem(
                    track=track.name,
                    image=frame.image,
                    x=frame.x,
                    y=frame.y,
                    sx=frame.sx,
                    sy=frame.sy,
                    kx=frame.kx,
                    alpha=frame.alpha,
                )
            )
        return tuple(items)

    def sample(
        self,
        position: float,
        *,
        loop: bool = True,
        interpolate: bool = True,
    ) -> tuple[PoseItem, ...]:
        """按「帧位置」取图，``position`` 可以是小数，例如 12.5。

        ``interpolate=True`` 时在相邻两帧之间取过渡帧（见 :meth:`tween`）。
        """
        count = self.frame_count
        if count == 0:
            return ()

        if loop:
            pos = position % count
        else:
            pos = min(max(position, 0.0), count - 1.0)

        i0 = int(pos)
        frac = pos - i0
        i1 = (i0 + 1) % count if loop else min(i0 + 1, count - 1)

        if not interpolate:
            return self.pose(i0)
        return self.tween(i0, i1, frac)

    def tween(self, i0: int, i1: int, frac: float) -> tuple[PoseItem, ...]:
        """取 ``i0`` 与 ``i1`` 之间的过渡帧，``0 ≤ frac ≤ 1``。

        PvZ 的 reanim 多为 12 fps，直接按帧切在 60/144Hz 屏上很涩。这里对
        **位移 / 缩放 / 旋转 / alpha** 做线性插值，图片本身**不混合**：
        两帧换图时取更近的那张（0.5 之前用 i0，之后用 i1）。交叉淡化虽然
        也能「补帧」，但快速动作会留重影，反而比原来的硬切更糊。

        两帧旋转角的差值按**最短弧**算：350° → 10° 是往前 20°，不是倒回 340°。
        某条轨道在下一帧不可见时保持本帧——出现与消失都是硬切，不做淡入淡出。
        """
        if frac <= 1e-6:
            return self.pose(i0)
        frac = min(max(frac, 0.0), 1.0)

        items: list[PoseItem] = []
        for track in self.tracks:
            f0 = track.frame_at(i0)
            f1 = track.frame_at(i1)

            if f0 is None or not f0.visible or f0.image is None:
                # 前半帧还没出现：过了 0.5 就按下一帧补上，否则会晚半帧才冒头
                if (
                    f1 is not None
                    and i1 != i0
                    and f1.visible
                    and f1.image is not None
                    and frac >= 0.5
                ):
                    items.append(_item(track.name, f1))
                continue

            if f1 is None or i1 == i0 or not f1.visible or f1.image is None:
                items.append(_item(track.name, f0))
                continue

            # 换图不混画面：取更近的那张，位置照样插值，所以运动是连续的
            image = f0.image if frac < 0.5 or f1.image == f0.image else f1.image
            items.append(
                PoseItem(
                    track=track.name,
                    image=image,
                    x=_lerp(f0.x, f1.x, frac),
                    y=_lerp(f0.y, f1.y, frac),
                    sx=_lerp(f0.sx, f1.sx, frac),
                    sy=_lerp(f0.sy, f1.sy, frac),
                    kx=f0.kx + _angle_delta(f0.kx, f1.kx) * frac,
                    alpha=_lerp(f0.alpha, f1.alpha, frac),
                )
            )
        return tuple(items)

    def __len__(self) -> int:
        return len(self.tracks)

    def __repr__(self) -> str:
        return (
            f"<Reanim {self.name!r} {self.fps:g}fps "
            f"tracks={len(self.tracks)} frames={self.frame_count}>"
        )


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _angle_delta(a: float, b: float) -> float:
    """``a`` 到 ``b`` 的最短旋转差，落在 (-180, 180]。"""
    return (b - a + 180.0) % 360.0 - 180.0


def _item(track: str, frame: ReanimFrame) -> PoseItem:
    """把一帧原样转成绘制项（不插值）。"""
    return PoseItem(
        track=track,
        image=frame.image or "",
        x=frame.x,
        y=frame.y,
        sx=frame.sx,
        sy=frame.sy,
        kx=frame.kx,
        alpha=frame.alpha,
    )


def _number(text: str | None) -> float | None:
    """解析数字；空串/空白/非法值都返回 None，表示「这一帧没写」。"""
    if text is None:
        return None
    text = text.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_reanim(text: str, *, name: str = "") -> Reanim:
    """把 reanim 文本解析成 :class:`Reanim`。"""
    if not text.strip():
        raise ReanimError(f"empty reanim{' ' + name if name else ''}")

    try:
        root = ET.fromstring("<root>" + text + "</root>")
    except ET.ParseError as exc:
        raise ReanimError(f"malformed reanim {name!r}: {exc}") from exc

    fps = _number(root.findtext("fps")) or 12.0
    tracks: list[ReanimTrack] = []

    for order, element in enumerate(root.findall("track")):
        track_name = (element.findtext("name") or f"track_{order}").strip() or f"track_{order}"

        images: list[str] = []
        frames: list[ReanimFrame] = []

        # 当前状态：reanim 的帧只写变化量，所以逐帧接力
        state = dict(_DEFAULTS)
        image: str | None = None
        visible = False
        label: str | None = None
        font: str | None = None

        for t in element.findall("t"):
            for field in ("x", "y", "sx", "sy", "kx", "ky"):
                value = _number(t.findtext(field))
                if value is not None:
                    state[field] = value

            alpha = _number(t.findtext("a"))
            if alpha is not None:
                state["a"] = alpha

            raw_f = t.findtext("f")
            f_index = _number(raw_f)
            if f_index is not None:
                if f_index < 0:
                    visible = False
                else:
                    visible = True
                    index = int(f_index)
                    if 0 <= index < len(images):
                        image = images[index]

            raw_i = (t.findtext("i") or "").strip()
            if raw_i and raw_i != "_":
                if raw_i not in images:
                    images.append(raw_i)
                image = raw_i
                # 只给了图没给 f 时按可见处理（少数手工编辑的 reanim 会这样）
                if f_index is None:
                    visible = True

            raw_text = t.findtext("text")
            if raw_text is not None and raw_text.strip():
                label = raw_text
            raw_font = t.findtext("font")
            if raw_font is not None and raw_font.strip():
                font = raw_font

            frames.append(
                ReanimFrame(
                    x=state["x"],
                    y=state["y"],
                    sx=state["sx"],
                    sy=state["sy"],
                    kx=state["kx"],
                    ky=state["ky"],
                    alpha=state["a"],
                    image=image,
                    # 可见性只跟 <f> 有关：动作轨道没有图，但它的可见区间定义了动作段
                    visible=visible,
                    text=label,
                    font=font,
                )
            )

        tracks.append(
            ReanimTrack(name=track_name, frames=tuple(frames), images=tuple(images))
        )

    if not tracks:
        raise ReanimError(f"reanim {name!r} contains no <track>")

    return Reanim(fps=fps, tracks=tracks, name=name or "reanim")


def load_reanim(path: Path | str) -> Reanim:
    """从文件读并解析。文件名（不含扩展名）作为动画名。"""
    path = Path(path)
    try:
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError as exc:
        raise ReanimError(f"cannot read {path}: {exc}") from exc
    return parse_reanim(raw, name=path.stem)


# ====================================================================== 绘制
#: 取图回调：给图片 ID，返回 Surface（或 None 表示缺失）
ImageGetter = Callable[[str], "pygame.Surface | None"]

#: 变换结果缓存上限。同一帧里重复的 (图, 尺寸, 角度) 只变换一次。
_TRANSFORM_CACHE: dict[tuple[int, int, int, float], tuple[pygame.Surface, float, float]] = {}
_TRANSFORM_CACHE_LIMIT = 512


def transform_image(
    image: pygame.Surface, sx: float, sy: float, kx: float, alpha: float
) -> tuple[pygame.Surface, float, float]:
    """按 reanim 语义变换一张图，返回 (结果, dx, dy)。

    ``(dx, dy)`` 是「旋转后的图中心」相对「原图左上角」的偏移。

    reanim 的变换是 **以图片左上角为原点** 的：先缩放，再绕左上角旋转。
    ``pygame.transform.rotate`` 只会绕中心转，所以这里算出中心的新位置，
    再把旋转后的图摆回去，等价于绕左上角旋转。
    """
    key = (id(image), round(sx, 3), round(sy, 3), round(kx, 1))
    cached = _TRANSFORM_CACHE.get(key)
    if cached is not None:
        surf, dx, dy = cached
        if abs(alpha - 1.0) > 1e-3:
            surf = surf.copy()
            surf.set_alpha(int(255 * max(0.0, min(alpha, 1.0))))
        return surf, dx, dy

    w, h = image.get_size()
    sw = max(1, round(w * sx))
    sh = max(1, round(h * sy))

    surf = image if (sw, sh) == (w, h) else pygame.transform.smoothscale(image, (sw, sh))
    if abs(kx) > 0.01:
        surf = pygame.transform.rotate(surf, -kx)  # pygame 正角度是逆时针

    theta = math.radians(kx)
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    dx = (sw / 2) * cos_t - (sh / 2) * sin_t
    dy = (sw / 2) * sin_t + (sh / 2) * cos_t

    if len(_TRANSFORM_CACHE) >= _TRANSFORM_CACHE_LIMIT:
        _TRANSFORM_CACHE.clear()
    _TRANSFORM_CACHE[key] = (surf, dx, dy)

    if abs(alpha - 1.0) > 1e-3:
        surf = surf.copy()
        surf.set_alpha(int(255 * max(0.0, min(alpha, 1.0))))
    return surf, dx, dy


def draw_pose(
    target: pygame.Surface,
    items: Iterable[PoseItem],
    origin: tuple[float, float],
    get_image: ImageGetter,
) -> int:
    """把一帧图层画到 ``target`` 上，``origin`` 是动画局部坐标 (0,0) 的屏幕位置。

    返回实际画出的图层数；缺图的图层会被跳过，不计入。偶尔有几张原版素材
    缺失（如 ``IMAGE_REANIM_SPOTLIGHT``），跳过不影响其余图层。
    """
    ox, oy = origin
    drawn = 0
    for item in items:
        image = get_image(item.image)
        if image is None:
            continue
        surf, dx, dy = transform_image(image, item.sx, item.sy, item.kx, item.alpha)
        w, h = surf.get_size()
        target.blit(surf, (ox + item.x + dx - w / 2, oy + item.y + dy - h / 2))
        drawn += 1
    return drawn
