# PVZpy 分阶段开发计划

> 原则：**每个阶段结束都能运行、能看见东西**，不做「写两周才第一次开窗」。
> 先纵向打通一条最小可玩链路（种豌豆 → 打死一个僵尸），再横向堆内容。
> 预计总工时约 13~18 个工作日（按每天 4~6 小时有效编码估算），仅作参考。
>
> **进度记号**：`[x]` 已完成 · `[~]` 进行中 · `[ ]` 未开始

---

## 阶段总览

| 阶段 | 主题 | 核心产出 | 验收标准 | 预估 | 状态 |
| --- | --- | --- | --- | --- | --- |
| **P0** | 工程骨架 | 800×600 窗口、日志、配置管理器、管理器基类、渲染后端 | `python main.py` 出窗口，日志按 `[时间][模块][级别]` 打印，常量从 JSON 读出 | 0.5d | ✅ 完成 |
| **P1** | 引擎核心 | 场景栈、资源、动画、音频、事件、输入 | 两个场景可互相切换；播放一段动画与音效；素材缺失不崩 | 2d | ✅ 完成 |
| **P2** | 战场与网格 | 草坪、背景、网格坐标、悬停高亮 | 屏幕上出现草坪，鼠标悬停格子高亮，F1 可见网格与坐标 | 1d | ⏳ |
| **P3** | 种植与阳光 | 卡槽选择、落位、冷却、阳光经济、3 种植物 | 花费阳光种下向日葵/豌豆射手/坚果，阳光产出与消耗正确 | 1.5d | ⏳ |
| **P4** | 僵尸与战斗 | 僵尸状态机、豌豆命中、伤害、死亡、小推车 | 僵尸走过来、啃植物、被豌豆打死；僵尸到家触发小推车 | 2d | ⏳ |
| **P5** | 关卡与波次 | 波次调度、进度条、胜负判定、结算 | 1-1 关卡可从开局打到通关，输赢都有结算界面 | 1.5d | ⏳ |
| **P6** | 内容扩充 | 12+ 植物、8+ 僵尸、4 种场景 | 每种生物机制可用；至少 10 关可通关 | 3d | ⏳ |
| **P7** | 元游戏 | 菜单、选关、暂停、设置、存档 | 进度持久化，重开游戏续上；设置生效并保存 | 2d | ⏳ |
| **P8** | 打磨与发布 | 平衡、性能、音乐音效、打包 | tps 稳定 30 且 fps 不设上限、全程不掉逻辑；PyInstaller 出单文件 exe | 1.5d | ⏳ |

---

## P0 · 工程骨架 ✅

**目标**：把「能跑起来的最小骨架」立住，后续所有代码有地方放。

- [x] `.gitignore`：`__pycache__/`、`.venv/`、`logs/`、`saves/*.json`、`*.pyc`、`*.miora`
- [x] `requirements.txt`：`pygame-ce==2.5.8`、`PyOpenGL`、`colorlog`；`requirements-dev.txt`：`pytest`（`ruff` 在 3.14 装不上，已注释）
- [x] `src/core/logger.py`：colorlog 彩色控制台 + 可选文件输出（`LOG_LEVEL` / `FILE_LOGGING`）
- [x] `main.py`：`setup_logging()` → 打印 5 行 ASCII 横幅（**必须是第一条日志**）→ 构造 `Game` → `run()`，异常带退出码（0 / 1 / 130）
- [x] `src/core/manager.py`：`Manager` 基类（`startup` / `on_startup` / `update` / `on_shutdown` / `shutdown`）
- [x] `src/core/config.py`：`Config`（点号路径读写、类型化取值、原子保存、`dirty` 标记）
- [x] `src/core/config_manager.py`：`ConfigManager` 单例，遍历 `configs/*.json` 全量加载
- [x] `configs/constants.json` + `configs/settings.json`
- [x] `src/core/render/`：`Renderer` 统一接口 + `software` / `opengl` 两后端 + 注册表与自动回退
- [x] `settings.json` 的 `display.renderer` 用字符串选后端（为 `vulkan` 等预留）
- [x] `src/game.py`：`Game`（管理器启动 → 应用常量 → 选后端建窗口 → 主循环）
- [x] 主循环拆成三步：`handle_event` / `update` / `draw`
- [x] **tps 与 fps 解耦**：`time.tps`（默认 30）固定步长 + 累加器补帧，渲染 fps 不设上限
- [x] 三道刹车：`max_frame_time` 单帧封顶、`max_updates_per_frame` 限步、掉队告警节流
- [x] `interpolation_alpha` 暴露亚步长比例，供渲染在两个逻辑步之间插值（reanim 已接入）
- [x] 建立 `assets/`、`configs/`、`saves/`、`logs/`、`tests/`、`docs/` 目录
- [x] `tests/`：`test_config`（读写往返）、`test_timing`（tps/fps 解耦）、`test_render`（后端）、`test_smoke`（无头）、`test_main`（横幅）
- [x] `README.md`：环境准备、启动命令、目录说明

**验收**：`python main.py` 弹出 800×600 窗口，日志形如
`[2026-12-13 16:44:26][game][INFO] game ready (800x600 | tps=30 @ 0.0333s | fps unlimited | renderer=software)`，
ESC 或关闭按钮退出码 0；把 `display.renderer` 改成 `opengl` 后窗口照常、日志显示 GL 版本；
HUD 上 fps 明显高于 30 而 tps 稳定在 30；`pytest` 全绿（当前 57 例）。

**提交记录**：`ade6ef7` 架构文档 → `491a20d` 框架骨架 → `65e4f21` 横幅 → `cf0eef7` 渲染后端 → `0a9adc2` 帧解耦 → `55fe4fd` 去中间层 → `cd1c55d` tps 改名

---

## P1 · 引擎核心 ✅

**目标**：把「与僵尸无关的通用能力」一次做对，避免后续每个场景重复造轮子。

**已完成**

- [x] `core/assets.py`：递归索引 `assets/`，按扩展名分 image/sound/music/font/reanim/data；懒加载 + 缓存；缺图给占位图、缺音效给 `None`、缺字体回退内置
- [x] `core/reanim.py`：reanim 解析器（关键帧继承、图片索引、动作段、变换与批量绘制），146 个动画全量验证（2694 轨道 / 404950 帧）
- [x] 名字归一化：`IMAGE_REANIM_PEASHOOTER_HEAD` ↔ `PeaShooter_Head.png`，无需映射表
- [x] `core/i18n.py`：`assets/i18n/*.json` 语言表（简中 / 繁中 / English），点号取值 + 回退链 + 运行期切换并写回 `settings.json`；日志文本同样走 `tr()`

**其余引擎能力**

- [x] `core/scene.py`：`Scene` 基类（`on_enter` / `on_exit` / `handle_event` / `update` / `draw`）+ `SceneManager` 栈式管理（push / pop / replace）
- [x] `core/animation.py`：`ReanimPlayer` —— 多个动作段的独立帧游标、按状态切换（idle / shooting / blink）、叠加渲染、循环/单次、播完回调
- [x] 帧间插值：`Reanim.tween` 对位移/缩放/旋转/alpha 补间，场景按 `interpolation_alpha` 在逻辑步之间取过渡帧——12 fps 的 reanim 在 60/144Hz 上不再跳格（`ARCHITECTURE` §8.3.2）
- [x] `core/audio.py`：`AudioManager`（BGM 播放/淡出、SFX 通道池、音量、静音、同音效去抖）
- [x] `core/events.py`：`EventBus` + 事件常量；订阅返回 token，场景销毁时统一退订
- [x] `core/input.py`：`InputState`（鼠标位置、按下/抬起、滚轮、按键集合）
- [x] `core/timer.py`：`Timer` / `Cooldown` / `Ticker`（`dt` 恒为 `tick_dt`，冷却按 tick 累计）
- [x] `core/text.py`：文本渲染 LRU 缓存 + `assets.font("pvz2", size)`
- [x] `core/debug.py`：F1 调试面板（fps / tps / 实体数 / 帧耗时；网格留到 P2）
- [x] `ui/widgets.py`：`Widget` / `Label` / `Button` / `Panel` / `Row` / `Dialog` / `Toast` + `Theme`，菜单已改用控件搭建
- [x] `scenes/menu_scene.py` 雏形 + 一个空白 `scenes/battle_scene.py`，验证场景切换与栈渲染（按下层仍可见的浮层渲染方式）

**验收**：主菜单点「开始」进入空白战斗场景，ESC 返回菜单；菜单 BGM 能淡出、战斗能切曲；
调试面板同时显示 fps 与 tps（tps 应稳定在 30）；素材缺失时画面出现品红占位图而不是崩溃。

**P1 验收结果**（无头实机跑通）

```
menu:   depth 1  music=mainmenu
battle: depth 2  music=game     动画 idle + shoot 叠加
back:   depth 1  music=mainmenu
debug:  F1 面板 FPS/TPS/耗时/场景/实体数齐全
```

素材缺失不崩有两层保障：`AssetManager.image()` 返回品红占位图，`BattleScene` 捕获 `ReanimError`
只画文字；`tests/test_assets.py` 覆盖前者。

**提交记录**：`b243f13` i18n → `ecd3aa1` main 日志固定英文 → `e4b8e96` 事件总线 →
`74f65ca` 计时 → `13e6955` 输入 → `8923d01` 音频 → `a5bcd45` 文本缓存 →
`e4a4c62` reanim 播放器 → `af80d81` 场景栈 + 菜单/战斗 → `bda4637` 调试面板 →
`0c75308` UI 控件 → 主菜单换原版美术（见下）

**主菜单（超出原计划，提前做）**

原版主菜单本来就是一段 reanim（`SelectorScreen`），素材现成，所以直接用它摆位，
不再手搓矩形按钮：

- [x] 开场 `[0,40]` 单次落位 + 待机草叶循环 `[78,102]`
      （木牌 `[41,77]` 不播：原版待机时它是静止的；云 `[198,705]` 也不播——那是 212px/s
      的过场，改成取 523 帧姿态按原版实测 5.5px/s 自己漂。见 ARCHITECTURE §8.5）
- [x] 草叶按原版录像对速：0.05 倍率（11 秒整片只挪 1px），配 16 档亚像素瓦片，
      整像素 `round` 抹不掉的 0.02~0.26px/帧 位移才能画出来
- [x] 落位后合成静态底图缓存；天空 / 云 / 近景分三层，云单独一层按原版实测 5.5px/s 慢漂
      （亚像素 8 档，循环周期 = 屏宽；原版顺序：天空 → 云 → 树/墓碑）
- [x] 四块石板：`ImageButton` 常态图 / 高亮图，alpha 掩膜命中
- [x] 石板常态压暗一半（只有「开始冒险吧」亮着当焦点）——原版截图逐像素比出来的
- [x] 花压在石板上：原版轨道顺序 石板 → 草 → 花，顺序反了花瓣会被石板切一刀
- [x] 三只花瓶：「选项 / 帮助 / 退出」用素材原字图（悬停换绿字 `*_light`），坐标模板匹配量取
- [ ] 木牌玩家名（`settings.player.name`）——**暂缓**，凹槽先留空，等石板文案定稿
- [x] ESC → 确认退出；小游戏 / 解谜 / 生存 → 占位说明；回车直进冒险
- [x] 修素材坑：`SelectorScreen_BG_*` 是黑底 JPG，改用 `assets/images/` 下带 alpha 的 `bg_*`（别名表）

---

## P2 · 战场与网格

**目标**：把「一块能种的草坪」画出来，坐标系先对齐。

- [ ] `world/lawn.py`：`world_to_cell` / `cell_to_world` / `cell_rect` / `is_valid_cell` / `cells[row][col]` 占位表（全部读 `constants.json` 的 `lawn` 段，不写死像素）
- [ ] `world/level.py`：关卡 JSON 加载 → `LevelDef`（背景、行列、可用植物、初始阳光、波次）
- [ ] `defs/schema.py` + `defs/loader.py`：先只支持 `LevelDef`，含字段校验与明确报错
- [ ] `scenes/battle_scene.py`：绘制背景图 + 草坪区域
- [ ] 鼠标悬停格高亮、非法区域不响应、`ui/cursor.py` 雏形
- [ ] `core/debug.py` 增加网格线、格坐标、鼠标坐标
- [ ] `tests/test_lawn.py`：坐标双向换算、边界格、非法输入

**验收**：鼠标在 9×5 草坪上移动，格子高亮跟手且不错位；改 `lawn.origin_x` 后网格整体平移、高亮依然贴合格子。
**提交**：`feat(P2): 草坪网格与关卡加载`

---

## P3 · 种植与阳光

**目标**：核心经济闭环——阳光进、植物出。

- [ ] `configs/plants.json` + `defs/schema.py` 的 `PlantDef`（cost / cooldown / hp / anim / attack）+ `registry.py` 反射实例化
- [ ] `entities/plant.py`：格子归属、HP、种植动画、被铲除
- [ ] `entities/plants/`：`sunflower`（周期产阳光）、`peashooter`（周期射击，本阶段只做动画与冷却）、`wallnut`（纯血包）
- [ ] `world/sun_manager.py`：初始阳光、天降阳光间隔随机、`spend()` / `earn()`
- [ ] `entities/sun.py`：天降漂移 + 落点停留 + 点击收集 + 超时消失 + `+25` 飘字
- [ ] `ui/seed_bank.py`：卡槽绘制、冷却遮罩、阳光不足变灰、选中/取消
- [ ] `ui/hud.py`：阳光计数、暂停按钮
- [ ] 种植流程：选中卡 → 预览跟手 → 合法格绿框/非法红框 → 点击落位 → 扣阳光 → 进冷却
- [ ] 冷却系统接到 `Cooldown`，支持卡片切换时保留进度

**验收**：50 初始阳光种下向日葵；向日葵每 ~24s 产 25 阳光；阳光不足时卡片变灰且无法种植；同一格不能重复种；冷却条按比例回落。
**提交**：`feat(P3): 种植交互与阳光经济`

---

## P4 · 僵尸与战斗（首个可玩版本 M1）

**目标**：出现「能被打死的敌人」，形成最小战斗闭环。**这是最重要的里程碑**。

- [ ] `configs/zombies.json` + `ZombieDef`（hp / speed / damage / attack_interval / armor）
- [ ] `entities/zombie.py`：状态机 `walk → eat → die`；入场动画（从右侧走入）、受击闪白、断臂/掉头
- [ ] `entities/zombies/basic.py`：普通僵尸
- [ ] `entities/projectile.py`：豌豆飞行、命中判定（同行最近僵尸）、命中特效
- [ ] `world/collision.py`：行内按 x 升序 + `bisect` 查找；矩形粗筛
- [ ] 僵尸找目标：脚下格植物 → 停下啃食（按 `attack_interval` 扣血）→ 植物死亡后继续走
- [ ] `entities/lawnmower.py`：每行一辆，僵尸越过阈值触发，横扫整行后消失
- [ ] 僵尸越界且无小推车 → 失败信号（先只打日志/弹提示）
- [ ] `world/battle.py`：固定顺序推进（见 ARCHITECTURE §4.4），把前面几阶段逻辑收拢
- [ ] `entities/effect.py`：爆炸、咬合、飘字

**验收**：一个豌豆射手能稳定打死一个普通僵尸（约 10 发）；僵尸啃坚果时坚果掉血、死后僵尸继续前进；僵尸走到最左触发小推车并清行。
**提交**：`feat(P4): 僵尸状态机与战斗闭环`

---

## P5 · 关卡与波次

**目标**：一场有始有终的关卡。

- [ ] `world/wave_manager.py`：波次延迟、逐个生成、大波旗标与音效、剩余数统计、通关判定
- [ ] `ui/hud.py`：波次进度条 + 旗标 + 僵尸头标记
- [ ] `scenes/result_scene.py`：胜利（解锁下一关、奖励）/ 失败（重试 / 回菜单）
- [ ] `scenes/battle_scene.py`：接入暂停（`pause_layer.py`）、重开、退出
- [ ] `configs/levels/1-1.json`：3 波、含一个大波
- [ ] `tests/test_wave.py`：总生成数守恒、波次按序、清空后判定胜利

**验收**：1-1 从开局打到通关，进度条与旗标正确；放跑僵尸进入失败结算；
暂停后战斗状态完全冻结（阳光不再增长、僵尸不动 —— 因为 `update` 不再被调用）。
**提交**：`feat(P5): 波次调度与关卡胜负结算`

---

## P6 · 内容扩充

**目标**：从「一个关卡」到「一个游戏」。分三批推进，每批都保持可玩。

**6.1 植物（每批 4 个）**
- [ ] 第一批：`cherry_bomb`（范围爆炸）、`potato_mine`（埋雷延时）、`snow_pea`（减速）、`repeater`（双发）
- [ ] 第二批：`chomper`（吞噬+咀嚼冷却）、`squash`（压扁）、`threepeater`（三行）、`spikeweed`（地刺，僵尸可踩过）
- [ ] 第三批：`torchwood`（点燃豌豆）、`jalapeno`（整行烧）、`tallnut`（高坚果）、`puff_shroom`（夜间短射程）

**6.2 僵尸**
- [ ] 护甲类：`conehead`（路障）、`buckethead`（铁桶，护甲先掉）
- [ ] 特殊类：`newspaper`（暴走加速）、`pole_vaulting`（跳过第一株植物）
- [ ] 高威胁：`football`（高速高血）、`balloon`（飞行，需仙人掌/三叶草）、`gargantuar`（巨人不吃控）

**6.3 场景与机制**
- [ ] 夜间：无天降阳光、蘑菇卡生效
- [ ] 泳池：6 行、水面/荷叶、潜水僵尸
- [ ] 屋顶：斜坡、花盆限制
- [ ] 关卡选择地图：10 关按进度解锁

**验收**：任一植物/僵尸的机制都能在实机复现；10 关全部可通关且难度递增；新增一种植物只需「1 个类 + 1 段 JSON」。
**提交**：`feat(P6): 植物/僵尸/场景内容扩充`

---

## P7 · 元游戏

**目标**：像一个成品游戏那样被使用。

- [ ] `save/profile.py`：`profile.json` 原子写、`schema_version` 迁移、损坏时回退默认
- [ ] `scenes/menu_scene.py`：标题、开始、选关、设置、退出
- [ ] `scenes/level_select_scene.py`：关卡节点 + 锁定态 + 通关星级
- [ ] `scenes/settings_scene.py`：BGM/SFX 音量、全屏、渲染后端、显示 fps，实时生效并写回 `settings.json`
- [ ] `pause_layer.py`：继续 / 重开 / 设置 / 退出到菜单
- [ ] 首选项与进度在重启后恢复

**验收**：通关 1-2 后退出游戏，重开时 1-3 已解锁、音量设置保留；手动改坏 `profile.json` 不崩溃而是回默认。
**提交**：`feat(P7): 菜单/选关/设置与存档`

---

## P8 · 打磨与发布

- [ ] 数值平衡：写无头批量仿真脚本，跑「固定阵容 vs 各关波次」，调 JSON
- [ ] 性能：峰值 120 僵尸 + 40 植物，**fps 不设上限但 tps 稳定 30、不出现掉队告警**；实体数与帧耗时进调试面板
- [ ] 手感：种植吸附、卡片回弹、阳光点击热区放大、命中顿帧
- [ ] 音乐音效全量接入；结算音乐切换
- [ ] PyInstaller 打包（`--add-data assets`），验证相对路径在 `sys._MEIPASS` 下仍可解析
- [ ] README 补截图、玩法说明、构建步骤

**验收**：打包后的 exe 在无 Python 环境的机器上双击可玩；全程无卡顿、无报错日志。
**提交**：`chore(P8): 平衡调优与打包发布`

---

## 里程碑

| 里程碑 | 时刻 | 判定 |
| --- | --- | --- |
| **M0 能开窗** | P0 结束 ✅ | `python main.py` 出画面，tps/fps 分别可观测 |
| **M1 能打** | P4 结束 | 种豌豆能稳定打死僵尸 |
| **M2 能通关** | P5 结束 | 1-1 有完整胜负 |
| **M3 能玩** | P7 结束 | 10 关 + 存档 + 菜单，可交付 |
| **M4 能发** | P8 结束 | 单文件 exe |

---

## 执行纪律

1. **每阶段一次提交**，信息带阶段号；跑不通不提交。
2. 阶段内任务按清单自上而下做，避免并行铺开导致长期不可运行。
3. 遇到「要不要重构」的犹豫：只要当前阶段验收通过就继续，重构留到 P8 之前统一做。
4. 任何时候缺美术资源，先用占位图（`AssetManager` 兜底），不阻塞逻辑开发。
5. 数值只在 JSON 里调，一旦发现在代码里写死数字就当场挪出去。
6. 文档随代码走：改了接口、常量或时间模型，同一次提交里更新 `docs/`，不留「以后补」。
