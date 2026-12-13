# PVZpy · 植物大战僵尸重制版

用 Pygame 做的植物大战僵尸重制版。单机、2D、固定视角、关卡制塔防。

## 快速开始

```bash
# 依赖
.venv/Scripts/python.exe -m pip install -r requirements.txt

# 运行（必须在项目根目录，配置与资源都走相对路径）
.venv/Scripts/python.exe main.py

# 测试（无头，不需要窗口）
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
.venv/Scripts/python.exe -m pytest
```

## 文档

- [架构设计](docs/ARCHITECTURE.md) —— 分层、模块职责、实体模型、数据驱动与全局约定
- [开发计划](docs/ROADMAP.md) —— P0~P8 分阶段任务清单与里程碑

## 当前进度

**P0 工程骨架 + P1 引擎核心已完成，主菜单已换成原版美术。**
菜单是原版 `SelectorScreen` 那段 reanim：版面从下方升上来落位，之后木牌轻晃、
墓碑脚下的草叶在摆、天上六朵云依次飘过；四块石板可点、悬停会亮，
花瓶上的「选项 / 帮助 / 退出」也能点。木牌上的玩家名这一版先留空。
但还没有可玩的游戏内容——种植物从 P3 开始，僵尸从 P4 开始。

石板的明暗照原版来：「开始冒险吧」亮着当焦点，另外三块压暗一半（截图逐像素比出来的），
鼠标移上去才亮起来。

| 按键 | 作用 |
| --- | --- |
| 鼠标 | 选石板（开始冒险 / 小游戏 / 解谜 / 生存）、点花瓶（选项 / 帮助 / 退出） |
| 任意键 / 点击 | 跳过开场动画 |
| `Enter` | 直接开始冒险 |
| `ESC` | 关对话框；菜单里再按一次开「确定退出」，战斗里返回菜单 |
| `F1` | 调试面板（fps / tps / 帧耗时 / 场景 / 实体数） |
| `F2` | 循环切换语言：简体 → 繁体 → English |

木牌第一块下方的凹槽在原版写玩家名，这一版**留空**（要先跟着牌子晃、再处理换名与截断，
等石板文案定稿一起做）。
石板和花瓶上的字都是**素材图里画好的**，所以不随语言切换变——`F2` 只影响对话框文案。
场景栈、reanim 动画、音频、事件总线、输入、计时、文本缓存与 UI 控件都已就位；
下一步是 P2 的草坪网格与关卡加载。

![主菜单](docs/images/main-menu.png)

## 目录

| 路径 | 说明 |
| --- | --- |
| `main.py` | 唯一程序入口 |
| `src/` | 游戏核心代码（`core` 引擎 / `scenes` 场景 / `entities` 实体 / `world` 玩法 / `ui` 界面 / `defs` 数据 / `save` 存档） |
| `configs/` | 所有 JSON 配置：`constants.json` 运行常量、`settings.json` 用户偏好（数值表与 `levels/` 随 P3/P5 补上） |
| `assets/` | 原版素材，`AssetManager` 按扩展名索引：`images/` 整图、`reanim/` 动画与部件贴图、`audio/{bgm,sfx}/`、`fonts/`、`data/` |
| `assets/i18n/` | 语言包：`zh_CN.json` / `zh_TW.json` / `en.json`，一个文件 = 一门语言 |
| `logs/` | 运行日志（`FILE_LOGGING = True` 时才生成，已 gitignore） |
| `saves/` | 本地存档（已 gitignore） |
| `tests/` | 单元测试与无头冒烟测试 |
| `docs/` | 架构与计划文档 |

## 环境

- Python 3.14.7
- pygame-ce 2.5.8 / colorlog / PyOpenGL（仅 opengl 后端需要）
- Windows（开发环境），窗口 800×600

## 时间模型

**tps** 与 **fps** 完全解耦，两个词不要混用：

| 词 | 含义 | 配置 |
| --- | --- | --- |
| **tps** | 每秒逻辑步数，固定步长推进 | `constants.json` 的 `time.tps`，默认 **30** |
| **fps** | 每秒渲染帧数 | **不设上限**，能画多快就画多快 |

主循环用累加器衔接：一帧可能推进 0 个逻辑步（fps 高于 tps），也可能补多个（掉帧），
剩余不足一步的时间通过 `Game.interpolation_alpha` 供渲染插值。
逻辑结果与机器性能无关，同样的输入在不同机器上得到同样的过程。

窗口右上角的 HUD 同时显示两者，例如 `1266.2 FPS | 30.0 TPS`。
卡顿时有 `max_frame_time`（单帧封顶）与 `max_updates_per_frame`（限步）两道刹车，不会追帧雪崩。

## 日志

`src/core/logger.py` 顶部两个开关：

```python
LOG_LEVEL = logging.DEBUG     # 级别
FILE_LOGGING = False          # True 则额外写 logs/YYYY-MM-DD_HH-MM-SS.log
```

也可以临时改级别：`PVZPY_LOG_LEVEL=WARNING python main.py`。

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
要**叠加**播放；单取一帧往往只有半个角色。详见架构文档 §8.3。

主菜单就是这套东西的实机样例：整屏是一段 reanim（`SelectorScreen`），
开场单次、待机三组循环（木牌 / 草 / 云）叠着播。做法与素材坑见架构文档 §8.5。

## 多语言（i18n）

一套语言 = `assets/i18n/<code>.json` 一个文件，加语言只需丢一个 json，代码不用改。
当前有简体中文（`zh_CN`，默认）、繁體中文（`zh_TW`）、English（`en`，回退语言）。

在 `configs/settings.json` 里切换，重启生效：

```json
{ "i18n": { "language": "zh_TW" } }
```

代码里取值（点号路径，支持 `str.format` 占位符）：

```python
game.i18n.t("hud.quit_hint")                     # 'ESC 退出'
game.i18n.t("battle.wave", current=2, total=5)   # '第 2 / 5 波'
game.i18n.set_locale("en", save=True)            # 运行期切换，并写回 settings.json
game.i18n.cycle()                                # 按顺序切下一门语言
```

缺 key 会按「当前语言 → `zh_CN` → `en` → key 本身」逐级回退，不会崩，也不会静默：
漏翻译会在日志里留一条 `missing translation` 警告。游戏内按 **F2** 可临时循环切换语言
（P7 会做成设置界面）。

日志文本也跟随语言：`log.info(tr("log.game.ready", ...))`。语言表就绪前（进程刚起、`settings.json` 还没读）
那几行固定英文，`I18n` 启动后就是配置里的语言。详见架构文档 §6 与 §8.4。

## 启动方式

必须在**项目根目录**运行，配置与资源都走相对路径：

```bash
python main.py
```
