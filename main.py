"""PVZpy 程序入口。

只做三件事：初始化日志 → 构造 Game → 启动主循环。
所有游戏逻辑都在 ``src`` 里，本文件保持极薄。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from src.core.logger import get_logger, setup_logging

#: 启动横幅，日志初始化后立刻逐行输出（含行尾空格，保持图形完整）
BANNER = (
    " ______ ___ ___ _______                  ",
    "|   __ \\   |   |__     |    .-----.--.--.",
    "|    __/   |   |     __|    |  _  |  |  |",
    "|___|   \\_____/|_______|    |   __|___  |",
    "                            |__|  |_____|",
)


def main(argv: list[str] | None = None) -> int:
    """返回进程退出码：0 正常，1 致命错误，130 用户中断。"""
    setup_logging()
    log = get_logger(__name__)

    # 必须走 pvzpy.* 下的 logger：直接 logging.info 会落到没挂 handler 的 root logger，信息会丢
    for line in BANNER:
        log.info(line)
    # 语言表还没加载（settings.json 要等 ConfigManager），这几行固定英文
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
