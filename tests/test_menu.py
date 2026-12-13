"""主菜单：reanim 落位、四块石板、花瓶文字、对话框与降级。"""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from pathlib import Path

import pygame
import pytest

from src.core.reanim import ReanimError
from src.game import Game
from src.scenes.menu_scene import (
    IDLE_FRAMES,
    INTRO_FRAMES,
    SETTLED_FRAME,
    MenuScene,
)

CONFIGS_DIR = Path("configs")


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
    """木牌既在底图里又在待机动画里，会摆出双层重影——底图必须让位。

    待机那段位移只有几像素，抠不出「大偏移」这种显眼证据，但边缘会糊成双线，
    所以直接盯「底图请求了哪些图」：木牌那三张不该出现在合成里。
    """
    assert scene._idle_tracks == {"woodsign1", "woodsign2", "woodsign3"}
    requested: list[str] = []
    original = scene._image

    def spy(key: str):
        requested.append(key)
        return original(key)

    scene._image = spy  # type: ignore[method-assign]
    try:
        scene._compose_backdrop()
    finally:
        scene._image = original  # type: ignore[method-assign]
    assert requested  # 底图确实在取图，不是空跑
    assert not [key for key in requested if "WOODSIGN" in key.upper()]


def test_player_name_follows_sign_sway(scene: MenuScene) -> None:
    """名字画在牌子凹槽里，牌一晃字不能留在原地。"""
    skip_intro(scene, scene.game)
    seen: set[tuple[int, int]] = set()
    for _ in range(120):
        scene.update(1 / 60)
        dx, dy = scene._name_shift()
        seen.add((round(dx), round(dy)))
    assert len(seen) > 1  # 名字的位置跟着木牌在动
    # 摆幅就几像素：跑偏说明取错了轨道
    assert all(abs(dx) <= 6 and abs(dy) <= 6 for dx, dy in seen)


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
    assert scene._player.active == ("idle",)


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


def test_idle_loops_sign_sway(scene: MenuScene) -> None:
    skip_intro(scene, scene.game)
    assert scene._player is not None
    assert scene._player.frame_of("idle") is not None
    for _ in range(200):
        scene.update(1 / 60)
    # 木牌那层一直在，不会播完自己消失
    frame = scene._player.frame_of("idle")
    assert frame is not None
    assert 0 <= frame < IDLE_FRAMES[1] - IDLE_FRAMES[0] + 1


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


def test_player_name_falls_back_to_login(game: Game) -> None:
    degraded = MenuScene(game)
    settings = game.configs.try_get_config("settings")
    assert settings is not None
    settings.set("player.name", "Narrator")
    try:
        assert degraded._player_name() == "Narrator"
    finally:
        settings.set("player.name", "")
    assert degraded._player_name() != "Narrator"
