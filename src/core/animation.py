"""reanim 播放器：把静态动画数据放起来。

一个 reanim 文件里塞着**多个动作**，它们共用一条时间轴，但**不是互斥的完整姿态**：

```
PeaShooter
  1-3      anim_blink                       眨眼
  4-28     anim_idle + anim_stem            身体
  29-53    anim_head_idle + anim_face       头
  54-78    anim_shooting + anim_face        头（射击）
  79-103   anim_full_idle + anim_stem       身体（另一套 idle）
```

所以「播完整角色」= 同时推进 **身体窗口** 与 **头窗口** 两段，各自有独立帧游标；
射击时只换头那段，身体不动。这正是原版 Reanimator 的行为。

最终 API 就围绕「窗口（Window）」展开：

```python
player = ReanimPlayer(anim, clips={"idle": [(4, 28), (29, 53)]}, get_image=assets.image)
player.play("idle")
player.play("shoot", loop=False, on_end=lambda p: p.play("idle"))
```

一个 clip = 一组窗口，每个窗口内所有可见的部件轨道一起画；多个 clip 叠加时
后来者覆盖同名轨道（射击的头盖住 idle 的头），不会整层打架。

``timeline_windows(anim)`` 可以直接列出所有窗口，省得手数帧号。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, Mapping

import pygame

from src.core.reanim import PoseItem, Reanim, draw_pose

__all__ = ["ReanimPlayer", "Window", "timeline_windows"]

#: 取图回调：给图片 ID，返回 Surface（None 表示缺失）
ImageGetter = Callable[[str], pygame.Surface | None]
OnEnd = Callable[["ReanimPlayer"], None]

#: 每个 clip 的默认循环开关，play() 时按名字查
DEFAULT_LOOP = True


@dataclass(frozen=True, slots=True)
class Window:
    """时间轴上一段连续区间，闭区间。"""

    start: int
    end: int

    @property
    def length(self) -> int:
        return self.end - self.start + 1

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise ValueError(f"window end ({self.end}) < start ({self.start})")

    def __repr__(self) -> str:
        return f"[{self.start}, {self.end}]"


def timeline_windows(anim: Reanim) -> list[Window]:
    """按所有 ``anim_*`` 轨道的区间端点切分时间轴，返回相邻窗口。

    PeaShooter 会得到 ``[1,3] [4,28] [29,53] [54,78] [79,103]``。
    没有动作轨道时返回空列表。
    """
    points: set[int] = set()
    for track in anim.tracks:
        if not track.is_action:
            continue
        for start, end in track.visible_ranges():
            points.add(start)
            points.add(end + 1)
    if not points:
        return []
    ordered = sorted(points)
    return [Window(a, b - 1) for a, b in zip(ordered, ordered[1:])]


@dataclass(slots=True)
class _Layer:
    """一个正在播放的 clip。``position`` 是 clip 内的局部帧（可以是小数）。

    ``speed`` 是**这一层自己的**倍率：同一份 reanim 里各段的「节奏」不一样
    （主菜单的云几乎不动、草叶轻轻抖、木牌慢慢晃），一个全局速度盖不住。
    """

    name: str
    windows: tuple[Window, ...]
    loop: bool = True
    hold: bool = False
    on_end: OnEnd | None = None
    position: float = 0.0
    #: 上一个逻辑步的位置。绘制时在 ``previous`` 与 ``position`` 之间按渲染帧插值
    previous: float = 0.0
    #: 这一 tick 是否刚好跨过循环接缝（跨接缝不插值，见 _render_position）
    wrapped: bool = False
    finished: bool = False
    speed: float = 1.0

    @property
    def length(self) -> int:
        return min((w.length for w in self.windows), default=0)

    @property
    def frame(self) -> int:
        return min(int(self.position), max(self.length - 1, 0))


class ReanimPlayer:
    """按 clip 播放 reanim。多个 clip 可同时激活并叠加。"""

    __slots__ = ("_anim", "_clips", "_get_image", "_layers", "_pose_cache", "fps", "speed")

    def __init__(
        self,
        anim: Reanim,
        clips: Mapping[str, Iterable[Window | tuple[int, int]]] | None = None,
        *,
        get_image: ImageGetter | None = None,
        fps: float | None = None,
    ) -> None:
        self._anim = anim
        self._get_image = get_image
        self._clips: dict[str, tuple[Window, ...]] = {}
        self._layers: list[_Layer] = []
        #: 同一 (reanim, 帧号) 的 pose 只算一次；重播时清空
        self._pose_cache: dict[int, tuple[PoseItem, ...]] = {}
        self.fps = float(fps if fps is not None else anim.fps)
        self.speed = 1.0

        if clips:
            for name, windows in clips.items():
                self.define(name, windows)

    # ---------------------------------------------------------------- 配置
    def define(self, name: str, windows: Iterable[Window | tuple[int, int]]) -> None:
        """注册（或覆盖）一个 clip。窗口越界会被夹到动画范围内。"""
        limit = self._anim.frame_count
        parsed: list[Window] = []
        for item in windows:
            window = item if isinstance(item, Window) else Window(int(item[0]), int(item[1]))
            start = max(0, window.start)
            end = min(window.end, limit - 1) if limit else window.end
            if end < start:
                continue
            parsed.append(Window(start, end))
        if not parsed:
            raise ValueError(f"clip {name!r} has no valid window (animation has {limit} frames)")
        self._clips[name] = tuple(parsed)

    def has(self, name: str) -> bool:
        return name in self._clips

    @property
    def clip_names(self) -> tuple[str, ...]:
        return tuple(self._clips)

    @property
    def anim(self) -> Reanim:
        return self._anim

    # ---------------------------------------------------------------- 播放
    def play(
        self,
        name: str,
        *,
        loop: bool | None = None,
        on_end: OnEnd | None = None,
        restart: bool = False,
        hold: bool = False,
        speed: float = 1.0,
    ) -> bool:
        """开始播一个 clip。已在播且 ``restart=False`` 时什么都不做。

        ``loop`` 省略时用 clip 的默认值（循环）。``hold=True`` 表示播完停在末帧
        而不是自动移除——死亡动画这类「停在最后一帧」的场合用它。
        ``speed`` 是这一层自己的倍率（乘在 player 级的 :attr:`speed` 之上）：
        主菜单的云要压到 0.2 才像原版那样「几乎不动」。
        """
        windows = self._clips.get(name)
        if windows is None:
            return False

        for layer in self._layers:
            if layer.name == name:
                if not restart:
                    return True
                layer.position = 0.0
                # 重播要从头开始，上一帧也归零，否则这一 tick 会从旧位置倒插回来
                layer.previous = 0.0
                layer.wrapped = False
                layer.finished = False
                layer.loop = DEFAULT_LOOP if loop is None else loop
                layer.on_end = on_end
                layer.hold = hold
                layer.speed = speed
                return True

        self._layers.append(
            _Layer(
                name=name,
                windows=windows,
                loop=DEFAULT_LOOP if loop is None else loop,
                hold=hold,
                on_end=on_end,
                speed=speed,
            )
        )
        return True

    def stop(self, name: str | None = None) -> int:
        """停止某个 clip；``None`` 表示全部。返回移除的层数。"""
        if name is None:
            removed = len(self._layers)
            self._layers.clear()
            return removed
        before = len(self._layers)
        self._layers = [layer for layer in self._layers if layer.name != name]
        return before - len(self._layers)

    # ---------------------------------------------------------------- 推进
    def update(self, dt: float) -> None:
        """按 ``dt`` 推进所有层。非循环层播完触发回调并移除（除非 ``hold``）。"""
        if not self._layers or dt <= 0.0:
            return

        step = dt * self.fps * self.speed
        finished: list[_Layer] = []

        for layer in list(self._layers):
            if layer.finished or layer.length <= 0:
                continue
            layer.previous = layer.position
            layer.position += step * layer.speed
            if layer.loop:
                layer.wrapped = layer.position >= layer.length
                layer.position %= layer.length
            else:
                layer.wrapped = False
                if layer.position >= layer.length:
                    layer.position = layer.length - 1
                    # 停在末帧：上一帧也指向末帧，否则 hold 期间会来回插值
                    layer.previous = layer.position
                    layer.finished = True
                    finished.append(layer)

        for layer in finished:
            if layer not in self._layers:
                continue  # 回调里已经被换掉了
            if layer.hold:
                layer.hold = False
                continue
            self._layers.remove(layer)
            if layer.on_end is not None:
                layer.on_end(self)

    # ---------------------------------------------------------------- 绘制
    def pose(self, alpha: float = 1.0) -> tuple[PoseItem, ...]:
        """合成当前所有层的图层，按 reanim 的轨道顺序（底 → 顶）返回。

        ``alpha`` 是渲染帧落在**两个逻辑步之间**的比例（``Game.interpolation_alpha``）：
        ``1.0``（默认）取最新逻辑状态，``0.0`` 取上一逻辑步。中间值在两层之间
        对位移/缩放/旋转/alpha 做线性插值，于是 12 fps 的 reanim 在 60/144Hz
        屏上也是连续运动的，而不是每 1/30 秒跳一格。

        注意这会让画面比逻辑**最多滞后一个 tick**（33ms）：这是固定步长下
        换取平滑的常规代价，逻辑本身仍然只看整数 tick，不受影响。
        """
        if not self._layers:
            return ()

        alpha = min(max(alpha, 0.0), 1.0)
        merged: dict[str, PoseItem] = {}
        for layer in self._layers:
            position, smooth = self._render_position(layer, alpha)
            for window in layer.windows:
                local = min(position, float(window.length - 1))
                base = int(local)
                index = window.start + base
                frac = local - base
                if smooth and frac > 1e-6 and index < window.end:
                    items = self._anim.tween(index, index + 1, frac)
                else:
                    items = self._pose_cache.get(index)
                    if items is None:
                        items = self._anim.pose(index)
                        self._pose_cache[index] = items
                for item in items:
                    # 后播的层覆盖同名轨道（射击的头盖住 idle 的头）
                    merged[item.track] = item

        order = self._anim.track_names
        return tuple(merged[name] for name in order if name in merged)

    @staticmethod
    def _render_position(layer: _Layer, alpha: float) -> tuple[float, bool]:
        """把「上一 tick → 当前 tick」按 ``alpha`` 折算成帧位置；返回 (位置, 可否插值)。

        跨过循环接缝的那一 tick 不插值：末帧和首帧之间常常是「云从左边出去、
        又从右边进来」这种真跳变，硬插会在 1/30 秒里把云从屏幕一头拖到另一头。
        接缝本来就硬切一次，保持硬切比拖影好。
        """
        length = layer.length
        if length <= 0:
            return 0.0, False
        if not layer.loop:
            return layer.previous + (layer.position - layer.previous) * alpha, True
        if layer.wrapped:
            return layer.position, False
        return layer.previous + (layer.position - layer.previous) * alpha, True

    def draw(
        self,
        target: pygame.Surface,
        origin: tuple[float, float],
        *,
        alpha: float = 1.0,
    ) -> int:
        """把当前帧画到 ``target``，``origin`` 是动画局部坐标原点。返回画出的图层数。"""
        if self._get_image is None:
            raise RuntimeError("ReanimPlayer.draw() needs get_image=... at construction")
        return draw_pose(target, self.pose(alpha), origin, self._get_image)

    # ---------------------------------------------------------------- 状态
    @property
    def active(self) -> tuple[str, ...]:
        return tuple(layer.name for layer in self._layers)

    @property
    def playing(self) -> bool:
        return bool(self._layers)

    def frame_of(self, name: str) -> int | None:
        for layer in self._layers:
            if layer.name == name:
                return layer.frame
        return None

    def speed_of(self, name: str) -> float | None:
        """这个 clip 自己的倍率（没在播返回 ``None``）。"""
        for layer in self._layers:
            if layer.name == name:
                return layer.speed
        return None

    def clear_cache(self) -> None:
        """换 reanim 或改了 clip 后清掉 pose 缓存。"""
        self._pose_cache.clear()

    def __repr__(self) -> str:
        return (
            f"<ReanimPlayer {self._anim.name!r} clips={list(self._clips)} "
            f"active={list(self.active)} speed={self.speed:g}>"
        )
