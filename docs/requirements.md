# 依赖与版本

这套工具跨四种运行时，全部是**可选中有必需**：不装机就不用 `app.asar` 那一组。

## Python（必需）

```bash
python -m pip install -r requirements.txt
```

`requirements.txt`：

```
numpy>=1.24          # 所有音频合成与数值分析
pillow>=10.0         # 图像测量、内嵌、验收
playwright>=1.40     # 版面测量、截图、自测、视频渲染
fonttools>=4.40      # 字体子集化（只用中文时必需，体积从 17 MB 降到 ~45 KB）
```

装完必须再跑一次：

```bash
python -m playwright install chromium
```

## 外部可执行文件（必需）

| 工具 | 用途 | 缺失时的修法 |
|---|---|---|
| `ffmpeg` / `ffprobe` | 解码、混音、编码、抽帧 | `winget install Gyan.FFmpeg`，或设 `FFMPEG=<全路径>` |
| `node` | asar 读写（`tools/asar.js`） | 装 Node.js LTS |
| `powershell` | 装机脚本 | Windows 自带 |

`python bin/doctor.py` 会把上面全部探测一遍，并打印缺哪项、怎么修。

## 环境变量（可选，覆盖自动探测）

| 变量 | 作用 |
|---|---|
| `FFMPEG` / `FFPROBE` | 覆盖 ffmpeg 路径 |
| `CHROME` | 覆盖 Chromium 路径 |
| `DSH_APP_ASAR` | 覆盖 `app.asar` 路径（默认沿进程祖先自动解析） |
| `BGM_SRC` | 源音乐文件（`build_bgm_full.py` 必填） |

## 版本基线（本项目验证过的组合）

```
Python 3.13 / 3.14 · numpy 2.x · pillow 13.x
playwright 1.60 · Chromium 1223
ffmpeg 6.x（Harness 捆绑版亦可）
Node 20+
```

不保证更低版本可用；不确定就先跑 `doctor.py`。
