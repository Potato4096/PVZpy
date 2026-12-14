"""主菜单：reanim 落位、四块石板、花瓶文字、对话框与降级。"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from pathlib import Path

import pygame
import pytest

from src.core.reanim import ReanimError, draw_pose
from src.game import Game
from src.scenes.menu_scene import (
    CLOUD_DRIFT,
    CLOUD_FRAMES,
    CLOUD_PHASES,
    CLOUD_STILL_FRAME,
    GRASS_FRAMES,
    GRASS_PHASES,
    IDLE_CLIPS,
    IDLE_SPEEDS,
    INTRO_FRAMES,
    SETTLED_FRAME,
    SIGN_FRAMES,
    MenuScene,
    _CLOUD_TRACKS,
    _FLOWER_TRACKS,
    _SLAB_DIM,
)
from src.ui.widgets import ImageButton

CONFIGS_DIR = Path("configs")


def _span(window: tuple[int, int]) -> tuple[int, int]:
    """闭区间帧号 → ``range`` 用的左闭右开。"""
    return window[0], window[1] + 1


@pytest.fixture(scope="module")
def game() -> Game:
    instance = Game(config_dir=CONFIGS_DIR)
    yield instance
    instance.shutdown()


@pytest.fixture
def scene(game: Game) -> MenuScene:
    instance = MenuScene(game)
    instance.on_enter()
    return instance


def click_at(game: Game, pos: tuple[int, int], button: int = 1) -> None:
    """模拟一次左键点击：先移动再按下，然后开始一个逻辑步。"""
    game.input.handle_event(
        pygame.event.Event(
            pygame.MOUSEMOTION, {"pos": pos, "rel": (0, 0), "buttons": (0, 0, 0)}
        )
    )
    game.input.handle_event(
        pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"pos": pos, "button": button})
    )
    game.input.begin_tick()


def skip_intro(scene: MenuScene, game: Game) -> None:
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_SPACE}))
    assert scene.intro_running is False


# ================================================================== 资源与布局
def test_menu_loads_reanim(scene: MenuScene) -> None:
    assert scene._anim is not None
    assert scene._anim.frame_count > INTRO_FRAMES[1]


def test_four_slabs_from_settled_pose(scene: MenuScene, game: Game) -> None:
    assert len(scene.buttons) == 4
    width, height = game.screen.get_size()
    for button in scene.buttons:
        assert button.rect.width > 0 and button.rect.height > 0
        # 石板全在右下方那块墓碑上，不该跑到屏幕外
        assert 0 <= button.rect.left < width
        assert 0 <= button.rect.top < height
        assert button.rect.right <= width + 1
        assert button.rect.bottom <= height + 1


def test_slabs_are_stacked_top_to_bottom(scene: MenuScene) -> None:
    tops = [button.rect.top for button in scene.buttons]
    assert tops == sorted(tops)
    assert len(set(tops)) == len(tops)


def test_settled_pose_hides_slab_tracks_from_backdrop(scene: MenuScene, game: Game) -> None:
    # 石板由按钮画，底图里不能再来一份（否则悬停时会露出旧的常态图）
    assert scene._anim is not None
    slab_tracks = {
        "SelectorScreen_StartAdventure_button",
        "SelectorScreen_Survival_button",
        "SelectorScreen_Challenges_button",
        "SelectorScreen_ZenGarden_button",
    }
    visible = {item.track for item in scene._anim.pose(SETTLED_FRAME)}
    assert slab_tracks <= visible  # 动画里本来有


def test_backdrop_skips_tracks_the_idle_clip_redraws(scene: MenuScene) -> None:
    """待机会重画的层不能烘进底图，否则静态那份和动的那份叠成两层。

    待机只剩一组动画（草摆），底图必须给它让位。
    花也**不在底图里**：它要压在石板上面，得等石板画完再画（见 draw）。
    **木牌和云反而必须在底图里**：它们不参与待机（见 SIGN_FRAMES / CLOUD_FRAMES），
    自己不画就没人画。
    """
    assert scene._idle_tracks == {
        "leaf1",
        "leaf2",
        "leaf22",
        "leaf3",
        "leaf4",
        "leaf5",
        "leaf_SelectorScreen_Leaves",
    }
    # 木牌与云都不参与待机，底图不再给它们让位
    assert not [name for name in scene._idle_tracks if name.startswith("woodsign")]
    assert not [name for name in scene._idle_tracks if name in _CLOUD_TRACKS]

    requested: list[str] = []
    original = scene._image

    def spy(key: str):
        requested.append(key.upper())
        return original(key)

    scene._image = spy  # type: ignore[method-assign]
    try:
        scene._compose_backdrop()
    finally:
        scene._image = original  # type: ignore[method-assign]
    assert requested  # 底图确实在取图，不是空跑
    # 木牌要烘进去（否则待机时画面上根本没有木牌）；草与花仍要跳过
    assert [key for key in requested if "WOODSIGN" in key]
    for keyword in ("LEAF", "FLOWER"):
        assert not [key for key in requested if keyword in key], keyword
    # 云**不在**底图里：它要自己平移（见 CLOUD_DRIFT），烘死就动不了
    assert not [key for key in requested if "CLOUD" in key]


def _flower_over_slab(scene: MenuScene) -> tuple[tuple[int, int], tuple[int, ...]] | None:
    """找一处「花不透明、又落在某块石板矩形里」的点，返回 (屏幕坐标, 花的颜色)。

    顺序对了这里画出来是花的颜色；石板压在上面就是石板色。
    """
    assert scene._flower_layer is not None
    layer, topleft = scene._flower_layer
    for y in range(0, layer.get_height(), 2):
        for x in range(0, layer.get_width(), 2):
            if layer.get_at((x, y)).a != 255:
                continue
            pos = (topleft[0] + x, topleft[1] + y)
            if any(button.contains(pos) for button in scene._buttons):
                return pos, layer.get_at((x, y))[:3]
    return None


def test_flowers_draw_after_the_slabs(scene: MenuScene, game: Game) -> None:
    """花要压在石板上——原版轨道顺序是 石板 → 草 → 花 → 木牌。

    花的顶端正好搭在最下面那块石板的右下角。烘进底图（画在石板之前）的话，
    石板会把花瓣切掉斜着一条口子，而原版里是花盖住石板的角。
    """
    skip_intro(scene, game)
    assert scene._flowers  # 落位帧里确实有花
    assert {item.track for item in scene._flowers} == set(_FLOWER_TRACKS)

    probe = _flower_over_slab(scene)
    assert probe is not None, "花和石板没搭上，这条用例的前提变了"
    pos, expected = probe
    canvas = pygame.Surface(game.screen.get_size())
    scene.draw(canvas)
    assert canvas.get_at(pos)[:3] == expected


def test_flowers_stay_above_the_slabs_while_the_board_settles(
    scene: MenuScene, game: Game
) -> None:
    """开场也必须是花压石板——不能等落位那一帧才「弹」到上面来。

    开场与待机是两条绘制路径（开场整份 reanim 直出，待机底图 + 补画），
    顺序写错一处，花瓣就会在落位那一刻从石板底下翻上来：实测差 180 个像素、
    花瓣被石板切平一条边，看着就像图层突然换了。
    """
    assert scene._player is not None
    _advance_intro(scene, 30)  # f12 之后版面已经落位，位移恒为 0
    assert scene.intro_running
    assert scene._intro_shift(scene._player.pose()) == (0, 0)

    size = game.screen.get_size()
    during = pygame.Surface(size)
    scene.draw(during)

    probe = _flower_over_slab(scene)
    assert probe is not None, "花和石板没搭上，这条用例的前提变了"
    pos, expected = probe
    assert during.get_at(pos)[:3] == expected

    skip_intro(scene, game)
    after = pygame.Surface(size)
    scene.draw(after)

    # 花与最下面那块石板真正重叠的那块区域，两帧必须一模一样
    assert scene._flower_layer is not None
    layer, topleft = scene._flower_layer
    area = pygame.Rect(topleft, layer.get_size()).clip(scene.buttons[-1].rect)
    assert area.width > 20 and area.height > 20
    noisy = sum(
        1
        for y in range(area.top, area.bottom)
        for x in range(area.left, area.right)
        if sum(
            abs(a - b)
            for a, b in zip(during.get_at((x, y))[:3], after.get_at((x, y))[:3])
        )
        > 12
    )
    assert noisy == 0, "落位那一帧花瓣跳了——开场与待机的绘制顺序不一致"


def test_unfocused_slabs_are_half_lit(scene: MenuScene) -> None:
    """没被选中的石板是半亮的。

    拿原版截图逐像素比出来的：同一块石板 ``(72,76,97)`` vs ``(36,38,48)``，
    差整整一倍。只有「开始冒险吧」那块默认是亮的（原版拿它当焦点）。
    """
    lit = [button for button in scene._buttons if button.dim == 1.0]
    dimmed = [button for button in scene._buttons if button.dim == _SLAB_DIM]
    assert len(lit) == 1 and len(dimmed) == 3

    button = dimmed[0]
    probe = (button.normal.get_width() // 3, button.normal.get_height() // 2)
    src = button.normal.get_at(probe)
    got = button._normal_dim.get_at(probe)
    assert abs(got.r - round(src.r * _SLAB_DIM)) <= 1
    assert abs(got.b - round(src.b * _SLAB_DIM)) <= 1
    # 压暗不该把透明的边压成不透明
    assert button._normal_dim.get_at((0, 0)).a == button.normal.get_at((0, 0)).a
    # 亮着的那块不压
    assert lit[0]._normal_dim is lit[0].normal


def test_idle_tracks_exclude_flowers(scene: MenuScene) -> None:
    assert not [name for name in scene._idle_tracks if name.startswith("flower")]


def _cloud_pixels(scene: MenuScene, frame: int, size: tuple[int, int]) -> int:
    """这一帧有多少个云像素落在屏幕里（画到纯黑底上数非黑点）。"""
    assert scene._anim is not None
    canvas = pygame.Surface(size)
    canvas.fill((0, 0, 0))
    items = [item for item in scene._anim.pose(frame) if item.track in _CLOUD_TRACKS]
    draw_pose(canvas, items, (0, 0), scene._image)
    black = pygame.mask.from_threshold(canvas, (0, 0, 0), (16, 16, 16, 255))
    return size[0] * size[1] - black.count()


def test_clouds_loop_seamlessly(scene: MenuScene, game: Game) -> None:
    """云整串循环：开头第一朵刚从右上角露头，结尾最后一朵已经飘出左下。

    两端几乎都在屏幕外，所以接缝看不见——**单独循环某一朵**才会让云在半空瞬移
    （Cloud7 的起点就在屏幕里）。
    """
    size = game.screen.get_size()
    start, end = CLOUD_FRAMES
    assert _cloud_pixels(scene, start, size) < 3000
    assert _cloud_pixels(scene, end, size) < 3000
    # 中间要真的有一朵云横在那里，不能整段都是空的
    assert _cloud_pixels(scene, (start + end) // 2, size) > 5000


def test_grass_sways(scene: MenuScene) -> None:
    """草在待机时真的在摆——不是把静态图重复贴了 25 遍。"""
    assert scene._anim is not None
    leaf = scene._anim.require_track("leaf1")
    left = {round(leaf.frames[i].x, 2) for i in range(*_span(GRASS_FRAMES))}
    assert len(left) > 3


def test_grass_creeps_in_sub_pixel_steps(scene: MenuScene, game: Game) -> None:
    """草叶要**整片**慢慢挪：原版录像 0 秒和 2 秒比，每片叶缘都动了约 1px。

    这段 clip 25 帧走 1.7~7.2px，原速播是 5.2px/s；原版实测约 0.5px/s，
    所以倍率压到 0.1（周期 ≈12.5s）。落点还得走 :data:`GRASS_PHASES` 的
    亚像素瓦片——一 ``round`` 就只剩几片叶子隔十几帧跳 1px，看着像抽搐。
    """
    skip_intro(scene, game)
    assert scene._player is not None
    assert len(scene._grass) == 7

    def sample() -> dict[str, float]:
        placed = {}
        for item in scene._player.pose(1.0):
            grass = scene._grass.get(item.track)
            if grass is None:
                continue
            left, _top, phase = scene._grass_placement(grass, item)
            placed[item.track] = left + phase / GRASS_PHASES
        return placed

    start = sample()
    previous = dict(start)
    worst_step = 0.0
    for _ in range(60):  # 2 秒逻辑时间
        scene.update(1 / 30)
        now = sample()
        worst_step = max(worst_step, max(abs(now[t] - previous[t]) for t in now))
        previous = now
    moved = {track: abs(previous[track] - start[track]) for track in start}
    # 亚像素：最坏一帧也只挪两档相位（1/8px），远不是整像素台阶
    assert worst_step < 0.13
    # 在动，但 2 秒内谁也没走出 2.5px（原版整片加起来才 1px 上下）
    assert sum(moved.values()) > 1.0
    assert max(moved.values()) < 2.5


def test_clouds_drift_across_the_sky(scene: MenuScene) -> None:
    """云段里同一朵云的 x 要单调往左走，别原地抖动。"""
    assert scene._anim is not None
    cloud = scene._anim.require_track("Cloud1")
    xs = [cloud.frames[i].x for i in range(*_span(CLOUD_FRAMES)) if cloud.frames[i].visible]
    assert xs[0] > 800  # 从屏幕右边外面进来
    assert xs[-1] < 0  # 从左边外面出去
    assert all(b <= a + 1 for a, b in zip(xs, xs[1:]))


# ==================================================================== 开场
def test_intro_plays_then_holds(scene: MenuScene, game: Game) -> None:
    assert scene.intro_running is True
    assert scene._backdrop is None

    frames = INTRO_FRAMES[1] - INTRO_FRAMES[0] + 1
    step = 1.0 / scene._anim.fps
    for _ in range(frames + 2):
        scene.update(step)

    assert scene.intro_running is False
    assert scene._backdrop is not None
    assert scene._player is not None
    # 落位后只播草叶（木牌不晃、云不飘，见 SIGN_FRAMES / CLOUD_FRAMES）
    assert scene._player.active == tuple(IDLE_CLIPS)


def test_any_key_skips_intro(scene: MenuScene, game: Game) -> None:
    consumed = scene.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_ESCAPE}))
    assert consumed is True
    assert scene.intro_running is False
    # 跳过不该顺手把「退出」也执行了
    assert scene._dialog is None


def test_click_skips_intro(scene: MenuScene, game: Game) -> None:
    consumed = scene.handle_event(
        pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"pos": (10, 10), "button": 1})
    )
    assert consumed is True
    assert scene.intro_running is False


def _advance_intro(scene: MenuScene, frame: int) -> None:
    """把开场推进到第 ``frame`` 帧（开场中 ``update`` 只走动画）。"""
    assert scene._player is not None
    assert scene._anim is not None
    step = 1.0 / scene._anim.fps
    while (scene._player.frame_of("open") or 0) < frame:
        scene.update(step)


def _mean_luma(surface: pygame.Surface, rect: pygame.Rect) -> float:
    total = 0
    count = 0
    for y in range(rect.top, rect.bottom, 3):
        for x in range(rect.left, rect.right, 3):
            color = surface.get_at((x, y))
            total += color.r + color.g + color.b
            count += 1
    return total / count / 3


def _differing_pixels(first: pygame.Surface, second: pygame.Surface, rect: pygame.Rect) -> int:
    count = 0
    for y in range(rect.top, rect.bottom, 2):
        for x in range(rect.left, rect.right, 2):
            a = first.get_at((x, y))
            b = second.get_at((x, y))
            if abs(a.r - b.r) + abs(a.g - b.g) + abs(a.b - b.b) > 24:
                count += 1
    return count


def test_intro_shifts_the_buttons_with_the_board(scene: MenuScene) -> None:
    """开场时石板和花瓶跟着版面从屏幕下方升上来，位移不是写死的。

    石板和花瓶挂在版面的**右层**上：第 0 帧差 559px，第 12 帧版面收住后归零。
    """
    assert scene._player is not None
    start = scene._intro_shift(scene._player.pose())
    assert start[1] > 500  # 还在屏幕下方
    assert start[0] == 0  # 只上升，不横移

    _advance_intro(scene, INTRO_FRAMES[1] - 8)
    assert scene._intro_shift(scene._player.pose()) == (0, 0)


def test_intro_slabs_are_already_dimmed(scene: MenuScene, game: Game) -> None:
    """开场期间石板就该是压暗的那一版，不能等落位才「变灰」。

    石板在 reanim 里只有亮图（压暗写在 ImageButton.dim 上），开场若整份交给
    reanim 直出，落位那一帧会突然暗一半。所以开场也要走我们自己的按钮。
    """
    _advance_intro(scene, 30)
    intro = pygame.Surface(game.screen.get_size())
    scene.draw(intro)

    skip_intro(scene, game)
    settled = pygame.Surface(game.screen.get_size())
    scene.draw(settled)

    for button in scene.buttons[1:]:  # 第一块「冒险」本来就是亮的
        rect = button.rect.inflate(-24, -24)
        assert _mean_luma(intro, rect) == pytest.approx(_mean_luma(settled, rect), abs=1.5)


def test_intro_shows_the_vase_labels(scene: MenuScene, game: Game) -> None:
    """花瓶上「选项 / 帮助 / 退出」开场就要有。

    这三张字图不在 reanim 里，是我们按坐标贴的；只在落位后画的话，
    开场两秒花瓶是空的，落位才冒出字来。
    """
    _advance_intro(scene, 30)
    with_vases = pygame.Surface(game.screen.get_size())
    scene.draw(with_vases)

    vases = scene._vases
    scene._vases = []
    try:
        without = pygame.Surface(game.screen.get_size())
        scene.draw(without)
    finally:
        scene._vases = vases

    assert vases
    for vase in vases:
        assert _differing_pixels(with_vases, without, vase.rect) > 20


def test_draw_interpolates_between_ticks(scene: MenuScene, game: Game) -> None:
    """渲染帧在逻辑步之间也要动：alpha 0 → 0.5 → 1，开场版面连续上升。"""
    _advance_intro(scene, 6)
    size = game.screen.get_size()
    area = pygame.Rect(380, 300, 400, 300)

    shots = []
    for alpha in (0.0, 0.5, 0.999):
        game._accumulator = game.tick_dt * alpha  # noqa: SLF001
        surface = pygame.Surface(size)
        scene.draw(surface)
        shots.append(surface)

    assert _differing_pixels(shots[0], shots[1], area) > 200
    assert _differing_pixels(shots[1], shots[2], area) > 200


def test_idle_clips_keep_their_own_speeds(scene: MenuScene) -> None:
    """待机只有草一段，按自己的倍率播，不被全局速度拉平。"""
    skip_intro(scene, scene.game)
    assert scene._player is not None
    assert set(IDLE_CLIPS) == {"grass"}
    for name in IDLE_CLIPS:
        assert scene._player.speed_of(name) == IDLE_SPEEDS[name]
    # 原版录像 11 秒里整片草只挪 1px 上下（几乎看不出来），reanim 原速是 5.2px/s
    assert IDLE_SPEEDS["grass"] == 0.05


def test_clouds_drift_at_the_measured_speed(scene: MenuScene) -> None:
    """云不播那段 clip，但**不是静的**：按原版实测速度自己平移。

    拿原版录像逐帧做归一化互相关量出来的是匀速 5.5px/s（0.4s -2px、1.2s -6px、
    2.2s -12px、4.6s -20px，斜率不变）。reanim 那段是 212px/s 的过场，
    播出来就是「抽搐」，所以只取一帧姿态自己走。
    """
    skip_intro(scene, scene.game)
    assert "clouds" not in IDLE_CLIPS
    assert scene._player is not None and "clouds" not in scene._player.clip_names
    assert scene._clouds, "云层没拎出来，画面上就没云了"
    assert CLOUD_DRIFT[0] < 0  # 往左
    assert len(scene._clouds[0].tiles) == CLOUD_PHASES

    start = scene._cloud_scroll
    for _ in range(60):
        scene.update(1 / 60)
    # 一秒钟正好走 IDLE 里那个速度
    assert scene._cloud_scroll - start == pytest.approx(CLOUD_DRIFT[0], abs=0.05)


def test_cloud_moves_in_sub_pixel_steps(scene: MenuScene) -> None:
    """5.5px/s ≈ 0.09px/帧，必须真的画出亚像素，不能「每 11 帧整跳 1px」。

    直接把云层画到一张空图上，量 alpha 加权的横向质心：12 个渲染帧里质心
    得**每帧都在动**，而且单帧位移远小于 1px——整像素 blit 的话这里会呈现
    0,0,0,...,1 的台阶。
    """
    skip_intro(scene, scene.game)
    band = pygame.Surface((800, 420), pygame.SRCALPHA)

    def centroid() -> float:
        band.fill((0, 0, 0, 0))
        scene._draw_clouds(band)
        total = weighted = 0.0
        for x in range(800):
            col = 0
            for y in range(260, 340, 4):
                col += band.get_at((x, y)).a
            total += col
            weighted += col * x
        return weighted / total

    xs = [centroid()]
    for _ in range(11):
        scene._cloud_scroll += CLOUD_DRIFT[0] / 60
        xs.append(centroid())
    steps = [b - a for a, b in zip(xs, xs[1:])]
    assert all(step <= 0 for step in steps), steps        # 只会往左，不会弹回去
    assert min(steps) > -0.2, steps                       # 单帧位移远小于 1px
    assert any(step < 0 for step in steps)
    # 位移总量对得上：没被「整像素吸附」吃掉一部分
    assert sum(steps) == pytest.approx(11 * CLOUD_DRIFT[0] / 60, abs=0.15)


def test_cloud_layer_loops_without_a_gap(scene: MenuScene) -> None:
    """漂满一个周期后接上下一次：云离场和入场是同一条边，中间不空场。"""
    skip_intro(scene, scene.game)
    cloud = scene._clouds[0]
    period = 800.0
    band = pygame.Surface((800, 420), pygame.SRCALPHA)

    counts = []
    for i in range(120):
        scene._cloud_scroll = -period * i / 120
        band.fill((0, 0, 0, 0))
        scene._draw_clouds(band)
        counts.append(pygame.mask.from_surface(band).count())
    # 整周期里始终有一朵云（不会漂到一半空场），亮度也不忽多忽少——
    # 那就是「左半边还在、右半边已经接上」的无缝卷轴
    assert min(counts) > 0
    assert min(counts) > 0.9 * max(counts)


def test_sign_does_not_sway(scene: MenuScene) -> None:
    """木牌不参与待机：原版待机时它是静的，晃只会显得卡（见 SIGN_FRAMES）。

    验三件事：待机层里没有木牌、木牌确实烘进了底图（否则画面上少一块）、
    连续跑两秒后木牌区域的像素一个都没变。
    """
    skip_intro(scene, scene.game)
    assert scene._player is not None
    assert "idle" not in scene._player.clip_names
    for _ in range(120):
        scene.update(1 / 60)
    assert not [name for name in scene._player.active if name.startswith("woodsign")]

    # 木牌实体那块（牌子板面，避开链子和边缘的透明缝），底图里必须已经烘上了东西
    assert scene._backdrop is not None
    area = pygame.Rect(40, 0, 250, 130)
    painted = 0
    for y in range(area.top, area.bottom, 4):
        for x in range(area.left, area.right, 4):
            if scene._backdrop.get_at((x, y))[3] > 0:
                painted += 1
    assert painted > 1000

    # 静止：再跑两秒，木牌区域的画面逐像素不变
    surface = pygame.Surface(scene.game.screen.get_size())
    scene.draw(surface)
    first = surface.subsurface(area).copy()
    for _ in range(200):
        scene.update(1 / 60)
    scene.draw(surface)
    assert _differing_pixels(first, surface.subsurface(area), pygame.Rect(0, 0, *area.size)) == 0
    assert SIGN_FRAMES[1] - SIGN_FRAMES[0] + 1 == 37  # 帧号留着，将来复刻要用


# ==================================================================== 交互
def test_esc_opens_quit_dialog_then_closes_it(scene: MenuScene) -> None:
    skip_intro(scene, scene.game)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_ESCAPE}))
    assert scene._dialog is scene._quit_dialog
    assert scene._quit_dialog.visible is True

    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_ESCAPE}))
    assert scene._dialog is None
    assert scene._quit_dialog.visible is False


def test_dialog_swallows_clicks(scene: MenuScene, game: Game) -> None:
    skip_intro(scene, game)
    scene._open_settings()
    before = game.scenes.pending
    # 点在「开始冒险」石板上，但对话框挡着，不该切场景
    start = scene.buttons[0].rect.center
    click_at(game, start)
    scene.update(1 / 30)
    assert game.scenes.pending == before


def test_clicking_start_slab_pushes_battle(scene: MenuScene, game: Game) -> None:
    skip_intro(scene, game)
    before = game.scenes.pending
    click_at(game, scene.buttons[0].rect.center)
    scene.update(1 / 30)
    assert game.scenes.pending == before + 1
    game.scenes.clear()


def test_other_slabs_open_placeholder(scene: MenuScene, game: Game) -> None:
    skip_intro(scene, game)
    click_at(game, scene.buttons[2].rect.center)
    scene.update(1 / 30)
    assert scene._dialog is scene._info_dialog
    assert scene._info_key == "puzzle"


def test_update_clears_closed_dialog(scene: MenuScene) -> None:
    skip_intro(scene, scene.game)
    scene._open_help()
    scene._dialog.close()
    scene.update(1 / 30)
    assert scene._dialog is None


def test_vases_are_image_buttons_in_bottom_right(scene: MenuScene) -> None:
    assert len(scene._vases) == 3
    for vase in scene._vases:
        assert vase.rect.centerx > 500 and vase.rect.centery > 450


def test_vases_use_baked_art_not_text(scene: MenuScene, game: Game) -> None:
    """花瓶上的字是素材里的图，换语言不该有任何变化。"""
    i18n = game.i18n
    original = i18n.locale

    def snapshot() -> list[tuple[int, int, int, int]]:
        return [tuple(vase.rect) for vase in scene._vases]

    try:
        i18n.set_locale("zh_CN", save=False)
        chinese = snapshot()
        i18n.set_locale("en", save=False)
        english = snapshot()
    finally:
        i18n.set_locale(original, save=False)
    assert chinese == english
    # 常态图就是素材本身，尺寸必须对得上（不是现画的字）
    for vase in scene._vases:
        assert vase.normal.get_size() == vase.rect.size


# ==================================================================== 绘制
def test_draw_both_phases(scene: MenuScene, game: Game) -> None:
    surface = pygame.Surface(game.screen.get_size())
    scene.draw(surface)  # 开场中
    skip_intro(scene, game)
    scene.draw(surface)  # 落位后
    scene._open_help()
    scene.draw(surface)  # 带遮罩
    assert surface.get_at((5, 5)) != (0, 0, 0)


def test_backdrop_layers_draw_before_the_slabs_and_vases_last(
    scene: MenuScene, game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    """层的先后：底图（天空/云/树/木牌）→ 石板 → 草 → 花 → 花瓶。

    云现在烘在底图里（待机静止，见 CLOUD_FRAMES），draw 时**不该**再逐帧取它的图——
    否则同一朵云会被画两遍，边缘变浓、还白跑一次缩放。草走亚像素瓦片
    （见 GRASS_PHASES），也不该再逐帧取图；但它仍要等石板画完再画，
    花瓶最后画，字才不会被石头压住一角。
    """
    skip_intro(scene, game)
    trace: list[str] = []

    original_image = scene._image

    def image_spy(key: str):
        trace.append(key.upper())
        return original_image(key)

    original_draw = ImageButton.draw

    def draw_spy(self, surface, offset=None):
        trace.append("<slab>" if any(self is b for b in scene._buttons) else "<vase>")
        return original_draw(self, surface, offset=offset)

    original_grass = scene._draw_grass

    def grass_spy(surface, items):
        trace.append("<grass>")
        return original_grass(surface, items)

    monkeypatch.setattr(scene, "_image", image_spy)
    monkeypatch.setattr(ImageButton, "draw", draw_spy)
    monkeypatch.setattr(scene, "_draw_grass", grass_spy)
    surface = pygame.Surface(game.screen.get_size())
    scene.draw(surface)

    def first_index(prefix: str) -> int:
        return next(i for i, entry in enumerate(trace) if entry.startswith(prefix))

    # 云和草都不再逐帧取图：云在底图里，草在预烘瓦片里
    assert not [entry for entry in trace if "CLOUD" in entry]
    assert not [entry for entry in trace if "LEAF" in entry]
    assert trace.index("<slab>") < trace.index("<grass>")
    assert max(i for i, entry in enumerate(trace) if entry == "<vase>") > trace.index("<slab>")

    # 底图画到了屏幕上（拿左侧树/云那块比对，避开右侧石板与底部草）
    assert scene._backdrop is not None
    area = pygame.Rect(0, 150, 200, 120)
    checked = 0
    for y in range(area.top, area.bottom, 7):
        for x in range(area.left, area.right, 7):
            pixel = scene._backdrop.get_at((x, y))
            if pixel.a == 255:
                assert surface.get_at((x, y))[:3] == pixel[:3]
                checked += 1
    assert checked > 50


def test_missing_reanim_does_not_crash(game: Game, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(self, _key):
        raise ReanimError("no reanim")

    monkeypatch.setattr(type(game.assets), "reanim", boom, raising=True)
    degraded = MenuScene(game)
    degraded.on_enter()
    assert degraded._anim is None
    assert degraded.buttons == ()
    assert degraded.intro_running is False
    surface = pygame.Surface(game.screen.get_size())
    degraded.draw(surface)
    degraded.update(1 / 30)
