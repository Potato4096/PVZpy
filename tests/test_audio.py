"""音频管理：音量分层、去抖、切曲队列、无 mixer 时静默降级。"""

from __future__ import annotations

from pathlib import Path

import pytest

pygame = pytest.importorskip("pygame")
from src.core.audio import AudioManager  # noqa: E402


@pytest.fixture
def mixer():
    """起一个 dummy 音频设备；没有可用设备就跳过（CI 上可能没有）。"""
    started_here = False
    if pygame.mixer.get_init() is None:
        try:
            pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            started_here = True
        except pygame.error as exc:  # pragma: no cover - 取决于运行环境
            pytest.skip(f"no audio device: {exc}")
    pygame.mixer.set_num_channels(8)
    yield pygame.mixer.get_init()
    if started_here:
        pygame.mixer.quit()


def make_sound() -> pygame.mixer.Sound:
    """0.05 秒静音。构造 Sound 不需要磁盘文件。"""
    return pygame.mixer.Sound(buffer=b"\x00\x00" * 4410)


def make_manager(sound: pygame.mixer.Sound | None = None, music: Path | None = None) -> AudioManager:
    return AudioManager(
        sound_source=lambda key: sound,
        music_source=lambda key: music,
    )


def test_volumes_default_and_clamped(mixer) -> None:
    audio = make_manager()
    audio.set_volume("master", 2.0)  # 越界夹到 1
    assert audio.volume("master") == 1.0
    audio.set_volume("sfx", -1.0)
    assert audio.volume("sfx") == 0.0

    with pytest.raises(ValueError):
        audio.volume("bass")
    with pytest.raises(ValueError):
        audio.set_volume("bass", 0.5)


def test_mute_is_multiplicative(mixer) -> None:
    audio = make_manager()
    audio.set_volume("master", 0.8)
    audio.set_volume("bgm", 0.5)
    assert audio._music_level() == pytest.approx(0.4)

    assert audio.toggle_mute() is True
    assert audio._music_level() == 0.0
    assert audio._sfx_level() == 0.0
    # 恢复后原来的音量还在，不需要重新记
    assert audio.toggle_mute() is False
    assert audio._music_level() == pytest.approx(0.4)


def test_play_sound_uses_channel_and_dedupes(mixer) -> None:
    sound = make_sound()
    audio = make_manager(sound)

    first = audio.play_sound("hit")
    assert first is not None
    # 同一时刻再次请求：去抖窗口内直接拒绝
    assert audio.play_sound("hit") is None

    audio.update(0.1)  # 推进内部时钟，越过 40ms 窗口
    assert audio.play_sound("hit") is not None

    # 关掉去抖就每次都放
    audio.update(0.1)
    assert audio.play_sound("hit", dedupe_ms=0) is not None
    assert audio.play_sound("hit", dedupe_ms=0) is not None


def test_play_sound_without_resource_is_safe(mixer) -> None:
    audio = make_manager(None)
    assert audio.play_sound("missing") is None


def test_play_music_immediate(mixer, tmp_path: Path) -> None:
    # 真放一首需要可解码文件，这里只验证「找不到资源」与「同一曲不重播」两条路径
    audio = make_manager(music=None)
    assert audio.play_music("bgm_menu", fade_ms=0) is False
    assert audio.music_key is None

    wav = tmp_path / "tone.wav"
    write_wav(wav)
    audio = make_manager(music=wav)
    assert audio.play_music("bgm_menu", fade_ms=0) is True
    assert audio.music_key == "bgm_menu"

    # 已在播同一首：直接返回 True，不重新 load
    assert audio.play_music("bgm_menu", fade_ms=0) is True


def test_play_music_defers_until_fade_finishes(mixer, tmp_path: Path) -> None:
    wav = tmp_path / "tone.wav"
    write_wav(wav)
    audio = make_manager(music=wav)

    assert audio.play_music("menu", fade_ms=0) is True
    assert audio.music_key == "menu"

    # 切曲要等淡出：请求先挂起，key 还是旧的
    assert audio.play_music("battle", fade_ms=200) is True
    assert audio.music_key == "menu"
    assert audio._pending is not None

    audio.update(0.1)
    assert audio.music_key == "menu"
    audio.update(0.15)
    assert audio.music_key == "battle"
    assert audio._pending is None


def test_stop_music_clears_pending(mixer, tmp_path: Path) -> None:
    wav = tmp_path / "tone.wav"
    write_wav(wav)
    audio = make_manager(music=wav)
    audio.play_music("menu", fade_ms=0)
    audio.play_music("battle", fade_ms=200)
    assert audio._pending is not None

    audio.stop_music()
    assert audio._pending is None
    assert audio.music_key is None
    audio.update(1.0)
    assert audio.music_key is None


def test_manager_is_noop_without_mixer() -> None:
    pygame.mixer.quit()
    audio = make_manager(None)
    assert audio.enabled is False
    assert audio.play_sound("hit") is None
    assert audio.play_music("menu") is False
    audio.stop_music()
    audio.set_volume("master", 0.3)  # 改配置不崩
    assert audio.volume("master") == 0.3


def test_shutdown_is_safe(mixer) -> None:
    audio = make_manager()
    audio.on_shutdown()  # 未播放任何东西也能收尾


def write_wav(path: Path, seconds: float = 0.05) -> None:
    """写一段静音 wav，避免依赖真实音频素材。"""
    import wave

    frames = int(44100 * seconds)
    with wave.open(str(path), "wb") as fp:
        fp.setnchannels(1)
        fp.setsampwidth(2)
        fp.setframerate(44100)
        fp.writeframes(b"\x00\x00" * frames)
