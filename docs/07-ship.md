# 07 · 发布与复用

三个问题：**别人怎么用**、**你下次怎么调**、**能不能发 GitHub**。

---

## 一、你下次怎么调用（本机）

三种方式，从最省事到最正式。

### ① 一句话交给 agent（推荐）

> 「用 `dsh-skin-splash-screen` 给我做一张 DSH 启动皮肤，先问我需求」

agent 会读 `SKILL.md` 或 `START-HERE.md`，然后按第 1 步开始访谈。
**前提是项目在这个会话能看到的位置**（比如 `C:\Users\coco\Dsh\test\dsh-skin-splash-screen`）。

### ② 装成正式 skill（每个会话自动生效）

把整个目录复制（或软链接）到 skills 目录：

```powershell
Copy-Item -Recurse C:\Users\coco\Dsh\test\dsh-skin-splash-screen C:\Users\coco\.dsh\skills\dsh-skin-splash-screen
```

之后你说「做个启动动画」，agent 会自动加载这套规程——不需要你提名字。
更新时重新复制一次即可。

### ③ 纯命令行（不经过 agent）

```bash
cd C:\Users\coco\Dsh\test\dsh-skin-splash-screen
python bin\doctor.py                      # 环境体检
python bin\new-project.py ..\my-boot --name "某某 × 某应用"
python bin\preflight.py ..\my-boot       # 看下一个门是什么
```

---

## 二、别人怎么用

### 方式 A · 拿到仓库（最常用）

```bash
git clone <你的仓库地址> dsh-skin-splash-screen
cd dsh-skin-splash-screen
python -m pip install -r requirements.txt
python -m playwright install chromium
python bin/doctor.py          # 缺什么它会说
python bin/new-project.py ./my-boot --name "我的启动动画"
```

对方需要自备：Python 3.13+、Node 20+、ffmpeg。`doctor.py` 逐项告诉他们缺哪个、怎么装。

### 方式 B · 只借方法，不跑脚本

`docs/` 六篇是可以独立阅读的：怎么访谈、怎么找素材、怎么出三方向、怎么搭单文件动画、
怎么验收、30 条踩坑。许多人真正需要的是这部分。

### 方式 C · 当 skill 用（给同样用 DSH 的人）

把目录放进 `~/.dsh/skills/dsh-skin-splash-screen/`，之后 agent 遇到"启动动画"就会自动加载。

---

## 三、能不能发 GitHub

**能。** 代码和文档是你的，MIT 授权即可。但有三条硬线（细节见 [`NOTICE.md`](../NOTICE.md)）：

1. **不发素材**：`assets/`、`render/`、`build/` 全部不进库（`.gitignore` 已挡）。
2. **不发应用本体**：不要提交 `build/app.asar` 或任何改过的二进制。
3. **不放成片 mp4 当演示**：要展示就放 1–2 张截图或 3 秒 GIF，并注明素材版权归原方。

案例目录只保留 README + 案例专用脚本，不含任何图/音/视频——这已经处理好了。

### 命名与品牌

- 仓库名固定 `dsh-skin-splash-screen`：**描述性命名**（说明用途），不是商标挪用。
- **不要**叫 `DeepSeek-Boot`、**不要**拿 DeepSeek 或 Kuro Games 的 logo 当项目图标。
- README 里写"给 DeepSeek Harness 桌面版换启动画面"是正当的指名说明，
  但必须同时声明**与 DeepSeek 官方无关**（README 顶部已有，别删）。

### 发布步骤

```bash
cd C:\Users\coco\Dsh\test\dsh-skin-splash-screen
git init
git add .
git status                # ← 务必看一眼：不该有 assets/、render/、build/、*.mp4
git commit -m "feat: boot-screen pipeline (interview → 3 directions → render → integrate → verify)"
git branch -M main
git remote add origin https://github.com/<你>/<仓库名>.git
git push -u origin main
```

`git status` 那一步是安检：**看到 `assets/` 或 `.mp4` 就停下来**，那说明 `.gitignore` 没生效或你绕过了它。

### 仓库里建议有的

| 文件 | 状态 |
|---|---|
| `README.md` | 有（入口、七道门、两条接入路径） |
| `LICENSE` | 有（MIT；把版权行改成你的名字或 handle） |
| `NOTICE.md` | 有（素材/商标/字体边界） |
| `.gitignore` | 有 |
| `requirements.txt` | 有 |
| `SKILL.md` | 有（给 agent 读的入口） |
| `docs/` | 7 篇 |
| `templates/` | 4 份 |
| `bin/` `tools/` | 门 + 25 个脚本 |
| `example/` | 案例文档（无素材） |

---

## 四、发布之后

- **别人提 issue 说"跑不起来"**：先让他贴 `python bin/doctor.py` 的输出。90% 是缺 playwright/chromium 或 ffmpeg。
- **加新案例**：在 `example/` 下放 README + 案例专用脚本，**不要放素材**。
- **改规程**：改 `AGENTS.md` 时一定保留"为什么"那一段——去掉理由，规则下周就会被绕过。
- **升级工具**：`tools/` 里任何脚本都只认 `_env.py` 的解析，不要重新引入绝对路径。

---

## 五、一句话总结

**发技术，不发素材；发方法，不发成片。**
别人 clone 下来跑 `doctor` → `new-project` 就能开始，剩下的靠访谈和三方向门兜住质量。
