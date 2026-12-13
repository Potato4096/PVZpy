"""configs / ConfigManager 的单元测试（不依赖 pygame）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.core.config import Config, ConfigError
from src.core.config_manager import ConfigManager


@pytest.fixture()
def config_dir(tmp_path: Path) -> Path:
    (tmp_path / "constants.json").write_text(
        json.dumps(
            {
                "app": {"name": "PVZpy", "version": "0.1.0"},
                "window": {"width": 800, "height": 600, "resizable": False},
                "render": {"background": [22, 24, 26]},
                "time": {"logic_fps": 60, "max_frame_time": 0.25, "max_updates_per_frame": 5},
                "waves": [{"zombies": ["basic"]}, {"zombies": ["conehead"]}],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "settings.json").write_text(
        json.dumps({"display": {"show_fps": True}, "audio": {"master": 0.8}}),
        encoding="utf-8",
    )
    (tmp_path / "notes.txt").write_text("not a config", encoding="utf-8")
    return tmp_path


def test_load_all_only_picks_json(config_dir: Path) -> None:
    manager = ConfigManager(config_dir)
    manager.clear()
    loaded = manager.load_all()

    assert set(loaded) == {"constants", "settings"}
    assert manager.names() == ["constants", "settings"]
    assert "constants" in manager
    assert len(manager) == 2


def test_singleton_identity() -> None:
    assert ConfigManager() is ConfigManager()
    assert ConfigManager.instance() is ConfigManager()


def test_dotted_get_and_list_index(config_dir: Path) -> None:
    manager = ConfigManager(config_dir)
    manager.clear()
    manager.load_all()
    constants = manager.get_config("constants")

    assert constants.require_int("window.width") == 800
    assert constants.get_str("app.name") == "PVZpy"
    assert constants.get("waves.1.zombies") == ["conehead"]
    assert constants.get("missing.key", "fallback") == "fallback"
    assert constants.has("render.background") is True
    assert constants.has("render.nope") is False


def test_missing_key_raises_with_context(config_dir: Path) -> None:
    manager = ConfigManager(config_dir)
    manager.clear()
    manager.load_all()
    constants = manager.get_config("constants")

    with pytest.raises(ConfigError, match="window.height"):
        constants.require("window.height2")
    with pytest.raises(ConfigError, match="should be int"):
        constants.require_int("app.name")


def test_set_then_save_roundtrip(config_dir: Path) -> None:
    manager = ConfigManager(config_dir)
    manager.clear()
    manager.load_all()
    settings = manager.get_config("settings")

    assert settings.dirty is False
    settings.set("display.show_fps", False)
    settings.set("graphics.new_section.value", 42)  # 中间层自动创建
    assert settings.dirty is True

    manager.save("settings")
    assert settings.dirty is False

    on_disk = json.loads((config_dir / "settings.json").read_text(encoding="utf-8"))
    assert on_disk["display"]["show_fps"] is False
    assert on_disk["graphics"]["new_section"]["value"] == 42
    assert not (config_dir / "settings.json.tmp").exists()


def test_reload_discards_unsaved_changes(config_dir: Path) -> None:
    manager = ConfigManager(config_dir)
    manager.clear()
    manager.load_all()
    settings = manager.get_config("settings")

    settings.set("audio.master", 0.1)
    settings.reload()

    assert settings.get_float("audio.master") == pytest.approx(0.8)
    assert settings.dirty is False


def test_unknown_config_raises(config_dir: Path) -> None:
    manager = ConfigManager(config_dir)
    manager.clear()
    manager.load_all()

    with pytest.raises(ConfigError, match="not loaded"):
        manager.get_config("audio_missing")
    assert manager.try_get_config("audio_missing") is None


def test_invalid_json_reports_location(tmp_path: Path) -> None:
    bad = tmp_path / "broken.json"
    bad.write_text('{"a": 1,,}', encoding="utf-8")
    manager = ConfigManager(tmp_path)
    manager.clear()

    with pytest.raises(ConfigError, match="invalid JSON"):
        manager.load("broken")


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        Config.from_file("ghost", tmp_path / "ghost.json")


def test_save_all_skips_clean_configs(config_dir: Path) -> None:
    manager = ConfigManager(config_dir)
    manager.clear()
    manager.load_all()
    manager.set("settings", "audio.muted", True)

    assert manager.save_all() == 1
    assert json.loads((config_dir / "settings.json").read_text(encoding="utf-8"))["audio"]["muted"] is True
