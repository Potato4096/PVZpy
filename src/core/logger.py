"""日志初始化（colorlog 风格）。

约定：
- 只在 ``main.py`` 里调用一次 :func:`setup_logging`，其余模块用 :func:`get_logger` 取 logger。
- 所有 logger 挂在 ``pvzpy`` 命名空间下，统一级别与输出目标。
- 路径一律用相对路径，必须以项目根目录为工作目录启动（``python main.py``）。
"""

from __future__ import annotations

import logging
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import colorlog

# ============================================================== 日志配置区

LOG_LEVEL = logging.DEBUG
FILE_LOGGING = False

CONSOLE_LOG_FORMAT = colorlog.ColoredFormatter(
    "%(datetime_log_color)s[%(asctime)s]%(reset)s"
    "%(module_log_color)s[%(module)s]%(reset)s"
    "%(log_color)s[%(levelname)s]%(reset)s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    log_colors={
        "DEBUG": "cyan",
        "INFO": "green",
        "WARNING": "yellow",
        "ERROR": "red",
        "CRITICAL": "red",
    },
    secondary_log_colors={
        "datetime": {
            "DEBUG": "green",
            "INFO": "green",
            "WARNING": "green",
            "ERROR": "green",
            "CRITICAL": "green",
        },
        "module": {
            "DEBUG": "purple",
            "INFO": "purple",
            "WARNING": "purple",
            "ERROR": "purple",
            "CRITICAL": "purple",
        },
    },
)

FILE_LOG_FORMAT = logging.Formatter(
    "[%(asctime)s][%(module)s][%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

FILE_LOG_DIRECTORY = Path("logs")
FILE_LOG_PATH = FILE_LOG_DIRECTORY / (datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + ".log")

ROOT_LOGGER_NAME = "pvzpy"

_configured = False


def setup_logging(level: int | str = LOG_LEVEL, file_logging: bool = FILE_LOGGING) -> logging.Logger:
    """配置 ``pvzpy`` 根 logger：控制台（彩色）+ 可选文件输出。

    重复调用只有第一次生效，方便在测试里反复构造 Game。
    环境变量 ``PVZPY_LOG_LEVEL`` 可临时覆盖级别。
    """
    global _configured
    root = logging.getLogger(ROOT_LOGGER_NAME)
    if _configured:
        return root

    env_level = os.environ.get("PVZPY_LOG_LEVEL", "").strip().upper()
    if env_level:
        level = env_level
    if isinstance(level, str):
        level = getattr(logging, level.upper(), LOG_LEVEL)

    root.setLevel(level)
    root.propagate = False

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    # 重定向到文件/管道时没有终端，彩色控制符会变成乱码，此时退化为纯文本格式
    console.setFormatter(CONSOLE_LOG_FORMAT if _supports_color(sys.stdout) else FILE_LOG_FORMAT)
    root.addHandler(console)

    if file_logging:
        FILE_LOG_DIRECTORY.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(FILE_LOG_PATH, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(FILE_LOG_FORMAT)
        root.addHandler(file_handler)

    _configured = True
    root.debug("logging initialised | level=%s | file_logging=%s", logging.getLevelName(root.level), file_logging)
    return root


def get_logger(name: str) -> logging.Logger:
    """取 ``pvzpy.*`` 下的 logger。

    ``get_logger(__name__)`` 会去掉 ``src.`` 前缀，
    所以 ``src/core/config.py`` 得到的是 ``pvzpy.core.config``。
    """
    if name.startswith(ROOT_LOGGER_NAME):
        return logging.getLogger(name)
    if name.startswith("src."):
        name = name[len("src.") :]
    return logging.getLogger(f"{ROOT_LOGGER_NAME}.{name}")


def _supports_color(stream: Any) -> bool:
    if not hasattr(stream, "isatty"):
        return False
    try:
        return bool(stream.isatty())
    except (ValueError, OSError):
        return False
