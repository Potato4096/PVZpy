# PVZpy · 植物大战僵尸重制版

用 Pygame 做的植物大战僵尸重制版。单机、2D、固定视角、关卡制塔防。

## 快速开始

```bash
# 依赖
.venv/Scripts/python.exe -m pip install -r requirements.txt

# 运行
.venv/Scripts/python.exe main.py
```

## 文档

- [架构设计](docs/ARCHITECTURE.md) —— 分层、模块职责、实体模型、数据驱动与全局约定
- [开发计划](docs/ROADMAP.md) —— P0~P8 分阶段任务清单与里程碑

## 目录

| 路径 | 说明 |
| --- | --- |
| `main.py` | 唯一程序入口 |
| `src/` | 游戏核心代码（`core` 引擎 / `scenes` 场景 / `entities` 实体 / `world` 玩法 / `ui` 界面 / `defs` 数据 / `save` 存档） |
| `configs/` | 所有 JSON 配置：`constants.json` 运行常量、`settings.json` 用户偏好、数值表、`levels/` 关卡 |
| `assets/` | 原版美术与音频（`images/reanim` 动画与部件贴图、`images/images` 背景卡片、`images/audio` 音效与 BGM、`images/fonts` 字体） |
| `logs/` | 运行日志（`FILE_LOGGING = True` 时才生成，已 gitignore） |
| `saves/` | 本地存档（已 gitignore） |
| `tests/` | 单元测试与无头冒烟测试 |
| `docs/` | 架构与计划文档 |

## 环境

- Python 3.14.7
- pygame-ce 2.5.8 / colorlog / PyOpenGL（仅 opengl 后端需要）
- Windows（开发环境），窗口 800×600

## 渲染后端

`configs/settings.json` 里改一行即可切换，重启生效：

```json
{ "display": { "renderer": "software" } }
```

| 值 | 说明 |
| --- | --- |
| `software` | 默认，窗口表面直接绘制，零依赖 |
| `opengl` | CPU 合成 + GL 纹理上传，需要 PyOpenGL |

名字写错、PyOpenGL 缺失或驱动不支持时，会自动回退到 `software` 并记一条警告，
不会导致游戏启动失败。绘制代码只面对 `Renderer.surface`，与后端无关。

## 资源与动画

`AssetManager` 递归扫描 `assets/`，按扩展名归类，名字大小写/下划线/`IMAGE_REANIM_` 前缀都不敏感：

```python
game.assets.image("PeaShooter_Head")          # 也能写 IMAGE_REANIM_PEASHOOTER_HEAD
game.assets.sound("plant")
game.assets.music_path("mainmenu")            # 音乐只给路径，由 AudioManager 流式播放
game.assets.font("pvz2", 20)
game.assets.reanim("PeaShooter")              # 解析成 Reanim 对象
```

动画由 `src/core/reanim.py` 解析（原版 reanim 关键帧格式）：

```python
anim = game.assets.reanim("PeaShooter")
anim.actions()                                # 动作段：[anim_idle 4-28, anim_head_idle 29-53, ...]
pose = anim.pose(90)                          # 某一帧要画的图层，从底到顶
draw_pose(surface, pose, origin, game.assets.image)   # 直接画到 surface
```

注意一个 reanim 里串着多个动作段，`anim_idle` 只管身体、`anim_head_idle` 只管头，
要**叠加**播放；单取一帧往往只有半个角色。详见架构文档 §7.1。

## 启动方式

必须在**项目根目录**运行，配置与资源都走相对路径：

```bash
python main.py
```
