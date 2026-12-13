"""计时工具：一次性倒计时、周期性冷却、固定间隔心跳。

三个类都只吃 ``dt``（逻辑步长 ``tick_dt``），不读真实时钟——这样暂停游戏、
调 tps、跑无头仿真时行为完全一致。把它们塞进实体的 ``update(dt)`` 即可。

语义区别：

- :class:`Timer`    一次性，到期时 ``update`` 返回一次 ``True``
- :class:`Cooldown` 周期性，问的是「现在能不能用」
- :class:`Ticker`   按固定间隔反复触发，返回本步触发次数（大步长可补多次）
"""

from __future__ import annotations

__all__ = ["Cooldown", "Ticker", "Timer"]


class Timer:
    """一次性倒计时。

    ``update`` 在到期的那一次返回 ``True``，之后保持 ``expired`` 但不再返回 ``True``，
    避免调用方漏写标志位导致重复触发。
    """

    __slots__ = ("_duration", "_elapsed", "running")

    def __init__(self, duration: float = 0.0) -> None:
        self._duration = max(float(duration), 0.0)
        self._elapsed = 0.0
        self.running = False

    # ------------------------------------------------------------------ 配置
    @property
    def duration(self) -> float:
        return self._duration

    def start(self, duration: float | None = None) -> None:
        """重新开始计时。``duration`` 省略时沿用当前时长。"""
        if duration is not None:
            self._duration = max(float(duration), 0.0)
        self._elapsed = 0.0
        self.running = True

    def cancel(self) -> None:
        """取消：回到「未开始」，后续 ``update`` 不会触发。"""
        self._elapsed = 0.0
        self.running = False

    def finish(self) -> None:
        """立刻到期（下一帧 ``update`` 返回一次 ``True``）。"""
        self._elapsed = self._duration
        self.running = True

    # ------------------------------------------------------------------ 推进
    def update(self, dt: float) -> bool:
        """推进 ``dt`` 秒；到期当次返回 ``True``。"""
        if not self.running:
            return False
        if self._duration <= 0.0:
            self.running = False
            return True

        self._elapsed += max(dt, 0.0)
        if self._elapsed + 1e-9 >= self._duration:
            self._elapsed = self._duration
            self.running = False
            return True
        return False

    # ------------------------------------------------------------------ 状态
    @property
    def elapsed(self) -> float:
        return self._elapsed

    @property
    def remaining(self) -> float:
        if not self.running:
            return 0.0
        return max(self._duration - self._elapsed, 0.0)

    @property
    def progress(self) -> float:
        """已走比例，0..1。未开始时为 0。"""
        if self._duration <= 0.0:
            return 1.0
        return min(self._elapsed / self._duration, 1.0)

    @property
    def expired(self) -> bool:
        """时间已走完（无论是否被 ``update`` 观察到）。"""
        return self._duration <= 0.0 or self._elapsed >= self._duration

    def __repr__(self) -> str:
        state = "running" if self.running else ("expired" if self.expired else "idle")
        return f"<Timer {self._elapsed:.3f}/{self._duration:.3f}s {state}>"


class Cooldown:
    """冷却：``start()`` 之后进入冷却，走完才 ``ready``。

    初始状态就是就绪的——刚种下的卡片没有冷却负担。
    """

    __slots__ = ("_duration", "_elapsed")

    def __init__(self, duration: float = 0.0) -> None:
        self._duration = max(float(duration), 0.0)
        # 初始视为「已冷却完」：刚拿到的卡片本来就能用
        self._elapsed = self._duration

    @property
    def duration(self) -> float:
        return self._duration

    def start(self, duration: float | None = None) -> None:
        if duration is not None:
            self._duration = max(float(duration), 0.0)
        # 时长为 0 时 elapsed 也是 0，``ready`` 立即成立，等价于「无冷却」
        self._elapsed = 0.0

    def reset(self) -> None:
        """立刻结束冷却。"""
        self._elapsed = self._duration

    def update(self, dt: float) -> None:
        if self._elapsed < self._duration:
            self._elapsed = min(self._elapsed + max(dt, 0.0), self._duration)

    # ------------------------------------------------------------------ 状态
    @property
    def ready(self) -> bool:
        return self._elapsed >= self._duration

    @property
    def remaining(self) -> float:
        return max(self._duration - self._elapsed, 0.0)

    @property
    def progress(self) -> float:
        """已冷却比例，0..1（1 表示就绪）。卡片遮罩按 ``1 - progress`` 画。"""
        if self._duration <= 0.0:
            return 1.0
        return min(self._elapsed / self._duration, 1.0)

    def __repr__(self) -> str:
        state = "ready" if self.ready else f"{self.remaining:.2f}s left"
        return f"<Cooldown {self._elapsed:.3f}/{self._duration:.3f}s {state}>"


class Ticker:
    """按固定间隔反复触发。

    ``update`` 返回本步应触发的次数——一次逻辑步跨过多个间隔时会补发多次
    （例如 ``dt=0.1``、``interval=0.03`` 触发 3 次），调用方按次数处理即可。
    """

    __slots__ = ("_interval", "_acc", "count")

    def __init__(self, interval: float, *, immediate: bool = False) -> None:
        if interval <= 0.0:
            raise ValueError(f"Ticker interval must be positive, got {interval!r}")
        self._interval = float(interval)
        self._acc = self._interval if immediate else 0.0
        #: 累计触发次数
        self.count = 0

    @property
    def interval(self) -> float:
        return self._interval

    def set_interval(self, interval: float) -> None:
        if interval <= 0.0:
            raise ValueError(f"Ticker interval must be positive, got {interval!r}")
        self._interval = float(interval)

    def update(self, dt: float) -> int:
        self._acc += max(dt, 0.0)
        # 加一点容差：0.1 的整数倍在二进制浮点里凑不齐，不加会少触发一次
        fired = int((self._acc + 1e-9) / self._interval)
        if fired:
            self._acc = max(self._acc - fired * self._interval, 0.0)
            self.count += fired
        return fired

    def reset(self) -> None:
        """清空累计时间与计数。"""
        self._acc = 0.0
        self.count = 0

    @property
    def progress(self) -> float:
        """距下次触发的比例，0..1。"""
        return min(self._acc / self._interval, 1.0)

    def __repr__(self) -> str:
        return f"<Ticker every {self._interval:.3f}s fired={self.count}>"
