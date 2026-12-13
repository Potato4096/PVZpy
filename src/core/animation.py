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
            layer.position += step * layer.speed
            if layer.loop:
                layer.position %= layer.length
            elif layer.position >= layer.length:
                layer.position = layer.length - 1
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
    def pose(self) -> tuple[PoseItem, ...]:
        """合成当前所有层的图层，按 reanim 的轨道顺序（底 → 顶）返回。"""
        if not self._layers:
            return ()

        merged: dict[str, PoseItem] = {}
        for layer in self._layers:
            local = layer.frame
            for window in layer.windows:
                index = window.start + min(local, window.length - 1)
                items = self._pose_cache.get(index)
                if items is None:
                    items = self._anim.pose(index)
                    self._pose_cache[index] = items
                for item in items:
                    # 后播的层覆盖同名轨道（射击的头盖住 idle 的头）
                    merged[item.track] = item

        order = self._anim.track_names
        return tuple(merged[name] for name in order if name in merged)

    def draw(self, target: pygame.Surface, origin: tuple[float, float]) -> int:
        """把当前帧画到 ``target``，``origin`` 是动画局部坐标原点。返回画出的图层数。"""
        if self._get_image is None:
            raise RuntimeError("ReanimPlayer.draw() needs get_image=... at construction")
        return draw_pose(target, self.pose(), origin, self._get_image)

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
