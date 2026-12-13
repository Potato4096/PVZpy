"""PVZpy 程序入口。

只做三件事：初始化日志 → 构造 Game → 启动主循环。
所有游戏逻辑都在 ``src`` 里，本文件保持极薄。
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from src.core.logger import get_logger, setup_logging

#: 启动横幅，日志初始化后立刻打印（含行尾空格，保持图形完整）
BANNER = (
    " ______ ___ ___ _______                  ",
    "|   __ \\   |   |__     |    .-----.--.--.",
    "|    __/   |   |     __|    |  _  |  |  |",
    "|___|   \\_____/|_______|    |   __|___  |",
    "                            |__|  |_____|",
)


def log_banner(log: logging.Logger) -> None:
    """逐行输出启动横幅。

    这里必须用 ``pvzpy.*`` 下的 logger，直接写 ``logging.info`` 会落到 root logger，
    而 root 没挂 handler，信息会被丢掉。
    """
    for line in BANNER:
        log.info(line)


def main(argv: list[str] | None = None) -> int:
    """返回进程退出码：0 正常，1 致命错误，130 用户中断。"""
    setup_logging()
    log = get_logger(__name__)

    log_banner(log)
    log.info("PVZpy starting | pid=%s | python %s", os.getpid(), sys.version.split()[0])
    log.info("project root: %s", Path.cwd())
    if argv:
        log.debug("argv: %s", argv)

    try:
        from src.game import Game  # 延迟导入：pygame 缺失时能给出可读的报错
    except ImportError as exc:
        log.critical("missing dependency: %s", exc)
        log.critical("run: .venv/Scripts/python.exe -m pip install -r requirements.txt")
        return 1

    game: Game | None = None
    try:
        game = Game()
        game.run()
    except KeyboardInterrupt:
        log.warning("interrupted by user (Ctrl+C)")
        return 130
    except Exception:
        log.exception("fatal error, aborting")
        return 1
    finally:
        if game is not None:
            game.shutdown()

    log.info("PVZpy exited normally")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
