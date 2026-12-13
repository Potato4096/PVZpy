"""计时工具：Timer / Cooldown / Ticker 的边界行为。"""

from __future__ import annotations

import pytest

from src.core.timer import Cooldown, Ticker, Timer


# ====================================================================== Timer
def test_timer_fires_once_at_deadline() -> None:
    timer = Timer(1.0)
    assert timer.expired is False
    assert timer.update(0.5) is False  # 未开始也不触发
    timer.start()
    assert timer.running is True

    assert timer.update(0.5) is False
    assert timer.update(0.5) is True
    assert timer.running is False
    # 到期后再推进不再重复触发
    assert timer.update(0.5) is False


def test_timer_progress_and_remaining() -> None:
    timer = Timer(2.0)
    timer.start()
    timer.update(0.5)
    assert timer.progress == pytest.approx(0.25)
    assert timer.remaining == pytest.approx(1.5)


def test_timer_restart_and_cancel() -> None:
    timer = Timer(1.0)
    timer.start()
    timer.update(0.9)
    timer.start()  # 重新计时，进度归零
    assert timer.elapsed == 0.0
    assert timer.update(0.5) is False

    timer.cancel()
    assert timer.running is False
    assert timer.update(10.0) is False


def test_timer_finish_triggers_on_next_update() -> None:
    timer = Timer(5.0)
    timer.start()
    timer.finish()
    assert timer.expired is True
    assert timer.update(0.0) is True


def test_timer_zero_duration_fires_immediately() -> None:
    timer = Timer(0.0)
    timer.start()
    assert timer.update(0.01) is True


def test_timer_start_with_new_duration() -> None:
    timer = Timer(1.0)
    timer.start(3.0)
    assert timer.duration == 3.0
    assert timer.update(2.0) is False


# =================================================================== Cooldown
def test_cooldown_starts_ready() -> None:
    cd = Cooldown(2.0)
    assert cd.ready is True
    assert cd.progress == 1.0


def test_cooldown_blocks_until_elapsed() -> None:
    cd = Cooldown(2.0)
    cd.start()
    assert cd.ready is False

    cd.update(1.0)
    assert cd.ready is False
    assert cd.progress == pytest.approx(0.5)

    cd.update(1.0)
    assert cd.ready is True
    assert cd.remaining == 0.0


def test_cooldown_reset_and_restart() -> None:
    cd = Cooldown(2.0)
    cd.start()
    cd.update(1.0)
    cd.reset()
    assert cd.ready is True

    cd.start()
    assert cd.ready is False
    cd.update(4.0)  # 超出部分不会溢出到下一轮
    assert cd.ready is True
    assert cd.remaining == 0.0


def test_cooldown_zero_duration_is_always_ready() -> None:
    cd = Cooldown(0.0)
    cd.start()
    assert cd.ready is True


# ===================================================================== Ticker
def test_ticker_fires_on_interval() -> None:
    ticker = Ticker(0.5)
    assert ticker.update(0.2) == 0
    assert ticker.update(0.2) == 0
    assert ticker.update(0.2) == 1
    assert ticker.count == 1


def test_ticker_catches_up_multiple_intervals() -> None:
    ticker = Ticker(0.1)
    assert ticker.update(0.35) == 3
    assert ticker.count == 3
    # 余下 0.05 秒留到下一步
    assert ticker.update(0.05) == 1


def test_ticker_immediate_and_reset() -> None:
    ticker = Ticker(1.0, immediate=True)
    assert ticker.update(0.0) == 1

    ticker.reset()
    assert ticker.count == 0
    assert ticker.update(0.5) == 0


def test_ticker_rejects_bad_interval() -> None:
    with pytest.raises(ValueError):
        Ticker(0)
    with pytest.raises(ValueError):
        Ticker(-1)

    ticker = Ticker(1.0)
    with pytest.raises(ValueError):
        ticker.set_interval(0)


def test_ticker_progress() -> None:
    ticker = Ticker(1.0)
    ticker.update(0.25)
    assert ticker.progress == pytest.approx(0.25)


def test_repr_readable() -> None:
    assert "Timer" in repr(Timer(1.0))
    assert "Cooldown" in repr(Cooldown(1.0))
    assert "Ticker" in repr(Ticker(1.0))
