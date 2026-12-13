"""i18n 的单元测试（不依赖 pygame）。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from src.core.config_manager import ConfigManager
from src.core.i18n import I18n

REAL_LOCALE_DIR = Path("assets/i18n")


def write_catalog(root: Path, code: str, data: dict[str, Any]) -> Path:
    path = root / f"{code}.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def flatten(data: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in data.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict):
            flat.update(flatten(value, f"{path}."))
        else:
            flat[path] = value
    return flat


@pytest.fixture()
def locale_dir(tmp_path: Path) -> Path:
    root = tmp_path / "i18n"
    root.mkdir()
    write_catalog(
        root,
        "zh_CN",
        {
            "_meta": {"code": "zh_CN", "name": "简体中文"},
            "app": {"title": "重制版"},
            "hud": {"quit_hint": "ESC 退出"},
            "battle": {"sun": "阳光 {count}"},
        },
    )
    # 故意缺 hud.quit_hint：验证回退到默认语言
    write_catalog(
        root,
        "zh_TW",
        {
            "_meta": {"code": "zh_TW", "name": "繁體中文"},
            "app": {"title": "重製版"},
            "battle": {"sun": "陽光 {count}"},
        },
    )
    write_catalog(
        root,
        "en",
        {
            "_meta": {"code": "en", "name": "English"},
            "app": {"title": "Remake"},
            "hud": {"quit_hint": "ESC to quit", "only_en": "English only"},
            "battle": {"sun": "Sun {count}"},
        },
    )
    return root


def test_available_sorted_with_labels(locale_dir: Path) -> None:
    i18n = I18n(locale_dir)
    assert i18n.available() == ["en", "zh_CN", "zh_TW"]
    assert i18n.languages() == [("en", "English"), ("zh_CN", "简体中文"), ("zh_TW", "繁體中文")]


def test_initial_locale_can_be_forced(locale_dir: Path) -> None:
    """语言表就绪前定格在英文：构造时就能指定当前语言，不必先切换一次。"""
    i18n = I18n(locale_dir, locale="en")
    assert i18n.locale == "en"
    assert i18n.default_locale == "zh_CN"
    assert i18n.t("app.title") == "Remake"


def test_translate_in_current_locale(locale_dir: Path) -> None:
    i18n = I18n(locale_dir)
    assert i18n.set_locale("zh_TW") is True
    assert i18n.locale == "zh_TW"
    assert i18n.label == "繁體中文"
    assert i18n.t("app.title") == "重製版"
    assert i18n.t("battle.sun", count=25) == "陽光 25"


def test_fallback_chain_zh_tw_to_default_to_en(locale_dir: Path) -> None:
    i18n = I18n(locale_dir)
    i18n.set_locale("zh_TW")

    # 繁中缺这个键 → 退到默认语言（zh_CN）
    assert i18n.t("hud.quit_hint") == "ESC 退出"
    # 简中也没有 → 退到 fallback（en）
    assert i18n.t("hud.only_en") == "English only"


def test_missing_key_returns_key_and_warns_once(locale_dir: Path, caplog: pytest.LogCaptureFixture) -> None:
    i18n = I18n(locale_dir)
    i18n.set_locale("en")

    with caplog.at_level("WARNING", logger="pvzpy.core.i18n"):
        assert i18n.t("menu.nope") == "menu.nope"
        assert i18n.t("menu.nope") == "menu.nope"

    warnings = [r for r in caplog.records if "missing translation 'menu.nope'" in r.getMessage()]
    assert len(warnings) == 1
    assert "menu.nope" in i18n.missing_keys()
    # 显式给了 default 就不该报缺失
    assert i18n.t("menu.nope", default="兜底") == "兜底"


def test_format_placeholders_and_bad_format(locale_dir: Path, caplog: pytest.LogCaptureFixture) -> None:
    i18n = I18n(locale_dir)
    assert i18n.t("battle.sun", count=3) == "阳光 3"

    # 没传参数就不做格式化，原样返回（占位符留着，一眼看出漏传）
    assert i18n.t("battle.sun") == "阳光 {count}"

    # 参数名对不上不能让 UI 崩，退回原文并记一条警告
    with caplog.at_level("WARNING", logger="pvzpy.core.i18n"):
        assert i18n.t("battle.sun", name="x") == "阳光 {count}"
    assert any("bad format" in r.getMessage() for r in caplog.records)


def test_locale_code_is_loose(locale_dir: Path) -> None:
    i18n = I18n(locale_dir)
    for alias in ("zh-CN", "zh_cn", "ZHCN", " ZH_CN "):
        assert i18n.set_locale(alias) is True
        assert i18n.locale == "zh_CN"
    # 只给语言部分时取第一个同前缀的语言
    assert i18n.set_locale("zh") is True
    assert i18n.locale == "zh_CN"
    assert i18n.set_locale("en-US") is True
    assert i18n.locale == "en"


def test_unknown_locale_keeps_previous(locale_dir: Path) -> None:
    i18n = I18n(locale_dir)
    i18n.set_locale("en")
    assert i18n.set_locale("ja_JP") is False
    assert i18n.locale == "en"


def test_cycle_walks_all_languages(locale_dir: Path) -> None:
    i18n = I18n(locale_dir)
    i18n.set_locale("en")
    assert i18n.cycle() == "zh_CN"
    assert i18n.cycle() == "zh_TW"
    assert i18n.cycle() == "en"
    assert i18n.cycle(step=-1) == "zh_TW"


def test_settings_drive_startup_and_save_roundtrip(tmp_path: Path, locale_dir: Path) -> None:
    config_dir = tmp_path / "configs"
    config_dir.mkdir()
    (config_dir / "settings.json").write_text(
        json.dumps({"display": {"show_fps": True}, "i18n": {"language": "zh_TW"}}),
        encoding="utf-8",
    )
    configs = ConfigManager(config_dir)
    configs.clear()
    configs.load_all()

    i18n = I18n(locale_dir)
    i18n.startup(SimpleNamespace(configs=configs))

    assert i18n.locale == "zh_TW"
    assert i18n.t("app.title") == "重製版"

    # 运行期切换并落盘，下次启动直接生效
    assert i18n.set_locale("en", save=True) is True
    on_disk = json.loads((config_dir / "settings.json").read_text(encoding="utf-8"))
    assert on_disk["i18n"]["language"] == "en"
    assert on_disk["display"]["show_fps"] is True


def test_startup_falls_back_when_language_unknown(tmp_path: Path, locale_dir: Path) -> None:
    config_dir = tmp_path / "configs"
    config_dir.mkdir()
    (config_dir / "settings.json").write_text(
        json.dumps({"i18n": {"language": "kl_GL"}}), encoding="utf-8"
    )
    configs = ConfigManager(config_dir)
    configs.clear()
    configs.load_all()

    i18n = I18n(locale_dir)
    i18n.startup(SimpleNamespace(configs=configs))
    assert i18n.locale == i18n.default_locale == "zh_CN"


def test_real_catalogs_share_the_same_keys() -> None:
    """三份真实语言包的键必须完全一致，否则就是漏翻译。"""
    files = sorted(REAL_LOCALE_DIR.glob("*.json"))
    assert [p.stem for p in files] == ["en", "zh_CN", "zh_TW"]

    key_sets = {
        path.stem: set(flatten(json.loads(path.read_text(encoding="utf-8")))) for path in files
    }
    reference = key_sets["en"]
    for code, keys in key_sets.items():
        assert keys == reference, f"{code} 与 en 的键不一致：{sorted(keys ^ reference)}"


def test_real_catalogs_load_through_manager() -> None:
    i18n = I18n(REAL_LOCALE_DIR)
    assert i18n.languages() == [("en", "English"), ("zh_CN", "简体中文"), ("zh_TW", "繁體中文")]
    assert i18n.set_locale("zh_TW") is True
    assert i18n.t("hud.quit_hint") == "ESC 離開"
    assert i18n.t("battle.wave", current=2, total=5) == "第 2 / 5 波"
    assert i18n.missing_keys() == []


def test_every_tr_key_used_in_code_exists() -> None:
    """代码里 ``tr("...")`` 用到的键必须都在语言包里，防止改文案时漏掉一处。"""
    pattern = re.compile(r'tr\(\s*"(log\.[A-Za-z0-9_.]+)"')
    used: set[str] = set()
    for path in Path("src").rglob("*.py"):
        used.update(pattern.findall(path.read_text(encoding="utf-8")))

    catalog = flatten(json.loads((REAL_LOCALE_DIR / "zh_CN.json").read_text(encoding="utf-8")))
    assert len(used) > 50, f"只扫到 {len(used)} 个键，正则可能失效了"
    missing = sorted(key for key in used if key not in catalog)
    assert not missing, f"代码用到但语言包里没有：{missing}"
