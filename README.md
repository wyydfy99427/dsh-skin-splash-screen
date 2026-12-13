# dsh-skin-splash-screen

给 DeepSeek Harness 换启动页面。不是给你一个皮肤，是给你一套流程：由 AI 引导你问清楚想要什么，找素材、出三个方向、选定、做出来、验收、装进 DSH。

中间踩的坑我全记下来了，跟大肥鱼一起整理成这个仓库，希望大家能一起来改进。

**English**

Change the DeepSeek Harness startup page. Not a skin — a workflow: the AI interviews you about what you actually want, helps you source material, builds three directions, then produces, verifies and installs the one you picked. Every pitfall I hit is written down here; this repo was put together with 大肥鱼, and improvements are welcome.

![演示](docs/media/demo.gif)

上面这三秒是从真实交付的 4K 动画里截的。画面和配乐是《鸣潮》的，版权归 Kuro Games，这里只放一小段说明效果，仓库里不带素材。

## 怎么用

```bash
pip install -r requirements.txt
python -m playwright install chromium
python bin/doctor.py
```

`doctor.py` 会挨个检查缺什么、该怎么装，全绿了就能往下走。

想自己从头做一份，跑 `python bin/new-project.py ./my-splash`，它会建好目录、铺好访谈表，然后告诉你下一步该干什么。细节都在 [docs/](docs/) 里——访谈问什么、素材怎么处理、三个方向怎么摆、验收要跑哪些数字、怎么接进 DSH。

## 装完之后，DSH 一更新就没了

这个得先说清楚，因为它坑了我两次。

把启动画面装进 DSH 的办法是改 `app.asar` 里的 `dist/index.html`。问题是 **DSH 每次更新都会把整个 `app.asar` 换回原版**，不是打补丁，是整包替换。所以我们注入的那一页就跟着没了，启动时又变回原生的「HARNESS + Loading plugins…」。

第一次遇到的时候我手动把它装回去了：重新锚定哈希、重新抽原版首页、重建、重打包、再退出 DSH 装机。五步，每一步做错了都是静默失败——要么重打包拒绝执行，要么页面上多出一个换行导致每次都长一字节，要么装的时候没真正替换还显示"成功"。

所以现在有了一条命令：

```bash
python tools/refresh.py --build --verify --install
```

它会自己发现归档变了、重新锚定、从 live 归档里推导出真正的原版首页、重建、重打包，然后验一遍遮挡效果再装。中间任何一步不对就停下来，不会给你一个半成品。

不想直接装也没关系，它默认什么都不改：

```bash
python tools/refresh.py                 # 只报告当前状态，一个字都不写
python tools/refresh.py --build         # 构建到 build/app.asar，先不装
python tools/refresh.py --build --verify # 再跑一遍遮挡自测
python tools/refresh.py --restore       # 装回备份的原版
```

装那一步要关掉 DSH，而脚本通常就跑在 DSH 里面，自己关自己会在"拷完了还没校验"的半路断掉——正好是留下半个安装的那个窗口。所以 `--install` 不自己干，而是丢给一个计划任务：等 15 秒（够你把正在说的话说完），关掉应用，替换，校验 SHA256，再拉起来。等"应用关掉了"的判据不是进程数为零——有个子进程用 `taskkill` 杀不掉——而是**能不能独占打开那个归档文件**。

不喜欢它自作主张就先别加 `--install`，`--build` 之后手动跑 `tools/install_asar.ps1 -Wait` 一样的。

`--verify` 那步值得单独说：DSH 更新之后，两个插件的小人和 Windows 的「应用/编辑」按钮会跑到启动画面上面来。原因是那层的 `z-index` 是 1100，而插件走的 `shell.overlay` 整个被困在应用根节点那个 1000 的层叠上下文里，怎么调都压不上去。只有 asar 里注入的这层（`z-index:2147483647`，紧跟 `<body>`，先于应用包执行）能盖住。`--verify` 用 `elementFromPoint` 实测这件事，不是看 CSS 猜的。

## 踩过的坑

挑几条最不像人能想到的：

- **重打包后的 asar 起不来，Electron 报 `Extra data`** —— asar 头部的 JSON 补位我用了 `\0`，`JSON.parse` 不接受尾随 NUL。得补空格。
- **"验证通过"但实际什么都没换** —— `--out` 指到了输入归档本身，`verify()` 读的是自己刚写的文件。输入输出同路径时必须直接拒绝，假通过比报错危险得多。
- **重建页每次长 1 字节** —— 用正则剥注入层，留下一个换行。得按拼接的逆运算精确剥。
- **遮挡测试说应用没启动** —— 复用了上次抽出来的 dist，而更新把 bundle 指纹全改了，app 包 404。测试得按当前 index 的引用重新抽资源。
- **安装脚本挂死** —— 等进程退出等不来。判据应该是"归档还能不能独占打开"，不是"进程名数到零"。

全部在 [docs/06-lessons.md](docs/06-lessons.md)，按需求/视觉/素材/音频/工程/更新后分了类。这一页是这个仓库里最有用的东西。

## 请勿商用

演示里的角色和配乐不是我的，请勿商用，也别把带它们的成片拿去卖或者做收费内容。

代码本身是 MIT，随便改随便传。但如果要商用，请先把所有第三方素材换成你自己的。

## 说明

非官方项目，和 DeepSeek 官方没有关系。

这个仓库只管启动那几秒，进到工作区就不管了。
