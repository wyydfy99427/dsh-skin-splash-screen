# 03 · 建造

目标产物：**一个不依赖任何外部文件的单文件 HTML**，由 `render(t)` 驱动，`t` 是秒。

---

## 1. 页面骨架（1920×1080 设计网格）

```html
<div id="bleed"></div>              <!-- 16:9 之外的留白：模糊放大的底图 -->
<div id="fit"><div id="stage">      <!-- 舞台，按 min() 缩放到窗口 -->
  <img id="Ap" class="plate">       <!-- 底图（4K webp） -->
  <canvas id="dust">                <!-- 星尘 -->
  <img id="Ae" class="edge">        <!-- 清晰线稿 -->
  <img id="Ag" class="edge">        <!-- 线稿的模糊辉光 -->
  <canvas id="bfly">                <!-- 蝴蝶 -->
  <div class="vig"></div>           <!-- 暗角 -->
  <div id="scrim"></div>            <!-- 底部压暗（给脚注让亮度） -->
  … 文字层 …
  <div id="shock"></div><div id="flash"></div><div id="iris"></div><div id="black"></div>
  <div class="grain"></div>
</div></div>
```

**缩放规则（实测有效）**：

```js
const s = Math.min(innerWidth / 1920, innerHeight / 1080);
stage.style.transform = `scale(${s})`;      // 内容永不裁切
```

**但 `min()` 会在非 16:9 窗口留下黑边**（1280×820 → 上下各 50 px）。修法不是裁切内容，而是把留白变成画面：

```css
#bleed{position:fixed;inset:-9%;background-size:cover;background-position:center;
       filter:blur(34px) brightness(.34) saturate(.95);opacity:.92;z-index:0}
```

`#bleed` 的背景图**直接复用 `#Ap` 的 src**（`bleed.style.backgroundImage = "url('"+Ap.src+"')"`），不额外占字节。

同时**去掉舞台自带的 1 px 描边**——它会在留白边界画出一个"视频矩形"，正是"黑边感"的来源。内圈暗角保留：

```css
.frame{position:absolute;inset:0;box-shadow:inset 0 0 150px 44px rgba(0,0,0,.6)}
```

验收：跨接缝亮度台阶 ≤ 0.002（见 `docs/05-verify.md`）。

---

## 2. `render(t)` 契约

**一个函数、一个时间轴、零隐式状态。**

```js
window.__render(t)   // 把画面推到第 t 秒（纯函数：同一个 t 永远同一帧）
window.__state()     // 'play' | 'exit' | 'done'
window.__confirm()   // 用户确认；返回 false 表示门没开
window.__reset(t)    // 复位到 t 并停表
window.__freeze(t)   // 停表并定格（截图/验收用）
```

**坑**：验收时先 `__reset(0); __freeze(t)`，再量版面。只调 `__render(t)` 会被 `requestAnimationFrame` 的下一帧覆盖回去，量到的是 t≈0。

**坑**：`?t=` 冻结模式必须**仍然走状态机**（门控、退出都用渲染时间 `curT`，不是挂钟），否则门在冻结模式下形同虚设。

---

## 3. 两个核心动效（可直接复用）

### 逐步描线：用径向遮罩"画出来"

```js
const HX = 66, HY = 24;                       // 起点（发梢），单位 %
const rw = smooth(0.60, 5.00, t) * 1700;      // 半径随时间扩张
edge.style.maskImage =
  `radial-gradient(ellipse ${rw}px ${rw}px at ${HX}% ${HY}%, #000 55%, transparent 100%)`;
```

两份线稿叠加：清晰的 `#Ae` + `filter: blur(7px) brightness(2.6)` 的 `#Ag` 做"引导辉光"。

### 从眼睛扩散上色

```js
const FX = 64.5, FY = 56;                     // 眼睛位置
const pr = smooth(6.00, 10.80, t) * 1750;
plate.style.maskImage =
  `radial-gradient(ellipse ${pr}px ${pr}px at ${FX}% ${FY}%, #000 100%, transparent 100%)`;
plate.style.transform = `scale(${1.045 - 0.045 * smooth(6, 10.8, t)})`;
```

底图从 1.045 缓慢收到 1.0，配合染色，产生"镜头推近+显影"的错觉。

---

## 4. 素材管线（Python + opencv + PIL）

**调色**：把任意源图压成三调渐变（shadow / mid / high），保留少量原色度：

```python
# 实测：A 方向
shadow=(0.008,0.022,0.048) mid=(0.060,0.150,0.220) hi=(0.800,0.950,1.000)
keep_chroma=0.40  pivot=0.40  contrast=1.05  vignette=0.48  grain=0.014
```

输出后**必须复测**：全图平均亮度、左 32% 条带平均亮度（本案 0.024 → 放字安全）。

**线稿**：`bilateralFilter(5,28,28)` → `Canny(48,120)` → `GaussianBlur(0.55)` → 提亮 1.45 → 染成主题色 (0.45,0.93,1.00)。

两条真实教训：

1. **不要用 morphological OPEN 去噪**——它会把细线整条吃掉（覆盖率从 2.5% 掉到 0.06%）。
2. **不要用 DoG 阈值法**——p90 阈值会把线糊成实心团。边缘检测更适合线稿。

**4K**：把签字版 1080p 调色板做 2× Lanczos 放大（保住色/暗角/对比），再从原始 2560 源图注入**亮度高通细节**（σ=1.55，amount≈0.62，只在中间调生效），导出 webp。

---

## 5. 音频

### 背景乐

| 步骤 | 参数（实测） |
|---|---|
| 取用 | 整首不裁切；若源曲开头静默过长，只裁"多余的静音"，不改变内部关系 |
| 前段补偿 | **dB 域**`intro_db = 18 * clip(1 - t/9.5, 0, 1)**1.1`；线性 `1+0.55*(1-t/8)` 的 +3 dB 完全听不出（前段本就 −78 dBFS） |
| 母带 | 峰值 **−8 dBFS**（给 AAC 留 headroom） |
| 淡出 | 最后 1.5 s，`linspace(1,0)**1.4` |
| 循环 | 源曲首尾都在静默（≤ −75 dBFS）→ 直接 `loop=true` 无缝 |

### 音效（"开闸"那一下）

四层结构：**预示（90 ms 上行）→ 撞击（3 ms 宽频 + 78/116 Hz 胸腔 + 46 Hz 短地板）→ 体重（峰值就在撞击点）→ 余振（88/132/176 Hz）**，0.62 s 处再放一层很轻的辉光。

三条实测教训：

1. **包络指数写反 = 永不衰减**。`exp(np.minimum(tt,0)/decay)` 对所有 `tt>0` 恒为 1 → 整支音效变成一条 −2 dB 平墙，听起来"没冲击"。正确写法是 `exp(-np.maximum(tt,0)/decay)`。诊断法：把每层单独算 50 ms RMS 包络，看哪层是平的。
2. **惊吓 ≠ 震撼**。惊吓 = 无预示的瞬态 + 次低频长轰鸣 + 长混响；震撼 = 有预示的快速起音 + 70–140 Hz + 高 RMS。要后者，就得加预示、减混响湿度（0.42→0.20）。
3. **响度不能靠抬峰值**。把音效峰值从 −6 抬到 −3.5 dBFS 后，母带归一化反而把整条混音压低 3.9 dB，音乐跟着变轻。正确做法是**饱和**（tanh drive 2.6，同峰值多得 4.1 dB RMS）+ **让音乐在音效下 duck 5.5 dB**。

### 编码

**AAC 一定会在峰值上过冲**。实测（母带 → AAC 解码峰值 / 过载采样数）：
`−1.2 → 1.392/71`、`−2.0 → 1.109/16`、`−3.0 → 1.242/4`、`−3.8 → 1.002/1`、`−4.0 → 0.897/0`。
调码率、加低通都救不了（192k→320k 仍过冲），**只能留 headroom**。本项目母带定 **−4.2 dBFS**。

### 无手势自动出声

浏览器（含部分 Electron 宿主）会把带声音的 `play()` 拒掉。可靠做法：

```js
el.muted = true;  await el.play();   // 静音播放永不被拦
el.muted = false;                    // 已在播放的元素解除静音不再过闸
```

若仍被暂停，才显示"点击任意处开启声音"，并在第一次手势时以非静音重试。

---

## 6. 重建链（每次改源必须整条跑）

```bash
python tools/build_inline.py      # boot.src.html + 本地资产 → boot.html（单文件，全 base64/gzip）
python tools/build_boot_page.py   # boot.html → build/dist_index.html（注入首页）
python tools/repack_asar.py       # dist_index.html → build/app.asar（只改一个成员）
```

任何一步跳过，交付的就是旧版本（真实事故：修好了"播完不消失"，但产物是旧的，被误诊为逻辑 bug）。

`build_inline.py` 一个必须注意的点：判断"这是不是要内嵌的资源路径"时，必须排除 `data:` / `http` / `#`，以及**含 `()+\t\n` 的表达式**——否则 `src='...'+canvas.toDataURL()` 会被误认成文件路径，报 MISSING。
