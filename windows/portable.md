# CS2 Timing Calculator 1.0.2 · 折纸版

完整解压到可写目录，双击 **CS2 Timing Calculator.exe**。连接地图起点和终点，设置武器、姿态、朝向和初速度，就能比较到点、首次可见、射击就绪与首枪时间。计算器内核为 1.0.0。

这是独立的界面版本。请解压到新目录，保留原版。点顶栏两只团子可以试算短片里的跑动和静步路线。若要复用旧目录的地图，可在首次运行前将原来的 `maps` 文件夹复制到新目录。程序会重新校验版本和文件完整性。

## 首次运行

启动器会优先使用本机已有的 Awpy 2000955 地图缓存。无匹配缓存时，从 GitHub 下载约 55 MB，按 SHA-256 校验并提取七张地图。下载时间取决于网络。完成后可以离线使用，无需安装 Python、Steam 或启动 CS2。运行时请保留同目录的文件。

**无法联网时**，在可联网的电脑打开 [Awpy Data 2000955](https://github.com/pnxenopoulos/awpy-data/releases/tag/2000955)，下载原始的 `callouts.json`、`navs.zip`、`geometry.zip`，不要解压。把这三个文件放进计算器目录内新建的 `input` 文件夹。在计算器目录打开 PowerShell 并运行

```powershell
.\prepare-maps.cmd --from-dir ".\input"
.\prepare-maps.cmd --check
```

校验成功时退出码为 0。若提示已有文件不完整或校验失败，请先把 `maps\2000955` 移到其他位置留作备份，然后重新准备。

## 试一条路线

选择 Mirage，起点 Stairs，目标 BombsiteB，保持默认 AK-47、站立静止、朝向 0°、反向急停。设截止时间 17.6 秒。固定输入三次专服首枪的中位数为 17.516 秒。更换起点和操作时机后，48 组独立测试中只有 30 组每次都赶得上。

要查看 1.0.2 新增的 **可能误差**，选择 Mirage 的 Apartments → Jungle，持 AK-47 站立移动，展开模拟路线下的「可能误差」。不同测距点共用同一落点，不能累加。参考区间不改变计时、选路和截止判断。

也可以直接在终端运行

```powershell
.\cs2calc.cmd --map de_mirage --start Stairs --end BombsiteB --deadline 17.6
.\cs2demo.cmd -i
```

- 《界面使用说明.md》介绍选点、楼层、路线预览和导出。
- 《命令行参考.md》列出更多参数和 JSON 字段。
- 《Demo 使用说明.md》介绍如何从本地录像的 Tick 或回合时刻开始算。录像只在本机读取。

首次可见、射击就绪、模拟开枪机会、历史专服扣弹和 Demo 中实际开火各有不同含义。首枪不保证命中，模型没有预测对手的后续移动。

本版项目自有内容采用源码可见许可 [MIT + NO CLAUDE（MITNC-1.0）](https://github.com/lunarine-labs/cs2-timing-calculator/blob/v1.0.2/LICENSE)，标识为 `LicenseRef-MITNC-1.0`。第 2 条列明 Anthropic 及其他被排除方。v1.0.1 已有的 MIT 授权和第三方原有许可保留。

[项目主页](https://github.com/lunarine-labs/cs2-timing-calculator) · [版本下载](https://github.com/lunarine-labs/cs2-timing-calculator/releases) · [再跳实验](https://github.com/lunarine-labs/cs2-timing-calculator/blob/v1.0.2/docs/rejump.md) · [第三方说明](https://github.com/lunarine-labs/cs2-timing-calculator/blob/v1.0.2/THIRD_PARTY.md)
