"""I18n：多语言文本表。

一套语言 = ``assets/i18n/<code>.json`` 一个文件，**文件名就是语言代码**
（``zh_CN`` / ``zh_TW`` / ``en``）。加一门语言只需要往目录里丢一个 json，
代码一行都不用改；显示名写在文件自己的 ``_meta`` 里。

结构任意嵌套，取值用点号路径：

```json
{
  "_meta": { "code": "zh_CN", "name": "简体中文" },
  "hud": { "quit_hint": "ESC 退出" }
}
```

::

    game.i18n.t("hud.quit_hint")                 # 'ESC 退出'
    game.i18n.t("battle.sun", count=25)          # 支持 str.format 占位符
    game.i18n.set_locale("en", save=True)        # 运行时切换并写回 settings.json

缺 key 不崩，按 **当前语言 → 回退语言（默认 ``en``）→ 调用处 default → key 本身**
逐级兜底，最后一级同时记一条警告——开发期漏翻译就是这样被发现的。

语言代码宽松：``zh-CN`` / ``zh_cn`` / ``ZHCN`` 都能落到 ``zh_CN``；
只写语言部分（``zh`` / ``en``）时取目录里第一个同前缀的语言。

**语言表就绪前的日志固定英文**：进程刚起来时 ``settings.json`` 还没被读进来，
与其多加一条「猜语言」的读盘路径，不如让最早几行日志统一说英语；
``I18n.on_startup`` 按配置切好语言之后，所有 ``tr()`` 才跟随当前语言。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.core.logger import get_logger
from src.core.manager import Manager

#: 语言包目录，相对项目根目录
LOCALE_DIR = Path("assets/i18n")
#: 没有配置时用的语言
DEFAULT_LOCALE = "zh_CN"
#: 某门语言缺 key 时退到这门语言
FALLBACK_LOCALE = "en"
#: 写回 ``configs/settings.json`` 的键
SETTINGS_KEY = "i18n.language"

log = get_logger(__name__)


def _flatten(data: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """把嵌套字典压成 ``{"a.b.c": 值}``，查询就是一次字典命中。"""
    flat: dict[str, Any] = {}
    for key, value in data.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict):
            flat.update(_flatten(value, f"{path}."))
        else:
            flat[path] = value
    return flat


class I18n(Manager):
    """语言表管理器。挂在 ``Game.i18n`` 上全局可用。"""

    name = "i18n"

    def __init__(
        self,
        root: Path | str = LOCALE_DIR,
        *,
        default: str = DEFAULT_LOCALE,
        fallback: str = FALLBACK_LOCALE,
        locale: str | None = None,
    ) -> None:
        super().__init__(self.name)
        self._root = Path(root)
        self._default = default
        self._fallback = fallback
        #: ``locale`` 只给「语言表还没读配置」的过渡期用（日志先统一说英语）
        self._locale = locale or default
        #: code → 扁平化后的键值表
        self._catalogs: dict[str, dict[str, Any]] = {}
        self._failed: set[str] = set()
        self._missing: set[str] = set()

    # ------------------------------------------------------------ 生命周期
    def on_startup(self) -> None:
        """先铺回退语言，再按 ``settings.json`` 的 ``i18n.language`` 定当前语言。"""
        self.load(self._fallback)

        wanted = self._default
        configs = getattr(self._game, "configs", None)
        settings = configs.try_get_config("settings") if configs is not None else None
        if settings is not None:
            wanted = settings.get_str(SETTINGS_KEY, self._default)

        if not self.set_locale(wanted):
            self.set_locale(self._default)
            log.warning(self.t("log.i18n.fallback", code=wanted, fallback=self._default))

        log.info(
            self.t("log.i18n.ready", locale=self._locale, available=", ".join(self.available()))
        )

    def on_shutdown(self) -> None:
        self._catalogs.clear()
        self._missing.clear()

    # ---------------------------------------------------------------- 语言包
    @property
    def root(self) -> Path:
        return self._root

    def path_of(self, code: str) -> Path:
        return self._root / f"{code}.json"

    def available(self) -> list[str]:
        """目录里现有的语言代码（按文件名排序）。"""
        if not self._root.is_dir():
            return []
        return sorted(p.stem for p in self._root.glob("*.json") if p.is_file())

    def languages(self) -> list[tuple[str, str]]:
        """``[(code, 显示名), ...]``，显示名取各语言 ``_meta.name``，缺失时用代码。"""
        pairs: list[tuple[str, str]] = []
        for code in self.available():
            catalog = self._catalogs.get(code) or {}
            if not catalog:
                self.load(code)
                catalog = self._catalogs.get(code) or {}
            pairs.append((code, str(catalog.get("_meta.name", code))))
        return pairs

    def load(self, code: str) -> bool:
        """读取并扁平化一门语言。已加载过就直接返回。"""
        resolved = self._resolve(code)
        if resolved is None:
            log.warning(self.t("log.i18n.no_catalog", code=code, dir=self._root))
            return False
        if resolved in self._catalogs:
            return True
        if resolved in self._failed:
            return False

        path = self.path_of(resolved)
        try:
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except OSError as exc:
            self._failed.add(resolved)
            log.error(self.t("log.i18n.read_failed", path=path, error=exc))
            return False
        except json.JSONDecodeError as exc:
            # 语言包写错就整门语言不可用，但游戏不该因此起不来
            self._failed.add(resolved)
            log.error(self.t("log.i18n.invalid_json", path=path, error=exc))
            return False
        if not isinstance(raw, dict):
            self._failed.add(resolved)
            log.error(self.t("log.i18n.not_object", path=path, type=type(raw).__name__))
            return False

        self._catalogs[resolved] = _flatten(raw)
        log.debug(
            self.t(
                "log.i18n.loaded",
                code=resolved,
                keys=len(self._catalogs[resolved]),
                path=path,
            )
        )
        return True

    def _resolve(self, code: str) -> str | None:
        """把任意写法的代码对到目录里真实存在的文件名。"""
        if not code:
            return None
        codes = self.available()
        if not codes:
            return None
        want = str(code).strip().lower().replace("-", "_")
        squashed = want.replace("_", "")
        for candidate in codes:
            name = candidate.lower()
            if name == want or name.replace("_", "") == squashed:
                return candidate
        # 只给了语言部分（zh / en）：取第一个同前缀的
        prefix = want.split("_")[0]
        for candidate in codes:
            if candidate.lower().split("_")[0] == prefix:
                return candidate
        return None

    # ---------------------------------------------------------------- 当前语言
    @property
    def locale(self) -> str:
        return self._locale

    @property
    def default_locale(self) -> str:
        return self._default

    @property
    def label(self) -> str:
        """当前语言的显示名，给 HUD / 设置界面用。"""
        catalog = self._catalogs.get(self._locale) or {}
        return str(catalog.get("_meta.name", self._locale))

    def set_locale(self, code: str, *, save: bool = False) -> bool:
        """切换语言。代码不认识时返回 ``False`` 并保持原语言。"""
        resolved = self._resolve(code)
        if resolved is None:
            log.warning(
                self.t(
                    "log.i18n.unknown",
                    code=code,
                    available=", ".join(self.available()) or "<none>",
                )
            )
            return False
        if not self.load(resolved):
            return False

        previous, self._locale = self._locale, resolved
        self._missing.clear()
        if resolved != previous:
            # 这行本身要用**新**语言说，所以放在赋值之后
            log.info(self.t("log.i18n.switched", old=previous, new=resolved))
        if save:
            self._persist(resolved)
        return True

    def cycle(self, step: int = 1, *, save: bool = True) -> str:
        """按目录顺序切到上/下一门语言，返回新代码。语言选择界面的快捷键用。"""
        codes = self.available()
        if not codes:
            return self._locale
        try:
            index = codes.index(self._locale)
        except ValueError:
            index = 0
        target = codes[(index + step) % len(codes)]
        self.set_locale(target, save=save)
        return self._locale

    def _persist(self, code: str) -> None:
        """把选择写回 ``settings.json``；没有配置文件就只生效到本次运行。"""
        configs = getattr(self._game, "configs", None)
        settings = configs.try_get_config("settings") if configs is not None else None
        if settings is None:
            log.debug(self.t("log.i18n.not_persisted"))
            return
        settings.set(SETTINGS_KEY, code)
        settings.save()

    # ---------------------------------------------------------------- 取文本
    def has(self, key: str) -> bool:
        return any(key in (self._catalogs.get(c) or {}) for c in (self._locale, self._fallback))

    def t(self, key: str, default: str | None = None, **kwargs: Any) -> str:
        """取翻译。``kwargs`` 会喂给 ``str.format``：``t("battle.sun", count=25)``。"""
        text = self._lookup(key)
        if text is None:
            if default is None:
                self._report_missing(key)
                return key
            text = default

        if not kwargs:
            return text if isinstance(text, str) else str(text)

        try:
            return str(text).format(**kwargs)
        except (KeyError, IndexError, ValueError):
            # 占位符和参数对不上：宁可露出原文，也不要让 UI 崩
            log.warning("bad format in locale key '%s': %r with %r", key, text, kwargs)
            return str(text)

    def _lookup(self, key: str) -> Any:
        """按「当前语言 → 默认语言 → 回退语言」找，沿途语言懒加载。"""
        for code in (self._locale, self._default, self._fallback):
            if code not in self._catalogs and not self.load(code):
                continue
            catalog = self._catalogs.get(code)
            if catalog is not None and key in catalog:
                return catalog[key]
        return None

    def _report_missing(self, key: str) -> None:
        """漏翻译只报一次，避免每帧刷屏。"""
        if key in self._missing:
            return
        self._missing.add(key)
        log.warning("missing translation '%s' (locale=%s)", key, self._locale)

    def missing_keys(self) -> list[str]:
        """本次运行查过但没找到的键，做翻译检查表用。"""
        return sorted(self._missing)

    def __repr__(self) -> str:
        return (
            f"<I18n locale={self._locale} loaded={sorted(self._catalogs)} "
            f"keys={len(self._catalogs.get(self._locale, {}))}>"
        )


# ====================================================================== 全局入口
#: 进程内共享的语言表。日志、Game 用的都是同一个实例。
_active: I18n | None = None


def get_i18n() -> I18n:
    """取进程内共享的语言表。

    刚创建时**故意定格在英文**：那会儿 ``settings.json`` 还没被 ConfigManager 读进来，
    猜语言只能靠再读一次盘。与其加一条探测路径，不如让语言表就绪前的日志统一说英语
    ——``I18n.on_startup`` 会马上按配置切到真正的语言。
    """
    global _active
    if _active is None:
        _active = I18n(locale=FALLBACK_LOCALE)
    return _active


def tr(key: str, default: str | None = None, **kwargs: Any) -> str:
    """翻译一句话（含日志）。

    与 :meth:`I18n.t` 的区别只是不用自己拿实例，因此 ``log.info(tr("..."))``
    在项目任何位置都能用，包括管理器启动之前。**只在拼给人看的文本时用**——
    i18n 自身的告警（漏翻译、占位符写错）必须留在英文里，否则会自己翻自己。
    """
    return get_i18n().t(key, default, **kwargs)
