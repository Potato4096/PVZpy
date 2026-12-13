# PVZpy 分阶段开发计划

> 原则：**每个阶段结束都能运行、能看见东西**，不做「写两周才第一次开窗」。
> 先纵向打通一条最小可玩链路（种豌豆 → 打死一个僵尸），再横向堆内容。
> 预计总工时约 13~18 个工作日（按每天 4~6 小时有效编码估算），仅作参考。

---

## 阶段总览

| 阶段 | 主题 | 核心产出 | 验收标准 | 预估 |
| --- | --- | --- | --- | --- |
| **P0** | 工程骨架 | 800×600 窗口、日志、配置管理器、管理器基类 | `python main.py` 出窗口，日志按 `[时间][模块][级别]` 打印，常量从 JSON 读出 | 0.5d |
| **P1** | 引擎核心 | 场景栈、资源、动画、音频、事件、输入 | 两个场景可互相切换；播放一段动画与音效；素材缺失不崩 | 2d |
| **P2** | 战场与网格 | 草坪、背景、网格坐标、悬停高亮 | 屏幕上出现草坪，鼠标悬停格子高亮，F1 可见网格与坐标 | 1d |
| **P3** | 种植与阳光 | 卡槽选择、落位、冷却、阳光经济、3 种植物 | 花费阳光种下向日葵/豌豆射手/坚果，阳光产出与消耗正确 | 1.5d |
| **P4** | 僵尸与战斗 | 僵尸状态机、豌豆命中、伤害、死亡、小推车 | 僵尸走过来、啃植物、被豌豆打死；僵尸到家触发小推车 | 2d |
| **P5** | 关卡与波次 | 波次调度、进度条、胜负判定、结算 | 1-1 关卡可从开局打到通关，输赢都有结算界面 | 1.5d |
| **P6** | 内容扩充 | 12+ 植物、8+ 僵尸、4 种场景 | 每种生物机制可用；至少 10 关可通关 | 3d |
| **P7** | 元游戏 | 菜单、选关、暂停、设置、存档 | 进度持久化，重开游戏续上；设置生效并保存 | 2d |
| **P8** | 打磨与发布 | 平衡、性能、音乐音效、打包 | 逻辑稳定 60 Hz 且渲染不掉帧；PyInstaller 出单文件 exe | 1.5d |

---

## P0 · 工程骨架

**目标**：把「能跑起来的最小骨架」立住，后续所有代码有地方放。

- [x] `.gitignore`：`__pycache__/`、`.venv/`、`logs/`、`saves/*.json`、`*.pyc`、`.ruff_cache/`
- [x] `requirements.txt`：`pygame-ce==2.5.8`、`colorlog`；`requirements-dev.txt`：`pytest`、`ruff`
- [x] `src/core/logger.py`：colorlog 彩色控制台 + 可选文件输出（`LOG_LEVEL` / `FILE_LOGGING`）
- [x] `src/core/manager.py`：`Manager` 基类（`startup` / `update` / `shutdown`）
- [x] `src/core/config.py`：`Config`（点号路径读写、原子保存、类型化取值）
- [x] `src/core/config_manager.py`：`ConfigManager` 单例，遍历 `configs/*.json` 全量加载
- [x] `configs/constants.json` + `configs/settings.json`
- [x] `src/core/render/`：`Renderer` 统一接口 + `software` / `opengl` 两后端 + 注册表与自动回退
- [x] `settings.json` 的 `display.renderer` 用字符串选后端（为 `vulkan` 等预留）
- [x] `src/game.py`：`Game`（管理器启动 → 应用常量 → 选后端建窗口 → 主循环）
- [x] 主循环拆成三步：`handle_event` / `update` / `draw`
- [x] 逻辑帧与渲染帧解耦：`time.logic_fps` 固定步长 + 累加器补帧，渲染不设帧率上限
- [x] `main.py`：日志初始化 → 打印横幅 → 构造 `Game` → `run()`，异常有退出码
- [x] 建立 `assets/`、`configs/`、`saves/`、`logs/`、`tests/`、`docs/` 目录
- [x] `tests/`：`Config` 读写往返 + 渲染后端 + 无头冒烟测试
- [x] `README.md`：环境准备、启动命令、目录说明

**验收**：`python main.py` 弹出 800×600 窗口，日志形如 `[2026-12-13 16:04:30][game][INFO] game ready (800x600 | logic 60 Hz @ 0.0167s | render unlimited | renderer=software)`，ESC 或关闭按钮退出码 0；把 `display.renderer` 改成 `opengl` 后窗口照常、日志显示 GL 版本；HUD 上渲染帧率明显高于 60 而逻辑稳定在 60 Hz；`pytest` 全绿。
**提交**：`chore(P0): 建立工程骨架与运行基线`

---

## P1 · 引擎核心

**目标**：把「与僵尸无关的通用能力」一次做对，避免后续每个场景重复造轮子。

- [ ] `core/scene.py`：`Scene` 基类（`on_enter/on_exit/handle_input/update/draw`）+ `SceneManager` 栈式管理（push/pop/replace）
- [x] `core/assets.py`：递归索引 `assets/`，按扩展名分 image/sound/music/font/reanim/data；懒加载 + 缓存；缺图给占位图、缺音效给 `None`、缺字体回退内置
- [x] `core/reanim.py`：reanim 解析器（关键帧继承、图片索引、动作段、绘制变换与批量绘制），146 个动画全量验证
- [ ] `core/animation.py`：`ReanimPlayer`（动作段叠加播放、帧推进、循环/单次、播完回调）与旧的精灵表 `Animation`
- [ ] `core/audio.py`：`AudioManager`（BGM 播放/淡出、SFX 通道池、音量、静音、同音效去抖）
- [ ] `core/events.py`：`EventBus` + 事件常量；订阅返回 token，场景销毁时统一退订
- [ ] `core/input.py`：`InputState`（鼠标位置、按下/抬起、滚轮、按键集合），坐标已换算为逻辑坐标
- [ ] `core/timer.py`：`Timer` / `Cooldown` / `Ticker`
- [ ] `core/text.py`：文本缓存 + 中文 TTF 加载（字体文件放 `assets/fonts/`）
- [ ] `core/debug.py`：F1 调试面板（FPS、实体数、帧耗时）
- [ ] `scenes/menu_scene.py` 雏形 + 一个空白 `scenes/battle_scene.py`，验证场景切换与栈渲染

**验收**：主菜单点「开始」进入空白战斗场景，ESC 返回菜单；菜单 BGM 能淡出、战斗能切曲；调试面板显示 FPS ≥ 60。
**提交**：`feat(P1): 引擎核心（场景/资源/动画/音频/事件/输入）`

---

## P2 · 战场与网格

**目标**：把「一块能种的草坪」画出来，坐标系先对齐。

- [ ] `world/lawn.py`：`world_to_cell` / `cell_to_world` / `cell_rect` / `is_valid_cell` / `cells[row][col]` 占位表
- [ ] `world/level.py`：关卡 JSON 加载 → `LevelDef`（背景、行列、可用植物、初始阳光、波次）
- [ ] `defs/schema.py` + `defs/loader.py`：先只支持 `LevelDef`，含字段校验与明确报错
- [ ] `scenes/battle_scene.py`：绘制背景图 + 草坪区域
- [ ] 鼠标悬停格高亮、非法区域不响应、`ui/cursor.py` 雏形
- [ ] `core/debug.py` 增加网格线、格坐标、鼠标逻辑坐标
- [ ] `tests/test_lawn.py`：坐标双向换算、边界格、非法输入

**验收**：鼠标在 9×5 草坪上移动，格子高亮跟手且不错位；窗口缩放到任意尺寸，高亮仍精确贴合格子。
**提交**：`feat(P2): 草坪网格与关卡加载`

---

## P3 · 种植与阳光

**目标**：核心经济闭环——阳光进、植物出。

- [ ] `defs/plants.json` + `PlantDef`（cost / cooldown / hp / art / attack）+ `registry.py` 反射实例化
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

- [ ] `defs/zombies.json` + `ZombieDef`（hp / speed / damage / attack_interval / armor）
- [ ] `entities/zombie.py`：状态机 `walk → eat → die`；入场动画（从右侧走入）、受击闪白、断臂/掉头
- [ ] `entities/zombies/basic.py`：普通僵尸
- [ ] `entities/projectile.py`：豌豆飞行、命中判定（同行最近僵尸）、命中特效
- [ ] `world/collision.py`：行内按 x 升序 + `bisect` 查找；矩形粗筛
- [ ] 僵尸找目标：脚下格植物 → 停下啃食（按 `attack_interval` 扣血）→ 植物死亡后继续走
- [ ] `entities/lawnmower.py`：每行一辆，僵尸越过阈值触发，横扫整行后消失
- [ ] 僵尸越界且无小推车 → 失败信号（先只打日志/弹提示）
- [ ] `world/battle.py`：固定顺序推进（见 ARCHITECTURE §4.2），把前面几阶段逻辑收拢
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

**验收**：1-1 从开局打到通关，进度条与旗标正确；放跑僵尸进入失败结算；暂停后战斗状态完全冻结（阳光不再增长、僵尸不动）。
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
- [ ] `scenes/settings_scene.py`：BGM/SFX 音量、全屏、显示 FPS，实时生效并持久化
- [ ] `pause_layer.py`：继续 / 重开 / 设置 / 退出到菜单
- [ ] 首选项与进度在重启后恢复

**验收**：通关 1-2 后退出游戏，重开时 1-3 已解锁、音量设置保留；手动改坏 `profile.json` 不崩溃而是回默认。
**提交**：`feat(P7): 菜单/选关/设置与存档`

---

## P8 · 打磨与发布

- [ ] 数值平衡：写无头批量仿真脚本，跑「固定阵容 vs 各关波次」，调 JSON
- [ ] 性能：峰值 120 僵尸 + 40 植物稳定 60 FPS；实体数与帧耗时进调试面板
- [ ] 手感：种植吸附、卡片回弹、阳光点击热区放大、命中顿帧
- [ ] 音乐音效全量接入；结算音乐切换
- [ ] PyInstaller 打包（`--add-data assets`），`asset_path()` 验证
- [ ] README 补截图、玩法说明、构建步骤

**验收**：打包后的 exe 在无 Python 环境的机器上双击可玩；全程无卡顿、无报错日志。
**提交**：`chore(P8): 平衡调优与打包发布`

---

## 里程碑

| 里程碑 | 时刻 | 判定 |
| --- | --- | --- |
| **M0 能开窗** | P0 结束 | `python main.py` 出画面 |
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
