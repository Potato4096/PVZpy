# PVZpy 架构设计

> 植物大战僵尸重制版 · Pygame 实现
> 目标：单机、2D、固定视角、数据驱动的关卡制塔防。先做「白天前院 1-1 ~ 1-10」，再做夜间/泳池/屋顶与特殊僵尸。
>
> **文档说明**：本文描述**当前代码的真实状态**。每个模块标了状态，不要按未标注的东西写代码：
>
> - `✅` 已实现，可直接用
> - `🚧` 进行中（P1）
> - `⏳` 规划中，接口尚未存在（阶段号见 `ROADMAP.md`）

---

## 1. 技术选型与关键决策

| 决策点 | 选择 | 理由 |
| --- | --- | --- |
| 渲染库 | **pygame-ce 2.5.8**（`import pygame`） | Python 3.14 有 cp314 轮子；社区维护版，性能与 API 兼容 pygame 2.x |
| 运行基线 | 固定窗口 **800×600**（PVZ 原版比例），不做缩放层 | 坐标即像素，省掉一层换算；窗口固定，UI 不会因缩放走样 |
| 渲染后端 | 字符串选择 `software` / `opengl`，统一 `Renderer` 接口 | 一套绘制代码跑多个后端，后续加 `vulkan` 只增一个类 |
| 时间模型 | 逻辑固定 **30 tps**（`constants.json` 的 `time.tps`），渲染 **fps 不设上限** | 逻辑结果与硬件/帧率无关；掉帧只丢画面不丢时间，可复现、可回放 |
| 实体模型 | 轻量继承层次（非 ECS） | 实体类型有限（植物/僵尸/投射物/掉落物），继承 + 组合足够，ECS 属过度设计 |
| 配置驱动 | JSON（`configs/*.json`）→ `Config` 对象 | 调数值不改代码；一个文件对应一个 `Config`，`ConfigManager` 全量加载 |
| 动画格式 | 直接读原版 **reanim**（不自建精灵表） | 原版资源随包就有，省掉切图与手工对齐；解析器已 146 个文件全量验证 |
| 解耦 | 同步事件总线（`EventBus`）⏳ | 僵尸死亡 → 掉阳光/加进度/播特效，无需互相持有引用 |
| 层级划分 | **逻辑层不依赖 pygame 显示** | `world/` 可在无头环境跑单元测试与批量平衡仿真 |
| 路径 | 全部用相对路径，以项目根为工作目录 | 不单独维护路径模块，改目录就是改字符串 |
| 日志 | `colorlog` 彩色控制台 + 可选文件输出（默认关） | 开发期一眼看清「哪个模块 / 什么级别」 |
| 存档 | `saves/*.json`，带 `schema_version` + 原子写 ⏳ | 崩溃不损坏存档；后续加字段可迁移 |

**术语（全项目统一，代码与日志里不再混用）**

| 词 | 含义 | 来源 |
| --- | --- | --- |
| **tps** | 每秒逻辑步数（ticks per second） | `Game.tps` ← `time.tps`，默认 30 |
| **tick** | 一个逻辑步，固定时长 `Game.tick_dt` | `Game.tick_count` 计数 |
| **fps** | 每秒渲染帧数，**不设上限** | `_render_meter` 实测 |
| **frame_dt** | 这一帧真实经过的秒数 | `perf_counter()` 差值 |

**明确不做（v1 非目标）**：联机、手机移植、无尽/小游戏模式、Dr. Zomboss Boss 战、3D/粒子物理。

---

## 2. 分层架构

```
┌────────────────────────────────────────────────────────────┐
│ 入口层    main.py ──▶ src/game.py (Game: 初始化 / 主循环)     │
├────────────────────────────────────────────────────────────┤
│ 场景层    scenes/   菜单 ✅ · 战斗 🚧 · 选关/暂停/结算/设置 ⏳  │  🚧
├────────────────────────────────────────────────────────────┤
│ 表现层    ui/       卡槽 · HUD · 通用控件 · 手持植物光标       │  ⏳
│           entities/ 植物 · 僵尸 · 投射物 · 阳光 · 小推车      │  ⏳
├────────────────────────────────────────────────────────────┤
│ 玩法层    world/    草坪网格 · 波次调度 · 阳光经济 · 碰撞 · 关卡 │  ⏳
├────────────────────────────────────────────────────────────┤
│ 引擎层    core/     配置 · 资源 · reanim · 渲染后端 · 日志      │  ✅
│                     场景栈 · 动画 · 音频 · 事件 · 输入 · 计时    │  ✅
├────────────────────────────────────────────────────────────┤
│ 数据层    defs/ (schema+registry+loader) · configs/*.json    │  ⏳ / ✅
└────────────────────────────────────────────────────────────┘
```

**依赖规则（硬约束）**

1. 只能向下依赖，**禁止** `core/` 反向 import `entities/`、`world/`、`scenes/`。
2. `world/` 不得 `import pygame.display`，只可用 `pygame.Rect`、`Vector2` 等纯数学类型 → 保证可测试。
3. 跨模块通信只走三条路：`BattleWorld` 持有的数据、`EventBus` 事件、构造函数注入。
4. 全局单例**只允许 `ConfigManager`**；其余管理器由 `Game` 持有（`Game.assets` 等），不做模块级 `global`。
5. 不做纯转发层：只服务一处调用的薄函数直接内联（除非它本身是一段有独立语义的步骤）。

---

## 3. 目录结构与职责

状态列对应当前提交，未标注的目录是空目录或仅有 `__init__.py`。

```
PVZpy/
├── main.py                       # ✅ 唯一入口：日志初始化 → 打印横幅 → Game → run()，异常带退出码
├── requirements.txt              # ✅ pygame-ce==2.5.8 / PyOpenGL / colorlog
├── requirements-dev.txt          # ✅ pytest（ruff 在 3.14 装不上，已注释）
├── pytest.ini                    # ✅ testpaths=tests, pythonpath=., addopts=-q
├── README.md                     # ✅ 环境、启动、目录说明
├── docs/
│   ├── ARCHITECTURE.md           # 本文
│   ├── ROADMAP.md                # 分阶段开发计划
│   └── images/reanim-demo.png    # ✅ 解析器实际渲染结果
├── assets/                       # ✅ 原版资源：按扩展名索引，不依赖目录结构
│   ├── images/                   #   背景 / 卡槽 / 按钮 / 铲子等整图
│   ├── reanim/                   #   146 个 .reanim + 部件贴图（同一目录，靠扩展名区分）
│   ├── audio/bgm/                #   背景音乐（.ogg）→ AssetKind.MUSIC
│   ├── audio/sfx/                #   音效（.ogg）→ AssetKind.SOUND
│   ├── fonts/pvz2.ttf            #   唯一字体
│   ├── data/levels/              #   预留：关卡数据
│   └── i18n/                     # ✅ 语言包：zh_CN.json / zh_TW.json / en.json，一个文件 = 一门语言
├── configs/                      # ✅ 一个 json = 一个 Config 对象
│   ├── constants.json            #   运行常量（窗口 / tps / 渲染 / 草坪网格）
│   ├── settings.json             #   用户偏好（音频 / 显示），运行期可写回
│   └── levels/                   #   空（P5 起放 1-1.json 等，子目录不参与自动加载）
├── logs/                         # 运行日志（gitignore；FILE_LOGGING=True 才有）
├── saves/                        # 存档（gitignore）
├── tests/
│   ├── helpers.py                # ✅ drive(game, dt, times)：驱动主循环三步
│   ├── test_config.py            # ✅ Config / ConfigManager 读写往返、dirty、错误定位
│   ├── test_main.py              # ✅ 横幅行数与宽度一致性
│   ├── test_smoke.py             # ✅ 无头启动、管理器顺序、常量落地、幂等 shutdown
│   ├── test_render.py            # ✅ 注册表、接口一致性、软件渲染、真实 GL 往返、回退
│   ├── test_timing.py            # ✅ tps/fps 解耦：0 步、补多步、封顶、插值、帧率无关
│   ├── test_assets.py            # ✅ 资源索引、键归一化、缺失回退
│   ├── test_i18n.py              # ✅ 语言包加载、回退链、宽松代码、切换落盘、三语键一致性
│   ├── test_events.py            # ✅ 派发、退订、owner 批量退订、延迟队列与重入
│   ├── test_timer.py             # ✅ 到期只触发一次、冷却就绪语义、Ticker 补发与浮点容差
│   ├── test_input.py             # ✅ 边沿跨帧不丢、多 tick 只消费一次、失焦清理
│   ├── test_audio.py             # ✅ 音量分层/夹取、去抖、切曲队列、无 mixer 降级
│   ├── test_text.py              # ✅ 缓存命中、LRU 淘汰、anchor 定位
│   ├── test_animation.py         # ✅ 窗口切分、多段叠加、循环/单次/回调、hold、speed
│   ├── test_scene.py             # ✅ 延迟应用、生命周期钩子、事件下传、只更新栈顶、退订
│   ├── test_debug.py             # ✅ 开关、内容行、无场景兜底、隐藏时不绘制
│   ├── test_widgets.py           # ✅ 断行、按钮点击、容器布局、对话框模态、吐司队列
│   ├── test_menu.py              # ✅ reanim 落位、四块石板、开场跳过、对话框互斥、缺素材降级
│   └── test_reanim.py            # ✅ 解析、继承、动作段、坐标语义、全量 146 文件校验
└── src/
    ├── __init__.py
    ├── game.py                   # ✅ Game：管理器 → 常量 → 窗口 → 主循环
    ├── core/                     # ── 引擎层：与「僵尸」无关 ──
    │   ├── logger.py             # ✅ colorlog 彩色控制台 + 可选文件（setup_logging / get_logger）
    │   ├── manager.py            # ✅ Manager 基类：startup / on_startup / update / on_shutdown / shutdown
    │   ├── config.py             # ✅ Config：点号路径读写、类型化取值、原子保存
    │   ├── config_manager.py     # ✅ ConfigManager：单例，遍历 configs/*.json 全量加载
    │   ├── i18n.py               # ✅ I18n：assets/i18n/*.json 语言表，点号取值 + 回退链 + 运行期切换
    │   ├── assets.py             # ✅ AssetManager：递归索引 assets/，按类型懒加载缓存 + 缺失回退
    │   ├── reanim.py             # ✅ reanim 解析器 + 动作段 + 变换/批量绘制
    │   ├── render/               # ✅ 渲染后端：一套接口，多种实现
    │   │   ├── base.py           #    Renderer 抽象（init/clear/present/shutdown）+ RendererError
    │   │   ├── software.py       #    软件渲染：窗口表面即画布
    │   │   ├── opengl.py         #    OpenGL：离屏 Surface → 纹理 → 全屏四边形
    │   │   └── __init__.py       #    RENDERERS 注册表 + create_renderer + available_renderers
    │   ├── scene.py              # ✅ Scene 基类 + SceneManager：延迟应用、事件下传、只更新栈顶
    │   ├── animation.py          # ✅ ReanimPlayer：窗口叠加播放、循环/单次、播完回调
    │   ├── audio.py              # ✅ AudioManager：BGM 淡出切曲、SFX 通道池与去抖、三层音量、静音
    │   ├── events.py             # ✅ EventBus：subscribe/unsubscribe/emit/defer，owner 批量退订
    │   ├── input.py              # ✅ InputState：按键/鼠标跨帧暂存，按逻辑步消费边沿
    │   ├── timer.py              # ✅ Timer / Cooldown / Ticker：只吃 dt，与真实时钟无关
    │   ├── text.py               # ✅ TextRenderer：文本 LRU 缓存、按 anchor 绘制
    │   └── debug.py              # ✅ DebugOverlay：F1 面板，fps/tps/耗时/场景/实体数
    ├── scenes/                   # 🚧 menu_scene（菜单）、battle_scene（P1 雏形）；其余 ⏳
    ├── entities/                 # ⏳ 全部：plant / zombie / projectile / sun / lawnmower / effect
    ├── world/                    # ⏳ 全部：battle / lawn / wave_manager / sun_manager / collision / level
    ├── ui/                       # 🚧 widgets（按钮/贴图按钮/标签/滑块/勾选框/面板/对话框/吐司）；seed_bank/hud/cursor ⏳
    ├── defs/                     # ⏳ schema / loader / registry
    └── save/                     # ⏳ profile
```

**文件量控制**：`plants/`、`zombies/` 是唯一允许持续增文件的地方（一个角色一个文件）；其余目录文件数保持稳定，新功能优先加方法而不是加模块。

---

## 4. 启动与生命周期

### 4.1 启动顺序（不可颠倒）

```
main()
 ├─ setup_logging()            日志必须先于一切，否则后面的日志全丢
 ├─ 打印 BANNER（5 行 ASCII，log.info）
 └─ Game.__init__
     ├─ _init_managers()       ConfigManager → I18n → AssetManager → AudioManager，逐个 startup(game)
     │   ├─ ConfigManager.on_startup() → load_all()  读 configs/*.json
     │   ├─ I18n.on_startup()          → 按 settings.json 的 i18n.language 载入语言表
     │   ├─ AssetManager.on_startup() → scan()       递归索引 assets/
     │   └─ AudioManager.on_startup() → 读 audio.* 音量（mixer 由 _init_display 起）
     ├─ _apply_constants()     取 constants.json 常量 + settings.json 偏好（窗口标题取当前语言）
     └─ _init_display()        display.init → 可选 mixer.init → 建后端窗口 → audio.bind_mixer → 建 HUD 字体
Game.run()
```

`AssetManager` 排在 `ConfigManager` 之后的原因：后续要读 `constants.json` 决定资源根目录。
`I18n` 排在两者之间：它要读 `settings.json` 选语言，而 `_apply_constants` 又要用它翻译窗口标题。

### 4.2 Manager 基类（`src/core/manager.py`）

| 成员 | 说明 |
| --- | --- |
| `name` | 类属性默认名，`Game` 用它查重（重复注册直接 `RuntimeError`） |
| `startup(game)` | 由 `Game` 调用；**重复调用无副作用**；内部调 `on_startup()` |
| `on_startup()` / `on_shutdown()` | 子类钩子，默认空实现 |
| `update(dt)` | 每个 tick 调一次，`dt` 恒为 `tick_dt` |
| `shutdown()` | 由 `Game` **逆序**调用，异常吞掉只记日志（保证其余管理器仍能收尾） |
| `game` / `started` | 只读属性；未启动时访问 `game` 抛 `RuntimeError` |

新增管理器只有两步：继承 `Manager` 实现 `on_startup` / `on_shutdown`，在 `Game._init_managers` 里 `self._register_manager(XxxManager())`。

### 4.3 主循环（tps 与 fps 解耦）

逻辑以固定步长推进，渲染不限帧率。两者用累加器衔接，**逻辑结果与机器性能无关**：

```
Game.run()
 └─ while running:
      frame_dt = perf_counter() - last            # 实测帧间隔，fps 不做任何限制
      handle_event()                              # 步骤 1：事件先喂 InputState，再交给场景栈
       ├─ QUIT / F2 由 Game 自己处理（进程级）
       └─ scenes.apply()                           # 场景在本帧请求的 push/pop 落地
      update(frame_dt)                            # 步骤 2：累加 → 按 tick_dt 补 0..N 个逻辑步
       ├─ accumulator += min(frame_dt, max_frame_time)
       ├─ while accumulator >= tick_dt:
       │    input.begin_tick()                     # 边沿状态交给本步
       │    各管理器 update(tick_dt)                # 配置/音频等
       │    scenes.update(tick_dt)                 # 只推进栈顶场景
       │    input.end_tick()                       # 清边沿，保留按住状态
       └─ 单帧最多补 max_updates_per_frame 步，超出丢弃积压并告警
      draw()                                      # 步骤 3：每帧必画
       ├─ scenes.draw(surface)                     # 从上往下画到第一个不透明场景
       ├─ _draw_hud(surface)                       # 帧率 / 构建信息（文本走缓存）
       └─ renderer.present()
```

由此产生两种正常情形，都不需要特判：

| 情形 | 表现 |
| --- | --- |
| fps 高于 tps（高刷屏 / 轻负载） | 一帧推进 **0 个**逻辑步，`interpolation_alpha` 连续变化，画面仍平滑 |
| fps 低于 tps（掉帧 / 切后台回来） | 一帧补多个逻辑步；超过上限则丢弃整步积压，只保留亚步长余量 |

`Game.interpolation_alpha = accumulator / tick_dt ∈ [0, 1)` 是渲染插值用的系数：
绘制时按它在「上一逻辑步 → 当前逻辑步」之间取值，即可在 30 tps 下得到任意 fps 的平滑运动。
`ReanimPlayer` 已经接入（§8.3.2）：场景把 `game.interpolation_alpha` 传给 `pose()` / `draw()`，
12 fps 的 reanim 因此在高刷屏上也是连续运动的。实体层以后有位置插值需求时照同一套做。

三道刹车，防止「越补越慢」的雪崩：

| 参数 | 作用 |
| --- | --- |
| `time.max_frame_time`（0.25s） | 单帧时长封顶：切后台、拖窗口、断点回来不会一次补几十帧 |
| `time.max_updates_per_frame`（5） | 单帧最多补几步；超出则 `accumulator %= tick_dt` 丢弃整步积压，并告警一次 |
| 告警节流 | `_lag_warned` 只在「刚掉队」时记一条，不刷屏 |

> 未用「可变 dt」：可变步长会让物理/冷却/波次的结果随帧率漂移，也让回放与无头测试不可复现。

### 4.3.1 场景栈（`src/core/scene.py`）

主循环的三个步骤都不直接碰具体屏幕，而是转给 `SceneManager`：

| 步骤 | 场景栈做什么 |
| --- | --- |
| `handle_event` | 事件从**栈顶向下**传，第一个返回 `True` 的场景截住；没人接就丢弃 |
| `update` | **只推进栈顶**。暂停菜单一压上去，战斗逻辑自然冻结，不需要额外的 `paused` 标志 |
| `draw` | 从**最上面那个不透明场景**开始往上画；`opaque=False` 的浮层能看到下层 |

栈操作（`push` / `pop` / `replace`）**不在调用瞬间生效**，先记录、由 `SceneManager.apply()`
在本帧末统一执行——否则场景在自己的 `update` 里切场景就会改动正在遍历的列表。
`Game.handle_event` 与 `Game.draw` 各调一次 `apply()`，点击后当帧就能看到新场景。

生命周期钩子：`on_enter(**kwargs)` → 栈顶时 `update` → 被覆盖 `on_pause` →
重新露出 `on_resume` → `on_exit`。`Scene.on_exit` 默认调 `events.unsubscribe_owner(self)`，
场景订阅事件后不需要逐个退订。

`replace` 走「摘栈顶但不 resume 下层」的路径，避免下层经历一次多余的 `resume → pause`。

`Scene.opaque` 管**遮挡**（决定往下画到哪一层），`Scene.hud` 管**顶部那条常驻压条**
（帧率 + 构建信息）。主菜单整屏都是原版美术，压条会把画面上沿切掉一块，所以它
`hud = False`——需要这些数字时按 F1。

### 4.4 战斗一帧的固定推进顺序（`BattleWorld.update`）⏳

顺序即规则，写死不可乱，避免「僵尸已死却仍啃了一口」这类竞态：

1. **输入意图**：选中卡槽 / 取消选择 / 铲子模式 / 点阳光
2. **种植结算**：格子合法 + 阳光足够 + 冷却完毕 → 扣阳光、生成植物、进冷却
3. **波次推进**：`wave_manager.update` 到点生成僵尸（含大波提示音与旗标）
4. **僵尸**：状态机（walk → eat → die）→ 找脚下格的植物 → 啃食扣血 → 越过左边界触发小推车 / 判负
5. **植物**：生产（阳光）、索敌、发射投射物、自爆类检查
6. **投射物**：位移 → 同行命中判定 → 伤害/减速 → 移除
7. **阳光与掉落物**：漂移、超时消失、点击入账
8. **死亡结算**：清理实体、触发事件（掉阳光、加进度、播特效）
9. **胜负判定**：僵尸到家 → 失败；波次全清且场上无僵尸 → 胜利
10. **UI 同步**：阳光数、冷却比例、进度条、剩余僵尸

### 4.5 关键数据流（一次射击）⏳

```
Peashooter.update → 冷却就绪 → BattleWorld.spawn(Pea)
Pea.update       → collision.first_zombie_in_row(x) → zombie.take_damage()
                 → EventBus.publish(ZOMBIE_HIT) → effect.flash / sfx
zombie.hp <= 0   → publish(ZOMBIE_DIED) → WaveManager.remaining-- , 概率掉阳光
```

---

## 5. 配置系统

配置是「一个 JSON 文件 → 一个 `Config` 对象」，`ConfigManager` 在启动时把 `configs/*.json` 全量加载。
**子目录不参与自动加载**（`configs/levels/` 按需读取），非 `.json` 文件忽略。

### 5.1 `Config`（`src/core/config.py`）

```python
cfg = game.configs.get_config("constants")

cfg.require_int("window.width")     # 800；缺失或类型不符 → ConfigError（带键名 + 文件路径）
cfg.get("lawn.rows", 5)             # 点号路径，可带默认值
cfg.get("waves.1.zombies")          # 列表用整数下标
cfg.set("lawn.cols", 10)            # 中间层不存在会自动创建；置 dirty
cfg.save()                          # tmp + os.replace 原子写
```

| 分类 | 方法 |
| --- | --- |
| 读取 | `get` / `has` / `require` / `get_int` / `get_float` / `get_str` / `get_bool` / `get_list` / `get_dict` / `require_int` / `require_float` / `require_str` / `require_bool` |
| 修改 | `set` / `update(values, deep=True)` / `remove` |
| 载入保存 | `from_file` / `reload` / `save(path=None)` |
| 其他 | `dirty` / `to_dict()`（深拷贝）/ `keys()` |

**错误必须响亮**：JSON 语法错带 `line/column`，缺键带键名与文件路径，类型不符带实际值。
不静默用默认值——配置错了要马上发现，而不是带着半套默认跑出诡异 bug。

### 5.2 `ConfigManager`（`src/core/config_manager.py`）

**全局唯一单例**。`ConfigManager()` 反复调用拿到同一个对象；换 `config_dir` 会清空重载（测试常用）。

| 方法 | 说明 |
| --- | --- |
| `load_all()` | 遍历 `*.json` 全量加载，返回 `{name: Config}` |
| `load(name, path=None)` / `reload(name)` / `reload_all()` / `unload(name)` / `clear()` | 单文件级操作 |
| `get_config(name)` / `try_get_config(name)` | 取配置；前者缺失抛 `ConfigError` 并列出已加载项，后者返回 `None` |
| `get(name, key, default)` / `set(name, key, value)` / `save(name)` / `save_all(only_dirty=True)` | 透传到 `Config` |
| `names()` / `in` / `[...]` / `len()` / 迭代 | 容器协议 |

### 5.3 `configs/constants.json`（全字段）

| 键 | 类型 | 当前值 | 用途 |
| --- | --- | --- | --- |
| `app.name` | str | `PVZpy` | 应用名（HUD 左下角） |
| `app.title` | str | `PVZpy · 植物大战僵尸重制版` | 窗口标题（语言包的 `app.title` 优先，见 §8.4） |
| `app.version` | str | `0.1.0` | 版本号 |
| `window.width` / `window.height` | int | 800 / 600 | 窗口尺寸，必须 > 0 |
| `window.resizable` | bool | false | 可缩放窗口 |
| `window.centered` | bool | true | 居中（设 `SDL_VIDEO_CENTERED`） |
| `window.fullscreen` | bool | false | 全屏 |
| `window.vsync` | bool | false | 垂直同步 |
| `render.background` | [r,g,b] | `[22,24,26]` | 每帧清屏色 |
| `time.tps` | int | **30** | 逻辑步频率，必须 > 0 |
| `time.max_frame_time` | float | 0.25 | 单帧时长上限，必须 ≥ `tick_dt` |
| `time.max_updates_per_frame` | int | 5 | 单帧补帧上限，必须 ≥ 1 |
| `lawn.cols` / `lawn.rows` | int | 9 / 5 | 草坪列行数 |
| `lawn.cell_width` / `lawn.cell_height` | int | 80 / 96 | 格子像素尺寸 |
| `lawn.origin_x` / `lawn.origin_y` | int | 40 / 96 | 草坪左上角像素坐标 |
| `lawn.mower_x` | int | 16 | 小推车 x |

校验失败一律抛 `ConfigError`（如 `time.tps must be positive, got 0`），不会带着非法值继续启动。

### 5.4 `configs/settings.json`（全字段）

| 键 | 类型 | 当前值 | 用途 |
| --- | --- | --- | --- |
| `audio.master` / `audio.bgm` / `audio.sfx` | float | 0.8 / 0.6 / 0.8 | 音量（P1 音频管理器读取） |
| `audio.muted` | bool | false | 静音 |
| `display.show_fps` | bool | true | HUD 是否显示 fps / tps |
| `display.fullscreen` | bool | false | 全屏 |
| `display.renderer` | str | `software` | 后端名，见 §7 |
| `gameplay.speed` | float | 1.0 | 游戏速度倍率（P5 起接入） |
| `gameplay.auto_collect_sun` | bool | false | 自动收集阳光（调试用） |
| `i18n.language` | str | `zh_CN` | 界面语言代码，见 §8.4；切语言时由 `I18n` 回写 |
| `player.name` | str | `""` | 主菜单木牌上的玩家名（**这一版还没接**，见 §8.5） |

`settings.json` 是**可选**文件：不存在时全部走代码默认值（`try_get_config`）。

---

## 6. 日志系统

只在 `main.py` 调一次 `setup_logging()`，其余模块用 `get_logger(__name__)`。

```python
LOG_LEVEL = logging.DEBUG          # 默认级别
FILE_LOGGING = False               # True 则额外写 logs/YYYY-MM-DD_HH-MM-SS.log
```

| 项 | 行为 |
| --- | --- |
| 命名空间 | 全部挂在 `pvzpy` 下；`src/core/config.py` → `pvzpy.core.config`（自动去 `src.` 前缀） |
| `propagate = False` | 不回传给 root logger —— 所以**不要用模块级 `logging.info`**，日志会消失 |
| 控制台格式 | `[时间][模块][级别] 消息`，级别/模块/时间分色 |
| 非 tty | 自动退化为纯文本格式（重定向到文件时不会出现 ANSI 乱码） |
| 环境变量 | `PVZPY_LOG_LEVEL=WARNING` 可临时覆盖级别 |
| 重复调用 | 只有第一次生效，方便测试里反复构造 `Game` |

`PyOpenGL` 的 debug logger 会被调高到 WARNING，静音它那条「No numpy module present」噪音（只影响加速路径）。

**日志文本也走 i18n**

```python
from src.core.i18n import tr

log.info(tr("log.game.ready", width=w, height=h, tps=tps, dt=dt, renderer=name))
```

| 阶段 | 语言 |
| --- | --- |
| `main.py`（横幅、启动、依赖缺失、中断、退出码收尾） | **固定英文**：进程级日志，直接写字面量，**一次 `tr()` 都不调** |
| 语言表就绪前（`ConfigManager` 加载配置） | **固定英文**：`I18n` 排在它后面，此时还没读到 `i18n.language` |
| `I18n.on_startup` 之后 | `tr()` 跟随 `settings.json` 的 `i18n.language` |

不做「启动时先读一遍 settings.json 猜语言」这种探测：多一条读盘路径，只为了翻译三四行日志，不划算。
`main.py` 的日志因此不进语言包——它的失败路径（ImportError / Ctrl+C / 未捕获异常）本来就可能在语言表不存在时触发，
翻不动也不必翻。

四条约束：

1. 占位符用 `{}` 而不是 `%s`——先翻译再拼装，`log.info(tr(...))` 只传一个成品字符串。
2. i18n 自己的两条告警（`missing translation` / `bad format`）**必须留在英文**，否则会自己翻自己。
3. 异常消息（`ConfigError` / `RendererError` / `ReanimError`）保持英文：面向开发者、被测试断言、要进 traceback。
4. 除 `main.py` 外，所有 `log.*` 键都放在语言包的 `log` 段里，三份语言包键集合必须一致（`tests/test_i18n.py` 强制）。

---

## 7. 渲染后端（可切换）

`configs/settings.json` 的 `display.renderer` 用**字符串**选后端：

| 值 | 后端 | 实现要点 |
| --- | --- | --- |
| `software` | 软件渲染（默认） | 窗口表面就是画布，绘制即呈现，零依赖 |
| `opengl` | OpenGL | 离屏 `Surface` → GL 纹理 → 全屏四边形，需要 PyOpenGL |
| 以后 | `vulkan` / `d3d12` … | 加一个后端子类 + 注册表一行 |

> pygame 只能**创建** GL 上下文（`set_mode(..., OPENGL)`、`gl_set_attribute`），
> **不自带 GL 函数绑定**（`pygame.opengl` 在 pygame 2 已移除），所以 GL 调用必须经 PyOpenGL。
> 这也决定了 GL 后端是「CPU 合成 + GPU 贴图」的混合管线，而不是逐精灵 GL 调用。

### 7.1 统一接口

```python
renderer.init(w, h, *, title, vsync, resizable, fullscreen, hidden)
renderer.surface          # pygame.Surface，统一绘制目标
renderer.clear(color)     # 纯色清空
renderer.present()        # 呈现到窗口
renderer.shutdown()       # 可重复调用

renderer.name             # 'software' / 'opengl'，配置里用的就是它
renderer.size             # (w, h)
renderer.ready            # 是否初始化完成
```

游戏侧只有一处绘制，且没有任何后端分支：

```python
def draw(self) -> None:
    surface = self.renderer.surface   # 唯一的通用入口
    surface.fill(self.background)
    surface.blit(sprite, (x, y))
    self.renderer.present()
```

两条路径的差别只在 `present()`：

```
software:  Surface == 窗口表面                    draw → flip
opengl:    Surface(离屏) → 纹理 → 全屏四边形        draw → glTexSubImage2D → flip
```

新增后端三步：继承 `Renderer` 实现 `_init_window` / `clear` / `present` → 在 `render/__init__.py` 的 `RENDERERS` 注册一行 → 配置里填名字。

### 7.2 后端的自检

`opengl` 后端在初始化时做两件事，避免「窗口开了但画面是黑的」这类静默故障：

1. **探测固定管线**：core profile 下 `glBegin` 会失败 → 立即抛 `RendererError`，交给 Game 回退
2. **首帧检查**：`present()` 后查一次 `glGetError()`，有错记警告（只查一次，避免每帧停顿）

本机实测：`OpenGL 4.6.0 / Intel UHD Graphics 750`，软件渲染约 1200 fps，OpenGL 约 550 fps（同场景）。

### 7.3 失败处理

| 情况 | 行为 |
| --- | --- |
| 配置写了不认识的名字（如 `vulkan`） | 警告 → 用 `software` |
| 缺 PyOpenGL / 驱动不支持 / 无 GL 上下文 | 警告 → **重置显示**（`display.quit()` + `init()`）→ 用 `software` |
| 两个后端都起不来 | `SystemExit`，日志说明原因 |

结论：**换渲染器永远不该让游戏起不来**。

---

## 8. 资源系统

### 8.1 `AssetManager`（`src/core/assets.py`）

原版资源是散着放的（贴图、ogg、字体、reanim 混在几个目录里），所以**不假设固定子目录**，
而是递归扫描整个 `assets/`，按扩展名归类，以归一化名字为键：

| `AssetKind` | 扩展名 | 规模（当前） |
| --- | --- | --- |
| `IMAGE` | png / jpg / jpeg / bmp / gif | 1846 |
| `SOUND` | ogg / wav / mp3 / au（路径不含 `bgm`） | 48 |
| `MUSIC` | 同上，但路径里有 `bgm` 目录 | 2 |
| `FONT` | ttf / otf | 1 |
| `REANIM` | reanim | 146 |
| `DATA` | json / txt / csv | 1 |

```python
game.assets.image("PeaShooter_Head")       # 也可写 IMAGE_REANIM_PEASHOOTER_HEAD
game.assets.sound("plant")                 # mixer 没起来 / 缺文件 → None
game.assets.music_path("mainmenu")         # 音乐只给路径，避免大文件常驻内存
game.assets.font("pvz2", 20)               # 缺字体 → pygame 内置字体
game.assets.reanim("PeaShooter")           # 唯一会抛异常的方法
game.assets.has("image", key) / names(kind) / stats() / path(kind, key)
```

| 特性 | 说明 |
| --- | --- |
| 懒加载 + 永久缓存 | 第一次访问才读盘，之后同一对象重复返回 |
| `convert_alpha` | 仅在有显示表面时做，无头环境下保持原始格式 |
| 缺失只报一次 | `_missing_reported` 去重，不会每帧刷日志 |
| 重名折叠 | 同名资源浅目录优先（根目录的规范素材胜过子目录副本） |

**缺失回退策略**

| 类型 | 缺失时 |
| --- | --- |
| 图片 | 32×32 品红底 + 白色对角叉占位图（一眼看出缺图，尺寸固定不破坏布局调试） |
| 音效 | `None` |
| 音乐 | `None` |
| 字体 | pygame 内置字体 |
| reanim | **抛 `ReanimError`**——动画缺失没有合理占位物，必须开发期暴露 |

### 8.2 键归一化

```
IMAGE_REANIM_PEASHOOTER_HEAD  ─┐
                               ├─▶  peashooterhead  ──▶  PeaShooter_Head.png
PeaShooter_Head.png           ─┘
```

规则：去扩展名 → 小写 → 删除所有 `_ - 空格` → 剥掉 `imagereanim` / `image` / `reanim` 前缀。
因此**不需要维护 ID→文件名的映射表**；1617 个图片 ID 里只有 7 个真的没有对应文件
（`SPOTLIGHT`、`PLANTSHADOW`、`STORE_SPEECHBUBBLE` 等），绘制时自动跳过。

### 8.3 reanim 动画格式

原版动画不是精灵表，而是 PopCap 的 reanim 关键帧格式（`assets/reanim/*.reanim`，纯文本 XML 片段）。
`src/core/reanim.py` 解析成 `Reanim → ReanimTrack → ReanimFrame`：

| 字段 | 含义 |
| --- | --- |
| `<x> <y>` | 图片**左上角**的落点，y 轴向下 |
| `<sx> <sy>` | 以左上角为中心的缩放倍率 |
| `<kx>` | 旋转角，**单位是度**，顺时针，绕左上角 |
| `<a>` | 透明度 0~1，与图片自身 alpha 相乘 |
| `<f>` | 图片索引，`-1` 表示本帧不画 |
| `<i>` | 图片 ID，如 `IMAGE_REANIM_PEASHOOTER_HEAD` |

**三条必须记住的规则**

1. **帧只写变化量**：缺省字段沿用上一帧，解析时逐帧接力，所以拿到的每个 `ReanimFrame` 都是完整状态。
2. **`tracks` 顺序就是绘制顺序**：下标 0 在最底层。向日葵花瓣轨道定义在花脸之前，顺序绘制时花瓣自然被脸挡住——用真实资源比对过。
3. **一个 reanim 串着多个动作段**：豌豆射手 `anim_idle`（4-28）只驱动身体，`anim_head_idle`（29-53）只驱动头，`anim_shooting`（54-78）只驱动头，`anim_full_idle`（79-103）才是全身。
   直接 `pose(i)` 只会拿到半个角色——必须按「窗口」分别推进再叠加，这件事由
   `ReanimPlayer`（§8.3.1）负责，业务代码不再自己算帧号。

**数据结构与 API**

| 类型 | 关键成员 |
| --- | --- |
| `Reanim` | `fps` / `name` / `tracks` / `track_names` / `frame_count` / `duration`；`track(name)` / `require_track` / `actions()` / `action(name)` / `require_action` / `pose(index)` / `sample(position, loop=True, interpolate=True)`（`position` 是帧位置，可以是小数）/ `tween(i0, i1, frac)`（两帧之间的过渡帧） |
| `ReanimTrack` | `name` / `frames` / `images` / `frame_at(i)` / `visible_ranges()`（返回 `[(start, end), ...]` 可见区间）/ `is_action` |
| `ReanimFrame` | `x` / `y` / `sx` / `sy` / `kx` / `ky` / `alpha` / `image` / `visible` / `text` / `font` |
| `ReanimAction` | `name` / `start` / `end` / `length` / `contains(i)` |
| `PoseItem` | `track` / `image` / `x` / `y` / `sx` / `sy` / `kx` / `alpha` —— 渲染层只需要这些 |

### 8.3.1 `ReanimPlayer`（`src/core/animation.py`）

| 成员 | 说明 |
| --- | --- |
| `Window(start, end)` | 时间轴闭区间；`length` = `end - start + 1` |
| `timeline_windows(anim)` | 按所有 `anim_*` 区间端点切分时间轴，直接给出可用的窗口列表 |
| `ReanimPlayer(anim, clips, *, get_image, fps=None)` | `clips` 是 `{名字: [窗口, ...]}`；`get_image` 绑定贴图源 |
| `define(name, windows)` | 运行期注册/覆盖 clip，越界自动夹取 |
| `play(name, *, loop=None, on_end=None, restart=False, hold=False, speed=1.0)` | 已在播且不 `restart` 时幂等；`hold` 播完停在末帧；`speed` 是**这一层**的倍率（乘在 `player.speed` 之上） |
| `update(dt)` | 只吃 `dt`（逻辑步长），循环取模、单次到末帧触发一次 `on_end` |
| `pose(alpha=1.0)` / `draw(target, origin, *, alpha=1.0)` | 合成所有层（后播的覆盖同名轨道），按 reanim 轨道顺序绘制；`alpha` 是渲染帧在两个逻辑步之间的比例，见 §8.3.2 |
| `stop(name=None)` / `active` / `playing` / `frame_of(name)` / `speed_of(name)` | 查询与停止 |

**为什么用「窗口」而不是「轨道名」**：窗口是数据里本来就有的东西（区间端点），
轨道名要靠命名约定去猜；PeaShooter 的 `anim_stem` 有两段、`anim_face` 跨两段，
按名字取只会拿到错的区间。窗口写法是 `{"idle": [(4, 28), (29, 53)]}`，一眼能对上原文件。

同一个 `(reanim, 帧号)` 的 `pose` 结果有缓存，多实体共享一份动画数据时不会重复遍历轨道。

**为什么要「每层一个倍率」**：一份 reanim 里各段的节奏本来就不一样，而同一段素材
在同一个场景里也可能要不同速度。主菜单 `SelectorScreen` 的草叶 20fps 原速播是 5.2px/s，
原版录像 11 秒里整片才挪 1px 上下——用同一个速度播全屏就全错。所以速度挂在**层**上
（`play(..., speed=...)`），`player.speed` 留作全局总倍率，两者相乘；
主菜单的倍率见 `menu_scene.IDLE_SPEEDS`。

```python
from src.core.animation import ReanimPlayer, timeline_windows

anim = assets.reanim("PeaShooter")
print(timeline_windows(anim))          # [1,3] [4,28] [29,53] [54,78] [79,103]

# 一个 clip = 一组窗口：身体 + 头同时推进，才是完整角色
player = ReanimPlayer(anim, {"idle": [(4, 28), (29, 53)], "shoot": [(4, 28), (54, 78)]},
                      get_image=assets.image)
player.play("idle")
player.update(dt)                      # dt 用 tick_dt，动画与逻辑同频
player.draw(surface, (x, y), alpha=game.interpolation_alpha)   # 渲染帧补间（§8.3.2）
```

`draw` 返回实际画出的图层数（缺图的跳过不计）。`transform_image(image, sx, sy, kx, alpha)`
按 reanim 语义变换单张图，返回 `(surface, dx, dy)`，内置 512 条缓存（同一图/尺寸/角度只算一次）。

**全量验证**：146 个文件 / 2694 轨道 / 404950 帧全部解析成功，`tests/test_reanim.py` 同时校验轨道数与帧数，任何字段错位都会立刻失败。

### 8.3.2 帧间插值（12 fps 的补间）

原版 reanim 大多 12 fps（`<fps>12</fps>`），30 tps 逻辑下相邻两帧要横跨 2.5 个 tick，
直接按整数帧切在高刷屏上就是「一格一格跳」。这里做两层插值：

1. **关键帧之间**（`Reanim.tween`）：位移 / 缩放 / 旋转 / alpha 线性插值。
   旋转按**最短弧**算（350° → 10° 是往前 20°，不是倒回 340°）；
   图片本身**不混合**，换图时取更近的那张——交叉淡化在快速动作上会留重影，比硬切更糊。
2. **逻辑步之间**（`ReanimPlayer.pose(alpha)`）：每个 clip 记住上一 tick 与当前 tick
   的帧位置，绘制时按 `Game.interpolation_alpha` 取中间值。场景负责传：
   `player.pose(game.interpolation_alpha)` / `player.draw(..., alpha=...)`。

两个例外：

- **循环接缝不插值**：末帧与首帧常是「云从左边出去、又从右边进来」这种真跳变，
  硬插会在 1/30 秒里把云拖过整屏。跨接缝的那一 tick 直接给新位置。
- **出现 / 消失不做淡入淡出**：下一帧不可见就整帧保持，本帧不可见就整帧不画
  （过了 0.5 才按下一帧补上，免得晚半帧冒头）。

代价是画面最多**滞后一个 tick**（33ms）——固定步长下换取平滑的常规做法，逻辑本身仍只看整数 tick。
效果：主菜单的草叶摆动不再「按 20fps 逐格跳」，高刷屏上每帧都有新位置。
`alpha=1.0`（默认）等于关掉插值，无头测试与回放依然确定。

**插值治不了亚像素**：位置算得再连续，`transform_image` 的 `round(w*sx)` 和 `blit` 的
整数落点还是会把它量化到 1px。位移小于 1px/帧的层插值之后仍是「走若干帧、停一帧」，
反而更明显。这类层只有两条路：别动，或者上**亚像素渲染**——把那几层单独成层，
预渲染成「整数落点 + k/P 像素相位」的若干版本（见 §8.5 的云），或局部 2× surface
再 `smoothscale` 回来。主菜单的木牌选了「别动」（原版本来就是静的），云选了亚像素
（原版实测在动），理由都在 §8.5。

### 8.4 多语言文本（`src/core/i18n.py`）

**一套语言 = `assets/i18n/<code>.json` 一个文件，文件名就是语言代码**。加一门语言只需丢一个 json，
代码零改动——所以语言包不放 `configs/`（那里一个文件对应一个 `Config` 对象，与语言表语义不同）。

当前三份：`zh_CN`（默认）、`zh_TW`、`en`（回退语言）。

```json
{
  "_meta": { "code": "zh_CN", "name": "简体中文" },
  "hud": { "quit_hint": "ESC 退出" },
  "battle": { "wave": "第 {current} / {total} 波" }
}
```

```python
game.i18n.t("hud.quit_hint")                      # 'ESC 退出'
game.i18n.t("battle.wave", current=2, total=5)    # '第 2 / 5 波'
game.i18n.label                                   # '简体中文'（HUD / 设置界面用显示名）
game.i18n.languages()                             # [('en','English'), ('zh_CN','简体中文'), ('zh_TW','繁體中文')]
game.i18n.set_locale("zh_TW", save=True)          # 立即生效并写回 settings.json
game.i18n.cycle()                                 # 按目录顺序切下一门（F2 用的就是它）
```

**取值与回退**

嵌套字典在加载时压平成 `{"a.b.c": 值}`，取值是一次字典命中（每帧调用也不怕）。
找不到就按这条链兜底，不让 UI 崩、也不让漏翻译静默通过：

```
当前语言 → 默认语言(zh_CN) → 回退语言(en) → 调用处 default → key 本身（并记一条 warning，只报一次）
```

| 情形 | 行为 |
| --- | --- |
| 缺 key | 逐级回退；最坏返回 key 本身 + `missing translation 'x'` 警告（`_missing` 去重，不刷屏） |
| 缺占位符参数 / 参数名写错 | `str.format` 失败 → 返回未格式化的原文 + `bad format` 警告 |
| 没传参数 | 不做格式化，原样返回（占位符留着，一眼看出漏传） |
| 语言包 JSON 写错 | 该语言整门不可用（`_failed` 记住，不再重试），游戏照常启动 |
| 代码写法不标准 | `zh-CN` / `zh_cn` / `ZHCN` 都落到 `zh_CN`；只写 `zh` 取第一个 `zh_*` |

**切换与持久化**

- 启动：`I18n.on_startup` 读 `settings.json` 的 `i18n.language`；代码不认识就退回默认语言并告警。
- 运行期：`set_locale(code, save=True)` 改当前语言 + 写回 `settings.json`（没有该文件就只生效本次运行）。
- HUD 每帧从 `i18n` 现取文本，窗口标题在切换时同步 `set_caption`，因此**不需要「语言变更事件」**。
- `F2` 是临时的切换入口（P7 交给设置界面），会顺带落盘。
- 语言表就绪前（`settings.json` 还没被 ConfigManager 读进来）`tr()` 定格在英文，日志因此是「前面英文、后面跟随配置」。

**约定**：玩家可见文本一律走 `game.i18n.t(...)`，源码里不写死中文。
**日志同样走 i18n**（`log.info(tr("log.game.ready", ...))`），只是语言表就绪前那几行固定英文，详见 §6。
`tests/test_i18n.py` 会校验三份语言包的键集合完全一致，新增 key 必须同时补齐三种语言。

---

### 8.5 主菜单（`src/scenes/menu_scene.py`）

主菜单不自己摆坐标——原版把整屏做成**一段 reanim**（`SelectorScreen`），
树、房子、墓碑、四块石板、木牌、花瓶、云都在里面。所以只做两件事：取它的帧，补它没有的部分。

**时间轴用法**（一屏里同时用到「单次 + 单组循环」）

| 帧区间 | 层 | 内容 |
| --- | --- | --- |
| `[0, 40]` | 全部 | 开场：整块版面从下方升上来落位 |
| `[41, 77]` | woodsign1-3 | 木牌的纵向拉伸——**不播**，见下 |
| `[78, 102]` | leaf1-5 等 | 墓碑脚下的草叶左右摆（首尾 x 相同） |
| `[103, 197]` | flower1-3 | 花被风吹弯——**不播**，见下 |
| `[198, 705]` | Cloud1-7 | 六朵云依次从右上方飘进、沉到山后——**不播**，只取 523 帧姿态自己慢漂 |

这份 reanim 被切成互不重叠的动作段，每段开头都 `<f>-1</f>` 把不属于它的图层藏起来。
所以待机在动的只有草叶那一段（`IDLE_CLIPS = {"grass": (78, 102)}`）和云——云不播 clip，
按 `CLOUD_DRIFT` 自己匀速往左漂（见下）；木牌、花是静的：

- `open` 不 `hold`：播完自动移除并回调，回调里启动待机 clip。
- 落位后石板不再动，所以把 40 帧合成成底图缓存住，`update + draw` 约 0.6ms/帧。

**底图分三层：天空 / 云 / 近景**

原版的轨道顺序是 `天空 → 云 → 树/房子/墓碑`。天空（`SelectorScreen_BG`，
一张 100×75 的小图放大 8 倍铺满）单独合成一张 `_sky`，树/房子/墓碑/木牌合成带透明通道的
`_backdrop`，**云夹在中间单独一层**（`_clouds`）：它要动，烘进任何一层都动不了。
`draw` 的顺序是 `_sky → 云 → _backdrop → 石板 → 草 → 花 → 花瓶`。

云不能取落位帧的姿态：`[198, 705]` 才可见，第 40 帧一朵都没有。它的姿态取自
`CLOUD_STILL_FRAME = 523`（`Cloud4` 那一帧），位置则由 `CLOUD_DRIFT` 自己走，
理由见本节末尾「云：不播 clip，但也不是静的」。

**花必须画在石板之后**

原版轨道顺序是 `石板(25-34) → 草(35-41) → 花(42-44) → 木牌(45-47)`，
花的顶端正好搭在最下面那块石板的右下角上。先前把花留在底图里（= 画在石板之前），
结果石板反过来把花瓣切掉斜着一条口子——拿原版截图放大会看成「花的边缘被刀切了」。
现在花不进底图，改为落位姿态烘成一张 146×97 的小图（`_compose_flowers`），
每帧一次 blit，压在石板上面。

**没被选中的石板是半亮的**

拿原版截图逐像素比：同一块石板 `(72,76,97)` vs `(36,38,48)`，RGB 正好差一倍。
只有「开始冒险吧」那块（`_Slab.lit`）亮着——原版拿它当默认焦点，
另外三块压到 `_SLAB_DIM = 0.5`，鼠标移上去换成 `*_highlight` 那张亮图，一压一亮才出对比。
`ImageButton` 的 `dim` 参数就是在干这个：构造时把常态图乘一遍（`BLEND_RGB_MULT`，
alpha 不动），之后每帧照常 blit，不用重算。

**开场那段也得走同一套画法**

开场 `[0,40]` 原来整份交给 `ReanimPlayer.draw()` 直出，于是石板是 reanim 里那张**亮**图
（压暗只写在 `ImageButton.dim` 上），花瓶那三张字图压根不在 reanim 里——这两样都要等
落位那一帧才第一次出现，看着就像「木牌掉稳之后按钮才变灰、花瓶才冒出字」，而版面其实
第 12 帧就收住了，中间空等 0.8 秒。

现在开场与待机走**同一个 `draw()`**，顺序固定：
天空 → **云** → **底图** → **石板** → 草 → **花** → 花瓶。两条路径只差「底图从哪儿来」：
开场由 `open` clip 逐层直出，待机是两张缓存底图 + 待机 clip 里的草 + 烘好的花图。
开场时先把石板（换成可点的压暗按钮）与草/花扣住，等按钮画完再补上去；按钮与花瓶按版面
位移平移。位移取自 `_intro_shift()`——量 `SelectorScreen_BG_Right` 相对落位帧的 y（石板与
花瓶挂在同一层，实测 f0 差 559px、f12 归零、之后恒为 0）。`ImageButton.draw(offset=...)`
只挪绘制位置、不动命中矩形（开场本来也不响应输入）。

顺序必须两条路径逐项一致：落位那一帧就是从开场切到待机的那一帧，差一项画面就当场跳一下。
2026-12-14 修的就是这个——开场整份 reanim 直出、石板再压上去，花瓣在最下面那块石板底下，
落位后花改成补画在石板之上，于是整整一块花瓣是「弹」出来的（实测交叠区差 180 个像素，
花瓣被切平一条边）。`tests/test_menu.py` 盯四条：开场第 30 帧与落位后同一块石板的亮度一致、
三只花瓶的字都真的画上去了、花确实压在石板上、花与石板的交叠区在两条路径里逐像素一致。


**云：不播 clip，但也不是静的**

云六段首尾相接（`Cloud1` → `Cloud7` → …），是一串「一朵云从右上飘进、沉到山后」
的过场：`Cloud4` 一段 65 帧走 688px 横、227px 竖，折合 **212px/s**。

原版待机时那朵云**确实在动，只是慢得多**。拿原版录像逐帧做归一化互相关，同一朵云：

| 时刻 | 0.4s | 1.2s | 2.2s | 4.6s | 12.4s |
| --- | --- | --- | --- | --- | --- |
| 横向位移 | -2px | -6px | -12px | -20px | -68px |
| 纵向位移 | 0 | 0 | +2px | +2px | +8px |

斜率始终不变：**匀速往左 5.5px/s、往下 0.6px/s**（不是缓入缓出，也不是静止）。
（先前一次「0px」的结论是量错的：列亮度剖面被树、房子这些静止内容占了大多数，
相关系数被它们拉到 0 位移；隔 12 秒比对时云又已经跑出取样窗。）

所以这段不播：它的步长 7.4~13.1px/帧，是原版的 ~40 倍，压速压不下来。做法是
—— 取 `CLOUD_STILL_FRAME = 523`（`Cloud4`）的姿态（把 198~705 每一帧的云单独渲染，
与原版截图的云块做白色掩码比对，这一帧重合最多，IoU 0.60；剩下的差异主要来自原版里
被树干/房子挡掉的那半边），然后按实测速度**自己平移**（`CLOUD_DRIFT`）：

- 竖直那 0.6px/s 不用：一分钟才 36px，肉眼分不出，挂久了却会让云一路沉到山后不回来；
- 横向按**屏宽**为周期循环：云滑出左边的那一刻，它的右半边正好从右边进来，像卷轴
  一样无缝，不会出现「一朵走完、下一朵还没到」的空场；
- **亚像素**：5.5px/s 在 60fps 下是 0.09px/帧，直接 `blit` 只能取整，就成了「每 11 帧
  整跳 1px」的爬行——这才是之前那个「抽搐」的另一半来源。`_phase_tiles()` 把云预渲染成
  8 个右移 `k/8` 像素的版本（放大 8 倍 → 左边垫 k 像素 → 缩回原尺寸），绘制时整数落点
  加一档相位，等效 0.125px 的精度，每帧都在动。

`tests/test_menu.py` 盯三条：速度对得上（一秒 -5.5px）、逐帧质心单调左移且单帧 < 0.2px
（整像素 blit 会出现 0/1 的台阶）、整周期里云始终在画且像素数不忽多忽少（循环无缝）。

**花为什么不播**

花三段（`flower2/1/3`，103~197）是「被风吹弯再飘出去」——首尾位移 100px 上下、
还带几十度旋转，循环回去会跳。它们没有别的入口接上，所以不播，静止在落位
姿态里（但要画在石板之后，见上）。`tests/test_menu.py` 盯这条：`_idle_tracks` 里
不许出现 `flower*`。

**木牌为什么不晃（`SIGN_FRAMES`）**

`[41, 77]` 那段是三块木牌各按不同相位做纵向拉伸（`sy` 1.0→1.088）叠几像素上下位移，
看着像挂在铁链上轻晃。本作**有意不播**，两条理由都在实测里：

- 原版待机时它就是静的。拿原版录像逐像素比，4 秒里木牌区域的 1D 亮度剖面与首帧
  几乎完全一致（SSD < 0.2，只剩视频压缩噪声），纵向位移量测出来是 0px。
- 这段的幅度本来也撑不住播放：`sy` 全程只变 8.8%，12 fps 下每帧 0.2px、每档缩放
  1px，被整像素量化（`transform_image` 的 `round(w*sx)` 与 `blit` 的整数落点）之后
  就成了「隔十几帧跳一格」的爬行——帧间插值算得再连续也画不出来，比静止更刺眼。

所以它和花一样钉在落位姿态，跟着底图一次 blit 画掉。帧号常量留着：
将来要给这几层配亚像素渲染再谈复刻（真做的话得把变换后的图先画到 2× 局部
surface 再缩回，靠 `smoothscale` 拿到半像素精度）。

**底图必须剔掉待机 clip 会重画的全部轨道**（`_tracks_in(*IDLE_CLIPS.values())`，7 片草叶）。不剔就会「两层草」：底图里烘死的那份停在落位帧，
`grass` 那份在旁边摆，摆幅只有几像素，扣不出大偏移，但草的黑色描边会糊成双线。
木牌**反而必须留在底图里**——它不参与待机，自己不画就没人画；它在墓碑左边、
不和石板重叠，烘死不压谁。云相反：它自己要平移，所以在底图之外单独一层。

**草叶走亚像素**（`GRASS_PHASES = 16`，见 `_compose_grass` / `_draw_grass`）。
待机这段里草的 `sx/sy` 只抖 0.3%、`kx` 恒 0，位移全在 `x` 上——正好能像云那样
整套预烘：每条轨道放大 16 倍、左边垫 k 像素、缩回原尺寸，得到 16 档「右移 k/16px」
的瓦片；`x` 的小数部分挑档，落点只取整数。否则 `round` 会把每帧 0.02~0.26px
的位移抹成「隔十几帧跳 1px」，7 片叶子里只有摆幅大的三四片在跳，看着像抽搐。
实测：原版录像 11 秒里整片草只挪 1px 上下（几乎看不出在动），我们压到
`IDLE_SPEEDS["grass"] = 0.05` 才落回同一量级。

**三处要自己补的**

1. **石板是动画的一部分**，但悬停要换图才好看：底图合成时按轨道名把石板剔掉，
   改由 `ImageButton` 画（常态图压暗一半 + 高亮图同尺寸），命中判定走 alpha 掩膜——
   石板四角是透明的，纯矩形判定会让鼠标停在空白处也能点中。
2. **三只花瓶上的字**在素材里是单独的三张小图（`options_button` / `help_button` /
   `quit_button`，悬停换 `*_light`，是原版那个绿字），坐标用模板匹配从原版截图上量，
   误差 ≤2px。**字烘焙在图里，所以不随语言变**——要跟着语言切换就得重刻，
   和石板是同一个取舍。这三张图是细笔画，`ImageButton` 要传 `alpha_hit=False`：
   按 alpha 掩膜判定会让鼠标停在字上却掉进笔画间的缝里点不中。
   花瓶排在绘制顺序的最后一环，是因为字被石头压住一角就认不出来了。
3. **木牌第一块下方的凹槽是玩家名**（原版写 `WELCOME BACK, <name>`）——**本版留空**。
   木牌静止之后这件事反而简单了：名字不用跟着晃，落位姿态定死往下贴就行。
   剩下的只是换名与超宽截断，等石板文案定稿再补，这一版不画。

**素材坑（重要）**

副本里 `SelectorScreen_BG_Left/Center/Right` 是**黑底铺满**的 JPG：没有 alpha，
直接画会把天空糊成黑块。真正带 alpha 的同一张图在 `assets/images/` 下，
叫 `bg_left` / `bg_center` / `bg_right`，名字和 reanim 里的图片 ID 对不上。
`menu_scene._IMAGE_ALIASES` 就干这件事——一张别名表，取图前先查。

`_image()` 用 `assets.has()` 先问再取（而不是直接 `assets.image()`），
缺图时返回 `None` 让 `draw_pose` 跳过这一层，菜单不会因为缺一张图就崩。

**降级**：`SelectorScreen` 整个读不出来时（`ReanimError`），场景退成纯色底 +
三只花瓶按钮照常可点，`tests/test_menu.py` 盯这条路径。

**注意**：石板和花瓶上的字都**烘焙在图里**，不是文本，所以 `F2` 切语言只影响对话框。
这套素材是中文版（「开始冒险吧 / 玩玩小游戏 / 解谜模式 / 生存模式」），正好不用刻字；
要换成别的语言得重新出图，引擎不掺和。

## 9. 实体模型 ⏳

```
Entity            pos, layer, alive, update(dt, world), draw(surface)
 ├─ AnimatedEntity  animator, play(state), 状态→动画映射
 │   ├─ Plant        row, col, hp, max_hp, on_planted(), on_removed()
 │   │   └─ Sunflower / Peashooter / WallNut / CherryBomb / ...
 │   └─ Zombie       x, row, hp, armor, speed, state, target_plant
 │       └─ Basic / Conehead / Buckethead / ...
 ├─ Projectile      row, x, damage, speed, on_hit()
 ├─ Sun             value, fall_speed, lifetime, collectible
 ├─ LawnMower        row, state(idle/triggered/gone)
 └─ Effect          一次性动画，播完自毁
```

**为什么不用组件化**：植物与僵尸的行为差异在「状态机 + 数值」，不在「属性拼装」。用 `Plant`/`Zombie` 两个基类 + 子类覆写钩子，配合 JSON 数值，新增一个豌豆射手的近亲只需 ~30 行。

**碰撞策略（性能关键，不做 O(n²) 全遍历）**

| 场景 | 方案 |
| --- | --- |
| 某格有什么植物 | `Lawn.cells[row][col]` 字典直查，O(1) |
| 僵尸啃谁 | 僵尸只查自己 row，按 `zombie.x` 找到脚下格 → 取该格植物 |
| 豌豆打谁 | 每 row 维护按 x 升序的僵尸列表，`bisect` 找第一个 `x > pea.x`，O(log n) |
| 僵尸到家 | 维护每 row 最左僵尸，避免全体扫描 |

所有判定先用 `pygame.Rect` 粗筛（包围盒），仅在同格/同行时才做精细判定。

---

## 10. 数据驱动设计 ⏳

> 当前 `configs/` 下只有 `constants.json` 与 `settings.json`。
> 下面这些表在 P3/P4 落地，格式先定下来，避免到时边写边改。

`configs/plants.json`（节选）：

```json
{
  "peashooter": {
    "name": "豌豆射手",
    "cost": 100,
    "cooldown": 7.5,
    "hp": 300,
    "class": "Peashooter",
    "attack": { "kind": "shoot", "damage": 20, "interval": 1.4, "projectile": "pea" },
    "anim": "PeaShooter"
  }
}
```

`configs/levels/1-1.json`（节选）：

```json
{
  "id": "1-1",
  "name": "白天 · 前院",
  "background": "background/day_front",
  "rows": 5,
  "cols": 9,
  "initial_sun": 50,
  "sky_sun_interval": [4.5, 8.0],
  "available_plants": ["sunflower", "peashooter"],
  "waves": [
    { "delay": 18, "zombies": [{ "type": "basic", "count": 1 }] },
    { "delay": 25, "zombies": [{ "type": "basic", "count": 3 }] },
    { "delay": 30, "is_huge": true, "zombies": [{ "type": "basic", "count": 8 }] }
  ]
}
```

**约定**：JSON 只放数值与资源名，行为写在类里（`"class"` 字段交给 `registry.py` 反射实例化）；
加载失败必须抛出「文件 + 键路径」的明确错误，不静默用默认值。

---

## 11. 全局约定

**坐标与网格**（`configs/constants.json` 的 `lawn` 段，全项目唯一来源）

```
窗口 / 画布  800 × 600（固定，不缩放）
顶部 UI 栏   y ∈ [0, 96]        卡槽 / 阳光 / 暂停
草坪        9 列 × 5 行，格子 80 × 96
            原点 (40, 96)，总 720 × 480
小推车      每行 x ≈ 16
剩余空间     y ∈ [576, 600]     进度条 / 提示
```

网格坐标由 `Lawn` 用 `origin + col * cell_width` 现算，代码里**不写死像素值**，
改 `constants.json` 即可整体平移/缩放草坪。

**图层 z-order**：`BG 0 < 地面物件 10 < 植物 20 < 投射物 30 < 僵尸 40 < 掉落物 50 < 特效 60 < 小推车 70 < 手持预览 80 < UI 90 < 调试 100`。
同层内按 `(row, -x)` 排序，保证后排植物被前排遮挡、僵尸互相压叠自然。

**命名**
- 模块 `snake_case`，类 `PascalCase`，常量 `UPPER_SNAKE`（可调数值放 `configs/*.json`，Python 里只留编译期常量）。
- 资源名宽松匹配（见 §8.2），不强制文件名与代码 id 一致。
- 事件名用 `domain:action`：`zombie:died`、`sun:collected`、`wave:started`。
- **玩家可见文本一律 `game.i18n.t("a.b")`（§8.4），源码里不写死中文；日志用 `tr("log.x.y")`（§6），`main.py` 例外——它是纯英文。**

**界面用 `ui/widgets`**
- 新建界面优先用 `Panel` / `Row` + `Button` / `Label`，不要手算按钮矩形坐标。
- 文案传字符串或 `lambda`；传 lambda 才能在切语言后自动更新（菜单就是这么做的）。
- 控件只吃逻辑步的输入：`Button` 内部用 `InputState.mouse_clicked()`，一帧补多步也只触发一次。
- 对话框是模态的：`Dialog.update()` 可见时恒返回 `True`，场景里先问它、再问其他控件。
- 换皮只改 `Theme`，控件代码不动。

```python
panel = Panel(game, title="设置", width=300)
panel.add(Button(game, lambda: game.i18n.t("menu.start"), start, size=(264, 54)))
panel.layout(...)          # 或 center_in(screen.get_rect())
panel.update(game.input)   # 逻辑步里调
panel.draw(surface)
```

**代码风格**
- 全量类型注解；纯数据用 `@dataclass(frozen=True, slots=True)`。
- 每帧热路径（`update` / `draw`）内禁止创建 `Surface`、禁止字符串拼接渲染、禁止 `import`。
- 不为「只有一处调用且没有独立语义」的代码造函数；有独立语义的步骤（如 `_create_renderer` 的「选后端 + 回退 + 重置显示」）才抽出来。

---

## 12. 性能与可测试性

**性能预算**：30 tps 下，峰值约 120 僵尸 + 40 植物 + 60 投射物；渲染 fps 不设上限，只要每帧耗时 < 33.3 ms 就不会因掉帧触发补帧。

- 贴图首次加载后缓存并按需 `convert_alpha()`；reanim 变换结果按 `(图, 尺寸, 角度)` 缓存 512 条，不每帧 `smoothscale + rotate`。
- 文本用 LRU 缓存（`core/text.py` ⏳），阳光数变化才重渲染。
- 实体列表每帧只过滤一次「死亡」并原地 `del`，不在遍历中增删。
- 交互音效走 `pygame.mixer` 通道池，同一音效 80ms 内不重复触发。

**测试（当前 186 例，`pytest` 直接跑，无需窗口）**

| 文件 | 覆盖 |
| --- | --- |
| `test_config.py` | 点号路径读写往返、`dirty` 标记、`reload` 回滚、缺键/类型/非法 JSON 报错定位、单例唯一性 |
| `test_main.py` | 横幅 5 行内容与等宽（防止误改导致图形错位） |
| `test_smoke.py` | 无头启动、管理器注册顺序、常量落地、`shutdown` 幂等 |
| `test_render.py` | 注册表、两后端接口一致性、软件渲染往返、真实 GL 隐藏窗口往返（无 GL 自动 skip）、回退路径 |
| `test_timing.py` | 9 个用例：不足一步不推进、余量累计、掉帧补多步、超长帧封顶、1 秒切 240 帧与 12 帧都得到 30 步 |
| `test_assets.py` | 目录索引、键归一化、重名折叠、缺失回退（占位图 / None / 内置字体） |
| `test_i18n.py` | 语言包加载与显示名、回退链（缺 key → 默认 → en）、宽松代码、缺 key/坏占位符不崩、`cycle`、settings 驱动启动与切换落盘、**三份真实语言包键集合一致**、**代码里的 `tr("log.*")` 键都存在** |
| `test_events.py` | 同步派发与载荷、退订幂等、owner 批量退订（`None` 不参与）、派发中退订/订阅、监听者异常不阻断、`defer`+`flush` 上限与重入链、`clear` |
| `test_timer.py` | `Timer` 到期只触发一次/重开/取消/零时长、`Cooldown` 初始就绪与 `progress`、`Ticker` 大步长补发与浮点容差 |
| `test_input.py` | 按键按住/边沿区分、一帧 0 步时输入不丢、一帧多步只消费一次点击、鼠标位移与滚轮、失焦清空 |
| `test_audio.py` | 三层音量相乘与夹取、静音可恢复、同音效去抖窗口、`fade_ms` 切曲挂起与 `update` 落地、无 mixer 全 no-op |
| `test_text.py` | 同文同参返回同一 Surface、颜色/文本变化各自缓存、`size` 与渲染结果一致、`anchor` 定位、LRU 淘汰顺序 |
| `test_debug.py` | 开关与 `show`、6 行内容取自 Game 统计、无当前场景时的兜底、隐藏时不改变像素 |
| `test_scene.py` | `push/pop/replace` 延迟到 `apply`、`on_pause/on_resume` 配对、`replace` 不抖动下层、事件从栈顶向下传递、只更新栈顶、`on_exit` 自动退订、空栈 `pop`、自压自的上限 |
| `test_animation.py` | 时间轴窗口切分（PeaShooter 5 段）、越界夹取、叠加后身体与头同时存在、射击层覆盖头部但不动身体、单次播完回调/`hold` 停帧/`speed` 倍速 |
| `test_widgets.py` | 像素断行、按钮点内/点外/禁用、`Panel` 垂直堆叠与宽度自适应、`Row` 水平排列、`Dialog` 居中与模态、`Toast` 过期与溢出丢最旧 |
| `test_reanim.py` | 字段继承、动作段区间、坐标与旋转语义、`sample` 插值、**146 文件全量校验** |

**无头约定**：`tests/*.py` 顶部统一

```python
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
```

驱动主循环用 `tests/helpers.drive(game, dt, times)`（依次调 `handle_event / update / draw`），
不用另造入口——`Game` 只暴露 `run()` 一个循环。

**未来的平衡性测试**：无 GUI 批量跑「给定阵容 vs 给定波次」，输出平均剩余血量，不靠手感调数值。

---

## 13. 风险与对策

| 风险 | 影响 | 对策 |
| --- | --- | --- |
| Python 3.14 生态新 | 依赖装不上 | 已实测 pygame-ce 2.5.8 / PyOpenGL 3.1.10 / colorlog 可用；锁定版本；不引入冷门 C 扩展。`ruff` 在 3.14 装不上，已从开发依赖注释掉 |
| 换渲染后端引入分支 | 绘制代码分裂 | 后端只暴露 `surface` + `present`，绘制侧零分支；后端起不来一律回退 `software` |
| reanim 动作段被误用 | 角色只剩半个 | `timeline_windows()` 给出窗口；`ReanimPlayer` 负责叠加播放；`tests/test_animation.py` 断言身体与头同时出现 |
| 逻辑掉队（卡顿/断点） | 一次补几十帧、后续持续落后 | `max_frame_time` 封顶 + `max_updates_per_frame` 限步 + 丢积压 + 告警节流 |
| 帧率抖动导致穿模 | 僵尸穿过植物 | 逻辑走固定步长，不存在 dt 抖动；投射物仍用「本步移动距离」做扫掠判定而非点判定 |
| 数值膨胀难调 | 关卡不平衡 | 全部数值进 JSON；P8 写平衡脚本批量跑 |
| 资源体积撑大 git | 仓库臃肿 | 当前 34MB / 2082 文件已可接受；若后续频繁替换素材，改用 Git LFS |

---

## 14. 提交规范

`<type>: <简述>`，type ∈ `feat` / `fix` / `refactor` / `docs` / `chore` / `test` / `balance`。
每个阶段结束一次提交，提交信息带阶段号，例：`feat(P3): 种植交互与阳光经济闭环`。
