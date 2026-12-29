# 从 Demo 这一刻开始算

读取本地已解压的 CS2 `.dem` 文件。无需启动地图界面、Steam 或 CS2。工具不向外发送录像，也不连接正在播放的客户端。便携版首次使用会检查地图缓存，若缺失需要下载约 55 MB 的地图数据，也可以按 README.md 离线导入。若你正用 CS2 看回放，请记下进度条对应的 **Demo Tick**，或者用回合号和本回合解冻后经过的时间。

## 不用背命令

在解压目录打开终端，输入 `.\cs2demo.cmd -i`。把录像拖进终端或粘贴路径，按回车。也可以直接输入 `.\cs2demo.cmd -i ".\match.dem"`。读取完整比赛可能需要几秒。

1. 输入 `14500` 表示绝对 Tick 14500。输入 `2 54.640625` 表示第 2 回合解冻后 54.640625 秒。也可以输入 `2 0:54.640625`。这不是回合倒计时。
2. 从当帧名单中输入起步玩家序号或名字。序号只对当前名单有效。
3. 输入另一人的序号或名字，计算最快枪线。输入 `BombsiteB` 或 `x,y,z`，计算到点时间。输入 `@14700`，计算到达这名玩家在 Tick 14700 所处位置的时间。
4. 可以沿用同一个起点时刻连续查不同组合。在起步玩家处按回车返回选时刻，在时刻处输入 `q` 退出。

## 一次一条命令

以下参数用 NaVi 对 G2 的 Inferno 录像举例。换录像时改成相应的路径、时刻和人名。任何目录中都可以使用 `cs2demo.cmd` 的完整路径调用。

```powershell
$demo = ".\match.dem"

# 查完整名字、SteamID 和回合解冻、结束 Tick
.\cs2demo.cmd $demo

# 看该帧的全员状态，或加 --player b1t 单看一人
.\cs2demo.cmd $demo --tick 14500

# 由 b1t 当时的位置与状态出发，何时能架到 NertZ 当时的位置
.\cs2demo.cmd $demo --tick 14500 --player b1t --target NertZ

# 同一起点改查去 A 区，判断能否在接下来 10 秒内到达
.\cs2demo.cmd $demo --round 2 --at 54.640625 --player b1t --end BombsiteA --deadline 10

# 以该玩家稍后的实录位置为终点，同时看实际间隔
.\cs2demo.cmd $demo --tick 14500 --player b1t --to-tick 14700

# 改变计算目标，展开路线和时间线
.\cs2demo.cmd $demo --tick 14500 --player b1t --end BombsiteA --goal-mode first_los --details

# 机器可读输出。PowerShell 下保留整行 JSON
.\cs2demo.cmd $demo --tick 14500 --player b1t --target NertZ --json | Set-Content -Encoding utf8 result.json
```

- 名字按全名匹配，忽略大小写。有重名用 SteamID。以减号开头的名字或坐标可以写成 `--player=-name` 或 `--end=-1000,300,64`。坐标使用脚底位置。查询地图报点可运行 `.\cs2calc.cmd --map de_inferno --list-callouts`。
- `--target` 默认计算首次枪线并反向急停。`--end` 默认计算到点、不制动。可用 `--goal-mode first_los|arrive_point` 与 `--stop-mode counter_strafe|natural_release|none` 修改。`--to-tick` 只支持同一计分回合内本人稍后的到点任务。
- `--round` 从 1 开始，省略 `--at` 时取解冻帧。秒数按 64 Hz 映射到最近的 Tick，半格向上。重开造成同一回合号对应多段时，请直接指定 `--tick`。输入超出回合、缺帧、死亡或状态不支持时给出原因，不会挑另一帧替代。

## 结果代表什么

**Demo 实录** 包含地图、原始 Tick、脚底坐标、水平和俯仰角、持有武器、蹲姿、开镜、静步和接地等字段。水平初速由同一玩家当前与上一连续 Tick 的位置差乘 64 推算，存在采样误差。接地时只把水平速度传入 V1。换弹、掏枪和射击冷却取可核对的剩余攻击限制，冷却借用 V1 的并行武器等待项。纯到点且不制动时不要求能开枪。

**计算结果** 来自冻结的 V1.0.0 和本地地图 Build 2000955。静步会延续，蹲姿移动采用先起身的模型。目标玩家固定在所选帧，不预测后来走位。几何通视不等于已经瞄准。动态烟雾、其他玩家碰撞、实际门状态、后坐力和致盲恢复不在该帧重建范围内。录像补丁号和地图 Build 是不同编号，地图版本差异可能影响结果。

**预测 Tick** 是相对秒数按 64 Hz 换算出的回放定位参考，未逐帧确认该事件在录像里发生。超出回合的预测不会标成下一回合的 Tick。**下次枪械开火** 只认所选 Tick 之后、本回合余下存活时间里的本人枪械 `weapon_fire` 事件。刀和投掷动作排除。无法据此确认开枪目标或命中。两帧间隔也不能说明玩家第一次到达终点的时间。

**适用范围** 已验证本地完整 SourceTV 比赛。POV、纯 Bot、片段及字段不全的录像可能无法给出计算结果。可先只用 `--tick` 看保留下来的状态。V1 要求可核对的计分回合和地面初态，水平初速不超过 250 hu/s。暂不接受腾空、梯子、蹲起过渡、同时蹲姿和开镜、受击减速、拆包、未配置武器等初始条件。位置落在导航范围外时不强制吸附。没有新建经验库，也不会将录像开火当作专服验证。

## JSON 接口

`--json` 与 `--json-out` 等价。成功时 `kind` 为 `index`、`snapshot` 或 `timing`。失败返回非零退出码、`kind=error`、`code`、`message`。录像摘要含 SHA-256 和补丁号。SteamID 保留为字符串。

| 字段 | 含义 |
|---|---|
| `moment`、`actor` | 实录时刻与起步玩家原始字段 |
| `derived` | 前帧、先前位置、推算速度、武器时钟和剩余等待 |
| `destination` | 固定的同帧玩家、报点／坐标或稍后本人位置 |
| `prediction.inputs` | V1 实际收到的输入 |
| `prediction.answer.model` | 所选动作路线的到点、首见、就绪、瞄准和模拟首枪机会 |
| `prediction.answer.fastest_los` | 所搜候选中预计最早获得枪线的路线 |
| `prediction.answer.observation` | 仅在严格匹配条件下出现的历史专服证据 |
| `prediction.answer.jump_uncertainty` | 若落地后再跳的参考范围。取自独立实验，无法说明录像里的玩家是否再跳，不改变预测 Tick |
| `prediction.timeline`、`prediction.candidates` | V1 原动作时间线及候选数据 |
| `estimated_demo_ticks` | 模型所选路线对应的预测回放位置 |
| `recorded_next_gunfire` | 实录中的下一次本人枪械开火，目标未知。未读到时为空 |
| `notes` | 本次输入特有的假设与限制 |
