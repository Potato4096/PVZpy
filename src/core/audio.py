"""音频管理：背景音乐与音效。

职责边界：

- ``pygame.mixer`` 的初始化仍归 ``Game._init_display``（它要和窗口一起决定采样率），
  这里只在 mixer 可用时工作，不可用时**全部静默降级**，不抛异常、不阻塞游戏。
- 音效走通道池，音乐走 ``pygame.mixer.music`` 单通道。
- ``pygame.mixer.music`` 一次只能装一首曲子，真正的「交叉淡入淡出」做不到；
  这里的做法是先把旧曲淡出，等淡出时间过去再装载新曲（由 ``update(dt)`` 驱动）。
  所以切场景后音乐会有几百毫秒的空档——这是 mixer 的限制，不是 bug。

音量三层相乘：``master × bgm`` / ``master × sfx``；静音等于把 master 视作 0，
恢复时不需要重新记原值。
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Final

import pygame

from src.core.i18n import tr
from src.core.logger import get_logger
from src.core.manager import Manager

log = get_logger(__name__)

#: 音量类型，对应 settings.json 的 ``audio`` 段
MASTER: Final = "master"
BGM: Final = "bgm"
SFX: Final = "sfx"
KINDS: Final = (MASTER, BGM, SFX)

DEFAULT_MASTER: Final = 0.8
DEFAULT_BGM: Final = 0.6
DEFAULT_SFX: Final = 0.8
#: 同一次爆发里同一音效的最小间隔（毫秒），避免几十个僵尸同时死亡时炸麦
DEFAULT_DEDUPE_MS: Final = 40

SoundSource = Callable[[str], pygame.mixer.Sound | None]
MusicSource = Callable[[str], Path | None]


class AudioManager(Manager):
    """BGM + SFX。mixer 不可用时所有方法都是安全的空操作。"""

    name = "audio"

    def __init__(
        self,
        *,
        sound_source: SoundSource | None = None,
        music_source: MusicSource | None = None,
    ) -> None:
        super().__init__(self.name)
        # 测试可注入假资源源，生产环境走 AssetManager
        self._sound_source = sound_source or self._asset_sound
        self._music_source = music_source or self._asset_music

        self._master = DEFAULT_MASTER
        self._bgm = DEFAULT_BGM
        self._sfx = DEFAULT_SFX
        self._muted = False

        #: 内部累计时钟（秒），用于音效去抖；不读真实时间，暂停时也会跟着停
        self._clock = 0.0
        self._last_played: dict[str, float] = {}

        self._music_key: str | None = None
        self._pending: tuple[Path, str, int, int] | None = None
        self._pending_left = 0.0

    # ------------------------------------------------------------ 生命周期
    def on_startup(self) -> None:
        """只读配置：mixer 由 ``Game._init_display`` 负责，那时还没初始化。"""
        settings = self.game.configs.try_get_config("settings")
        if settings is not None:
            self._master = _clamp(settings.get_float("audio.master", DEFAULT_MASTER))
            self._bgm = _clamp(settings.get_float("audio.bgm", DEFAULT_BGM))
            self._sfx = _clamp(settings.get_float("audio.sfx", DEFAULT_SFX))
            self._muted = settings.get_bool("audio.muted", False)

    def bind_mixer(self) -> None:
        """mixer 就绪后调用（``Game._init_display`` 末尾）：应用音量并打一条日志。"""
        if not self.enabled:
            log.warning(tr("log.audio.disabled"))
            return
        self._apply_volumes()
        log.info(
            tr(
                "log.audio.ready",
                master=self._master,
                bgm=self._bgm,
                sfx=self._sfx,
                muted=self._muted,
            )
        )

    def on_shutdown(self) -> None:
        if not self.enabled:
            return
        self._pending = None
        pygame.mixer.music.stop()
        pygame.mixer.stop()
        self._music_key = None
        log.debug(tr("log.audio.shutdown"))

    def update(self, dt: float) -> None:
        self._clock += dt
        if self._pending is None:
            return
        self._pending_left -= dt
        if self._pending_left > 0.0:
            return
        path, key, loops, fade_ms = self._pending
        self._pending = None
        self._start_music(path, key, loops, fade_ms)

    # ---------------------------------------------------------------- 状态
    @property
    def enabled(self) -> bool:
        return pygame.mixer.get_init() is not None

    @property
    def muted(self) -> bool:
        return self._muted

    @property
    def music_key(self) -> str | None:
        return self._music_key

    @property
    def music_playing(self) -> bool:
        return self.enabled and pygame.mixer.music.get_busy()

    def volume(self, kind: str) -> float:
        if kind == MASTER:
            return self._master
        if kind == BGM:
            return self._bgm
        if kind == SFX:
            return self._sfx
        raise ValueError(f"unknown volume kind {kind!r}, expected one of {KINDS}")

    # ---------------------------------------------------------------- 音量
    def set_volume(self, kind: str, value: float) -> None:
        """设定某一层音量；运行期生效，不写盘（落盘由设置界面负责）。"""
        if kind not in KINDS:
            raise ValueError(f"unknown volume kind {kind!r}, expected one of {KINDS}")
        level = _clamp(value)
        if kind == MASTER:
            self._master = level
        elif kind == BGM:
            self._bgm = level
        else:
            self._sfx = level
        self._apply_volumes()

    def mute(self) -> None:
        self._muted = True
        self._apply_volumes()

    def unmute(self) -> None:
        self._muted = False
        self._apply_volumes()

    def toggle_mute(self) -> bool:
        """返回切换后的静音状态。"""
        self._muted = not self._muted
        self._apply_volumes()
        return self._muted

    def _apply_volumes(self) -> None:
        if not self.enabled:
            return
        pygame.mixer.music.set_volume(self._music_level())
        level = self._sfx_level()
        for index in range(pygame.mixer.get_num_channels()):
            pygame.mixer.Channel(index).set_volume(level)

    def _music_level(self) -> float:
        return 0.0 if self._muted else self._master * self._bgm

    def _sfx_level(self) -> float:
        return 0.0 if self._muted else self._master * self._sfx

    # ---------------------------------------------------------------- 音乐
    def play_music(self, key: str, *, loops: int = -1, fade_ms: int = 400) -> bool:
        """播放背景音乐。同一首正在播时不重来，返回是否已接受。"""
        if not self.enabled:
            return False
        # 已在播这首、且没有待切换的曲子：什么都不做。
        # 有 pending 说明先前请求过切曲（可能正在淡出），这次要重新裁定。
        if key == self._music_key and self._pending is None and self.music_playing:
            return True

        path = self._music_source(key)
        if path is None:
            log.warning(tr("log.audio.music_missing", name=key))
            return False

        if fade_ms > 0 and self.music_playing:
            # 旧曲先淡出，等 update 数完时间再装新曲（mixer 单通道，不能真交叉）
            pygame.mixer.music.fadeout(fade_ms)
            self._pending = (path, key, loops, fade_ms)
            self._pending_left = fade_ms / 1000.0
        else:
            self._pending = None
            self._pending_left = 0.0
            self._start_music(path, key, loops, 0)
        return True

    def stop_music(self, fade_ms: int = 0) -> None:
        if not self.enabled:
            return
        self._pending = None
        self._pending_left = 0.0
        if fade_ms > 0:
            pygame.mixer.music.fadeout(fade_ms)
        else:
            pygame.mixer.music.stop()
        self._music_key = None

    def _start_music(self, path: Path, key: str, loops: int, fade_in_ms: int) -> bool:
        try:
            pygame.mixer.music.load(str(path))
            pygame.mixer.music.set_volume(self._music_level())
            pygame.mixer.music.play(loops, fade_ms=fade_in_ms)
        except (pygame.error, OSError) as exc:
            # OSError 也接住：素材被挪走/删掉时 mixer 抛的是 FileNotFoundError，
            # 不是 pygame.error，漏掉就会把整个游戏带走
            log.warning(tr("log.audio.music_failed", path=path, error=exc))
            self._music_key = None
            return False
        self._music_key = key
        log.info(tr("log.audio.music", name=key))
        return True

    # ---------------------------------------------------------------- 音效
    def play_sound(
        self,
        key: str,
        *,
        volume: float = 1.0,
        dedupe_ms: int = DEFAULT_DEDUPE_MS,
    ) -> pygame.mixer.Channel | None:
        """播一个音效，返回占用的通道；被去抖/无资源/无空闲通道时返回 ``None``。"""
        if not self.enabled:
            return None
        if dedupe_ms > 0 and self._debounced(key, dedupe_ms):
            return None

        sound = self._sound_source(key)
        if sound is None:
            return None

        channel = pygame.mixer.find_channel(True)  # True：没有空闲通道就抢最老的
        if channel is None:
            return None
        channel.set_volume(self._sfx_level() * _clamp(volume))
        channel.play(sound)
        self._last_played[key] = self._clock
        return channel

    def _debounced(self, key: str, window_ms: int) -> bool:
        last = self._last_played.get(key)
        if last is None:
            return False
        return (self._clock - last) * 1000.0 < window_ms

    def stop_all_sounds(self) -> None:
        if self.enabled:
            pygame.mixer.stop()

    def clear(self) -> None:
        """清空去抖记录与播放状态，切场景时用。"""
        self._last_played.clear()
        self._pending = None
        self._pending_left = 0.0

    # ---------------------------------------------------------------- 资源源
    def _asset_sound(self, key: str) -> pygame.mixer.Sound | None:
        return self.game.assets.sound(key)

    def _asset_music(self, key: str) -> Path | None:
        return self.game.assets.music_path(key)

    def __repr__(self) -> str:
        return (
            f"<AudioManager enabled={self.enabled} music={self._music_key!r} "
            f"master={self._master:.2f} bgm={self._bgm:.2f} sfx={self._sfx:.2f} "
            f"muted={self._muted}>"
        )


def _clamp(value: float) -> float:
    return max(0.0, min(float(value), 1.0))
