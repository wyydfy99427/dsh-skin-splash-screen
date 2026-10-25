# START HERE

这是一套**把「某个 IP / 世界观」做成「DeepSeek Harness 启动画面」的完整流水线**。它不是一个模板仓库，而是一份**带硬门禁的作业规程**：照着做，结果可信；跳着做，一定返工。

本项目的核心不是代码，是**顺序**：

> 先问清楚 → 再找素材 → 出三个方向让他选 → 写成规格 → 才动手做 → 用数字验收 → 才装机

---

## 铁律

**阶段 0（访谈）没有结束之前，不要写一行代码、不要下载素材、不要联网搜索。**

用户常常只给一句「做一个 XX 的启动动画」。这一句话里缺的信息有：给谁看、屏幕多大、要不要声音、能不能用官方图、要不要交互、装在什么程序上、失败怎么回滚。缺任何一条，后面都会返工——本项目就是在这些返工里长出来的（见 `docs/06-lessons.md`）。

门禁由脚本执行，不靠自觉：

```bash
python bin/doctor.py                        # 先确认这台机器能跑（缺什么、怎么装）
python bin/preflight.py <项目目录>          # 缺什么就报什么，退出码非 0 就是不许动工
python bin/new-project.py 我的项目名        # 从 templates/ 生成一个带状态文件的空项目
```

---

## 六个阶段

| 阶段 | 你在做什么 | 产物 | 停止点 |
|---|---|---|---|
| **0 访谈** | 问清需求 | `project/intake.md` | **必须停下等用户回答** |
| **1 素材** | 收集/确认素材，缺了才联网 | `assets/raw/`、`project/sources.md` | 素材到位或用户书面同意替代方案 |
| **2 三方向** | 真实渲染三张方向板 | `design-demos/board_A|B|C.png` | **摆出来就停，等用户选** |
| **3 规格** | 写导演稿 + 方向确认 | `导演稿.md`、`direction-approved.md` | 用户原话入档 |
| **4 建造** | 素材管线 → 页面 → 音频 | `boot.src.html`、`build/` | 自检全绿 |
| **5 验证** | 数值验收 | `render/` 里的报告 | 全绿才可继续 |
| **6 装机** | 插件 或 asar | `build/app.asar` + 日志 | 备份 + 校验 + 回滚路径 |

阶段 0、2 是**强制停止点**。跳过它们省下的时间，会在阶段 6 以三倍还回来。

---

## 两条交付路径

做完的动画有两种落地方式，选之前先问用户：

**A. 浏览器插件（可预览、可卸载、零风险）**
用 `tools/build_plugin.py` 打成 DSH 插件包，走官方 `plugin_manager` 安装。适合看效果、给别人看、随时撤。
代价：它叠在**已经启动好的**应用上，不是真正的第一帧。

**B. 真启动画面（改 asar，需要关掉应用）**
把动画注入 Web 前端首页，成为应用启动后看到的第一帧。适合当成品交付。
代价：要替换 `resources\app.asar`，必须先退出应用，必须留备份（见 `docs/04-integrate-dsh.md`）。

**默认建议：先 A 后 B。** 用 A 把效果确认掉，再花一次重启的代价做 B。

---

## 目录

```
START-HERE.md           ← 你在这里
AGENTS.md               作业规程（给 agent 读的硬规则，12 条）
SKILL.md                给 agent 的入口（放进 skills 目录后自动触发）
README.md               项目说明 + 快速开始
LICENSE / NOTICE.md     MIT 授权 / 素材·商标·字体边界
docs/
  00-intake.md          访谈稿：问什么、怎么问、问到什么程度算够
  01-materials.md       素材来源、合法性、拿不到时怎么办
  02-directions.md      三方向门：方向板必须包含什么
  03-build.md           建造：调色/线稿/4K/音乐/音效的实测参数
  04-integrate-dsh.md   接进 DSH：插件路径与 asar 路径、风险、回滚
  05-verify.md          验收矩阵：每条都是可测的数字
  06-lessons.md         踩过的坑与对应规则（最有价值的一页）
  07-ship.md            别人怎么用 / 你下次怎么调 / 发 GitHub 前要做什么
  requirements.md       运行时依赖与版本基线
templates/              访谈表、导演稿、方向确认、状态文件
tools/                  25 个可运行脚本 + README + _env.py（路径解析）
bin/                    doctor.py（环境体检）、preflight.py（门禁）、new-project.py（脚手架）
example/shorekeeper/    真实案例：一个 4K、149 秒配乐、带交互门的成品
```

---

## 最短可用流程

```bash
# 0. 环境体检（换机器必做）
python bin/doctor.py

# 1. 建项目（会生成 project/ 与空模板）
python bin/new-project.py 我的启动皮肤

# 2. 按 docs/00-intake.md 跟用户聊，把答案填进 project/intake.md
#    —— 没聊完不要往下

# 3. 门禁
python bin/preflight.py projects/我的启动动画

# 4. 素材 → 三方向 → 停止 → 等用户选
#    然后写 导演稿.md 与 direction-approved.md

# 5. 建造（按 docs/03-build.md）
# 6. 验收（按 docs/05-verify.md，跑 tools/ 里的检查脚本）
# 7. 装机（按 docs/04-integrate-dsh.md，先插件后 asar）
```

---

## 已知边界

- **模型可能没有视觉能力。** 本项目所有验收都写成**数值**（亮度、坐标、时长、峰值、台阶），不写「看起来不错」。如果读不了图，就用 `tools/audit.py`、`tools/bgcheck.py`、`tools/seam.py` 这类脚本自检，把成片交给用户的眼睛。不要把「我算过了」说成「我看过了」。
- **环境会变。** 联网是否可用、ffmpeg/python 在哪、应用装在哪，全部在阶段 0 现场探测，不要沿用上一台机器的结论。
- **确定性优先。** 所有动画由 `render(t)` 驱动，同一 `t` 永远同一帧；随机只用带种子的 PRNG。否则你无法复现 bug。
