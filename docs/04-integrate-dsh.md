# 04 · 接进 DeepSeek Harness

两条路。**先 A 后 B**：A 用来确认效果，B 用来交付成品。

---

## A. 插件路径（可预览、可卸载、零风险）

### 结论先行

用官方 `shell.overlay` 槽位把整屏动画叠上去，内部放一个 `iframe srcdoc` 装单文件 HTML。安装走 `plugin_manager`，卸载即恢复。

**局限要说清**：它叠在**已经启动好的**应用上，不是真正第一帧。加载动画时应用已在后面跑起来了。

### 包结构

```
dsh-<name>-boot/
  package.json          exports: ".", "./client", "./locale/*.json", "./icon"
                        dsh.bundle.patch = "./cordis.patch.yml"
                        dsh.client = { platform:"web", immediately:true,
                                       inject:["@deepseek-ai/dsh-client-ui-slots"] }
  cordis.patch.yml      - insert: [ { id: <name>-boot, name: 'dsh-<name>-boot' } ]
  index.js              export function apply() {}
  client.js             由 src/client.tpl.js 生成（内嵌 gzip+base64 的 HTML）
  locale/en.json        { "meta": { "title": "...", "description": "..." } }
  locale/zh.json        同上
  icon.svg              自绘，≤256 KiB
```

### client.js 的关键三件事

```js
// 1) 解码：gzip + base64 比直接 base64 略小，且是纯 ASCII
const bytes = Uint8Array.from(atob(B64), c => c.charCodeAt(0));
const html = await new Response(
  new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).text();

// 2) 放进 iframe：避免污染宿主 DOM，也让 srcdoc 拥有独立文档
const frame = document.createElement('iframe');
frame.setAttribute('allow', 'autoplay');   // 媒体自动播放需要显式委派
frame.srcdoc = html;

// 3) 用 postMessage 收"播完了"（父文档看不到子文档的 CustomEvent）
window.addEventListener('message', e => {
  if (e.data && e.data.type === 'dsh-boot-complete') unmount();
});
```

子文档在 `confirmEnter()` 与 `k>=1` 时分别 `window.parent.postMessage({type:'dsh-boot-confirmed'|'dsh-boot-complete'}, '*')`。

### 注册

```js
ctx.slots.inject('shell.overlay', () => ctx.slots.register({
  name: 'shell.overlay', id: '<name>-boot', order: 1000
}, Splash));
```

`shell.overlay` 是**整层点击穿透**的，需要在组件根节点自己 opt-in 指针事件。

### 安装与验证

```bash
python tools/build_plugin.py                      # tpl + gzip(boot.html) → client.js
# 然后让 agent 调 plugin_manager(install_bundle) 指向包目录
```

自测脚本 `tools/test_plugin.py` 的做法值得抄：本地起 http 服务（**`file://` 下 `sessionStorage` 会抛 SecurityError**），stub 掉 `window.__ModuleLoader__`，手写 `factory(require)` 与 `apply(ctx)`，用 ReactDOM 把组件挂到夹具节点上，然后断言：注册参数、iframe 内 `__state()`、门控、点击、`postMessage`、卸载、sessionStorage 标记。

---

## B. 真启动画面（改 asar）

### 先确认三件事（否则不要动）

1. **Electron fuses**：`EnableEmbeddedAsarIntegrityValidation` 是否为 `disabled`。若是 enabled，重打包会触发完整性校验，这条路走不通。
   → `mcp__rea__inspect_electron_fuses` 可读。
2. **首页从哪来**：桌面外壳 `protocol.handle('dsh-app')` 里，`hostname === 'app'` 时从 `resources.dsh/node_modules/@deepseek-ai/dsh-web-frontend/dist` 读文件；`resources.dsh` 打包态 = `join(app.getAppPath(), 'dsh')`，而 `app.getAppPath()` 就是 asar 内部根 → **要改的是 asar 里的 `dist/index.html`**。
3. **有没有 CSP**：主窗口无 CSP 注入时，注入的内联 `<script>` 才能跑。（`main.js` 里搜 `default-src` / `onHeadersReceived`，为 0 即无。）

### 注入方式

外壳（`serveWebDocument`）对 index 只做一处替换：
`replace('<head>', '<head><script>globalThis.__DSH_BOOT_READY__ = Promise.withResolvers()</script>')`

这就是天然的挂起点。把覆盖层紧跟 `<body>` 注入：

```html
<body>
<style>#cover{position:fixed;inset:0;background:#000;z-index:2147483647}</style>
<div id="cover"></div>
<script>/* 经典内联脚本：先于 type="module" 的应用包执行 */</script>
…原 index 内容…
```

内联脚本做四件事：判 `sessionStorage` 是否已播 → 解 gzip+base64 → 建 iframe `srcdoc` → 收到 `dsh-boot-complete` 后淡出并 `remove()`。

**必须是 classic inline script 且位于 `<body>` 顶部**，否则应用会先画出来一帧。

### 重打包 asar

格式（实测）：

```
u32(4) | u32(pickle_size) | u32(json_len+4) | u32(json_len)
dataStart = 8 + pickle_size
```

- `json` 是 `{"files": {…}}` 树，成员条目 `{size, offset:"<十进制字符串>", integrity?}`；
- `integrity = {algorithm:"SHA256", hash, blockSize:4194304, blocks:[…]}` —— 改了哪个文件就重算哪个；
- `unpacked: true` 的成员不占包体，重排时跳过；
- 只在**原 offset 顺序**上重排，替换目标成员，其余逐字节复制；
- 写完**回读逐成员比对**，断言"只有目标成员变了"。

### 安装（Windows）

```powershell
# 1) 关闭应用（句柄释放才能覆盖）
Get-Process -Name "<App>" | ForEach-Object { $_.Kill() }
# 2) 复制到同目录临时文件，再 Move-Item -Force 覆盖（原子性更好）
Copy-Item build\app.asar "$dir\app.asar.tmp" -Force
Move-Item "$dir\app.asar.tmp" "$dir\app.asar" -Force
# 3) 校验 SHA256，失败则回滚并重启
```

**三个真实坑**：

1. **不要用 `Get-Process` 轮询等进程退出**——会挂住（`waiting for 1 process(es) ...` 然后被 Ctrl+C 掐断，安装半途而废）。正确做法是**重试复制**，用"能不能写进去"判断句柄。
2. **PowerShell 5.1 + StrictMode 下，单值结果的 `.Count` 会抛异常**（"Property 'Count' cannot be found"）。用 `@(…)` 包一层再取 `.Count`。
3. **必须脱离父进程运行**。安装要杀掉应用，而 agent 往往就跑在这个应用里——杀掉等于杀掉自己。用计划任务（`schtasks /create` + `/run`）拉起，脚本才活得下去。

### 回滚

替换前把原 asar 复制到 `build/asar-backup/app.asar.<时间戳>`。回滚 = 关应用 → 把备份复制回去 → 重启。
若忘了备份，可用原始 `dist/index.html`（安装前 dump 一份）重新打包回去。

---

## 边界与代价

| 项 | 说明 |
|---|---|
| 应用更新 | 更新会覆盖 asar，动画消失 → **一条命令恢复**：`python tools/refresh.py --build --verify --install`（见下节） |
| 签名/完整性 | fuses disabled 时无影响；enabled 时必须放弃这条路 |
| 首次安装 | 需要退出应用，用户会短暂失去窗口 |
| 卸载 | 恢复备份的 asar 即可（`python tools/refresh.py --restore`） |

---

## C. 更新之后：`tools/refresh.py`

**DSH 每次更新都会把 `app.asar` 整包换回原版**，我们注入的 `dist/index.html` 随之消失。判断方法：启动动画不见了、或者看到原生的「HARNESS + Loading plugins…」卡片。

```bash
python tools/refresh.py                            # 只报告，什么都不改
python tools/refresh.py --build                    # 重新锚定 + 重建 + 重打包
python tools/refresh.py --build --verify           # 再加一道遮挡自测
python tools/refresh.py --build --verify --install # 一键装回去（会关掉 DSH）
python tools/refresh.py --restore                  # 装回备份的原版
```

退出码：`0` 正常 / `1` 出错 / `2` 构建期间归档又被更新了（重跑一次）。

它做四件事，每一步都是手工做时最容易静默出错的地方：

1. **发现归档变了** —— 比对 `EXPECTED_SHA256`；变了就重新锚定，并在 `tools/repack_asar.py` 的注释历史表里留一行。
2. **从 live 归档里重新推导原始 index.html** —— 不再依赖 `ref/` 里那份会过期的手工副本。注入层的剥离是 `build_boot_page.py` 拼接的逆运算（`<body>` 之后到第一个 `</script>`，并吃掉紧跟的一个换行），不是正则猜。
3. **重建 + 重打包** —— 调 `build_boot_page.py` 与 `repack_asar.py`，后者逐成员回读比对，断言"只有 `dist/index.html` 变了"。
4. **可选：遮挡自测** —— `--verify` 跑 `tools/test_occlusion.py`，用 `elementFromPoint` 证明「应用/编辑」菜单与插件小人在启动期间确实被盖住、确认后才出现。**它失败就不装**。

> 一个反直觉的细节：如果 live 归档**已经**带着覆盖层（比如你刚装完又跑一次 `--build`），脚本**不会**重新锚定。否则仓库基线会被记成我们自己产出的补丁包，下一次真正的更新看起来就像"对不上一个从来没 pristine 过的基线"。这种情况下重建结果是**逐字节相同**的，`repack` 会打印 `VERIFIED rebuild is byte-identical to the input (already patched)`——这是成功，不是失败。
