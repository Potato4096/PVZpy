"""ReanimPlayer：窗口切分、多段叠加、循环/单次、回调。"""

from __future__ import annotations

import pygame
import pytest

from src.core.animation import ReanimPlayer, Window, timeline_windows
from src.core.assets import AssetManager

#: PeaShooter 的时间轴窗口：眨眼 / 身体 / 头 / 射击 / 另一套身体
IDLE = [(4, 28), (29, 53)]
SHOOT = [(4, 28), (54, 78)]


@pytest.fixture(scope="module")
def assets() -> AssetManager:
    return AssetManager().scan()


@pytest.fixture(scope="module")
def player_factory(assets: AssetManager):
    anim = assets.reanim("PeaShooter")

    def make(clips=None, **kwargs) -> ReanimPlayer:
        return ReanimPlayer(anim, clips or {"idle": IDLE}, get_image=assets.image, **kwargs)

    return make


# ================================================================== 时间轴
def test_timeline_windows_splits_on_action_bounds(assets: AssetManager) -> None:
    windows = timeline_windows(assets.reanim("PeaShooter"))
    assert [tuple((w.start, w.end)) for w in windows] == [
        (1, 3),
        (4, 28),
        (29, 53),
        (54, 78),
        (79, 103),
    ]


def test_window_rejects_inverted_range() -> None:
    with pytest.raises(ValueError):
        Window(10, 9)
    assert Window(4, 28).length == 25


def test_define_clamps_to_animation_length(player_factory) -> None:
    player = player_factory({})
    player.define("edge", [(0, 10_000)])
    assert player.has("edge")
    with pytest.raises(ValueError):
        player.define("empty", [(10_000, 10_001)])


def test_clip_names_and_has(player_factory) -> None:
    player = player_factory({"idle": IDLE, "shoot": SHOOT})
    assert set(player.clip_names) == {"idle", "shoot"}
    assert player.has("shoot") is True
    assert player.has("nope") is False


# ================================================================== 播放
def test_play_unknown_clip_returns_false(player_factory) -> None:
    assert player_factory().play("nope") is False


def test_play_is_idempotent_without_restart(player_factory) -> None:
    player = player_factory()
    assert player.play("idle") is True
    assert player.play("idle") is True
    assert player.active == ("idle",)


def test_restart_resets_position(player_factory) -> None:
    player = player_factory()
    player.play("idle")
    player.update(3 / player.fps)
    assert player.frame_of("idle") == 3

    player.play("idle", restart=True)
    assert player.frame_of("idle") == 0


def test_loop_wraps_position(player_factory) -> None:
    player = player_factory()
    player.play("idle")
    player.update(26 / player.fps)  # clip 长度 25
    assert 0 <= player.frame_of("idle") < 25


def test_non_loop_finishes_and_calls_back(player_factory) -> None:
    player = player_factory()
    calls: list[str] = []
    player.play("idle", loop=False, on_end=lambda p: calls.append("done"))

    player.update(25 / player.fps)
    assert calls == ["done"]
    assert player.active == ()
    assert player.playing is False


def test_hold_keeps_last_frame(player_factory) -> None:
    player = player_factory()
    player.play("idle", loop=False, hold=True)
    player.update(30 / player.fps)

    assert player.active == ("idle",)
    assert player.frame_of("idle") == 24


def test_on_end_can_chain_next_clip(player_factory) -> None:
    player = player_factory({"idle": IDLE, "shoot": SHOOT})
    player.play("idle", loop=False, on_end=lambda p: p.play("shoot"))
    player.update(25 / player.fps)
    assert player.active == ("shoot",)


def test_stop_by_name_and_all(player_factory) -> None:
    player = player_factory({"idle": IDLE, "shoot": SHOOT})
    player.play("idle")
    player.play("shoot")

    assert player.stop("shoot") == 1
    assert player.active == ("idle",)
    assert player.stop() == 1
    assert player.playing is False


# ================================================================== 叠加
def test_layers_combine_body_and_head(player_factory) -> None:
    player = player_factory()
    player.play("idle")

    tracks = {item.track for item in player.pose()}
    # 4-28 窗口给身体，29-53 窗口给头，两个窗口必须同时生效
    assert "stalk_bottom" in tracks
    assert "idle_mouth" in tracks
    assert "anim_face" in tracks


def test_overlay_replaces_same_tracks(player_factory) -> None:
    player = player_factory({"idle": IDLE, "shoot": SHOOT})
    player.play("idle")
    idle_only = {item.track: item for item in player.pose()}

    player.play("shoot")
    merged = {item.track: item for item in player.pose()}

    # 射击层换掉了头，身体轨道不变
    assert merged["stalk_bottom"] == idle_only["stalk_bottom"]
    assert merged["anim_face"] != idle_only["anim_face"]
    # 结果仍按 reanim 的轨道顺序排列
    order = [item.track for item in player.pose()]
    assert order == list(dict.fromkeys(order))


def test_pose_empty_when_nothing_playing(player_factory) -> None:
    assert player_factory().pose() == ()


def test_draw_returns_layer_count(player_factory) -> None:
    player = player_factory()
    player.play("idle")
    target = pygame.Surface((400, 400), pygame.SRCALPHA)
    assert player.draw(target, (200, 200)) > 0


def test_draw_without_image_source_raises(assets: AssetManager) -> None:
    player = ReanimPlayer(assets.reanim("PeaShooter"), {"idle": IDLE})
    player.play("idle")
    with pytest.raises(RuntimeError):
        player.draw(pygame.Surface((10, 10)), (0, 0))


def test_speed_scales_advance(player_factory) -> None:
    player = player_factory()
    player.speed = 2.0
    player.play("idle")
    player.update(2 / player.fps)
    assert player.frame_of("idle") == 4


def test_clip_speed_only_affects_that_clip(player_factory) -> None:
    """同一份 reanim 里，两段可以跑不同的速度（主菜单：云慢、草快）。"""
    player = player_factory(clips={"idle": IDLE, "shoot": SHOOT})
    player.play("idle", speed=1.0)
    player.play("shoot", speed=0.5)
    assert player.speed_of("idle") == 1.0
    assert player.speed_of("shoot") == 0.5

    player.update(2 / player.fps)
    assert player.frame_of("idle") == 2  # 2 帧
    assert player.frame_of("shoot") == 1  # 半速 → 1 帧


def test_clip_speed_defaults_to_one_and_is_reset_by_replay(player_factory) -> None:
    player = player_factory()
    player.play("idle", speed=0.25)
    player.play("idle", restart=True)
    assert player.speed_of("idle") == 1.0
    assert player.speed_of("missing") is None


def test_repr_is_readable(player_factory) -> None:
    player = player_factory()
    player.play("idle")
    text = repr(player)
    assert "ReanimPlayer" in text and "idle" in text
