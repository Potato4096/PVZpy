"""Config：一个 JSON 配置文件对应一个 Config 对象。

职责：加载、按点号路径读取、修改、原子保存。不做业务解释——
数值怎么用是调用方的事，这里只管"数据怎么存怎么取"。
"""

from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

from src.core.i18n import tr
from src.core.logger import get_logger

log = get_logger(__name__)

_MISSING: Any = object()


class ConfigError(Exception):
    """配置缺失、类型不符或读写失败。带文件与键路径，直接能定位问题。"""


class Config:
    """单个配置文件的内存视图。

    支持点号路径访问嵌套结构，列表用整数下标，例如::

        cfg.get("window.width")          # 800
        cfg.get("lawn.rows")             # 5
        cfg.get("waves.1.zombies")       # 第 2 波的僵尸列表
    """

    def __init__(self, name: str, path: Path | str, data: Mapping[str, Any] | None = None) -> None:
        self.name = name
        self.path = Path(path)
        self._data: dict[str, Any] = dict(data) if data else {}
        self._dirty = False

    # ---------------------------------------------------------------- 元信息
    @property
    def dirty(self) -> bool:
        """自上次保存以来是否有改动。"""
        return self._dirty

    def __repr__(self) -> str:
        return f"<Config {self.name!r} keys={len(self._data)} dirty={self._dirty} path={self.path.name}>"

    # ------------------------------------------------------------ 内部：寻址
    def _resolve(self, key: str) -> Any:
        node: Any = self._data
        for part in key.split("."):
            if isinstance(node, dict):
                if part not in node:
                    return _MISSING
                node = node[part]
            elif isinstance(node, list):
                try:
                    node = node[int(part)]
                except (ValueError, IndexError):
                    return _MISSING
            else:
                return _MISSING
        return node

    # ------------------------------------------------------------------ 读取
    def has(self, key: str) -> bool:
        return self._resolve(key) is not _MISSING

    def get(self, key: str, default: Any = None) -> Any:
        value = self._resolve(key)
        return default if value is _MISSING else value

    def require(self, key: str) -> Any:
        value = self._resolve(key)
        if value is _MISSING:
            raise ConfigError(f"[{self.name}] missing required key '{key}' ({self.path})")
        return value

    def get_int(self, key: str, default: int | None = None) -> int:
        return self._convert(key, self.get(key, _MISSING), int, default)

    def get_float(self, key: str, default: float | None = None) -> float:
        return self._convert(key, self.get(key, _MISSING), float, default)

    def get_str(self, key: str, default: str | None = None) -> str:
        return self._convert(key, self.get(key, _MISSING), str, default)

    def get_bool(self, key: str, default: bool | None = None) -> bool:
        raw = self.get(key, _MISSING)
        if raw is _MISSING:
            if default is None:
                raise ConfigError(f"[{self.name}] missing required key '{key}' ({self.path})")
            return default
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, (int, float)):
            return bool(raw)
        if isinstance(raw, str):
            lowered = raw.strip().lower()
            if lowered in ("true", "yes", "on", "1"):
                return True
            if lowered in ("false", "no", "off", "0", ""):
                return False
        raise ConfigError(f"[{self.name}] key '{key}' should be bool, got {raw!r}")

    def get_list(self, key: str, default: list[Any] | None = None) -> list[Any]:
        raw = self.get(key, _MISSING)
        if raw is _MISSING:
            if default is None:
                raise ConfigError(f"[{self.name}] missing required key '{key}' ({self.path})")
            return list(default)
        if not isinstance(raw, list):
            raise ConfigError(f"[{self.name}] key '{key}' should be list, got {type(raw).__name__}")
        return raw

    def get_dict(self, key: str, default: dict[str, Any] | None = None) -> dict[str, Any]:
        raw = self.get(key, _MISSING)
        if raw is _MISSING:
            if default is None:
                raise ConfigError(f"[{self.name}] missing required key '{key}' ({self.path})")
            return dict(default)
        if not isinstance(raw, dict):
            raise ConfigError(f"[{self.name}] key '{key}' should be object, got {type(raw).__name__}")
        return raw

    def require_int(self, key: str) -> int:
        return self._convert(key, self.require(key), int, _MISSING)

    def require_float(self, key: str) -> float:
        return self._convert(key, self.require(key), float, _MISSING)

    def require_str(self, key: str) -> str:
        return self._convert(key, self.require(key), str, _MISSING)

    def require_bool(self, key: str) -> bool:
        return self.get_bool(key)  # 缺失时 get_bool 会抛出带键名的错误

    def _convert(self, key: str, raw: Any, caster: type, default: Any) -> Any:
        if raw is _MISSING:
            if default is _MISSING or default is None:
                raise ConfigError(f"[{self.name}] missing required key '{key}' ({self.path})")
            return default
        if isinstance(raw, bool) and caster is not bool:
            raise ConfigError(f"[{self.name}] key '{key}' should not be bool")
        try:
            return caster(raw)
        except (TypeError, ValueError) as exc:
            raise ConfigError(
                f"[{self.name}] key '{key}' should be {caster.__name__}, got {raw!r}"
            ) from exc

    def to_dict(self) -> dict[str, Any]:
        """深拷贝一份数据，避免外部改动绕过 dirty 标记。"""
        return deepcopy(self._data)

    def keys(self) -> list[str]:
        return list(self._data.keys())

    # ------------------------------------------------------------------ 修改
    def set(self, key: str, value: Any) -> None:
        """写入一个值；中间层不存在时自动创建字典。"""
        parts = key.split(".")
        node = self._data
        for part in parts[:-1]:
            child = node.get(part)
            if not isinstance(child, dict):
                if child is not None and not isinstance(child, dict):
                    raise ConfigError(
                        f"[{self.name}] cannot set '{key}': '{part}' is {type(child).__name__}, not object"
                    )
                child = {}
                node[part] = child
            node = child
        node[parts[-1]] = value
        self._dirty = True

    def update(self, values: Mapping[str, Any], *, deep: bool = True) -> None:
        """批量合并；``deep=True`` 时嵌套字典递归合并。"""
        self._merge(self._data, dict(values), deep)
        self._dirty = True

    @staticmethod
    def _merge(dst: dict[str, Any], src: dict[str, Any], deep: bool) -> None:
        for key, value in src.items():
            if deep and isinstance(value, dict) and isinstance(dst.get(key), dict):
                Config._merge(dst[key], value, deep)
            else:
                dst[key] = value

    def remove(self, key: str) -> bool:
        parts = key.split(".")
        node = self._resolve(".".join(parts[:-1])) if len(parts) > 1 else self._data
        if isinstance(node, dict) and parts[-1] in node:
            del node[parts[-1]]
            self._dirty = True
            return True
        return False

    # ------------------------------------------------------------ 载入与保存
    @classmethod
    def from_file(cls, name: str, path: Path | str) -> Config:
        path = Path(path)
        data = _read_json(path)
        return cls(name, path, data)

    def reload(self) -> Config:
        """从磁盘重新读取，丢弃内存中的改动。"""
        self._data = _read_json(self.path)
        self._dirty = False
        log.debug(tr("log.config.reloaded", name=self.name, path=self.path))
        return self

    def save(self, path: Path | str | None = None) -> bool:
        """原子写回（先写 .tmp 再 replace），避免中途崩溃留下半截文件。"""
        target = Path(path) if path is not None else self.path
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        try:
            with open(tmp, "w", encoding="utf-8", newline="\n") as fp:
                json.dump(self._data, fp, ensure_ascii=False, indent=2)
                fp.write("\n")
            os.replace(tmp, target)
        except OSError as exc:
            raise ConfigError(f"[{self.name}] failed to save {target}: {exc}") from exc
        self._dirty = False
        log.debug(tr("log.config.saved", name=self.name, path=target))
        return True


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    try:
        with open(path, "r", encoding="utf-8") as fp:
            data = json.load(fp)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"invalid JSON in {path} (line {exc.lineno}, column {exc.colno}): {exc.msg}") from exc
    except OSError as exc:
        raise ConfigError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must contain a JSON object at top level, got {type(data).__name__}")
    return data
