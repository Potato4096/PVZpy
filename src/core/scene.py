"""场景基类与栈式场景管理。

游戏不是「一个屏幕」，而是一摞屏幕：菜单上面压着设置浮层，战斗上面压着暂停菜单。
栈式管理把这件事写清楚：

- ``push``    暂停当前场景，新的压在上面（暂停菜单：下层仍要画出来）
- ``pop``     销毁栈顶，下层恢复（``on_resume``）
- ``replace`` 换掉栈顶（菜单 → 战斗，不需要回来）

**栈操作不在调用瞬间生效**，而是记录下来由 :meth:`SceneManager.apply` 在帧末统一执行。
这样场景在自己的 ``update`` / ``handle_event`` 里切场景不会改动正在遍历的列表。

事件从栈顶向下传，直到有人返回 ``True`` 表示消费；``update`` 只推进栈顶
（所以暂停菜单一压上去，战斗逻辑就自然冻结，不需要额外的暂停标志）。
绘制则从最上面那个不透明场景开始往下画——半透明浮层能看到下层。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

import pygame

from src.core.events import SCENE_POPPED, SCENE_PUSHED, SCENE_REPLACED
from src.core.i18n import tr
from src.core.logger import get_logger

if TYPE_CHECKING:
    from src.game import Game

log = get_logger(__name__)

#: 一帧内允许连续应用的栈操作上限，防止 on_enter 里无限 push 自己
MAX_APPLY_PER_FRAME = 16


class Scene:
    """一个屏幕。子类只覆写需要的钩子。"""

    #: 唯一标识，用于日志与调试面板
    name: ClassVar[str] = ""
    #: 是否遮挡下层。浮层（暂停菜单）设 ``False``，让下层继续可见
    opaque: bool = True
    #: 是否显示常驻 HUD（帧率/构建信息那条压条）。全屏美术界面设 ``False``
    hud: bool = True

    def __init__(self, game: Game) -> None:
        self.game = game

    # ------------------------------------------------------------ 生命周期
    def on_enter(self, **kwargs: Any) -> None:
        """入栈后调用。``kwargs`` 来自 ``push(scene, **kwargs)``。"""

    def on_exit(self) -> None:
        """出栈后调用。默认把这场景的事件订阅全部退掉。"""
        bus = getattr(self.game, "events", None)
        if bus is not None:
            bus.unsubscribe_owner(self)

    def on_pause(self) -> None:
        """上层压了一个新场景。"""

    def on_resume(self) -> None:
        """上层弹走了，重新成为栈顶。"""

    # ---------------------------------------------------------------- 帧钩子
    def handle_event(self, event: pygame.event.Event) -> bool:
        """返回 ``True`` 表示消费掉，不再向下传。"""
        return False

    def update(self, dt: float) -> None:
        """只推进栈顶场景。"""

    def draw(self, surface: pygame.Surface) -> None:
        """画到后端的绘制目标上。"""

    def __repr__(self) -> str:
        return f"<{type(self).__name__} name={self.name!r}>"


class SceneManager:
    """场景栈。所有栈操作延迟到 :meth:`apply` 执行。"""

    __slots__ = ("_game", "_pending", "_stack")

    def __init__(self, game: Game) -> None:
        self._game = game
        self._stack: list[Scene] = []
        #: (动作, 场景, kwargs)
        self._pending: list[tuple[str, Scene | None, dict[str, Any]]] = []

    # ---------------------------------------------------------------- 查询
    @property
    def current(self) -> Scene | None:
        return self._stack[-1] if self._stack else None

    @property
    def stack(self) -> tuple[Scene, ...]:
        return tuple(self._stack)

    @property
    def depth(self) -> int:
        return len(self._stack)

    @property
    def pending(self) -> int:
        return len(self._pending)

    # ---------------------------------------------------------------- 操作
    def push(self, scene: Scene, **kwargs: Any) -> None:
        self._pending.append(("push", scene, kwargs))

    def pop(self) -> None:
        self._pending.append(("pop", None, {}))

    def replace(self, scene: Scene, **kwargs: Any) -> None:
        self._pending.append(("replace", scene, kwargs))

    def apply(self) -> int:
        """执行所有挂起的栈操作，返回执行的条数。"""
        applied = 0
        while self._pending and applied < MAX_APPLY_PER_FRAME:
            action, scene, kwargs = self._pending.pop(0)
            applied += 1
            if action == "push":
                self._do_push(scene, kwargs)  # type: ignore[arg-type]
            elif action == "pop":
                self._do_pop()
            else:
                # 先摘掉栈顶但**不**恢复下层：replace 紧接着就压新场景，
                # 让下层经历 resume → pause 是没意义的抖动
                self._do_pop(resume=False)
                self._do_push(scene, kwargs)  # type: ignore[arg-type]
                self._game.events.emit(SCENE_REPLACED, scene=scene)

        if self._pending:
            log.warning(tr("log.scene.too_many_ops", count=len(self._pending)))
        return applied

    def _do_push(self, scene: Scene, kwargs: dict[str, Any]) -> None:
        if self._stack:
            self._stack[-1].on_pause()
        self._stack.append(scene)
        scene.on_enter(**kwargs)
        self._game.events.emit(SCENE_PUSHED, scene=scene)
        log.debug(tr("log.scene.enter", name=scene.name or type(scene).__name__))

    def _do_pop(self, *, resume: bool = True) -> None:
        if not self._stack:
            log.warning(tr("log.scene.pop_empty"))
            return
        scene = self._stack.pop()
        scene.on_exit()
        self._game.events.emit(SCENE_POPPED, scene=scene)
        log.debug(tr("log.scene.exit", name=scene.name or type(scene).__name__))
        if resume and self._stack:
            self._stack[-1].on_resume()

    def clear(self) -> None:
        """清空栈（关机用）：逐个 ``on_exit``。"""
        self._pending.clear()
        while self._stack:
            self._stack.pop().on_exit()

    # ---------------------------------------------------------------- 帧钩子
    def handle_event(self, event: pygame.event.Event) -> bool:
        """从栈顶往下传，第一个返回 ``True`` 的场景截住。"""
        for scene in reversed(self._stack):
            if scene.handle_event(event):
                return True
        return False

    def update(self, dt: float) -> None:
        if self._stack:
            self._stack[-1].update(dt)

    def draw(self, surface: pygame.Surface) -> None:
        """从最上面那个不透明场景开始，往上依次画。"""
        start = 0
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index].opaque:
                start = index
                break
        for scene in self._stack[start:]:
            scene.draw(surface)

    def __repr__(self) -> str:
        names = [scene.name or type(scene).__name__ for scene in self._stack]
        return f"<SceneManager depth={len(names)} stack={names}>"
