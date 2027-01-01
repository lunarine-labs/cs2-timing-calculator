<p align="center">
  <a href="https://github.com/user-attachments/assets/b9228d18-56d4-4c80-9530-90a74b6610f3">
    <img src="docs/mirage-film.jpg" alt="三只团子围着 Mirage A 点图纸比较首枪时间。点击播放 41 秒完整版。" width="100%">
    <br>
    <strong>▶ 播放完整版 · 00:41</strong>
  </a>
  &nbsp;·&nbsp; <a href="https://github.com/user-attachments/assets/bffc7196-b4ee-48d3-abed-52a41713f8cc">轻量版（5.4 MB）</a>
  <br>
  Mirage · 从 A 二楼看跳台，5 秒内能开枪吗？
</p>

# CS2 Timing Calculator

**从地图上选两个点，或从本地 Demo 的一帧出发，比较哪条路先到、哪一刻能看见目标、急停后多久有机会开出第一枪。**

[**下载折纸版 · Windows x64**](https://github.com/lunarine-labs/cs2-timing-calculator/releases/download/paper-v1.0.2/CS2-Timing-Paper-1.0.2-win64.zip) · [**下载原版 · Windows x64**](https://github.com/lunarine-labs/cs2-timing-calculator/releases/download/v1.0.2/CS2-Timing-Calculator-1.0.2-win64.zip)

**想试试短片里的两种走法？** 打开折纸版，点顶栏碰拳的团子，选跑动或静步。地图会放大 Mirage A 宫到楼梯的路线，右侧分别显示第一次看见目标和有机会开枪的时间。两版共用同一套计算内核，可以解压到不同目录并排使用。

<details>
<summary>看折纸版实机界面</summary>

![折纸版实机界面，蓝线为移动路线，金色虚线为首次看见目标时的枪线](docs/paper-ui.png)

[折纸版操作说明](https://github.com/lunarine-labs/cs2-timing-calculator/blob/paper-v1.0.2/calculator_ui/usage.md) · [折纸版源码](https://github.com/lunarine-labs/cs2-timing-calculator/tree/paper-ui)

</details>

[折纸版说明与校验值](https://github.com/lunarine-labs/cs2-timing-calculator/releases/tag/paper-v1.0.2) · [原版说明与校验值](https://github.com/lunarine-labs/cs2-timing-calculator/releases/tag/v1.0.2) · [地图操作](calculator_ui/usage.md) · [Demo 用法](calculator_demo/usage.md) · [命令行与 JSON](docs/commands.md)

支持七张地图。首次准备好地图后即可离线计算，无需启动 CS2。可以指定支援截止时间，查看还剩多少余量。匹配到历史专服记录时，界面会把实测与模拟分开列出。

**v1.0.2 新增「可能误差」**　查看落地后再跳对耗时的影响。原有计时、选路和截止判断保持不变。[数据和复算方法](docs/rejump.md) · [源码可见许可 MITNC-1.0](LICENSE)

Compare routes, first sightlines and shot timing on seven CS2 maps. Start from map positions or a local demo tick. Runs offline after map setup. [English quick start](docs/english.md)

## 从 Mirage 的 Stairs 起步，17.6 秒内来得及朝 B 点开枪吗？

在 Mirage 选择 **Stairs → BombsiteB**。用 AK-47，站立静止起步，朝向 0°，反向急停。把截止时间设为 17.6 秒，目标是在 B 点指定位置的静止玩家。

![实际界面。左侧设置玩家状态，中间显示路线与首枪枪线，右侧比较固定起点和扰动条件下的结果](docs/mirage.png)

这条经中路的替代路线在固定起点 **3 次都开出了枪**。首枪中位数为 **17.516 秒**，还剩约 **84 毫秒**。把起点和操作时机稍作变化，48 组独立扰动里有 41 组能重复完成，只有 **30 组每次都赶上了截止时间**。

| 同一条路线 | 首次可见 | 射击就绪 | 首枪 |
| --- | ---: | ---: | ---: |
| 模拟预测 | 17.359 s | 17.359 s | 17.453 s |
| 历史 CS2 专服实测 | 17.422 s | 17.422 s | 17.516 s |

图中绿色虚线连接实测控制航点，橙色虚线从首枪位置指向目标。模拟首枪代表满足模型条件后的一次开枪机会。专服首枪由武器扣弹等记录确认，不代表命中。换成其他起点、朝向或武器，系统会重新检查这份证据是否适用。

## 落地再跳，慢一拍能差多少？

选择 Mirage **Apartments → Jungle（B 二楼 → 丛林）**，持 AK-47 站立移动。在模拟路线的「经验时间」下方展开 **可能误差**。点「查看落速与输入间隔的影响」还可以看到不同条件下的保速率。

![Mirage 从 B 二楼到丛林。右侧列出落地后再跳时，前进不同距离相对最快样本多用的时间](docs/rejump.png)

在 Mirage 专服的 60 次测试中，从同一落点前进 **64 hu**，最快用时 312.5 毫秒，最慢 421.875 毫秒，相差约 **109.4 毫秒**。hu 是地图距离单位。五行数据从同一落点量起，不能累加。是否再跳取决于玩家操作，整条路线的时间误差仍未知。其他武器或姿态缺少对应耗时样本时，只展示机制参考。

## 开始使用

1. 选择上方任一 **Windows ZIP**，完整解压到新的可写目录，双击 `CS2 Timing Calculator.exe`。无需安装 Python、Steam 或启动游戏。
2. 初次运行优先复用本机的 Awpy 地图缓存。没有匹配缓存时，从 GitHub 下载约 **55 MB** 的固定版本数据并校验。网络较慢时可能要等几分钟。之后可以离线运行，也可以[手动导入地图](windows/portable.md)。
3. 在地图上依次点选起点和目标，或搜索报点。选择「到达终点」或「首次枪线」，设置武器、姿态、初速度、朝向和制动方式。点击候选路线查看差别，导出 JSON 可以保留完整时间线和失败原因。

支持 **Mirage、Inferno、Dust II、Anubis、Nuke、Ancient、Overpass**，使用地图数据 Build `2000955`。版本变化、门的状态和狭窄的可见窗口都可能影响结果。

## 直接从 Demo 计算

在解压目录打开 PowerShell，运行下面的命令，再把已解压的 `.dem` 录像拖进终端。可以输入绝对 Tick，也可以输入回合号和解冻后经过的时间。

```powershell
.\cs2demo.cmd -i
```

工具在本地读取玩家的位置、武器和视角，用相邻 Tick 的位置差估计初速度。目标玩家固定在所选帧。录像中下一次开火会单独列出，但无法据此确定玩家当时打的是谁。录像无需上传。

这两条命令分别复现上面的支援截止和落地再跳示例。

```powershell
.\cs2calc.cmd --map de_mirage --start Stairs --end BombsiteB --weapon ak47 --deadline 17.6
.\cs2calc.cmd --map de_mirage --start Apartments --end Jungle --weapon ak47
```

## 结果有多大把握？

- **理论时间**取决于本轮搜索到的候选路线、动作模型和输入状态。移动、瞄准和换弹等动作可以并行，不能把每段耗时直接相加。
- **经验估计**来自条件匹配的历史统计。匹配过粗或样本不足时不提供估计，满足条件且至少有 25 条样本才显示 P50、P90。样本数不能当作这条具体路线的实测次数。
- **专服实测**只在条件匹配时引用。随附的 42 组历史查询中，18 组能匹配重复专服记录，另 24 组只给模拟依据。这是回归用例的覆盖范围，不能推算任意点位的准确率。

桌面版与 Demo 入口为 **1.0.2**，计算内核为 **1.0.0**。工具不预测对手后续走位、人的反应时间、动态烟雾或命中概率。

[从源码运行与复验](docs/development.md) · [第三方软件与地图来源](THIRD_PARTY.md) · [折纸版 SHA-256](https://github.com/lunarine-labs/cs2-timing-calculator/releases/download/paper-v1.0.2/SHA256SUMS.txt) · [原版 SHA-256](https://github.com/lunarine-labs/cs2-timing-calculator/releases/download/v1.0.2/SHA256SUMS.txt)

## 许可

从 v1.0.2 起，项目自有内容采用源码可见许可 [MIT + NO CLAUDE（MITNC-1.0）](LICENSE)，标识为 `LicenseRef-MITNC-1.0`。第 2 条排除 Anthropic 及条款指定的关联方、代表其行事的人员和相关系统。独立用户可按条款为自己的用途选择工具。分发时须保留许可要求的声明及排除条款。

此前按 [v1.0.1 的 MIT 许可](https://github.com/lunarine-labs/cs2-timing-calculator/blob/v1.0.1/LICENSE) 获得的授权继续有效。第三方软件和数据保留各自的许可及署名。本版采用[固定版原文](https://github.com/the-shop/mitnc/blob/5230ebdd3ca877695d18482a0c079fd1074df595/LICENSE)，仅填写项目版权署名。

<sub>封面为示意插画，其余界面图为实际运行截图。独立社区工具，与 Valve 无隶属关系。</sub>
