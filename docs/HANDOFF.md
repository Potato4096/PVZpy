# PVZpy 交接文档（2026-12-14 08:20）

> 给下一段对话用的上下文。读完这一份就能接上，不必翻旧聊天记录。
> 工作目录：`C:/Users/Potato/Desktop/PVZpy`，虚拟环境 `.venv/Scripts/python.exe`。

---

## 1. 项目是什么

用 Python + pygame-ce 复刻《植物大战僵尸》，学习/复刻向，非商业。
- 分支 `main`，最后一次提交 `ae8385e`。`tmpframes/`、`tmpserve/` 已进 `.gitignore`，可随时删。
  **`configs/settings.json` 有一处未提交的本地改动（`display.renderer: software → opengl`）**，
  是用户自己切的，不是本轮产物，别顺手提交或还原。
- 逻辑分辨率 **800×600**（早期的 1280×720 方案已作废）。
- 测试 **238 例全绿**（`pytest`，约 8 秒）。
- 进度：**P0 工程骨架 + P1 引擎核心完成**；主菜单是**超出原计划提前做完的**。
  下一个正式阶段是 **P2（草坪网格与关卡加载）**，尚未开工，等用户发话。

## 2. 当前实现状态

### 已完成
- **P0**：`main.py` / `src/game.py` / `src/core/{logger,config,config_manager,manager}.py`，无头可跑，`Game.step(dt)` 可单独驱动。
- **渲染后端抽象**：`src/core/render/`，software 与 opengl（PyOpenGL 固定管线）双后端，接口一致，自动回退。
- **时间模型**：逻辑帧叫 **tps**（`constants.json` 的 `time.tps`，默认 30），渲染帧叫 **fps** 不设上限；累加器 + 插值。
- **AssetManager + reanim 解析器**：`src/core/assets.py` / `src/core/reanim.py`。递归扫描 `assets/`，按扩展名分类，不假设目录结构。
- **i18n**：简中 / 繁中 / English，`assets/i18n/<code>.json`，`tr(key, **kwargs)`；日志也走 i18n（启动头几行是写死英文）。
- **UI 组件**：`src/ui/widgets.py` 有 `Dialog` / `ImageButton` / `Slider` / `Checkbox` / `Theme`。
- **主菜单**：整屏是原版 `SelectorScreen.reanim`，见下节。

### 未做 / 占位
- 游戏玩法全无：`src/world/`、`src/entities/`、`src/defs/`、`src/save/` 都是空 `__init__.py`。
- `src/scenes/battle_scene.py` 是占位场景（点石板会进去，ESC 返回）。
- 花瓶上的「帮助 / 退出」点了只是弹占位对话框。

---

## 3. 主菜单是怎么做的（重点，容易踩坑）

### 3.1 一屏就是一段 reanim
`assets/reanim/SelectorScreen.reanim` 一份文件里串了多个**首尾相接的动作段**（每段开头有一条 `<f>-1</f>` 把不属于自己的图层隐藏）：

| 帧区间 | clip | 内容 | 备注 |
| --- | --- | --- | --- |
| `[0, 40]` | `open`（单次） | 整块版面从下方升上来落位 | 20fps，约 2s |
| `[41, 77]` | 木牌三段 | 纵向拉伸 sy 1.0→1.088 | **不播**（见下，原版待机时木牌是静的） |
| `[78, 102]` | `grass` | 墓碑脚下草叶左右摆 | x 幅 1.7~7.2px，待机压到 0.05 倍率 |
| `[103, 197]` | 花三段 | 被风吹弯再飘出去 | **不播**（见下） |
| `[198, 705]` | 云六段 | 六朵云依次从右上飘进、沉到山后 | **不播**，取 523 帧姿态自己慢漂（见下） |

**待机在动的只有草叶和云**：草叶走 clip（`IDLE_CLIPS = {"grass": (78, 102)}`），云自己按 `CLOUD_DRIFT` 匀速往左漂；木牌和花是静的。

**草叶倍率 0.05**（`IDLE_SPEEDS = {"grass": 0.05}`，乘在 reanim 声明的 20fps 之上）。
用户给了两段并排录像（原版 `屏幕录制 2026-12-14 093410.mp4`、本作 `…093456.mp4`），
报「你的草在抽」。拿两段逐帧量：

- 原版 11 秒里整片草只挪 **1px 上下**（时空图几乎是水平线），2 秒和 5 秒测出来
  都是 1px——不是一路漂走，是「几乎看不出在动」。
- 本作 0.6 倍率是 2 秒一个来回、帧间差值是原版 2 倍，肉眼就是抽搐。

所以压到 0.05（这段 clip 周期变成 ≈25s），并给草加了 **16 档亚像素**
（`GRASS_PHASES`，见 §"底图必须剔轨"那段）：这段里 `sx/sy` 只抖 0.3%、`kx` 恒 0，
位移全在 `x` 上，正好整套预烘；`x` 的小数部分挑瓦片、落点只取整数，
`round` 再也抹不掉那 0.02~0.26px/帧 的位移。
倍率是**每层自己的**（`play(..., speed=)`，`speed_of()` 可查），player 级 `speed` 仍然全局叠加。

**木牌不晃（`SIGN_FRAMES = (41, 77)` 只留帧号，不进 `IDLE_CLIPS`）**。用户报过两次「木牌晃得很卡」，
查下来的结论是**这段根本不该播**：

- 原版待机时木牌是**静止**的。拿原版录像（`屏幕录制 2026-12-13 201034.mp4`）逐像素比，
  待机 4 秒里木牌区的 1D 亮度剖面与首帧几乎完全一致（SSD < 0.2，只剩压缩噪声），
  模板匹配量出的纵向位移是 **0px**。晃是我们自己多出来的动作。
- 就算要播也播不动：`sy` 全程只变 8.8%，12 fps 下每帧 0.2px、每档缩放 1px，
  而 `transform_image` 的 `round(w*sx)` 和 `blit` 的整数落点会把亚像素全吃掉——
  插值算出连续坐标，画出来还是「隔十几帧跳一格」的爬行。

现在木牌跟花一样钉在落位姿态，**烘进底图**一次 blit 画掉（它在墓碑左边，和石板不重叠，
不必单独排序）。`tests/test_menu.py::test_sign_does_not_sway` 盯三件事：
待机层里没有 `woodsign*`、底图木牌区有像素、跑两秒后逐像素不变。

**云：不播 clip，但确实在动（`CLOUD_FRAMES = (198, 705)` 只留帧号，不进 `IDLE_CLIPS`）**。
用户先报「云和草都快了」，压到 0.2 倍速后又报「后面的云总在抽搐」，最后一句「云是动的」
把方向拨正了——**之前那次「原版云静止」是我量错了**：

- 错法：拿**列亮度剖面**在 0~60px 里找最优位移。取样窗里树、房子这些静止内容占大头，
  相关系数被它们钉在 0 位移；再隔 12 秒比对时云已经跑出窗，读数自然是 0。
- 正确量法：归一化互相关（NCC），小块只框云和天空。同一朵云 0.4 / 1.2 / 2.2 / 4.6 / 12.4 秒的
  位移是 -2 / -6 / -12 / -20 / -68px 横、0 / 0 / +2 / +2 / +8px 竖，NCC 0.99→0.67，
  **斜率始终不变：匀速往左 5.5px/s、往下 0.6px/s**。

reanim 那段是「一朵云从右上飘进、沉到山后」的**过场**：Cloud4 一段 65 帧走 688px，
折合 212px/s，是原版的 ~40 倍。压速压不下来（步长 7.4~13.1px/帧），压到能对上的倍率时
档位差又被拉长成几秒一次的忽快忽慢。所以：

- 姿态取 **`CLOUD_STILL_FRAME = 523`**：把 198~705 每一帧的云单独渲染，与原版截图的云块
  做白色掩码比对，这一帧（`Cloud4`）重合最多（IoU 0.60，其余差异主要被树干/房子挡住）。
- 位置不再问 reanim：`CLOUD_DRIFT = (-5.5, 0.0)` 自己走。竖直那 0.6px/s 不用——一分钟才
  36px，肉眼分不出，挂久了却会让云沉到山后不回来。
- 横向按**屏宽**循环：云滑出左边那一刻右半边正好从右边进来，像卷轴一样无缝。
- **亚像素**：5.5px/s 在 60fps 下是 0.09px/帧，整像素 `blit` 就是「每 11 帧整跳 1px」。所以
  `_phase_tiles()` 把云预渲染成 8 个右移 `k/8` 像素的版本（放大 8 倍 → 左边垫 k 像素 → 缩回），
  绘制时整数落点 + 一档相位，等效 0.125px。

云**不在底图里**，单独一层（`_clouds`），画在天空之后、`_backdrop` 之前。
`tests/test_menu.py` 盯三条：`test_clouds_drift_at_the_measured_speed`（一秒 -5.5px）、
`test_cloud_moves_in_sub_pixel_steps`（逐帧质心单调左移、单帧 < 0.2px）、
`test_cloud_layer_loops_without_a_gap`（整周期不空场、像素数不忽多忽少）。

**帧间插值**（`ARCHITECTURE` §8.3.2）是后加的：`SelectorScreen` 是 20 fps、其它 reanim 多为 12 fps，
按整数帧切在 60/144Hz 屏上就是一格一格跳。现在 `tween` 补位移/缩放/旋转/alpha，
场景按 `game.interpolation_alpha` 在逻辑步之间取过渡帧。

### 3.2 三条硬规则（违反就会出 bug）
1. **底图必须剔掉「待机会重画的全部轨道」**（7 片草叶）。
   不剔就是**双层重影**——底图里烘死的那份 + 动起来的那份叠一起，草的摆幅只有几像素，
   扣不出大偏移但黑描边会糊成双线。用 `_tracks_in(*IDLE_CLIPS.values())` 取并集。
   **木牌反过来必须留在底图里**：它不参与待机，自己不画就没人画（它在墓碑左边、不和石板重叠）。
   **云也剔除**，但不是不画——它单独一层自己平移（见 3.1）。
2. **云不播整串 `[198,705]`**（那是 212px/s 的过场），姿态取 523 帧、位置按
   `CLOUD_DRIFT` 自己走，**必须配亚像素**（8 档相位）：5.5px/s 在 60fps 下 0.09px/帧，
   整像素 blit 就是「每 11 帧跳 1px」的爬行。哪天要改回播 clip，这两条都不能少。
3. **花不播**：三段首尾位移 100px 上下还带几十度旋转，循环回去会跳，没有别的入口接上。
   花静止在落位姿态，**并且不烘进底图**——要压在石板上面（见下）。

### 3.3 分层与绘制顺序
底图拆三层，因为原版轨道顺序是 `天空 → 云 → 树/房子/墓碑`：
- `_sky`：`SelectorScreen_BG`（100×75 小图放大 8 倍铺满）
- `_clouds`：云单独一层，姿态取 523 帧，位置按 `CLOUD_DRIFT` 自己走 + 8 档亚像素（见 3.1）
- `_backdrop`：近景（树/房子/墓碑/木牌），带透明通道
- `_grass`：7 条草叶轨道各一套 16 档亚像素瓦片，待机时按 `x` 的小数部分挑档
  （`_compose_grass` / `_draw_grass`，见 3.1）
- 花单独一层 `_compose_flowers()`，预生成成 146×97 的小图（`_flower_layer`）

`draw` 顺序：**`_sky` → 云（`_draw_clouds`）→ `_backdrop`（含木牌）→ 石板 → 草 → 花 → 花瓶**。
花瓶最后画，因为它的字是细笔画，被压住一角就认不出来。
花压在石板上，因为花顶端正好搭着最下面那块石板的右下角；烘进底图（= 画在石板前）会被石板切掉一条斜口。

**开场与待机走同一个 `draw()`**，顺序固定：天空 → 云 → 底图 → 石板 → 草 → 花 → 花瓶；
两条路径只差「底图从哪儿来」。开场先把石板（reanim 里只有亮图，压暗写在 `ImageButton.dim`）
与花瓶字（不在 reanim 里）扣出来自己画，并**把草/花留到按钮之后再补**——否则开场时花瓣
在最下面那块石板底下，落位后补画的花又跑回石板上面，视觉上就是「花瓣弹出来」。
位移取 `_intro_shift()`：量 `SelectorScreen_BG_Right` 相对落位帧的 y，f0 差 559px、f12 归零。
`ImageButton.draw(offset=...)` 只挪画、不动命中矩形。`test_flowers_stay_above_the_slabs_while_the_board_settles`
盯这条：开场第 30 帧与落位后的花∩石板区域必须逐像素一致。

### 3.4 石板（四块可点按钮）
- 素材里**图名整体错位了一格**（`Survival_button` 那张画的其实是 MINI-GAMES），按「轨道顺序 = 从上到下」排列，以画面上的字为准。
- **未被选中的石板要压暗一半**（`_SLAB_DIM = 0.5`）——原版截图实测同一像素 `(72,76,97)` vs `(36,38,48)`，RGB 都正好除以 2。只有「开始冒险吧」那块亮着当焦点。
- `ImageButton` 有 `dim` 参数（构造时 `BLEND_RGB_MULT` 压一遍，alpha 不动），悬停换 `*_highlight` 亮图。
- 命中判定走 **alpha 掩膜**（石板四角透明，矩形判定会点到空白）。

### 3.5 花瓶按钮
- 字是素材里现成的三张小图（`options_button` / `help_button` / `quit_button`，悬停换 `*_light`），**字烘焙在图里，不随语言变**。
- 坐标用模板匹配从原版截图量的，误差 ≤2px。
- `ImageButton` 要传 **`alpha_hit=False`**：细笔画的字，按 alpha 掩膜判定会让鼠标停在字上却掉进笔画缝里点不中。

### 3.6 素材坑（重要）
- `SelectorScreen_BG_Left/Center/Right` 是**黑底铺满 JPG**（无 alpha），直接画会把天空盖成黑的。
  真正带 alpha 的是 `assets/images/bg_left|bg_center|bg_right`，靠 `_IMAGE_ALIASES` 别名表接上。
- 资源目录已**扁平化**：`assets/{images,reanim,audio,fonts,data,i18n}`（用户手工移过一次，代码已同步）。
  `AssetManager` 递归扫描 + 按扩展名索引，所以搬迁时索引逻辑零改动。
- 规模：`image=1881, sound=48, music=2, font=1, reanim=146, data=4`。
- `AudioManager._start_music` 必须同时捕 `pygame.error` 与 `OSError`（文件被挪走会抛 `FileNotFoundError`）。
- `play_music` 短路条件要带 `and self._pending is None`，否则切场景 BGM 不换。

### 3.7 玩家名（暂缓）
木牌第二行的玩家名**已删掉、先不做**。原实现是 `TextRenderer` 现画，要跟着木牌一起晃
（`_name_shift()` 取「当前帧 `woodsign1` 减落位帧的它」），还有换名/超宽截断的问题。
**木牌改静止之后「跟着晃」这一半不用做了**——落位姿态定死往下贴就行，只剩换名与截断。
凹槽仍留空。用户说「等石碑画完了再画」。

---

## 4. 未决事项

1. ~~`src/ui/stone.py` 孤儿文件~~ **已删**（`e8408f2`）。中文素材已让刻字实验失去意义。
2. **P2（草坪网格与关卡加载）** 未开工，需用户确认再开始。
3. **「按钮压到花」待用户指认**：静态比对（对齐后逐像素）显示花/石板/花瓶的前后关系与原版一致，
   石板压在花瓣上原版也是这样；花束其实是烘在 `bg_right.png` 里的，reanim 的 flower1-3 只是三朵小花。
   要用户截一张图定位，别自己猜着改。
4. `tmpframes/`、`tmpserve/`、`.tmp_ui/` 都是临时调试目录，已进 `.gitignore`，随时可删。
5. **木牌晃仍未做**（原版待机本来就是静的，见 §3.1）。真要复刻任何亚像素级动作，
   现成方案是 `_phase_tiles()`（云 8 档、草 16 档）：把变换后的图放大 P 倍 → 左边垫 k 像素
   → `smoothscale` 回原尺寸，得到「整数落点 + k/P 相位」的若干瓦片。
   前提是这层在整段里**变换不变**（`sx/sy/kx` 恒定）、只有位移在变；木牌是 `sy` 一直在变，
   得先按帧分档再谈。

---

## 5. 必须遵守的工程约定

- **逻辑分辨率 800×600**，坐标只按这个写。
- **草坪 9×5，格子 80×96，原点 (40,96)，小推车 x≈16**。
- **分层依赖只能向下**：core（引擎）→ world（玩法）→ entities/ui（表现）→ scenes → game。
  `core/` 禁止反向 import；`world/` 禁止用 `pygame.display`（保证可无头测试）。
- **不用 paths.py**，全部相对路径（`Path("configs")`），必须以项目根为工作目录启动。
- **实体用轻量继承**（Entity → AnimatedEntity → Plant/Zombie），不用 ECS。
- **数值与关卡全走 JSON**（`assets/data/`），`"class"` 字段经 `defs/registry.py` 反射实例化。
- **碰撞不用 O(n²)**：植物按 `cells[row][col]` 直查，僵尸按 row 分桶 + bisect。
- **命名**：逻辑帧 = `tps`，渲染帧 = `fps`。HUD 显示 `{fps} FPS | {tps} TPS`。
- **日志**：模块级 `LOG_LEVEL`/`FILE_LOGGING`/`CONSOLE_LOG_FORMAT`… 常量，colorlog 模板。
  非 tty 自动退化纯文本。`get_logger(__name__)` 自动加 `pvzpy.` 前缀。
- **用户偏好**：中文交流、简洁表达；**只在一处被调用的薄函数不要保留**
  （保留标准是「一步」而不是「一次转发」，20 行以上或带独立职责的才留）。
- **改接口/常量/时间模型必须同一次提交更新 docs**（写在 ROADMAP 第 6 条）。
- ruff 在 Python 3.14 装不上，已从 requirements-dev 注释掉，不阻塞开发。
- pip 已配清华源（`.venv/pip.conf`），装包别默认走 PyPI。

---

## 6. 文档在哪

- `docs/ARCHITECTURE.md`（~700 行）：分层架构、模块表（每个标 ✅/🚧/⏳）、
  启动与生命周期、配置系统、日志、资源系统、**§8.5 主菜单**（本节的浓缩版）、测试表、风险表。
- `docs/ROADMAP.md`：P0–P8 阶段清单 + M0–M4 里程碑，主菜单在「超出原计划」那栏。
- `README.md`：当前进度、按键表、资源行、`docs/images/main-menu.png` 实机截图。
- 本文件：`docs/HANDOFF.md`。

## 7. 常用命令

```bash
cd /c/Users/Potato/Desktop/PVZpy
.venv/Scripts/python.exe -m pytest -q          # 全量测试
.venv/Scripts/python.exe main.py               # 跑游戏（ESC 退出，F2 切语言）
.venv/Scripts/python.exe -m pytest tests/test_menu.py -q   # 只跑主菜单
```

无头渲染/离屏实验的套路（已验证可用）：

```python
import os
os.environ["SDL_VIDEODRIVER"] = "dummy"; os.environ["SDL_AUDIODRIVER"] = "dummy"
import pygame; pygame.init()
from src.game import Game
from src.scenes.menu_scene import MenuScene
g = Game(config_dir="configs")
s = MenuScene(g); s.on_enter()
s.handle_event(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_SPACE}))  # 跳过开场
surf = pygame.Surface(g.screen.get_size())
for _ in range(120): s.update(1/60)
s.draw(surf)
```

对着用户录像做节奏比对（已验证可用）：`imageio-ffmpeg` 装在 venv 里（PyPI 走不通时直接
`curl` 清华源的 wheel 再 `pip install --no-index --no-deps`），抽帧比较：

```bash
FF=$(.venv/Scripts/python.exe -c "import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())")
"$FF" -hide_banner -loglevel error -t 12 -i 录像.mp4 -vf fps=30 -y tmpframes/vid/f_%03d.png
```

录像 1598×848 / 30fps：**左窗口原版、右窗口我们**，内容偏移约 (-2,109)。

## 8. 最近的提交链（倒序）

```
df65462 fix(menu): 开场就画压暗的石板与花瓶字，不再等落位那一帧
488bf67 fix(menu): 待机动画按组独立倍率——云和草不再动得过快
e8408f2 chore: 删除孤儿 stone.py，临时批次目录不入库
8a69d8a fix(menu): 石板太亮一倍、花瓣被石板切掉——照原版对齐
d9a253b feat(menu): 草和云动起来；玩家名先不做；花瓶压在最后画
f99298f fix(menu): 木牌双层重影——底图不该烘进待机动画要重画的轨道
af12540 docs: 刷新主菜单截图（花瓶换成原字图）
509cedf docs: 石板文字说明改口径——这套素材本来就是中文版，不需要刻字
fd3b4af chore(assets): 资源目录扁平化，images/reanim/audio/fonts 提到 assets 根下
874d01b feat(menu): 花瓶改用素材原字图，不再现画文本
51a178b docs: README 放一张主菜单实机截图
2e2a0e0 docs: 主菜单实现记录（架构 §8.5 + README 进度 + ROADMAP）
a49d3d1 feat(menu): 主菜单换成原版 SelectorScreen 动画
d387992 feat(ui): 贴图按钮 / 滑块 / 勾选框
7d05d2b chore: 忽略 .tmp_*/ 临时试验目录
```

## 9. 参考图

原版主菜单标尺截图（逐像素比对用）：
`C:\Users\Potato\Desktop\屏幕截图 2026-12-13 182935.png`（不是 800×600，比对前先 `smoothscale` 到 800×600）。
当前实现的实机图：`docs/images/main-menu.png`。
