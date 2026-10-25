---
name: dsh-skin-splash-screen
description: 给 DeepSeek Harness 桌面版做/换启动画面（splash / boot screen）。先访谈需求，再找素材，出三个真实方向让用户选，写导演稿，用单文件 HTML + Playwright 逐帧渲成视频与 4K 素材，最后通过 shell.overlay 插件或改 resources/app.asar 接进 DSH，成为真正的启动第一帧。触发词：DSH 启动画面、DSH 启动动画、换掉启动界面、splash、boot screen、给 DSH 做皮肤、启动动画、改 app.asar。
metadata:
  author: "dsh-skin-splash-screen"
  version: "1.0.0"
---

# dsh-skin-splash-screen · DSH 启动皮肤流水线

这个仓库只服务一个目标：**DeepSeek Harness 桌面版启动时看到的那一帧**。

它的核心不是"怎么画"，而是**四件容易翻车的事各有门和数字**：
需求没问清、方向没比较、验收没数字、装机装坏。规程在 `AGENTS.md`，12 条，每条都写了为什么。

## 接到这个任务时，按顺序做

### 第 0 步 · 先确认环境（30 秒）

```bash
python bin/doctor.py
```

任何一项 `MISS` 就先修它，不要带着缺项开工。缺 ffmpeg / chromium 时的报错信息很难懂，
doctor 会把修法直接打出来。

### 第 1 步 · 建项目

```bash
python bin/new-project.py ./<项目名> --name "<一句话项目名>" --app-name "<目标应用名>"
```

### 第 2 步 · 访谈（这是最重要的门，不许跳）

读 `templates/intake.md`，**分 3–4 轮**问用户，每轮不超过 5 个问题，每题都给推荐项。
必答项一共 17 个，集中在五件事：

1. **形态**：真启动首帧 / 可播放成片 / 两者都要
2. **窗口**：多大、能不能全屏、有没有黑边
3. **素材**：用户手上有什么（这是第一优先级，不要让用户去网上找）
4. **观感**：参照片 + 情绪词 + 动态手法（描线 / 粒子 / 缩放 / 字标）
5. **介入程度**：必须交互才进入吗？能改应用本体吗？能重启吗？

填完跑 `python bin/preflight.py <项目>`，非 0 退出就继续问，**不要开始写代码**。

用户说"随便"时：把推荐项当默认并明确告知，而不是继续追问。

### 第 3 步 · 素材

顺序永远是：用户手上的 → 用户指定的 → 公开官方素材 → 联网搜索。
每个素材记进 `project/sources.md`（来源 URL / 版权状态 / 日期）。
官方版权图必须当场告知"自用可以，分发有风险"。

处理方法（`docs/01-materials.md`）：调色成三调渐变、抽线稿（Canny，**不要用 morphology OPEN，会把线吃掉**）、
提取应用 logo 的暗部做透明标记。

### 第 4 步 · 三方向门（强制停止点）

出 **3 个真实渲染的方向**，每个方向一张方向板（真实关键帧 + 5 色色板 + 一句定位 + 参照名）
+ 一段 6 秒预览。**摆出来就停，结束回合等用户选。**

禁止：只出 1 个方案、用文字描述代替渲染、用户没选就继续实现。

### 第 5 步 · 规格落纸

用户选定后写两份文件再动手：
- `导演稿.md`：分镜表（时间段→画面→文字→声音）、组件规格、校准常量、验收标准（都是数字）
- `direction-approved.md`：**逐字抄录用户的选择原话**（带 `mNNNNN` 消息引用）

### 第 6 步 · 实现

`docs/03-build.md`。要点：
- 单文件 HTML，`window.__render(t)` 驱动，**同一 t 必须同一帧**（固定种子 PRNG，禁 `Math.random()`）
- 字体子集化后内嵌（17 MB → 45 KB）；只内嵌 OFL 字体，系统字体不能内嵌分发
- 描线用 CSS mask 的 radial-gradient 展开；染色单独一层
- 文字用 `fit()` 自动缩放到目标宽度，但要在 display 切换**之后**测量（隐藏元素宽度是 0）

### 第 7 步 · 验收（六类，全要数字）

| 脚本 | 阈值 |
|---|---|
| `bgcheck.py` | 文字区底图亮度 ≤ 0.10 |
| `acceptance.py` | 门控 false / 版面盒在安全区 / console 无 error |
| `seam.py` | 跨接缝亮度台阶 ≤ 0.02 |
| `check_audio_auto.py` | 无手势起播、循环开关、duck 生效 |
| `verify_v2.py` | 分辨率 / 帧率 / 时长 / 编码 |
| 音频 | AAC 解码峰值 ≤ 1.0、过载 0 采样 |

`docs/05-verify.md` 有全部踩坑与正解。

### 第 8 步 · 接进应用

两条路（`docs/04-integrate-dsh.md`）：

- **插件**（零风险，可卸载）：注册到 `shell.overlay` 槽位，iframe 挂载同一份 HTML。适合先看效果。
- **改 asar**（真正的第一帧）：把内嵌 HTML 作为覆盖层注入 `dist/index.html`，重打包。
  需要备份 + 日志 + 可回滚。

装机必须**脱离父进程**（agent 往往就跑在目标应用里，杀它等于自杀）→ 用计划任务拉起
`tools/apply-install.ps1`。

### 第 9 步 · 报告

说清：做了什么、怎么验证的（哪条命令、什么数字）、还有什么没做/做不到。
**做不到的事必须明说**，不能含糊成"已确认"。

---

## 最容易犯的四个错

1. **没访谈就开工** → 音效改四版、方向推倒重来。这是本项目历史上 90% 返工的原因。
2. **改了源文件不重建** → `boot.src.html → boot.html → dist_index.html → app.asar` 全链，
   只改源会交付旧版本（真实事故：修好了逻辑，产物是旧的，被误诊成 bug）。
3. **用"看起来可以"验收** → 尤其在没有视觉能力时，必须把判断转成可测的数字。
4. **`.ps1` 里写中文注释** → PowerShell 5.1 把无 BOM UTF-8 当 ANSI 读，乱码字节打断语法，
   整个脚本的函数都不存在。`.ps1` 一律只说英文。

## 目录速查

```
AGENTS.md            12 条规程（含事故与理由）
docs/00-intake.md    怎么问才不返工
docs/01-materials.md 素材获取与处理
docs/02-directions.md 三方向怎么出
docs/03-build.md     单文件 HTML / 内嵌 / 确定性
docs/04-integrate-dsh.md 插件 vs 改 asar
docs/05-verify.md    验收方法与阈值
docs/06-lessons.md   30+ 条真实故障
templates/           访谈表 / 导演稿 / 方向确认 / project.json
bin/                 doctor / new-project / preflight
tools/               25 个可运行脚本
example/shorekeeper/ 真实案例（只有文档与案例专用脚本，无版权素材）
```
