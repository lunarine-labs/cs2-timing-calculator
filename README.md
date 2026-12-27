![CS2 Timing Calculator · Routes, sightlines, timing](docs/cover.jpg)

**从地图上的两个点，或一帧 CS2 Demo 开始，算出多久能到、多久能看到目标、多久能开出第一枪。**

[**下载 Windows x64 · v1.0.1**](https://github.com/lunarine-labs/cs2-timing-calculator/releases/download/v1.0.1/CS2-Timing-Calculator-1.0.1-win64.zip) · [版本说明与校验值](https://github.com/lunarine-labs/cs2-timing-calculator/releases/tag/v1.0.1) · [地图操作](calculator_ui/usage.md) · [Demo 用法](calculator_demo/usage.md) · [命令行与 JSON](docs/commands.md)

CS2 Timing Calculator compares movement routes, first sightlines and shot timing on seven maps. Start from two map positions or a tick in a local demo. The Windows app runs offline after map setup. [English quick start](docs/english.md)

## 从 Mirage 的 Stairs 起步，17.6 秒内来得及朝 B 点开枪吗？

在 Mirage 选择 **Stairs → BombsiteB**。用 AK-47，站立静止起步，朝向 0°，反向急停。把截止时间设为 17.6 秒，目标是在 B 点指定位置的静止玩家。

![实际界面。左侧设置玩家状态，中间显示路线与首枪枪线，右侧比较固定起点和扰动条件下的结果](docs/mirage.png)

这条经中路的替代路线在固定起点 **3 次都开出了枪**。首枪中位数为 **17.516 秒**，还剩约 **84 毫秒**。把起点和操作时机稍作变化，48 组独立扰动里有 41 组能重复完成，只有 **30 组每次都赶上了截止时间**。

| 同一条路线 | 首次可见 | 射击就绪 | 首枪 |
| --- | ---: | ---: | ---: |
| 模拟预测 | 17.359 s | 17.359 s | 17.453 s |
| 历史 CS2 专服实测 | 17.422 s | 17.422 s | 17.516 s |

图中绿色虚线连接实测控制航点，橙色虚线从首枪位置指向目标。模拟首枪代表满足模型条件后的一次开枪机会。专服首枪由武器扣弹等记录确认，不代表命中。换成其他起点、朝向或武器，系统会重新检查这份证据是否适用。

## 开始使用

1. 下载上方的 **Windows ZIP**，完整解压到可写目录，双击 `CS2 Timing Calculator.exe`。无需安装 Python、Steam 或启动游戏。
2. 初次运行优先复用本机的 Awpy 地图缓存。没有匹配缓存时，从 GitHub 下载约 **55 MB** 的固定版本数据并校验。网络较慢时可能要等几分钟。之后可以离线运行，也可以[手动导入地图](windows/portable.md)。
3. 在地图上依次点选起点和目标，或搜索报点。选择「到达终点」或「首次枪线」，设置武器、姿态、初速度、朝向和制动方式。点击候选路线查看差别，导出 JSON 可以保留完整时间线和失败原因。

支持 **Mirage、Inferno、Dust II、Anubis、Nuke、Ancient、Overpass**，使用地图数据 Build `2000955`。版本变化、门的状态和狭窄的可见窗口都可能影响结果。

## 直接从 Demo 计算

在解压目录打开 PowerShell，运行下面的命令，再把已解压的 `.dem` 录像拖进终端。可以输入绝对 Tick，也可以输入回合号和解冻后经过的时间。

```powershell
.\cs2demo.cmd -i
```

工具在本地读取玩家的位置、武器和视角，用相邻 Tick 的位置差估计初速度。目标玩家固定在所选帧。录像中下一次开火会单独列出，但无法据此确定玩家当时打的是谁。录像无需上传。

如果只想复现上面的 Mirage 例子，可以直接运行

```powershell
.\cs2calc.cmd --map de_mirage --start Stairs --end BombsiteB --weapon ak47 --deadline 17.6
```

## 结果有多大把握？

- **理论时间**取决于本轮搜索到的候选路线、动作模型和输入状态。移动、瞄准和换弹等动作可以并行，不能把每段耗时直接相加。
- **经验估计**来自条件匹配的历史统计。匹配过粗或样本不足时不提供估计，满足条件且至少有 25 条样本才显示 P50、P90。样本数不能当作这条具体路线的实测次数。
- **专服实测**只在条件匹配时引用。随附的 42 组历史查询中，18 组能匹配重复专服记录，另 24 组只给模拟依据。这是回归用例的覆盖范围，不能推算任意点位的准确率。

桌面版与 Demo 入口为 **1.0.1**，计算内核为 **1.0.0**。工具不预测对手后续走位、人的反应时间、动态烟雾或命中概率。

[从源码运行与复验](docs/development.md) · [第三方软件与地图来源](THIRD_PARTY.md) · [MIT 许可](LICENSE)

<sub>封面为示意插画。第二张图为应用实际截图。独立社区工具，与 Valve 无隶属关系。</sub>
