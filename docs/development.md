# 源码运行与复验

本分支构建的折纸版为 `CS2-Timing-Paper-1.0.2-win64.zip`。团子素材已随源码提供，无需安装渲染工具。

原版 Windows 用户直接使用 [v1.0.2 便携版](https://github.com/lunarine-labs/cs2-timing-calculator/releases/tag/v1.0.2) 即可。以下步骤供需要检查或复现计算结果的用户使用。

## 从源码启动

在项目根目录运行。以下命令使用 PowerShell 和 Python 3.12，无需激活虚拟环境。Python 发行包、桌面界面和 Demo 入口为 1.0.2。计时内核保留 1.0.0，仍由 `cs2calc --version`、UI 配置和 Demo 结果中的 `calculator.version` 报告。

```powershell
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -c windows/requirements.txt -c windows/demo-requirements.txt ".[demo,test]"
& $python -m cs2_timing.setup_maps
$env:AWPY_DATA_DIR = (Resolve-Path .\maps).Path
& $python calculator_ui/server.py
```

首次准备数据时会检查本机 Awpy 缓存。缺失时仅从固定版本读取 `callouts.json`、`navs.zip` 和 `geometry.zip`，不下载雷达图、录像或其他版本。下载包和解包后的每个文件各自校验。已有目录校验失败时程序会停止，保留原文件。

在项目根目录开启新的 PowerShell 窗口时，命令行计算需要重新设置 `AWPY_DATA_DIR`。若直接使用已有的 Awpy 缓存，可把它指向包含 `2000955` 的父目录。

```powershell
$env:AWPY_DATA_DIR = (Resolve-Path .\maps).Path
.\.venv\Scripts\cs2calc.exe --map de_mirage --start Stairs --end BombsiteB --deadline 17.6 --json-out
.\.venv\Scripts\python.exe -m calculator_demo -i
.\.venv\Scripts\python.exe -m pytest -q
```

可选的真实 Demo 回归使用 MOUZ NXT 对 Ursa 的 Mirage 录像。将 `CS2_TEST_MIRAGE_DEMO` 设为本地 `.dem` 的完整路径即可开启。缺少该文件时仅跳过此项，合成帧和异常输入测试可以独立运行。界面输入换算测试需要 Node.js。

## 如何核对结果

- [历史输入](../tests/fixtures/before.json)与[预期结果](../tests/fixtures/after.json)各包含七张图、每图六组查询。前者保留用于核对的历史数值。当前结果依据后者验证。
- 42 组中，14 组命中可重复的固定控制记录，4 组命中经复测的替代控制，24 组使用模拟依据。保留被拒绝的候选。普通查询与 `--include-motion` 扩展查询各运行一遍，`answer` 必须一致。
- [固定事件核对](../scripts/v1_events.py)从两份精简记录中重建首见、就绪和开枪事件。测试核验原始试次编号与重复次数，包括全部失败的路线。精简记录只保留复验所需字段。这里没有原始服务器日志或比赛录像。
- `calc_latency_ms` 是本机执行查询的耗时，随电脑和缓存而变化。核对游戏时间时比较其他字段。所有游戏时刻以所选初态为零点，单位为秒，Demo 的绝对 Tick 另列。
- [落地再跳测试](../tests/test_jump_uncertainty.py)根据 [60 条精简专服记录](../tests/fixtures/rejump.csv)重算五个测距点的耗时范围，再检查不同装备、姿态、无效路线、旧 JSON 和临界截止时间。[方法与适用范围](rejump.md)

要进行实际浏览器交互测试，先安装 Node.js 和 `playwright-core`，并提供本机 Edge 或 Chrome 的路径。打开一个独立终端运行下面的本地服务。

```powershell
.\.venv\Scripts\python.exe calculator_ui/server.py --no-browser --port 18765 --idle 0
```

在另一个终端的项目根目录运行

```powershell
npm install --no-save --no-package-lock playwright-core
$env:UI_BROWSER = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
node scripts/ui_pointer.cjs http://127.0.0.1:18765
node scripts/ui_browser.cjs http://127.0.0.1:18765
```

第一项用鼠标在地图上选点，第二项检查七图查询、路线对照、时间线、参数变更和导出。测试后在服务所在终端按 Ctrl+C 退出。

## 构建 Windows 包

使用 Windows x64、CPython 3.12.13、.NET Framework 4.x 的 C# 编译器和独立的空输出目录。以下示例使用 `uv`。两份依赖清单锁定基础运行时和 Demo 读取所需的附加包。使用干净的源码检出和干净的 Python 安装目录构建。

```powershell
uv pip install --python .\.venv\Scripts\python.exe --only-binary :all: --no-deps --target build/core -r windows/requirements.txt
uv pip install --python .\.venv\Scripts\python.exe --only-binary :all: --no-deps --target build/demo -r windows/demo-requirements.txt
.\.venv\Scripts\python.exe windows/build.py --core build/core --demo build/demo --out dist
```

输出包含独立文件夹、Windows ZIP 和 `SHA256SUMS.txt`。地图在用户本机单独准备。重新编译时间戳和归档时间戳可能不同，请以实际下载的版本所附校验值验证文件完整性。
