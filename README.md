# dsh-skin-splash-screen

给 DeepSeek Harness 更改启动页面，是一套完整流程：直接用 DeepSeek Harness 进行安装，由 AI 引导你设计自己想要的启动页面。个人走过的坑我都记录了下来，并用大肥鱼整理成这个仓库，希望大家能一起来改进。

**English**

Changing the DeepSeek Harness startup page is a complete workflow: install it directly through DeepSeek Harness, and let the AI walk you through designing the startup page you want. I wrote down every pitfall I ran into along the way and put this repository together with 大肥鱼 — hope everyone can help improve it.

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

## 请勿商用

演示里的角色和配乐不是我的，请勿商用，也别把带它们的成片拿去卖或者做收费内容。

代码本身是 MIT，随便改随便传。但如果要商用，请先把所有第三方素材换成你自己的。

## 说明

非官方项目，和 DeepSeek 官方没有关系。

这个仓库只管启动那几秒，进到工作区就不管了。
