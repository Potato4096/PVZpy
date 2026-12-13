"""入口横幅测试：保证 ASCII 图形的行数与对齐不被误改。"""

from __future__ import annotations

from main import BANNER


def test_banner_shape() -> None:
    assert len(BANNER) == 5
    assert all(line.strip() for line in BANNER)


def test_banner_width_is_consistent() -> None:
    # 图形靠行尾空格对齐，各行不应出现明显宽度差异
    widths = {len(line.rstrip()) for line in BANNER}
    assert max(widths) - min(widths) <= 30
