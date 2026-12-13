"""通用 UI 控件。

目标：**用几行代码拼出一个能点的界面**，不用每做一个菜单就手画一遍矩形。

```python
panel = Panel(game, title="设置")
panel.add(Button(game, "开始游戏", on_click=start))
panel.add(Button(game, "退出", on_click=game.quit))
panel.center_in(game.screen.get_rect())
panel.draw(surface)
```

三个约定：

- **保留模式**：控件是对象，挂在自己的 ``children`` 里，布局一次、每帧画；
  按 ``layout()`` 的位置关系排版，不需要手算坐标。
- **只吃逻辑步的输入**：``update(input_state)`` 里用 ``InputState.mouse_clicked()``，
  它已经保证「一次点击只在一个逻辑步生效」（见 ``core/input.py``）。
- **文案走 i18n**：``label`` / ``title`` / ``text`` 都可以传字符串或 ``lambda``，
  传 lambda 就能在切语言后自动取新文案，不用重建控件。

坐标一律是屏幕像素；需要居中就 ``center_in``，需要贴边就 ``move_to``。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Self

import pygame

if TYPE_CHECKING:
    from src.core.input import InputState
    from src.game import Game

__all__ = [
    "Button",
    "Checkbox",
    "Dialog",
    "ImageButton",
    "Label",
    "Panel",
    "Row",
    "Slider",
    "Theme",
    "Toast",
    "Widget",
    "wrap_text",
]

Color = tuple[int, int, int] | tuple[int, int, int, int]
#: 文案可以是成品字符串，也可以是「切语言后自动更新」的可调用对象
TextSource = str | Callable[[], str]


def wrap_text(font: pygame.font.Font, text: str, max_width: int) -> list[str]:
    """按像素宽度断行。中文按字断、英文按空格优先，超长单词才硬切。"""
    if max_width <= 0:
        return text.split("\n")

    lines: list[str] = []
    for paragraph in text.split("\n"):
        if not paragraph:
            lines.append("")
            continue
        current = ""
        for char in paragraph:
            candidate = current + char
            if current and font.size(candidate)[0] > max_width:
                # 行尾是空格就吞掉，避免下一行行首多个空格
                lines.append(current.rstrip())
                current = "" if char == " " else char
            else:
                current = candidate
        lines.append(current)
    return lines


@dataclass(frozen=True, slots=True)
class Theme:
    """配色与尺寸。换皮只改这里，控件代码不动。"""

    panel_bg: Color = (38, 46, 32, 238)
    panel_border: Color = (104, 124, 82)
    panel_title: Color = (244, 228, 158)
    button_bg: Color = (56, 68, 44)
    button_hover: Color = (94, 130, 64)
    button_disabled: Color = (44, 48, 40)
    button_border: Color = (26, 32, 20)
    text: Color = (240, 240, 232)
    text_dim: Color = (158, 164, 150)
    overlay: Color = (0, 0, 0, 150)
    toast_bg: Color = (22, 26, 20, 236)
    toast_border: Color = (110, 128, 88)
    toast_text: Color = (238, 238, 228)
    #: 滑块轨道（压暗的凹槽）与滑块三角
    track: Color = (28, 30, 40)
    track_light: Color = (150, 152, 168)
    knob: Color = (206, 208, 220)
    #: 勾选框
    check_border: Color = (24, 26, 34)
    check_mark: Color = (226, 228, 240)
    radius: int = 8
    padding: int = 16
    spacing: int = 10


DEFAULT_THEME = Theme()


class Widget:
    """控件基类：只负责位置、可见性与输入。"""

    def __init__(self, game: Game, *, theme: Theme = DEFAULT_THEME) -> None:
        self.game = game
        self.theme = theme
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.visible = True
        self.enabled = True

    # ---------------------------------------------------------------- 布局
    def measure(self, width: int | None = None) -> tuple[int, int]:
        """返回自身尺寸。容器在排版前先问一遍。"""
        return self.rect.size

    def layout(self, pos: tuple[int, int], width: int | None = None) -> None:
        """把自己摆到 ``pos``。容器控件覆写它来排版子控件。"""
        self.rect.topleft = pos

    def move_to(self, pos: tuple[int, int]) -> Self:
        self.rect.topleft = pos
        return self

    def center_in(self, rect: pygame.Rect) -> Self:
        self.rect.center = rect.center
        return self

    # ---------------------------------------------------------------- 行为
    def update(self, input_state: InputState) -> bool:
        """处理输入，返回是否消费。"""
        return False

    def draw(self, surface: pygame.Surface) -> None:
        """画到 surface 上。"""

    # ---------------------------------------------------------------- 工具
    def _font(self, size: int) -> pygame.font.Font:
        return self.game.ui_font(size)

    @staticmethod
    def _resolve(source: TextSource) -> str:
        return source() if callable(source) else source

    def _draw_text(
        self,
        surface: pygame.Surface,
        text: str,
        pos: tuple[int, int],
        color: Color,
        *,
        size: int,
        anchor: str = "topleft",
    ) -> pygame.Rect:
        return self.game.text.draw(
            surface, self._font(size), text, pos, color, anchor=anchor
        )

    def __repr__(self) -> str:
        return f"<{type(self).__name__} rect={tuple(self.rect)}>"


class Label(Widget):
    """一段文字。``max_width`` 给了就自动换行。"""

    def __init__(
        self,
        game: Game,
        text: TextSource,
        *,
        font_size: int = 22,
        color: Color | None = None,
        max_width: int | None = None,
        line_gap: int = 4,
        align: str = "left",
        theme: Theme = DEFAULT_THEME,
    ) -> None:
        super().__init__(game, theme=theme)
        self.text = text
        self.font_size = font_size
        self.color = color or theme.text
        self.max_width = max_width
        self.line_gap = line_gap
        self.align = align

    def lines(self) -> list[str]:
        content = self._resolve(self.text)
        if self.max_width is None:
            return content.split("\n")
        return wrap_text(self._font(self.font_size), content, self.max_width)

    def measure(self, width: int | None = None) -> tuple[int, int]:
        font = self._font(self.font_size)
        rows = self.lines()
        if not rows:
            return (0, 0)
        w = max(font.size(row)[0] for row in rows)
        h = len(rows) * font.get_height() + (len(rows) - 1) * self.line_gap
        return (w, h)

    def layout(self, pos: tuple[int, int], width: int | None = None) -> None:
        self.rect.size = self.measure(width)
        self.rect.topleft = pos

    def draw(self, surface: pygame.Surface) -> None:
        if not self.visible:
            return
        font = self._font(self.font_size)
        x = self.rect.left
        y = self.rect.top
        for row in self.lines():
            if self.align == "center":
                self.game.text.draw(surface, font, row, (self.rect.centerx, y), self.color, anchor="midtop")
            else:
                self.game.text.draw(surface, font, row, (x, y), self.color)
            y += font.get_height() + self.line_gap


class Button(Widget):
    """矩形按钮。按下即触发（和种植卡片一样，不等抬起）。"""

    def __init__(
        self,
        game: Game,
        label: TextSource,
        on_click: Callable[[], None] | None = None,
        *,
        size: tuple[int, int] = (220, 50),
        font_size: int = 24,
        theme: Theme = DEFAULT_THEME,
    ) -> None:
        super().__init__(game, theme=theme)
        self.label = label
        self.on_click = on_click
        self.font_size = font_size
        self.rect.size = size
        self._hover = False

    @property
    def hovered(self) -> bool:
        return self._hover

    def measure(self, width: int | None = None) -> tuple[int, int]:
        return self.rect.size

    def update(self, input_state: InputState) -> bool:
        if not (self.visible and self.enabled):
            self._hover = False
            return False

        inside = self.rect.collidepoint(input_state.mouse_pos)
        self._hover = inside
        if inside and input_state.mouse_clicked(1):
            if self.on_click is not None:
                self.on_click()
            return True
        return False

    def draw(self, surface: pygame.Surface) -> None:
        if not self.visible:
            return
        if not self.enabled:
            fill = self.theme.button_disabled
        elif self._hover:
            fill = self.theme.button_hover
        else:
            fill = self.theme.button_bg

        pygame.draw.rect(surface, fill, self.rect, border_radius=self.theme.radius)
        pygame.draw.rect(
            surface, self.theme.button_border, self.rect, 2, border_radius=self.theme.radius
        )
        self._draw_text(
            surface,
            self._resolve(self.label),
            self.rect.center,
            self.theme.text,
            size=self.font_size,
            anchor="center",
        )


class ImageButton(Widget):
    """贴图按钮：常态一张图、悬停换一张。

    原版菜单的按钮都是**画好的石板或木牌**，不是「矩形 + 文字」，
    所以这里直接吃图。命中判定走 alpha 掩膜——石板边角是透明的，
    按矩形判定会让鼠标停在空白处也能点中。

    点中会播 ``click_sound``（缺素材时静默）。
    """

    def __init__(
        self,
        game: Game,
        normal: pygame.Surface,
        hover: pygame.Surface | None = None,
        on_click: Callable[[], None] | None = None,
        *,
        click_sound: str | None = "buttonclick",
        lift: int = 0,
        alpha_hit: bool = True,
        dim: float = 1.0,
        theme: Theme = DEFAULT_THEME,
    ) -> None:
        super().__init__(game, theme=theme)
        self.normal = normal
        self.hover = hover if hover is not None else normal
        self.on_click = on_click
        self.click_sound = click_sound
        #: 悬停时整体上移几个像素，模仿原版按钮「抬起来」的手感
        self.lift = lift
        #: 命中判定是否按 alpha 掩膜。**细笔画的字图要关掉**——笔画之间全是缝，
        #: 按掩膜判定会让鼠标停在字上却点不中
        self.alpha_hit = alpha_hit
        #: 常态图的亮度倍率。原版菜单里没被选中的石板就是半亮的（见 menu_scene），
        #: 鼠标移上去换成 ``hover`` 那张亮图，对比才出得来
        self.dim = dim
        self.rect.size = normal.get_size()
        self._hover = False
        self._normal_dim = _shade(normal, dim) if dim < 1.0 else normal
        self._mask = _mask_of(normal) if alpha_hit else None
        self._hover_mask = _mask_of(self.hover) if alpha_hit and self.hover is not normal else self._mask

    @property
    def hovered(self) -> bool:
        return self._hover

    def contains(self, pos: tuple[int, int]) -> bool:
        if not self.rect.collidepoint(pos):
            return False
        if self._mask is None:
            return True
        local = (pos[0] - self.rect.left, pos[1] - self.rect.top)
        return bool(self._mask.get_at(local))

    def update(self, input_state: InputState) -> bool:
        if not (self.visible and self.enabled):
            self._hover = False
            return False

        inside = self.contains(input_state.mouse_pos)
        self._hover = inside
        if inside and input_state.mouse_clicked(1):
            if self.click_sound:
                self.game.audio.play_sound(self.click_sound)
            if self.on_click is not None:
                self.on_click()
            return True
        return False

    def draw(self, surface: pygame.Surface, *, offset: tuple[int, int] = (0, 0)) -> None:
        """画按钮。``offset`` 只挪绘制位置、不动命中矩形。

        主菜单开场要用：版面还在往上升的时候，按钮得跟着它的位移一起走，
        但命中矩形必须留在落位后的位置（开场期间本来也不响应输入）。
        """
        if not self.visible:
            return
        image = self.hover if self._hover else self._normal_dim
        lift = self.lift if self._hover else 0
        surface.blit(
            image,
            (self.rect.left + offset[0], self.rect.top + offset[1] - lift),
        )


def _shade(surface: pygame.Surface, factor: float) -> pygame.Surface:
    """按比例压暗 RGB（alpha 原样保留），返回**新的** Surface。

    原版主菜单里没被选中的石板就是半亮的：拿原版截图逐像素比，
    同一块石板 RGB 正好差一倍（``(36,38,48)`` vs ``(72,76,97)``）。
    素材里的 ``*_Button`` 图是「亮」的那一版，所以常态要先压暗，
    否则四块石板会一起发白，和墓碑的夜色对不上。
    """
    dimmed = surface.copy()
    level = max(0, min(255, round(255 * factor)))
    dimmed.fill((level, level, level), special_flags=pygame.BLEND_RGB_MULT)
    return dimmed


def _mask_of(surface: pygame.Surface) -> pygame.mask.Mask:
    """取贴图的 alpha 掩膜；整张全透明时退回「整块矩形」。"""
    mask = pygame.mask.from_surface(surface)
    if not mask.count():
        return pygame.mask.Mask(surface.get_size(), fill=True)
    return mask


class Slider(Widget):
    """横向滑块：一根压暗的细槽 + 一个三角指针。

    原版选项面板就是这个样子（没有圆钮，是个小三角）。
    按下槽内任意位置直接跳到那儿，按住拖动连续生效。
    """

    def __init__(
        self,
        game: Game,
        value: float = 0.5,
        on_change: Callable[[float], None] | None = None,
        *,
        width: int = 200,
        theme: Theme = DEFAULT_THEME,
    ) -> None:
        super().__init__(game, theme=theme)
        self.value = _clamp01(value)
        self.on_change = on_change
        self.rect.size = (width, 26)
        self._dragging = False

    def set_value(self, value: float) -> None:
        level = _clamp01(value)
        if abs(level - self.value) < 1e-6:
            return
        self.value = level
        if self.on_change is not None:
            self.on_change(level)

    # ------------------------------------------------------------------ 几何
    @property
    def _track(self) -> pygame.Rect:
        margin = 8
        return pygame.Rect(
            self.rect.left + margin,
            self.rect.centery,
            self.rect.width - margin * 2,
            1,
        )

    def _knob_x(self) -> int:
        track = self._track
        return track.left + round(track.width * self.value)

    # ------------------------------------------------------------------ 行为
    def update(self, input_state: InputState) -> bool:
        if not (self.visible and self.enabled):
            self._dragging = False
            return False

        pressed = input_state.mouse_down(1)
        if not pressed:
            self._dragging = False
            return False

        if self._dragging:
            self.set_value((input_state.mouse_pos[0] - self._track.left) / max(self._track.width, 1))
            return True

        # 按下：判定区比可见轨道宽松一点，手指/鼠标更容易抓
        grab = self.rect.inflate(0, 12)
        if grab.collidepoint(input_state.mouse_pos) and input_state.mouse_clicked(1):
            self._dragging = True
            self.set_value((input_state.mouse_pos[0] - self._track.left) / max(self._track.width, 1))
            return True
        return False

    def draw(self, surface: pygame.Surface) -> None:
        if not self.visible:
            return
        track = self._track
        # 凹槽：暗线压在上面，亮线在下沿——光从上方来
        pygame.draw.line(surface, self.theme.track, (track.left, track.top), (track.right, track.top), 3)
        pygame.draw.line(
            surface, self.theme.track_light, (track.left, track.top + 2), (track.right, track.top + 2), 1
        )

        knob_x = self._knob_x()
        base_y = track.top - 4
        tip_y = base_y - 13
        pygame.draw.polygon(
            surface,
            self.theme.knob,
            [(knob_x - 6, base_y), (knob_x + 6, base_y), (knob_x, tip_y)],
        )
        pygame.draw.polygon(
            surface,
            self.theme.check_border,
            [(knob_x - 6, base_y), (knob_x + 6, base_y), (knob_x, tip_y)],
            1,
        )


class Checkbox(Widget):
    """方形勾选框。原版选项面板里「3D 加速 / 全屏」就是它。"""

    def __init__(
        self,
        game: Game,
        checked: bool = False,
        on_toggle: Callable[[bool], None] | None = None,
        *,
        size: int = 26,
        theme: Theme = DEFAULT_THEME,
    ) -> None:
        super().__init__(game, theme=theme)
        self.checked = checked
        self.on_toggle = on_toggle
        self.rect.size = (size, size)

    def update(self, input_state: InputState) -> bool:
        if not (self.visible and self.enabled):
            return False
        if self.rect.collidepoint(input_state.mouse_pos) and input_state.mouse_clicked(1):
            self.toggle()
            return True
        return False

    def toggle(self) -> None:
        self.checked = not self.checked
        if self.game is not None:
            self.game.audio.play_sound("buttonclick")
        if self.on_toggle is not None:
            self.on_toggle(self.checked)

    def draw(self, surface: pygame.Surface) -> None:
        if not self.visible:
            return
        rect = self.rect
        pygame.draw.rect(surface, (22, 24, 32), rect)
        pygame.draw.rect(surface, self.theme.track_light, rect.inflate(-2, -2), 1)
        pygame.draw.rect(surface, self.theme.check_border, rect, 2)
        if self.checked:
            mark = self.theme.check_mark
            pygame.draw.lines(
                surface,
                mark,
                False,
                [
                    (rect.left + rect.width * 0.24, rect.top + rect.height * 0.52),
                    (rect.left + rect.width * 0.44, rect.top + rect.height * 0.74),
                    (rect.left + rect.width * 0.78, rect.top + rect.height * 0.28),
                ],
                3,
            )


def _clamp01(value: float) -> float:
    return max(0.0, min(float(value), 1.0))


class _Container(Widget):
    """有子控件的基类：统一 add / update 聚合 / draw 顺序。"""

    def __init__(self, game: Game, *, spacing: int, theme: Theme) -> None:
        super().__init__(game, theme=theme)
        self.children: list[Widget] = []
        self.spacing = spacing

    def add(self, widget: Widget) -> Widget:
        self.children.append(widget)
        return widget

    def clear(self) -> None:
        self.children.clear()

    def update(self, input_state: InputState) -> bool:
        if not self.visible:
            return False
        consumed = False
        for child in self.children:
            if child.update(input_state):
                consumed = True  # 不短路：同一步里多个控件都该更新悬停态
        return consumed

    def draw(self, surface: pygame.Surface) -> None:
        if not self.visible:
            return
        for child in self.children:
            child.draw(surface)


class Panel(_Container):
    """垂直堆叠的卡片式容器：背景 + 可选标题 + 子控件居中排列。"""

    def __init__(
        self,
        game: Game,
        *,
        title: TextSource | None = None,
        title_size: int = 26,
        padding: int = 16,
        spacing: int = 10,
        width: int | None = None,
        background: pygame.Surface | None = None,
        theme: Theme = DEFAULT_THEME,
    ) -> None:
        super().__init__(game, spacing=spacing, theme=theme)
        self.title = title
        self.title_size = title_size
        self.padding = padding
        #: 固定宽度；``None`` 表示按最宽子控件自适应
        self.width = width
        #: 贴图底板（石面板/木牌）。给了就不画矩形，只把图铺上去
        self.background = background

    def _title_height(self) -> int:
        if self.title is None:
            return 0
        return self._font(self.title_size).get_height() + self.spacing

    def measure(self, width: int | None = None) -> tuple[int, int]:
        avail = self.width or width
        inner = (avail - self.padding * 2) if avail else None
        content_w = 0
        content_h = 0
        for index, child in enumerate(self.children):
            cw, ch = child.measure(inner)
            content_w = max(content_w, cw)
            content_h += ch
            if index:
                content_h += self.spacing

        total_w = (avail if avail else content_w + self.padding * 2)
        total_h = content_h + self.padding * 2 + self._title_height()
        return (total_w, total_h)

    def layout(self, pos: tuple[int, int], width: int | None = None) -> None:
        self.rect.size = self.measure(width)
        self.rect.topleft = pos

        inner = self.rect.width - self.padding * 2
        x = self.rect.left + self.padding
        y = self.rect.top + self.padding
        if self.title is not None:
            y += self._title_height()

        for index, child in enumerate(self.children):
            cw, ch = child.measure(inner)
            child.rect.size = (cw, ch)
            # 子控件水平居中，避免按钮宽度不一致时左对齐显得歪
            child.layout((x + (inner - cw) // 2, y))
            y += ch
            if index < len(self.children) - 1:
                y += self.spacing

    def draw(self, surface: pygame.Surface) -> None:
        if not self.visible:
            return
        if self.background is not None:
            surface.blit(self.background, self.rect.topleft)
        else:
            pygame.draw.rect(surface, self.theme.panel_bg, self.rect, border_radius=self.theme.radius)
            pygame.draw.rect(
                surface, self.theme.panel_border, self.rect, 2, border_radius=self.theme.radius
            )
        if self.title is not None:
            self._draw_text(
                surface,
                self._resolve(self.title),
                (self.rect.centerx, self.rect.top + self.padding),
                self.theme.panel_title,
                size=self.title_size,
                anchor="midtop",
            )
        super().draw(surface)


class Row(_Container):
    """水平排列，用于对话框底部的按钮行。"""

    def __init__(
        self,
        game: Game,
        *,
        spacing: int = 12,
        theme: Theme = DEFAULT_THEME,
    ) -> None:
        super().__init__(game, spacing=spacing, theme=theme)

    def measure(self, width: int | None = None) -> tuple[int, int]:
        total_w = 0
        max_h = 0
        for index, child in enumerate(self.children):
            cw, ch = child.measure(width)
            total_w += cw
            max_h = max(max_h, ch)
            if index:
                total_w += self.spacing
        return (total_w, max_h)

    def layout(self, pos: tuple[int, int], width: int | None = None) -> None:
        self.rect.size = self.measure(width)
        self.rect.topleft = pos
        x = self.rect.left
        for child in self.children:
            cw, ch = child.measure()
            child.rect.size = (cw, ch)
            child.layout((x, self.rect.top + (self.rect.height - ch) // 2))
            x += cw + self.spacing

class Dialog(Panel):
    """模态对话框：半透明遮罩 + 面板 + 按钮行。

    ``update`` 在可见时**总是返回 True**，把点击吃掉——底下的场景不会误触。
    """

    def __init__(
        self,
        game: Game,
        *,
        title: TextSource | None = None,
        message: TextSource | None = None,
        width: int = 440,
        padding: int = 16,
        background: pygame.Surface | None = None,
        theme: Theme = DEFAULT_THEME,
    ) -> None:
        super().__init__(
            game,
            title=title,
            width=width,
            padding=padding,
            background=background,
            theme=theme,
        )
        self.visible = False
        if message is not None:
            self.add(
                Label(
                    game,
                    message,
                    max_width=width - self.padding * 2,
                    color=theme.text_dim,
                    align="center",
                    theme=theme,
                )
            )

    # ---------------------------------------------------------------- 开关
    def open(self) -> None:
        self.visible = True
        # 先量出尺寸再定位：子控件是绝对坐标，光移动容器不会带走它们
        screen_w, screen_h = self.game.screen.get_size()
        width, height = self.measure()
        self.layout(((screen_w - width) // 2, (screen_h - height) // 2))

    def close(self) -> None:
        self.visible = False

    def add_buttons(self, buttons: list[tuple[TextSource, Callable[[], None] | None]]) -> Row:
        """在底部加一行按钮；回调为 ``None`` 时默认关闭对话框。"""
        row = Row(self.game, theme=self.theme)
        for label, callback in buttons:
            row.add(
                Button(
                    self.game,
                    label,
                    on_click=callback or self.close,
                    size=(140, 44),
                    font_size=21,
                    theme=self.theme,
                )
            )
        self.add(row)
        return row

    # ---------------------------------------------------------------- 行为
    def update(self, input_state: InputState) -> bool:
        if not self.visible:
            return False
        super().update(input_state)
        return True  # 模态：遮罩挡住下层

    def draw(self, surface: pygame.Surface) -> None:
        if not self.visible:
            return
        veil = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        veil.fill(self.theme.overlay)
        surface.blit(veil, (0, 0))
        super().draw(surface)


@dataclass(slots=True)
class _ToastItem:
    text: str
    duration: float
    elapsed: float = 0.0


class Toast:
    """屏幕底部的轻提示（「阳光不足」「关卡已保存」）。

    排队显示，最多同时 3 条；最后 ``fade`` 秒淡出。不消费输入。
    """

    def __init__(
        self,
        game: Game,
        *,
        duration: float = 2.4,
        fade: float = 0.35,
        font_size: int = 20,
        max_visible: int = 3,
        theme: Theme = DEFAULT_THEME,
    ) -> None:
        self.game = game
        self.theme = theme
        self.duration = duration
        self.fade = fade
        self.font_size = font_size
        self.max_visible = max_visible
        self._items: list[_ToastItem] = []

    # ---------------------------------------------------------------- 队列
    def show(self, text: str, *, duration: float | None = None) -> None:
        self._items.append(_ToastItem(text, self.duration if duration is None else duration))
        # 超出上限丢最老的，保证最新的提示一定看得到
        while len(self._items) > self.max_visible:
            self._items.pop(0)

    def clear(self) -> None:
        self._items.clear()

    @property
    def count(self) -> int:
        return len(self._items)

    def update(self, dt: float) -> None:
        for item in tuple(self._items):
            item.elapsed += dt
            if item.elapsed >= item.duration + self.fade:
                self._items.remove(item)

    # ---------------------------------------------------------------- 绘制
    def draw(self, surface: pygame.Surface) -> None:
        if not self._items:
            return

        font = self.game.ui_font(self.font_size)
        padding = 10
        gap = 6
        height = font.get_height() + padding * 2
        bottom = surface.get_height() - 34

        for item in reversed(self._items):
            alpha = 1.0
            if item.elapsed > item.duration:
                alpha = max(0.0, 1.0 - (item.elapsed - item.duration) / max(self.fade, 1e-6))

            width = font.size(item.text)[0] + padding * 3
            box = pygame.Rect(0, 0, width, height)
            box.centerx = surface.get_width() // 2
            box.bottom = bottom

            panel = pygame.Surface((width, height), pygame.SRCALPHA)
            bg = self.theme.toast_bg
            panel.fill((*bg[:3], int(bg[3] * alpha)))
            pygame.draw.rect(panel, (*self.theme.toast_border, int(255 * alpha)), panel.get_rect(), 1, border_radius=6)
            text = font.render(item.text, True, self.theme.toast_text)
            text.set_alpha(int(255 * alpha))
            panel.blit(text, text.get_rect(center=(width // 2, height // 2)))
            surface.blit(panel, box)
            bottom = box.top - gap
