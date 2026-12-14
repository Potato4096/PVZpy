"""reanim 解析器测试：内联样例 + 真实资源全量冒烟。"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.core.reanim import Reanim, ReanimError, load_reanim, parse_reanim

REANIM_DIR = Path("assets/reanim")

SAMPLE = """
<fps>12</fps>
<track>
<name>body</name>
<t><f>-1</f></t>
<t><x>10</x><y>20</y><sx>0.5</sx><sy>0.5</sy><f>0</f><i>IMAGE_REANIM_FOO_BODY</i></t>
<t><x>12</x></t>
<t><a>0.5</a><f>-1</f></t>
</track>
<track>
<name>anim_idle</name>
<t><f>0</f></t>
<t><f>0</f></t>
<t><f>0</f></t>
<t><f>0</f></t>
</track>
"""


@pytest.fixture(scope="module")
def sample() -> Reanim:
    return parse_reanim(SAMPLE, name="sample")


def test_header(sample: Reanim) -> None:
    assert sample.fps == 12
    assert len(sample.tracks) == 2
    assert sample.frame_count == 4
    assert sample.duration == pytest.approx(4 / 12)
    assert sample.track_names == ("body", "anim_idle")


def test_missing_fields_are_inherited(sample: Reanim) -> None:
    body = sample.require_track("body")
    first, second, third, fourth = (body.frame_at(i) for i in range(4))

    assert first.visible is False
    assert second.visible is True
    assert second.image == "IMAGE_REANIM_FOO_BODY"
    assert (second.x, second.y) == (10, 20)
    assert (second.sx, second.sy) == (0.5, 0.5)

    # 第三帧只写了 x，其余字段沿用上一帧
    assert third.x == 12
    assert third.y == 20
    assert third.sx == 0.5
    assert third.visible is True
    assert third.image == "IMAGE_REANIM_FOO_BODY"

    # 第四帧只写了 alpha 和 f=-1
    assert fourth.alpha == 0.5
    assert fourth.visible is False
    assert fourth.x == 12


def test_pose_only_returns_visible_layers(sample: Reanim) -> None:
    assert sample.pose(0) == ()
    items = sample.pose(1)
    assert len(items) == 1
    assert items[0].track == "body"
    assert items[0].image == "IMAGE_REANIM_FOO_BODY"


def test_pose_skips_tracks_without_image(sample: Reanim) -> None:
    # anim_idle 是动作轨道，只有 f 没有 i，不该出现在绘制列表里
    assert all(item.track != "anim_idle" for item in sample.pose(2))


def test_sample_interpolates_translation(sample: Reanim) -> None:
    items = sample.sample(1.5)
    assert len(items) == 1
    assert items[0].x == pytest.approx(11.0)
    assert items[0].y == pytest.approx(20.0)


def test_sample_without_interpolation_uses_keyframe(sample: Reanim) -> None:
    items = sample.sample(1.9, interpolate=False)
    assert items[0].x == pytest.approx(10.0)


def test_sample_wraps_when_looping(sample: Reanim) -> None:
    # 第 4 帧等于回到第 0 帧（全部不可见）
    assert sample.sample(4.0) == sample.pose(0) == ()
    # 5.0 → 回绕到第 1 帧
    assert sample.sample(5.0)[0].x == pytest.approx(10.0)


def test_bad_input_raises() -> None:
    with pytest.raises(ReanimError):
        parse_reanim("")
    with pytest.raises(ReanimError):
        parse_reanim("<fps>12</fps>")
    with pytest.raises(ReanimError):
        parse_reanim('<fps>12</fps><track><name>x</name><t><x>1<x></t></track>')


@pytest.mark.skipif(not REANIM_DIR.is_dir(), reason="原版 reanim 资源未就位")
def test_real_peashooter() -> None:
    anim = load_reanim(REANIM_DIR / "PeaShooter.reanim")
    assert anim.fps == 12
    assert len(anim.tracks) == 24
    assert anim.frame_count == 104
    assert "anim_face" in anim.track_names

    items = anim.pose(40)
    assert len(items) >= 8
    assert all(item.image.startswith("IMAGE_REANIM_") for item in items)

    # 缩放应落在合理区间，说明字段解析没串位
    assert all(0.0 < item.sx < 3.0 for item in items)
    assert all(0.0 < item.alpha <= 1.0 for item in items)


@pytest.mark.skipif(not REANIM_DIR.is_dir(), reason="原版 reanim 资源未就位")
def test_action_segments() -> None:
    """动作段划分：PvZ 的分层动画就是靠这些区间组合出来的。"""
    anim = load_reanim(REANIM_DIR / "PeaShooter.reanim")
    actions = {action.name: action for action in anim.actions()}

    assert actions["anim_idle"].start == 4
    assert actions["anim_idle"].end == 28
    assert actions["anim_idle"].length == 25

    assert actions["anim_head_idle"].start == 29
    assert actions["anim_shooting"].contains(60) is True
    assert actions["anim_shooting"].contains(79) is False
    assert actions["anim_full_idle"].end == 103

    assert anim.require_action("anim_idle") == actions["anim_idle"]
    assert anim.action("no_such_action") is None
    with pytest.raises(KeyError):
        anim.require_action("no_such_action")


@pytest.mark.skipif(not REANIM_DIR.is_dir(), reason="原版 reanim 资源未就位")
def test_track_visible_ranges() -> None:
    anim = load_reanim(REANIM_DIR / "PeaShooter.reanim")
    backleaf = anim.require_track("backleaf")
    assert backleaf.visible_ranges() == [(4, 28), (79, 103)]


@pytest.mark.skipif(not REANIM_DIR.is_dir(), reason="原版 reanim 资源未就位")
def test_all_reanim_files_parse() -> None:
    """146 个动画全部解析，任何一个字段错位都会在这里暴露。"""
    files = sorted(REANIM_DIR.glob("*.reanim"))
    assert len(files) == 146

    total_tracks = total_frames = 0
    for path in files:
        anim = load_reanim(path)
        assert anim.fps > 0
        assert anim.frame_count > 0
        assert anim.tracks
        total_tracks += len(anim.tracks)
        total_frames += sum(len(track) for track in anim.tracks)

    assert total_tracks == 2694
    assert total_frames == 404_950


# ==================================================================== 插帧
TWEEN = """
<fps>12</fps>
<track>
<name>body</name>
<t><x>0</x><y>0</y><kx>350</kx><sx>1</sx><sy>1</sy><i>IMG_A</i></t>
<t><x>10</x><y>4</y><kx>10</kx><sx>2</sx><sy>2</sy><a>0.5</a></t>
<t><x>20</x><y>4</y><a>0.5</a></t>
<t><x>30</x><y>4</y><a>0.5</a><i>IMG_B</i></t>
<t><x>40</x><y>4</y><f>-1</f><i>_</i></t>
<t><x>50</x><y>4</y><i>IMG_A</i></t>
</track>
"""


@pytest.fixture(scope="module")
def tweened() -> Reanim:
    return parse_reanim(TWEEN, name="tweened")


def test_tween_interpolates_transform_and_rotation(tweened: Reanim) -> None:
    """同图的两帧之间：位移/缩放/alpha 线性插值，旋转走最短弧。"""
    (item,) = tweened.tween(0, 1, 0.5)
    assert item.image == "IMG_A"  # 图片不混合
    assert item.x == pytest.approx(5.0)
    assert item.y == pytest.approx(2.0)
    assert item.sx == pytest.approx(1.5)
    assert item.sy == pytest.approx(1.5)
    assert item.alpha == pytest.approx(0.75)
    # 350° → 10° 是往前 20°，中点 360°；别绕成倒回 340°
    assert (item.kx - 350.0) % 360.0 == pytest.approx(10.0)


def test_tween_switches_image_at_halfway(tweened: Reanim) -> None:
    """换图不交叉淡化：0.5 之前用前一帧的图，之后用后一帧的，位置照样插值。"""
    assert tweened.tween(2, 3, 0.4)[0].image == "IMG_A"
    assert tweened.tween(2, 3, 0.6)[0].image == "IMG_B"
    assert tweened.tween(2, 3, 0.6)[0].x == pytest.approx(26.0)


def test_tween_holds_when_next_frame_is_hidden(tweened: Reanim) -> None:
    """下一帧不可见就是硬切：整帧保持本帧，不做淡出。"""
    (item,) = tweened.tween(3, 4, 0.5)
    assert item.image == "IMG_B"
    assert item.x == pytest.approx(30.0)
    assert item.alpha == pytest.approx(0.5)


def test_tween_shows_appearing_layer_after_halfway(tweened: Reanim) -> None:
    """本帧还没出现的图层，过半帧后按下一帧补上，不会整帧空白。"""
    assert tweened.tween(4, 5, 0.4) == ()
    (item,) = tweened.tween(4, 5, 0.6)
    assert item.image == "IMG_A"
    assert item.x == pytest.approx(50.0)


def test_tween_at_zero_fraction_is_exact_keyframe(tweened: Reanim) -> None:
    assert tweened.tween(1, 2, 0.0) == tweened.pose(1)
    assert tweened.tween(1, 1, 0.5) == tweened.pose(1)
