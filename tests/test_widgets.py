"""UI 控件：断行、按钮交互、容器布局、对话框模态、吐司队列。"""

from __future__ import annotations

from types import SimpleNamespace

import pygame
import pytest

from src.core.input import InputState
from src.core.text import TextRenderer
from src.ui.widgets import (
    Button,
    Checkbox,
    Dialog,
    ImageButton,
    Label,
    Panel,
    Row,
    Slider,
    Theme,
    Toast,
    wrap_text,
)


class FakeGame:
    """控件只用到 ui_font / text / screen / i18n / audio 五样东西。"""

    def __init__(self, size: tuple[int, int] = (800, 600)) -> None:
        pygame.font.init()
        self.screen = pygame.Surface(size)
        self.text = TextRenderer()
        self.i18n = SimpleNamespace(locale="zh_CN")
        self.audio = SimpleNamespace(play_sound=lambda *args, **kwargs: None)
        self._fonts: dict[int, pygame.font.Font] = {}

    def ui_font(self, size: int) -> pygame.font.Font:
        font = self._fonts.get(size)
        if font is None:
            font = pygame.font.Font(None, size)
            self._fonts[size] = font
        return font


@pytest.fixture
def game() -> FakeGame:
    return FakeGame()


def press_at(state: InputState, pos: tuple[int, int], button: int = 1) -> None:
    state.handle_event(pygame.event.Event(pygame.MOUSEMOTION, {"pos": pos, "rel": (0, 0), "buttons": (0, 0, 0)}))
    state.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"pos": pos, "button": button}))
    state.begin_tick()


# ================================================================== wrap_text
def test_wrap_text_breaks_by_pixel_width(game: FakeGame) -> None:
    font = game.ui_font(20)
    # 默认字体没有汉字字形，用拉丁字符测断行逻辑本身
    rows = wrap_text(font, "abcdefghijklmnop", 50)
    assert len(rows) > 1
    assert "".join(rows) == "abcdefghijklmnop"
    assert all(font.size(row)[0] <= 50 for row in rows)


def test_wrap_text_keeps_blank_lines_and_short_text(game: FakeGame) -> None:
    font = game.ui_font(20)
    assert wrap_text(font, "a\n\nb", 400) == ["a", "", "b"]
    assert wrap_text(font, "短", 400) == ["短"]
    # 非正宽度：不换行，原样返回
    assert wrap_text(font, "a\nb", 0) == ["a", "b"]


# =================================================================== Button
def test_button_triggers_on_click_inside(game: FakeGame) -> None:
    clicks: list[str] = []
    button = Button(game, "开始", on_click=lambda: clicks.append("hit"))
    button.move_to((100, 100))

    state = InputState()
    press_at(state, button.rect.center)
    assert button.update(state) is True
    assert clicks == ["hit"]
    assert button.hovered is True


def test_button_ignores_clicks_outside(game: FakeGame) -> None:
    clicks: list[str] = []
    button = Button(game, "开始", on_click=lambda: clicks.append("hit"))
    button.move_to((100, 100))

    state = InputState()
    press_at(state, (5, 5))
    assert button.update(state) is False
    assert clicks == []
    assert button.hovered is False


def test_button_disabled_does_nothing(game: FakeGame) -> None:
    clicks: list[str] = []
    button = Button(game, "开始", on_click=lambda: clicks.append("hit"))
    button.move_to((100, 100))
    button.enabled = False

    state = InputState()
    press_at(state, button.rect.center)
    assert button.update(state) is False
    assert clicks == []


def test_button_accepts_callable_label(game: FakeGame) -> None:
    current = {"text": "开始"}
    button = Button(game, lambda: current["text"])
    assert Button._resolve(button.label) == "开始"
    current["text"] = "Start"
    assert Button._resolve(button.label) == "Start"

    surface = pygame.Surface((400, 200))
    button.move_to((10, 10))
    button.draw(surface)  # 切语言后重绘不崩


def test_button_measure_is_configured_size(game: FakeGame) -> None:
    button = Button(game, "x", size=(180, 40))
    assert button.measure() == (180, 40)
    assert button.rect.size == (180, 40)


# ==================================================================== Label
def test_label_measure_and_wrap(game: FakeGame) -> None:
    label = Label(game, "一行", font_size=20)
    width, height = label.measure()
    assert width > 0 and height > 0

    wrapped = Label(game, "很长的文字" * 4, font_size=20, max_width=80)
    w, h = wrapped.measure()
    assert w <= 80
    assert h > game.ui_font(20).get_height()


def test_label_draws_multiline(game: FakeGame) -> None:
    surface = pygame.Surface((400, 200))
    label = Label(game, "a\nb\nc", font_size=18)
    label.layout((10, 10))
    label.draw(surface)
    assert label.rect.height >= game.ui_font(18).get_height() * 3


# ==================================================================== Panel
def test_panel_stacks_children_vertically(game: FakeGame) -> None:
    panel = Panel(game, padding=10, spacing=8)
    first = panel.add(Button(game, "一", size=(120, 40)))
    second = panel.add(Button(game, "二", size=(120, 40)))

    panel.layout((50, 50))
    assert first.rect.top == 50 + 10
    assert second.rect.top == first.rect.bottom + 8
    assert first.rect.centerx == second.rect.centerx == panel.rect.centerx


def test_panel_width_fits_widest_child(game: FakeGame) -> None:
    panel = Panel(game, padding=12, spacing=6)
    panel.add(Button(game, "a", size=(100, 30)))
    panel.add(Button(game, "b", size=(200, 30)))
    width, _ = panel.measure()
    assert width == 200 + 12 * 2


def test_panel_title_adds_height(game: FakeGame) -> None:
    plain = Panel(game, padding=10)
    plain.add(Button(game, "a", size=(100, 30)))
    titled = Panel(game, title="标题", padding=10)
    titled.add(Button(game, "a", size=(100, 30)))

    assert titled.measure()[1] > plain.measure()[1]
    assert titled.measure()[0] == plain.measure()[0]


def test_panel_forwards_clicks_to_children(game: FakeGame) -> None:
    clicks: list[str] = []
    panel = Panel(game, padding=10)
    button = panel.add(Button(game, "点我", on_click=lambda: clicks.append("ok"),
                              size=(120, 40)))
    panel.layout((100, 100))

    state = InputState()
    press_at(state, button.rect.center)
    assert panel.update(state) is True
    assert clicks == ["ok"]


# ====================================================================== Row
def test_row_lays_out_horizontally(game: FakeGame) -> None:
    row = Row(game, spacing=10)
    a = row.add(Button(game, "a", size=(80, 40)))
    b = row.add(Button(game, "b", size=(80, 40)))
    row.layout((0, 0))

    assert a.rect.left == 0
    assert b.rect.left == 80 + 10
    assert row.measure() == (80 + 10 + 80, 40)


# =================================================================== Dialog
def test_dialog_starts_hidden_and_opens_centered(game: FakeGame) -> None:
    dialog = Dialog(game, title="提示", message="确定要退出吗？")
    assert dialog.visible is False

    dialog.open()
    assert dialog.visible is True
    assert dialog.rect.center == game.screen.get_rect().center
    assert dialog.rect.width == 440


def test_dialog_is_modal(game: FakeGame) -> None:
    dialog = Dialog(game, title="提示", message="内容")
    dialog.open()
    state = InputState()
    press_at(state, (5, 5))  # 遮罩上乱点
    assert dialog.update(state) is True  # 消费掉，下层收不到

    dialog.close()
    assert dialog.update(state) is False


def test_dialog_buttons_close_by_default(game: FakeGame) -> None:
    dialog = Dialog(game, title="提示", message="内容")
    dialog.add_buttons([("确定", None), ("取消", None)])
    dialog.open()

    row = dialog.children[-1]
    assert isinstance(row, Row)
    assert row.rect.width > 0

    confirm = row.children[0]
    state = InputState()
    press_at(state, confirm.rect.center)
    dialog.update(state)
    assert dialog.visible is False


def test_dialog_custom_callback_runs(game: FakeGame) -> None:
    calls: list[str] = []
    dialog = Dialog(game, message="内容")
    dialog.add_buttons([("好的", lambda: calls.append("custom"))])
    dialog.open()

    button = dialog.children[-1].children[0]
    state = InputState()
    press_at(state, button.rect.center)
    dialog.update(state)
    assert calls == ["custom"]
    assert dialog.visible is True  # 自定义回调不自动关闭


# ==================================================================== Toast
def test_toast_expires_after_duration(game: FakeGame) -> None:
    toast = Toast(game, duration=1.0, fade=0.5)
    toast.show("阳光不足")
    assert toast.count == 1

    toast.update(0.9)
    assert toast.count == 1
    toast.update(0.7)  # 超过 1.0 + 0.5
    assert toast.count == 0


def test_toast_keeps_newest_when_overflow(game: FakeGame) -> None:
    toast = Toast(game, max_visible=2)
    toast.show("第一条")
    toast.show("第二条")
    toast.show("第三条")

    assert toast.count == 2
    assert toast._items[-1].text == "第三条"


def test_toast_draw_does_not_crash(game: FakeGame) -> None:
    toast = Toast(game)
    surface = pygame.Surface((800, 600))
    toast.draw(surface)  # 空队列直接返回

    toast.show("保存成功")
    toast.draw(surface)
    assert surface.get_at((400, 560))[:3] != (0, 0, 0)


def test_theme_defaults_are_usable() -> None:
    theme = Theme()
    assert theme.radius > 0
    assert len(theme.panel_bg) == 4


# ============================================================== ImageButton
def _plaque(size: tuple[int, int] = (120, 40)) -> pygame.Surface:
    """一块中间实、四角透明的「石板」，用来测 alpha 命中。"""
    surface = pygame.Surface(size, pygame.SRCALPHA)
    pygame.draw.ellipse(surface, (140, 140, 160, 255), surface.get_rect())
    return surface


def test_image_button_hit_test_ignores_transparent_corner(game: FakeGame) -> None:
    normal = _plaque()
    button = ImageButton(game, normal)
    button.move_to((100, 100))

    assert button.contains((160, 120)) is True  # 石板中间
    assert button.contains((102, 102)) is False  # 左上角透明
    assert button.contains((5, 5)) is False  # 完全在外面


def test_image_button_clicks_only_on_opaque_pixel(game: FakeGame) -> None:
    hits: list[str] = []
    button = ImageButton(game, _plaque(), on_click=lambda: hits.append("hit"))
    button.move_to((100, 100))

    state = InputState()
    press_at(state, (102, 102))
    assert button.update(state) is False
    assert hits == []

    state = InputState()
    press_at(state, (160, 120))
    assert button.update(state) is True
    assert hits == ["hit"]
    assert button.hovered is True


def test_image_button_hover_swaps_image(game: FakeGame) -> None:
    normal = _plaque()
    hover = _plaque()
    hover.fill((255, 0, 0, 0))
    pygame.draw.ellipse(hover, (240, 240, 120, 255), hover.get_rect())
    button = ImageButton(game, normal, hover)
    button.move_to((100, 100))

    surface = pygame.Surface((400, 300))
    button.draw(surface)
    assert surface.get_at((160, 120))[:3] == (140, 140, 160)

    state = InputState()
    press_at(state, (160, 120))
    button.update(state)
    button.draw(surface)
    assert surface.get_at((160, 120))[:3] == (240, 240, 120)


def test_image_button_disabled_does_nothing(game: FakeGame) -> None:
    hits: list[str] = []
    button = ImageButton(game, _plaque(), on_click=lambda: hits.append("hit"))
    button.move_to((100, 100))
    button.enabled = False

    state = InputState()
    press_at(state, (160, 120))
    assert button.update(state) is False
    assert hits == []
    assert button.hovered is False


# ================================================================= Slider
def test_slider_click_jumps_and_clamps(game: FakeGame) -> None:
    values: list[float] = []
    slider = Slider(game, 0.5, values.append, width=200)
    slider.move_to((100, 100))

    state = InputState()
    press_at(state, (110, slider.rect.centery))  # 最左端（含 8px 边距）
    slider.update(state)
    assert slider.value == pytest.approx(0.0, abs=0.05)
    assert values  # 回调被调用


def test_slider_drag_keeps_updating(game: FakeGame) -> None:
    slider = Slider(game, 0.0, width=200)
    slider.move_to((100, 100))
    state = InputState()
    press_at(state, (110, slider.rect.centery))
    slider.update(state)

    slider.set_value(0.75)
    assert slider.value == pytest.approx(0.75)
    slider.set_value(3.0)  # 夹到 1
    assert slider.value == pytest.approx(1.0)


def test_slider_draw_does_not_crash(game: FakeGame) -> None:
    slider = Slider(game, 0.3, width=180)
    slider.move_to((50, 50))
    surface = pygame.Surface((300, 120))
    slider.draw(surface)


# =============================================================== Checkbox
def test_checkbox_toggles_on_click(game: FakeGame) -> None:
    states: list[bool] = []
    box = Checkbox(game, on_toggle=states.append)
    box.move_to((40, 40))

    state = InputState()
    press_at(state, box.rect.center)
    assert box.update(state) is True
    assert box.checked is True
    assert states == [True]


def test_checkbox_draw_marks_checked(game: FakeGame) -> None:
    box = Checkbox(game, checked=False, size=24)
    box.move_to((10, 10))
    surface = pygame.Surface((60, 60))

    empty = pygame.Surface((60, 60))
    box.draw(surface)
    box.checked = True
    box.draw(surface)
    assert surface.get_at((22, 22)) != empty.get_at((22, 22))
