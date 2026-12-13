"""入口横幅测试：保证 ASCII 图形的行数与内容不被误改。"""

from __future__ import annotations

from main import BANNER, log_banner


class _Recorder:
    """只记录 info 调用的假 logger，避免依赖真实 handler。"""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def info(self, msg: str, *args: object, **kwargs: object) -> None:
        self.lines.append(msg % args if args else msg)


def test_banner_is_printed_line_by_line() -> None:
    recorder = _Recorder()
    log_banner(recorder)  # type: ignore[arg-type]

    assert recorder.lines == list(BANNER)
    assert len(recorder.lines) == 5


def test_banner_width_is_consistent() -> None:
    # 图形靠行尾空格对齐，各行不应出现明显宽度差异
    widths = {len(line.rstrip()) for line in BANNER}
    assert max(widths) - min(widths) <= 30
