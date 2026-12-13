"""管理器基类。

Game 启动时按注册顺序逐个 ``startup``，退出时逆序 ``shutdown``。
每个管理器负责一类全局资源，例如配置、素材、音频、存档。

新管理器只需要：继承 ``Manager``、实现 ``on_startup`` / ``on_shutdown``，
然后在 ``Game._init_managers`` 里 ``self._register_manager(XxxManager())``。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from src.core.logger import get_logger

if TYPE_CHECKING:
    from src.game import Game

log = get_logger(__name__)


class Manager:
    """所有管理器的基类。"""

    #: 唯一标识，用于查重与日志；子类可覆盖，默认取类名
    name: ClassVar[str] = ""

    def __init__(self, name: str | None = None) -> None:
        self.name = name or self.name or type(self).__name__
        self._game: Game | None = None
        self._started = False

    # ------------------------------------------------------------------ 状态
    @property
    def game(self) -> Game:
        if self._game is None:
            raise RuntimeError(f"manager '{self.name}' is not started yet")
        return self._game

    @property
    def started(self) -> bool:
        return self._started

    # -------------------------------------------------------------- 生命周期
    def startup(self, game: Game) -> None:
        """由 Game 调用；重复调用无副作用。"""
        # 函数内导入：I18n 继承本类，模块级导入会形成循环依赖
        from src.core.i18n import tr

        if self._started:
            log.debug(tr("log.manager.already_started", name=self.name))
            return
        self._game = game
        self._started = True
        log.debug(tr("log.manager.starting", name=self.name))
        self.on_startup()
        log.debug(tr("log.manager.started", name=self.name))

    def shutdown(self) -> None:
        """由 Game 逆序调用；异常不外抛，保证其余管理器仍能收尾。"""
        if not self._started:
            return
        from src.core.i18n import tr

        log.debug(tr("log.manager.stopping", name=self.name))
        try:
            self.on_shutdown()
        except Exception:  # noqa: BLE001 - 收尾阶段吞掉异常，日志留痕
            log.exception(tr("log.manager.shutdown_failed", name=self.name))
        finally:
            self._started = False
            self._game = None

    # ------------------------------------------------------------ 子类钩子
    def on_startup(self) -> None:
        """初始化自身资源。"""

    def on_shutdown(self) -> None:
        """释放自身资源。"""

    def update(self, dt: float) -> None:
        """每帧调用，默认什么都不做。"""

    def __repr__(self) -> str:
        return f"<{type(self).__name__} name={self.name!r} started={self._started}>"
