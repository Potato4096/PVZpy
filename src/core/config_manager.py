"""ConfigManager：全局唯一的配置管理器。

启动时遍历 ``configs/*.json``，一个文件 = 一个 :class:`Config` 对象，
以文件名（不含扩展名）为键存放，例如 ``constants.json`` → ``"constants"``。

用法::

    configs = ConfigManager()          # 单例，重复实例化拿到同一个对象
    configs.startup(game)              # 或 configs.load_all()
    cfg = configs.get_config("constants")
    cfg.require_int("window.width")
    configs.set("settings", "display.show_fps", False)
    configs.save("settings")

子目录（如 ``configs/levels/``）不会被自动加载——关卡按需读取。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

from src.core.config import Config, ConfigError
from src.core.logger import get_logger
from src.core.manager import Manager

#: 配置文件目录，相对项目根目录（以 ``python main.py`` 启动即为根）
CONFIG_DIR = Path("configs")

log = get_logger(__name__)


class ConfigManager(Manager):
    """配置管理器（单例）。"""

    name = "config"

    _instance: ConfigManager | None = None

    def __new__(cls, *args: Any, **kwargs: Any) -> ConfigManager:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, config_dir: Path | str | None = None) -> None:
        # 单例：只有第一次构造时做真正的初始化
        if getattr(self, "_initialised", False):
            if config_dir is not None and Path(config_dir) != self.config_dir:
                # 换目录意味着换一套配置，清空避免串味（测试常用）
                self.config_dir = Path(config_dir)
                self._configs.clear()
                log.debug("ConfigManager re-bound to %s", self.config_dir)
            return

        super().__init__(self.name)
        self.config_dir: Path = Path(config_dir) if config_dir is not None else CONFIG_DIR
        self._configs: dict[str, Config] = {}
        self._initialised = True
        log.debug("ConfigManager bound to %s", self.config_dir)

    # ------------------------------------------------------------ 生命周期
    def on_startup(self) -> None:
        self.load_all()

    # ---------------------------------------------------------------- 加载
    def load_all(self) -> dict[str, Config]:
        """遍历配置目录下的所有 ``*.json`` 并加载，返回 ``{名称: Config}``。

        单个文件格式错误会立即抛 :class:`ConfigError`——配置错了要马上发现，
        而不是带着半套默认值跑出一个诡异 bug。
        """
        if not self.config_dir.is_dir():
            log.warning("config directory not found: %s", self.config_dir)
            return {}

        files = sorted(p for p in self.config_dir.glob("*.json") if p.is_file())
        if not files:
            log.warning("no config files found in %s", self.config_dir)
            return {}

        for path in files:
            self.load(path.stem, path)

        log.info(
            "loaded %d config(s) from %s: %s",
            len(self._configs),
            self.config_dir,
            ", ".join(sorted(self._configs)),
        )
        return dict(self._configs)

    def load(self, name: str, path: Path | str | None = None) -> Config:
        """加载单个配置；已存在则重新读取覆盖。"""
        source = Path(path) if path is not None else self.config_dir / f"{name}.json"
        config = Config.from_file(name, source)
        self._configs[name] = config
        log.debug("config '%s' loaded (%d keys) from %s", name, len(config.keys()), source)
        return config

    def reload(self, name: str) -> Config:
        config = self.get_config(name)
        return config.reload()

    def reload_all(self) -> None:
        for config in list(self._configs.values()):
            config.reload()

    def unload(self, name: str) -> bool:
        return self._configs.pop(name, None) is not None

    def clear(self) -> None:
        """清空已加载配置（主要给测试与热重载用）。"""
        self._configs.clear()

    # ---------------------------------------------------------------- 获取
    def get_config(self, name: str) -> Config:
        try:
            return self._configs[name]
        except KeyError:
            available = ", ".join(sorted(self._configs)) or "<none>"
            raise ConfigError(
                f"config '{name}' is not loaded (available: {available}); "
                f"expected file {self.config_dir / f'{name}.json'}"
            ) from None

    def try_get_config(self, name: str) -> Config | None:
        """可选配置用这个：不存在时返回 ``None`` 而不是抛异常。"""
        return self._configs.get(name)

    def get(self, name: str, key: str, default: Any = None) -> Any:
        return self.get_config(name).get(key, default)

    # ---------------------------------------------------------------- 修改
    def set(self, name: str, key: str, value: Any) -> None:
        self.get_config(name).set(key, value)

    # ---------------------------------------------------------------- 保存
    def save(self, name: str) -> bool:
        return self.get_config(name).save()

    def save_all(self, *, only_dirty: bool = True) -> int:
        """保存全部配置（默认只存有改动的），返回实际写入的文件数。"""
        saved = 0
        for config in self._configs.values():
            if only_dirty and not config.dirty:
                continue
            config.save()
            saved += 1
        if saved:
            log.info("saved %d config file(s)", saved)
        return saved

    # -------------------------------------------------------------- 容器协议
    def names(self) -> list[str]:
        return sorted(self._configs)

    def __getitem__(self, name: str) -> Config:
        return self.get_config(name)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name in self._configs

    def __iter__(self) -> Iterator[str]:
        return iter(self.names())

    def __len__(self) -> int:
        return len(self._configs)

    def __repr__(self) -> str:
        return f"<ConfigManager dir={self.config_dir} loaded={self.names()}>"

    # -------------------------------------------------------------- 单例入口
    @classmethod
    def instance(cls) -> ConfigManager:
        """显式拿单例（与 ``ConfigManager()`` 等价，可读性更好）。"""
        return cls()
