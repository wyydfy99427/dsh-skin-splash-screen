# tools/ — 脚本清单

所有脚本都**从自己所在的位置推导项目根**（`ROOT = dirname(dirname(__file__))`），
不写死任何机器路径。装机脚本连"应用装在哪"都是运行时问操作系统问出来的。

运行环境：
- Python 脚本用**装了 playwright 的解释器**跑（版面/截图/自测类都需要）。
- 只做数值计算的（`make_sfx` / `mix_audio` / `build_bgm_full`）有 numpy 即可。
- `node` 用于 asar 读写。`powershell -NoProfile -ExecutionPolicy Bypass -File` 用于装机。

---

## 1 环境探测

| 脚本 | 做什么 |
|---|---|
| `shot.py` | 用 playwright 打开指定 URL/t 冻结一帧并截图；同时返回所有 `.box` 的 `getBoundingClientRect`。**量之前必须 `__reset(0)` + `__freeze(t)`**，否则 rAF 会覆盖。 |
| `audit.py` | 帧亮度统计 + 每个文字框的 p10/p99 对比度（判断"字压在亮部上"）。 |
| `probe_autoplay.py` | 检查页面能否**无手势**起播音频；同时量 `#audiounlock` 提示是否可见。**注意：playwright 会吞掉 `--autoplay-policy=document-user-activation-required`，模拟不了"被浏览器拒绝"**——需要打补丁才能测那条分支。 |
| `asarinfo.js` | 打印 asar 头（`4 | pickle | jsonlen+4 | jsonlen`）、成员数、unpacked 数、目标成员条目。 |
| `asar.js` | `node asar.js <asar> x list "<substr>"` 列成员；`node asar.js <asar> <out> dump "<path>"` 抽文件（**必须给 out**）。 |

---

## 2 门控与验收

| 脚本 | 检查什么 | 通过线 |
|---|---|---|
| `acceptance.py` | 门控四条（未达时刻 `confirm()`/真实点击都必须 false）、11 个版面盒在安全区、console 无 error | 全 PASS |
| `bgcheck.py` | 隐藏文字层后逐盒量底图亮度 | ≤ 0.10 |
| `seam.py` | 16:9 舞台在 1280×820 / 2560×1400 等窗口下的跨接缝亮度台阶 | ≤ 0.02 |
| `check_audio_auto.py` | 无手势起播、时长、循环、duck 后 volume、提示条隐藏 | 全 PASS |

**共性坑**：`__state()` 返回的是**字符串**（`'play'`），不是对象。

---

## 3 成片

| 脚本 | 做什么 |
|---|---|
| `render_demo.py` | 逐帧截图 → ffmpeg 编码；有 `render/demo_audio.wav` 就自动混音轨（`-c:a aac -b:a 192k -shortest`），否则 `-an` |
| `verify_v2.py` | 校验成片分辨率/帧率/时长/编码，并抽若干帧量亮度 |

编码基线：`libx264 -preset slow -crf 17 -profile:v high -level 4.1 -pix_fmt yuv420p -movflags +faststart`。

---

## 4 音频

| 脚本 | 做什么 |
|---|---|
| `make_sfx.py` | 合成点击音效（分层：预示/撞击/体重/余振/辉光）。`SFX_SAT` 环境变量控制饱和量。 |
| `build_bgm_full.py` | 从源曲构建 BGM：dB 域首段增益骑乘（补近静默开场）、去首部静音、尾部淡出、母带留 headroom、导出 mp3。 |
| `mix_audio.py` | 音乐 + 音效 + ducking + 母带；**同时导出 `stem_bgm.wav` / `stem_sfx.wav`**（母带增益折进每个 stem），否则无法可信测量。 |
| `layerdiag.py` | 把 SFX 各层单独算 50 ms RMS 包络——定位"某一层不衰减"这类 bug 的唯一手段。 |
| `satsweep.py` | 扫 tanh 饱和度，输出 RMS / crest / 起落差，用来选"有冲击但不闷"的点。 |

关键测量事实：
- **抬峰值不等于更响**——母带归一化会把整条混音压下去，音乐跟着变轻。响度靠饱和 + ducking。
- **wav 峰值达标不代表 AAC 达标**，必须把 mp4 里的音轨解码回来重测（会过冲 0.3–0.6）。
- **不要用 `mix − bgm` 求残差**，两个文件各自归一化，会在没有音效的地方报出 −29 dB。

---

## 5 页面与装机

| 脚本 | 做什么 |
|---|---|
| `build_inline.py` | `boot.src.html` → `boot.html`，把所有 `url()`/`src=` 换成 `data:` URI；结束时报"还剩几个相对引用"（必须是 0）。 |
| `build_plugin.py` | `client.tpl.js` + `gzip(base64(boot.html))` → `client.js`（插件壳）。 |
| `build_boot_page.py` | 把同一份内嵌 HTML 作为覆盖层注入 dist 的 `index.html`，输出 `build/dist_index.html`。 |
| `repack_asar.py` | 只替换 `dist/index.html` 成员，重算 integrity 与 header 长度，回读逐成员校验。`--check` 先看基线 SHA 是否还是旧的。 |
| `install_asar.ps1` | 备份 → 复制 → 校验 → 失败回滚。`-Check` 只看状态；`-Wait` 等应用退出再装；`-Restore` 回滚。 |
| `_app.ps1` | 解析"哪个在跑的应用拥有 `resources\app.asar`"（沿进程祖先 → 全进程扫描），并推出应用名与启动 exe。 |
| `apply-install.ps1` | **脱离父进程用的安装包装器**：settle → 调 `install_asar.ps1 -Wait`（内部按句柄可写性等应用释放归档）→ 校验 SHA256 → relaunch / shutdown / 不重启。由计划任务拉起。 |
| `test_plugin.py` | stub `__ModuleLoader__` + `apply(ctx)`，在夹具页里挂插件，断言注册/门控/点击/postMessage/卸载/会话标记。 |
| `test_boot_page.py` | 起本地 http（`file://` 下 `sessionStorage` 会抛 SecurityError），模拟外壳注入 `__DSH_BOOT_READY__`，断言覆盖层覆盖/点击/移除/不重播。 |

---

## 装机流程（一条链）

```powershell
# 1) 构建（Python 侧）
python tools\build_inline.py
python tools\build_boot_page.py
python tools\repack_asar.py --check      # 基线 SHA 变了就先更新 EXPECTED_SHA256
python tools\repack_asar.py

# 2) 自测
python tools\test_boot_page.py

# 3) 装机（必须脱离父进程：用计划任务）
schtasks /create /tn BootInstall /tr "powershell -NoProfile -ExecutionPolicy Bypass -File <项目>\tools\apply-install.ps1 -Mode relaunch" /sc once /st 00:00 /f
schtasks /run /tn BootInstall
```

装机失败时：日志在 `build\install-log.txt`；回滚 `install_asar.ps1 -Restore`。
