# PVZpy 架构设计

> 植物大战僵尸重制版 · Pygame 实现
> 目标：单机、2D、固定视角、数据驱动的关卡制塔防。先做「白天前院 1-1 ~ 1-10」，再做夜间/泳池/屋顶与特殊僵尸。

---

## 1. 技术选型与关键决策

| 决策点 | 选择 | 理由 |
| --- | --- | --- |
| 渲染库 | **pygame-ce 2.5.8**（`import pygame`） | Python 3.14 有 cp314 轮子；社区维护版，性能与 API 兼容 pygame 2.x |
| 运行基线 | 固定窗口 **800×600**（PVZ 原版比例），不做缩放层 | 坐标即像素，省掉一层换算；窗口固定，UI 不会因缩放走样 |
| 渲染后端 | 字符串选择 `software` / `opengl`，统一 `Renderer` 接口 | 一套绘制代码跑多个后端，后续加 `vulkan` 只增一个类 |
| 时间模型 | 逻辑固定 **60 Hz**（`constants.json` 的 `time.logic_fps`），渲染帧率**不设上限** | 逻辑结果与硬件/帧率无关；掉帧只丢画面不丢时间，可复现、可回放 |
| 实体模型 | 轻量继承层次（非 ECS） | 实体类型有限（植物/僵尸/投射物/掉落物），继承 + 组合足够，ECS 属过度设计 |
| 配置驱动 | JSON（`configs/*.json`）→ `Config` 对象 | 调数值不改代码；一个文件对应一个 `Config`，`ConfigManager` 全量加载 |
| 解耦 | 同步事件总线（`EventBus`） | 僵尸死亡 → 掉阳光/加进度/播特效，无需互相持有引用 |
| 层级划分 | **逻辑层不依赖 pygame 显示** | `world/` 可在无头环境跑单元测试与批量平衡仿真 |
| 路径 | 全部用相对路径，以项目根为工作目录 | 不单独维护路径模块，改目录就是改字符串 |
| 日志 | `colorlog` 彩色控制台 + 可选文件输出（默认关） | 开发期一眼看清「哪个模块 / 什么级别」 |
| 存档 | `saves/*.json`，带 `schema_version` + 原子写 | 崩溃不损坏存档；后续加字段可迁移 |

**明确不做（v1 非目标）**：联机、手机移植、无尽/小游戏模式、Dr. Zomboss Boss 战、3D/粒子物理。

---

## 2. 分层架构

```
┌────────────────────────────────────────────────────────────┐
│ 入口层    main.py ──▶ src/game.py (Game: 主循环 / 场景栈)     │
├────────────────────────────────────────────────────────────┤
│ 场景层    scenes/   菜单 · 选关 · 战斗 · 暂停 · 结算 · 设置   │
├────────────────────────────────────────────────────────────┤
│ 表现层    ui/       卡槽 · HUD · 通用控件 · 手持植物光标       │
│           entities/ 植物 · 僵尸 · 投射物 · 阳光 · 小推车      │
├────────────────────────────────────────────────────────────┤
│ 玩法层    world/    草坪网格 · 波次调度 · 阳光经济 · 碰撞 · 关卡 │
├────────────────────────────────────────────────────────────┤
│ 引擎层    core/     场景栈 · 实体基类 · 资源 · 动画 · 音频      │
│                     事件 · 输入 · 配置 · 计时 · 文本 · 调试    │
├────────────────────────────────────────────────────────────┤
│ 数据层    defs/ (schema+registry+loader) · configs/*.json    │
└────────────────────────────────────────────────────────────┘
```

**依赖规则（硬约束）**

1. 只能向下依赖，**禁止** `core/` 反向 import `entities/`、`world/`、`scenes/`。
2. `world/` 不得 `import pygame.display`，只可用 `pygame.Rect`、`Vector2` 等纯数学类型 → 保证可测试。
3. 跨模块通信只走三条路：`BattleWorld` 持有的数据、`EventBus` 事件、构造函数注入。
4. 全局单例只允许 `ConfigManager`（配置读写入口）；其余管理器由 `Game` 持有并注入，不做模块级 `global`。

---

## 3. 目录结构与职责

```
PVZpy/
├── main.py                  # 唯一入口：解析启动参数、构造 Game、run()
├── requirements.txt         # 运行依赖（pygame-ce）
├── requirements-dev.txt     # 开发依赖（pytest / ruff）
├── README.md
├── docs/
│   ├── ARCHITECTURE.md      # 本文
│   └── ROADMAP.md           # 分阶段开发计划
├── assets/                  # 原版资源：按扩展名索引，不依赖目录结构
│   ├── images/
│   │   ├── reanim/          # 146 个 .reanim + 1835 张部件贴图（同一目录）
│   │   ├── images/          # 背景 / 卡槽 / 按钮 / 铲子等整图
│   │   ├── audio/bgm/       # 背景音乐（.ogg）
│   │   ├── audio/sfx/       # 音效（.ogg）
│   │   └── fonts/           # pvz2.ttf
│   ├── data/                # 数值表与关卡数据（plants/zombies/levels，待补）
│   ├── sounds/              # 预留规范目录（当前为空，实际音效在 images/audio）
│   ├── bgm/                 # 同上
│   └── fonts/               # 同上，实际字体在 images/fonts
├── configs/                 # 配置目录：一个 json = 一个 Config 对象
│   ├── constants.json       # 运行常量（窗口 / 逻辑帧率 / 草坪网格），启动时读取
│   ├── settings.json        # 用户偏好（音量 / 显示），运行期可写回
│   ├── plants.json          # 植物数值表
│   ├── zombies.json         # 僵尸数值表
│   ├── projectiles.json     # 投射物表
│   └── levels/1-1.json      # 关卡文件；子目录不参与自动加载，按需读取
├── logs/                    # 运行日志（已 gitignore，FILE_LOGGING 打开才有）
├── saves/                   # 存档（已 gitignore）
├── tests/
│   ├── test_lawn.py         # 网格坐标换算 / 占位
│   ├── test_wave.py         # 波次调度与总数守恒
│   └── test_smoke.py        # 无头跑 N 帧不崩
└── src/
    ├── __init__.py
    ├── game.py              # Game：启动管理器 → 应用常量 → 建窗口 → 主循环
    ├── core/                # ── 引擎层：与「僵尸」无关 ──
    │   ├── logger.py        # 日志：colorlog 彩色控制台 + 可选文件（默认关）
    │   ├── manager.py       # Manager 基类：startup / update / shutdown 生命周期
    │   ├── config.py        # Config：单个 json 的读取、点号路径修改、原子保存
    │   ├── config_manager.py# ConfigManager：单例，遍历 configs/*.json 全量加载
    │   ├── render/          # 渲染后端：一套接口，多种实现
    │   │   ├── base.py      # Renderer 抽象（init/clear/present/shutdown）+ RendererError
    │   │   ├── software.py  # 软件渲染：窗口表面即画布
    │   │   └── opengl.py    # OpenGL：离屏 Surface → 纹理 → 全屏四边形
    │   ├── scene.py         # Scene 基类（on_enter/on_exit/handle_event/update/draw）+ SceneManager(栈式)
    │   ├── entity.py        # Entity / AnimatedEntity / EntityGroup（可叠加渲染、按 layer+sort_key 排序）
    │   ├── assets.py        # AssetManager：递归索引 assets/，按类型懒加载缓存；缺资源回退占位图
    │   ├── reanim.py        # reanim 解析器：关键字帧 → Reanim/Track/Frame，含动作段与绘制变换
    │   ├── animation.py     # Animation(帧序列+fps+loop) / Animator(状态切换 + 单次播放回调)
    │   ├── audio.py         # AudioManager：BGM 淡入淡出、SFX 通道池、音量、静音
    │   ├── events.py        # EventBus：subscribe/unsubscribe/publish，Event 常量枚举
    │   ├── input.py         # InputState：鼠标/键盘快照、点击/拖拽语义
    │   ├── timer.py         # Timer(一次性) / Cooldown(可重置) / Ticker(周期回调)
    │   ├── text.py          # 文本渲染 LRU 缓存（避免每帧 render）
    │   └── debug.py         # F1 调试面板：FPS/实体数/命中框/网格/波次状态
    ├── scenes/              # ── 场景层 ──
    │   ├── menu_scene.py    # 主菜单：开始 / 选关 / 设置 / 退出
    │   ├── level_select_scene.py  # 关卡地图（按进度解锁）
    │   ├── battle_scene.py  # 战斗场景：只做「输入→指令→调 world→渲染」，不含数值规则
    │   ├── pause_layer.py   # 暂停浮层（覆盖在战斗场景之上，不销毁战斗状态）
    │   ├── result_scene.py  # 胜利 / 失败结算（掉落奖励、下一关）
    │   └── settings_scene.py# 音量 / 全屏 / 显示 FPS，写入存档
    ├── entities/            # ── 表现层：游戏对象 ──
    │   ├── plant.py         # Plant 基类：格子归属、HP、受伤闪白、铲除、动画状态
    │   ├── plants/          # sunflower / peashooter / wallnut / cherry_bomb / potato_mine / snow_pea / repeater ...
    │   ├── zombie.py        # Zombie 基类：X 轴推进状态机、啃食、护甲、减速/冰冻、死亡
    │   ├── zombies/         # basic / flag / conehead / buckethead / newspaper / pole_vaulting ...
    │   ├── projectile.py    # Projectile 基类 + pea / snow_pea（直线飞行、穿透、命中回调）
    │   ├── sun.py           # 阳光：天降漂移 + 花产静止、点击收集、超时消失
    │   ├── lawnmower.py     # 小推车：触发后横扫整行
    │   └── effect.py        # 一次性特效：爆炸、咬合火花、掉头、飘字（伤害/阳光 +25）
    ├── world/               # ── 玩法层：规则与状态 ──
    │   ├── battle.py        # BattleWorld：战斗状态聚合根，固定顺序推进一帧
    │   ├── lawn.py          # Lawn：行列↔像素、cells[row][col] 占位表、合法性校验、行内实体分桶
    │   ├── wave_manager.py  # 波次调度：拖延计时、大波旗标、进度条、剩余僵尸计数、通关判定
    │   ├── sun_manager.py   # 阳光经济：初始阳光、天降间隔、产出、扣除与余额
    │   ├── collision.py     # 碰撞判定：行内有序查找最近僵尸、格内植物命中、矩形粗筛
    │   └── level.py         # 关卡加载与运行时状态（可用植物、背景、波次、特殊规则）
    ├── ui/                  # ── 表现层：界面 ──
    │   ├── widgets.py       # Button / Label / Panel / ProgressBar / Toggle（含 hover/press 态）
    │   ├── seed_bank.py     # 卡槽：卡片绘制、冷却遮罩、阳光不足变灰、选中与切换
    │   ├── hud.py           # 阳光计数、波次进度条与旗标、暂停按钮
    │   └── cursor.py        # 手持植物预览：半透明跟随、落位格高亮、非法位置红框
    ├── defs/                # ── 数据层 ──
    │   ├── schema.py        # PlantDef / ZombieDef / ProjectileDef / WaveDef / LevelDef（dataclass）
    │   ├── loader.py        # JSON → dataclass，字段校验与默认值填充，报错定位到文件+键
    │   └── registry.py      # id → 类 的注册表：JSON 里的 "peashooter" 映射到 Peashooter 类
    └── save/
        └── profile.py       # 读写 profile.json：音量、全屏、已解锁关卡、最高进度、schema 迁移
```

**文件量控制**：`plants/`、`zombies/` 是唯一允许持续增文件的地方（一个角色一个文件）；其余目录文件数保持稳定，新功能优先加方法而不是加模块。

---

## 4. 运行时数据流

### 4.1 主循环（逻辑帧与渲染帧解耦）

逻辑以固定步长推进，渲染不限帧率。两者用累加器衔接，**逻辑结果与机器性能无关**：

```
Game.run()
 └─ while running:
      frame_dt = perf_counter() - last            # 实测帧间隔，不做帧率限制
      Game.step(frame_dt)
        ├─ handle_event()                          # 事件泵：QUIT / ESC，其余交 on_event
        ├─ update(frame_dt)                        # 累加 → 按 logic_dt 补 0..N 个逻辑步
        │    ├─ accumulator += min(frame_dt, max_frame_time)
        │    ├─ while accumulator >= logic_dt:
        │    │     accumulator -= logic_dt
        │    │     update_logic(logic_dt)          # 管理器 / 场景，只认固定步长
        │    └─ 单帧最多补 max_updates_per_frame 步，超出丢弃积压并告警
        └─ draw()                                  # 每帧必画
             └─ draw_scene(renderer.surface) → renderer.present()
```

由此产生两种正常情形，都不需要特判：

| 情形 | 表现 |
| --- | --- |
| 渲染快于逻辑（高刷屏 / 轻负载） | 一帧推进 **0 个**逻辑步，`interpolation_alpha` 连续变化，画面仍平滑 |
| 渲染慢于逻辑（掉帧 / 切后台回来） | 一帧补多个逻辑步；超过上限则丢弃整步积压，只保留亚步长余量 |

`interpolation_alpha = accumulator / logic_dt ∈ [0, 1)` 是渲染插值用的系数：
实体保存上一逻辑帧与当前逻辑帧的位置，绘制时按 alpha 插值，即可在 60 Hz 逻辑下得到任意帧率的平滑运动。

> 未用「可变 dt」：可变步长会让物理/冷却/波次的结果随帧率漂移，也让回放与无头测试不可复现。

### 4.2 战斗一帧的固定推进顺序（`BattleWorld.update`）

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

### 4.3 关键数据流（一次射击）

```
Peashooter.update → 冷却就绪 → BattleWorld.spawn(Pea)
Pea.update       → collision.first_zombie_in_row(x) → zombie.take_damage()
                 → EventBus.publish(ZOMBIE_HIT) → effect.flash / sfx
zombie.hp <= 0   → publish(ZOMBIE_DIED) → WaveManager.remaining-- , 概率掉阳光
```

---

## 5. 渲染后端（可切换）

`configs/settings.json` 的 `display.renderer` 用**字符串**选后端：

| 值 | 后端 | 实现要点 |
| --- | --- | --- |
| `software` | 软件渲染（默认） | 窗口表面就是画布，绘制即呈现，零依赖 |
| `opengl` | OpenGL | 离屏 `Surface` → GL 纹理 → 全屏四边形，需要 PyOpenGL |
| 以后 | `vulkan` / `d3d12` … | 加一个后端子类 + 注册表一行 |

> pygame 只能**创建** GL 上下文（`set_mode(..., OPENGL)`、`gl_set_attribute`），
> **不自带 GL 函数绑定**（`pygame.opengl` 在 pygame 2 已移除），所以 GL 调用必须经 PyOpenGL。
> 这也决定了 GL 后端是「CPU 合成 + GPU 贴图」的混合管线，而不是逐精灵 GL 调用。

### 5.1 统一接口

```python
renderer.init(w, h, *, title, vsync, resizable, fullscreen, hidden)
renderer.surface          # 统一绘制目标
renderer.clear(color)     # 清屏
renderer.present()        # 呈现到窗口
renderer.shutdown()
```

游戏侧的绘制只接收一个 `Surface`，内部没有任何后端分支：

```python
def draw_scene(self, surface: pygame.Surface) -> None:
    surface.fill(self.background)
    surface.blit(sprite, (x, y))
```

两条路径的差别只在 `present()`：

```
software:  Surface == 窗口表面                    draw → flip
opengl:    Surface(离屏) → 纹理 → 全屏四边形        draw → glTexSubImage2D → flip
```

### 5.2 后端的自检

`opengl` 后端在初始化时做两件事，避免「窗口开了但画面是黑的」这类静默故障：

1. **探测固定管线**：core profile 下 `glBegin` 会失败 → 立即抛 `RendererError`，交给 Game 回退
2. **首帧检查**：`present()` 后查一次 `glGetError()`，有错记警告（只查一次，避免每帧停顿）

### 5.3 失败处理

| 情况 | 行为 |
| --- | --- |
| 配置写了不认识的名字（如 `vulkan`） | 警告 → 用 `software` |
| 缺 PyOpenGL / 驱动不支持 / 无 GL 上下文 | 警告 → 重置显示 → 用 `software` |
| 两个后端都起不来 | `SystemExit`，日志说明原因 |

结论：**换渲染器永远不该让游戏起不来**。

---

## 6. 实体模型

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

**为什么不用组件化**：植物与僵尸的行为差异在「状态机 + 数值」，不在「属性拼装」。用 `Plant`/`Zombie` 两个基类 + 子类覆写 `behavior()` 钩子，配合 JSON 数值，新增一个豌豆射手的近亲只需 ~30 行。

**碰撞策略（性能关键，不做 O(n²) 全遍历）**

| 场景 | 方案 |
| --- | --- |
| 某格有什么植物 | `Lawn.cells[row][col]` 字典直查，O(1) |
| 僵尸啃谁 | 僵尸只查自己 row，按 `zombie.x` 找到脚下格 → 取该格植物 |
| 豌豆打谁 | 每 row 维护按 x 升序的僵尸列表，`bisect` 找第一个 `x > pea.x`，O(log n) |
| 僵尸到家 | 维护每 row 最左僵尸，避免全体扫描 |

所有判定先用 `pygame.Rect` 粗筛（包围盒），仅在同格/同行时才做精细判定。

---

## 7. 数据驱动设计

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
    "art": { "sheet": "plants/peashooter.png", "frame": [80, 100], "fps": 8 }
  }
}
```

`configs/levels/1-1.json`（节选）：

```json
{
  "id": "1-1",
  "name": "白天 · 前院",
  "background": "background/day_front.png",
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

**约定**：JSON 只放数值与资源路径，行为写在类里（`"class"` 字段交给 `registry.py` 反射实例化）；加载失败必须抛出「文件 + 键路径」的明确错误，不静默用默认值。

### 7.1 动画资源（reanim）

原版动画不是精灵表，而是 PopCap 的 reanim 关键帧格式（`assets/images/reanim/*.reanim`）。
`src/core/reanim.py` 把它解析成 `Reanim → ReanimTrack → ReanimFrame`：

| 字段 | 含义 |
| --- | --- |
| `<x> <y>` | 图片**左上角**的落点，y 轴向下 |
| `<sx> <sy>` | 以左上角为中心的缩放倍率 |
| `<kx>` | 旋转角，**单位是度**，顺时针，绕左上角 |
| `<a>` | 透明度 0~1，与图片自身 alpha 相乘 |
| `<f>` | 图片索引，`-1` 表示本帧不画 |
| `<i>` | 图片 ID，如 `IMAGE_REANIM_PEASHOOTER_HEAD` |

三条必须记住的规则：

1. **帧只写变化量**：缺省字段沿用上一帧，解析时就地接力，所以拿到的每个 `ReanimFrame` 都是完整状态。
2. **`tracks` 顺序就是绘制顺序**：下标 0 在最底层。向日葵的花瓣轨道定义在花脸之前，顺序绘制时花瓣自然被脸挡住——这一点用真实资源比对过。
3. **一个 reanim 串着多个动作段**：豌豆射手的 `anim_idle`（4-28）只驱动身体，`anim_head_idle`（29-53）只驱动头，`anim_shooting`（54-78）只驱动头，`anim_full_idle`（79-103）才是全身。用 `actions()` 取段，分别推进后**叠加**绘制；直接 `pose(i)` 只会拿到半个角色。

资源 ID 与文件名是解耦的：`IMAGE_REANIM_PEASHOOTER_HEAD` 经 `normalize_key` 归一化成
`peashooterhead`，与 `PeaShooter_Head.png` 命中同一索引项，因此不需要维护映射表。

---

## 8. 全局约定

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
- 资源 id 与文件名一致：`plants.json` 的 `"peashooter"` ↔ `assets/images/plants/peashooter.png`。
- 事件名用 `domain:action`：`zombie:died`、`sun:collected`、`wave:started`。

**代码风格**：全量类型注解；纯数据用 `@dataclass(slots=True)`；每帧热路径（update/draw）内禁止创建 `Surface`、禁止字符串拼接渲染、禁止 `import`。

---

## 9. 性能与可测试性

**性能预算**：逻辑 60 Hz 下，峰值约 120 僵尸 + 40 植物 + 60 投射物；渲染帧率不设上限，只要每帧耗时 < 16.7 ms 就不会因掉帧触发补帧。

- 精灵表首次加载后缓存并按需 `convert_alpha()`；缩放后的帧另行缓存，不每帧 `transform.scale`。
- 文本用 LRU 缓存（`core/text.py`），阳光数变化才重渲染。
- 实体列表每帧只过滤一次「死亡」并原地 `del`，不在遍历中增删。
- 交互音效走 `pygame.mixer` 通道池，同一音效 80ms 内不重复触发。

**可测试性**

- `Lawn`、`WaveManager`、`SunManager`、伤害结算全是纯 Python，`pytest` 直接跑，不需要窗口。
- `tests/test_smoke.py`：`SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy` 下加载 1-1 关卡空跑 600 帧，断言无异常、实体数收敛。
- 平衡性靠脚本：无 GUI 批量跑「给定阵容 vs 给定波次」，输出平均剩余血量，避免靠手感调数值。

---

## 10. 风险与对策

| 风险 | 影响 | 对策 |
| --- | --- | --- |
| Python 3.14 生态新（已实测 pygame-ce 2.5.8 可用） | 依赖装不上 | 锁定版本到 `requirements.txt`；不引入冷门 C 扩展 |
| 缺少美术资源 | 开发阻塞 | 所有贴图走 `AssetManager`，缺失时回退「纯色矩形 + 角色首字」占位，进度不被卡住 |
| 音频延迟/爆音 | 手感差 | `mixer.pre_init(44100, -16, 2, 512)`；BGM 与 SFX 分离通道 |
| 帧率抖动导致穿模 | 僵尸穿过植物 | 逻辑走固定步长，不存在 dt 抖动；投射物仍用「本步移动距离」做扫掠判定而非点判定 |
| 数值膨胀难调 | 关卡不平衡 | 全部数值进 JSON；写平衡脚本批量跑 |
| 资源体积撑大 git | 仓库臃肿 | 单文件 < 2MB，Sprite 合表；超限再引入 Git LFS |

---

## 11. 提交规范

`<type>: <简述>`，type ∈ `feat` / `fix` / `refactor` / `docs` / `chore` / `test` / `balance`。
每个阶段结束一次提交，提交信息带阶段号，例：`feat(P3): 种植交互与阳光经济闭环`。
