"""事件总线：解耦「谁发生了什么」与「谁关心」。

战斗系统里大量逻辑是「一地对多地的广播」：僵尸死了要让波次统计、掉落物、
成就、UI、音效同时知道。如果直接互相持有引用，删掉一个实体就会有一堆悬空指针。
这里统一走 ``EventBus``：

- ``subscribe(name, handler, owner=...)`` 返回 ``Subscription``，可随时退订
- ``owner`` 让**整个场景**一次性退订（``unsubscribe_owner``），不用逐个记账
- ``emit`` 同步派发，``defer`` 入队等本 tick 末尾统一派发

为什么要有 ``defer``：实体在自己的 ``update`` 里发事件时，监听者可能正在遍历
同一批实体。延迟到 tick 末尾派发，就不会在遍历途中改动集合。

事件名用 ``domain:action``（``zombie:died``），常量集中在下方，避免各处拼字符串。
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Final, Mapping

from src.core.logger import get_logger

log = get_logger(__name__)

# ====================================================================== 事件常量
#: 请求退出游戏
GAME_QUIT: Final = "game:quit"
#: 语言已切换（参数：``old`` / ``new``）
LOCALE_CHANGED: Final = "locale:changed"
#: 场景入栈 / 出栈（参数：``scene``）
SCENE_PUSHED: Final = "scene:pushed"
SCENE_POPPED: Final = "scene:popped"
SCENE_REPLACED: Final = "scene:replaced"
#: 静音状态或音量变化（参数：``muted`` / ``volume``）
AUDIO_CHANGED: Final = "audio:changed"


@dataclass(frozen=True, slots=True)
class Event:
    """一次事件派发。``data`` 只读，避免监听者互相踩数据。"""

    name: str
    data: Mapping[str, Any] = field(default_factory=dict)

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def __contains__(self, key: object) -> bool:
        return key in self.data

    def __repr__(self) -> str:
        args = ", ".join(f"{k}={v!r}" for k, v in self.data.items())
        return f"<Event {self.name}{' ' + args if args else ''}>"


Handler = Callable[[Event], None]


class Subscription:
    """订阅凭据。退订后 ``active`` 变 ``False``，可重复调用。"""

    __slots__ = ("_bus", "_active", "handler", "name", "owner")

    def __init__(self, bus: EventBus, name: str, handler: Handler, owner: object | None) -> None:
        self._bus = bus
        self._active = True
        self.name = name
        self.handler = handler
        self.owner = owner

    @property
    def active(self) -> bool:
        return self._active

    def unsubscribe(self) -> bool:
        """等价于 ``bus.unsubscribe(sub)``。"""
        return self._bus.unsubscribe(self)

    def __repr__(self) -> str:
        state = "active" if self._active else "dead"
        return f"<Subscription {self.name} {state} handler={self.handler!r}>"


class EventBus:
    """同步派发 + 可选延迟队列。单线程使用，不加锁。"""

    __slots__ = ("_bindings", "_deferred")

    def __init__(self) -> None:
        self._bindings: dict[str, list[Subscription]] = {}
        self._deferred: deque[Event] = deque()

    # ------------------------------------------------------------------ 订阅
    def subscribe(self, name: str, handler: Handler, *, owner: object | None = None) -> Subscription:
        """订阅事件。``owner`` 用于整批退订，通常传场景或实体自身。"""
        sub = Subscription(self, name, handler, owner)
        self._bindings.setdefault(name, []).append(sub)
        return sub

    def unsubscribe(self, sub: Subscription) -> bool:
        """退订。重复调用返回 ``False``，不会报错。"""
        if not sub._active:
            return False
        sub._active = False
        bindings = self._bindings.get(sub.name)
        if bindings is not None:
            try:
                bindings.remove(sub)
            except ValueError:
                pass
            if not bindings:
                del self._bindings[sub.name]
        return True

    def unsubscribe_owner(self, owner: object | None) -> int:
        """退掉某个 owner 的全部订阅，返回条数。``None`` 不参与（视为无主）。"""
        if owner is None:
            return 0
        removed = 0
        for name in list(self._bindings):
            for sub in tuple(self._bindings[name]):
                if sub.owner is owner and self.unsubscribe(sub):
                    removed += 1
        return removed

    # ------------------------------------------------------------------ 派发
    def emit(self, name: str, **data: Any) -> int:
        """立刻同步派发，返回实际调用的监听者数量。

        单个监听者抛异常只记日志，不影响其余监听者——一个 UI 回调不该让
        整场战斗的死亡事件丢失。
        """
        bindings = self._bindings.get(name)
        if not bindings:
            return 0

        event = Event(name, data)
        count = 0
        for sub in tuple(bindings):  # 快照：派发中订阅/退订不影响本次遍历
            if not sub._active:
                continue
            count += 1
            try:
                sub.handler(event)
            except Exception:  # noqa: BLE001 - 监听者的错误不该打断派发
                from src.core.i18n import tr

                log.exception(
                    tr("log.events.handler_failed", name=name, handler=getattr(sub.handler, "__name__", sub.handler))
                )
        return count

    def defer(self, name: str, **data: Any) -> None:
        """入队，等 :meth:`flush` 统一派发。"""
        self._deferred.append(Event(name, data))

    def flush(self, limit: int = 256) -> int:
        """派发延迟队列，最多 ``limit`` 条，防止一帧内互相触发导致死循环。"""
        dispatched = 0
        while self._deferred and dispatched < limit:
            event = self._deferred.popleft()
            self.emit(event.name, **event.data)
            dispatched += 1
        if self._deferred:
            from src.core.i18n import tr

            log.warning(tr("log.events.backlog", count=len(self._deferred)))
        return dispatched

    # ------------------------------------------------------------------ 状态
    def handler_count(self, name: str) -> int:
        return sum(1 for sub in self._bindings.get(name, ()) if sub._active)

    @property
    def pending(self) -> int:
        """延迟队列里还有多少条没派发。"""
        return len(self._deferred)

    def clear(self) -> None:
        """清空全部订阅与队列，用于关机或测试隔离。"""
        for bindings in self._bindings.values():
            for sub in bindings:
                sub._active = False
        self._bindings.clear()
        self._deferred.clear()

    def __len__(self) -> int:
        return sum(len(v) for v in self._bindings.values())

    def __repr__(self) -> str:
        return f"<EventBus events={sorted(self._bindings)} deferred={len(self._deferred)}>"
