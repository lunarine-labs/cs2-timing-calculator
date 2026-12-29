# CS2 Timing Calculator 1.0.2

计时内核保持 1.0.0，`cs2calc --version` 返回内核版本。桌面发行版、Demo 入口和 Python 发行包版本为 1.0.2。

在 Windows 64 位系统上解压完整目录，在该目录打开 PowerShell。便携版带有 Python 运行时、配置、参数库和实测摘要。首次查询会复用本机已有的匹配地图缓存，或从 GitHub 下载约 55 MB 的地图数据。完成校验后，查询可以离线运行。保留目录结构即可整体移动。

## 先跑一个有实测的例子

```powershell
.\cs2calc.cmd --map de_mirage --start Stairs --end BombsiteB --weapon ak47 --deadline 17.6
```

从 Stairs 起跑，目标是站在 B 点代表坐标的静止玩家。固定输入经 Mid 的 J032 三次都开枪，首见与首次就绪为 17.421875 s，首枪为 17.515625 s。按 17.6 s 的截止时间，固定起点余量 84.375 ms。独立的 48 组扰动中，41 组能重复完成，只有 30 组可以在该截止时间内重复完成。原控制器没有通过的候选，仍保留它的失败标签。

## 常用查询

```powershell
# 查看版本、地图可用报点和参数
.\cs2calc.cmd --version
.\cs2calc.cmd --map de_nuke --list-callouts
.\cs2calc.cmd --help

# 从 A 到 B，只看到达，不要求停车和举枪
.\cs2calc.cmd --map de_mirage --start PalaceInterior --end Connector --goal-mode arrive_point --stop-mode none --deadline 14

# 地面起跑，带初始朝向、速度、武器与姿态。坐标使用脚底位置
.\cs2calc.cmd --map de_mirage --start "440,-2100,-40" --end "-660,-1080,-165" --yaw 90 --vel "75,-35,0" --weapon awp --posture scoped

# 同一初始状态对照持枪、切刀和静步
.\cs2calc.cmd --map de_mirage --start PalaceInterior --end Connector --weapon ak47 --compare

# 仅沿直达导航路线搜索。该例有同图同类的移动比例样本
.\cs2calc.cmd --map de_mirage --start BackAlley --end House --route-mode direct

# 改为判断能否及时看到目标。观察反向键与直接松键时分别运行
.\cs2calc.cmd --map de_nuke --start LockerRoom --end Lobby --deadline 12 --deadline-event first_los
.\cs2calc.cmd --map de_nuke --start LockerRoom --end Lobby --stop-mode natural_release --deadline 12

# 机器可读结果及候选详情
.\cs2calc.cmd --map de_overpass --start Alley --end Connector --json-out
.\cs2calc.cmd --map de_mirage --start Stairs --end BombsiteB --include-motion --json-out
.\cs2calc.cmd --map de_mirage --start Stairs --end BombsiteB --route-case H42
```

安装 Python 包后可把上述命令里的 ` .\cs2calc.cmd ` 换成 `cs2calc`、`python -m cs2_timing` 或原入口 `cs2timing atlas-calc`。wheel 包含配置、历史参数和实验摘要，地图需要另有本地 Awpy 数据目录。环境变量 `AWPY_DATA_DIR` 应指向包含 `2000955` 的目录，例如便携版的 `maps`。未设置时使用用户目录下的 `.awpy`。

## 输入和模型边界

- 地图为 de_mirage、de_inferno、de_dust2、de_anubis、de_nuke、de_ancient、de_overpass。只使用本机已归档的 Build 2000955。报点对应一个代表坐标。含糊匹配会要求提供完整报点。手填坐标默认保留，可用 `--no-preserve-coordinates` 明确要求吸附。坐标检查取附近导航区域，平面距轮廓 24 hu 内、高度距顶点范围 36 hu 内才纳入。此检查无法保证玩家碰撞体处处可通行。
- 时间单位为从起跑算起的秒，距离单位为 hu。速度为世界坐标分量 `vx,vy,vz`，V1 支持静止或水平地面起跑，速度上限 250 hu/s。动作图保留第一段的有符号速度投影，横向惯性是近似。途中台阶、转向、跳跃、落差、梯子按原有模型估计。未复测的复杂地形需结合提示使用。
- `--yaw` 决定起始水平转向，`--pitch` 参与起点视野判断。几何可见按眼位到静态目标头、胸的通视判断，不要求已经瞄准。可以使用 `--target-crouching`。地图状态默认采用已有几何和局部修正，`--visibility-state connector_open` 仅用于 Overpass，`mesh_only` 用于纯几何对照。
- `--posture stand|walk|crouch|scoped`。walk 对应慢走，crouch 表示从蹲姿起身移动，scoped 表示起步时开镜，移动后计入重新开镜。动作可选 `rifle_move`、`knife_switch_move`、`shift_walk_move`、`hold_angle`。切刀使用原主武器作为切回目标。持刀本身没有枪械就绪与开枪事件。旧 `flash_support` 仅提供引爆时刻估算。
- 支持 AK、两把 M4、AWP、SSG 08、Galil、FAMAS、MP9、MAC-10、Deagle、USP-S、Glock、刀等已配置武器，例 `--weapon m4a1_silencer`。默认武器有弹可用。设置 `--reload-remaining-s` 或 `--weapon-deploy-remaining-s` 可表示正在换弹或掏枪。仅给 `--is-reloading` 时按刚开始换弹。已在执行的换弹可与移动同时完成，切刀按取消换弹处理。
- 默认反向键急停。可选 `--stop-mode natural_release` 松键或 `none` 不要求制动。速度达标指降到该武器速度门槛，未要求速度为零。动作图的就绪取速度和武器条件满足的时刻，瞄准完成另列。AK 模拟采用保留 6 个 64 Tick 指令间隔且瞄准完成后的开枪机会，其他枪按瞄准完成即可按下攻击的假设。机会要求届时仍接地、通视、低速。实际首枪仅使用专服扣弹与冷却证据，早期控制器的判据与后续严格复测分别标明。均未测命中与伤害。
- `--goal-mode first_los` 搜索目标枪线，`arrive_point` 搜索实际到达终点。默认搜索直达导航及经其他报点的可行候选。到点候选要求两段连通、无重复航点。最快只对比较过的候选及当前动作模型成立。解析推荐会避开有已知受阻风险的方向，预计最早首见可属于另一条路线。
- `--deadline` 可指定从起跑开始计算的截止秒数，等于截止时间也算按时。默认到点任务判到达，枪线任务判首枪，持刀或不要求制动时判首见。用 `--deadline-event arrival|first_los|ready|shot` 覆盖。余量为截止时间减事件时间。显示以固定输入重复实测优先，否则按模拟判断。事件不适用时结果为空。如果只需要到点，请使用 `arrive_point`，避免把获得枪线的位置误当终点。

## 读取 JSON

程序集成先读 `answer`。时间为 null 表示无匹配事件，0 仅用于事件确实已经发生。非法输入、超出计算范围或缺地图资产的查询返回非零退出码。启用 `--json-out` 时，这三类计算器错误分别给出 invalid_input、out_of_scope、missing_assets。

| 字段 | 用法 |
|---|---|
| `answer.status` | estimated 只有模拟计时。measured 有重复实测参考。measured_alternative 表示原控制器未通过但有实测替代。no_los 是无枪线，unreachable 是导航未找到可达路径，no_executable_candidate 是当前候选未通过。 |
| `answer.confidence` 和 `answer.evidence` | 仅表示证据层级与各档案中的控制方案数量。不同来源可能重复，不能相加当作样本量。 |
| `answer.fastest_los` | 可参与搜索的路线中预计最早的几何首见，含来源、路线、时间与风险。 |
| `answer.analytical_via`、`answer.model` | 原动作图所选路线及到达、首见、速度门槛、就绪、瞄准完成和模拟首枪机会。 |
| `answer.observation` | 固定输入中通过复测且首枪最早的归档控制，含试验编号、控制方式、次数、实测值。prediction 与 measured_minus_prediction 只比较同一控制下定义可比的事件。 |
| `answer.observation.perturbations` | 有 Phase 9 主验收时才提供。时间均值和分位数只统计成功首枪，覆盖时间将全部条件计入分母。固定起点三次实测没有被算作扰动分布。 |
| `answer.deadline` | event、basis、via 和 trial 标明判断依据，meets_deadline 表示按时与否，slack_s 保留带符号余量。若按首见判断，实测路线按首次可见排序。 |
| `answer.jump_uncertainty` | 若推荐路线有跳跃或落差，列出玩家选择再跳时的参考范围。`study` 给出按落速和输入间隔分组的实测比例。`timing` 仅在有对应装备及姿态的参考数据时给出各距离的耗时和相对最快样本的差值，单位为秒。`route_error_s` 为 null 表示本路线误差未知，`included_in_total` 为 false。 |
| `inputs`、`candidates`、`timeline` | 归一化后的输入、候选及拒绝原因、原动作图的顺序和并行关系。理论动作图失败时不伪造替代路线的细分动作，改看实测事件。 |
| 顶层 `status`、`theoretical_min_s`、`ready_to_fire_s` | 为兼容旧程序保留，分别表示原解析控制器状态、所选动作图关键路径耗时和含瞄准的完成时间。到达时间另看 model.arrival_s。不能将这些值与另一控制器的实测相减。 |
| `calibration`、`answer.empirical_status` | 原有参数库按照移动耗时比例估算解析动作总时间。L3 以上才匹配同地图、目标、动作、武器类别与距离档，L4 再匹配地形。5–24 条只发均值，至少 25 条才发 P50、P90。未匹配、过粗、移动段不足 50 hu 或模型移动时间超出 0.15–12 s 的不出估算。类别汇总包含不同初态和控制，旧 rifle 组也混有部分其他武器。样本数代表历史类别支持量，不代表该路线实测次数。 |

本工具不预测真人反应、网络时延、动态烟雾、战术胜负或绝对最优的游戏操作。已有测试档案仅适用于记录中的地图版本、起终点、朝向、速度、武器、姿态、目标、门状态和控制方式。窄缝的结论对制动时间敏感，优先看成功率和失败条件。计算使用本机已准备好的地图和随附的实验摘要。
