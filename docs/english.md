# CS2 Timing Calculator

[Download the Windows x64 build](https://github.com/lunarine-labs/cs2-timing-calculator/releases/download/v1.0.1/CS2-Timing-Calculator-1.0.1-win64.zip) · [Release notes and checksums](https://github.com/lunarine-labs/cs2-timing-calculator/releases/tag/v1.0.1) · [Screenshot and example](../README.md)

The desktop app and demo reader are version 1.0.1. The timing engine is version 1.0.0. The interface and most output are in Chinese.

1. Extract the complete ZIP to a writable folder. Run **CS2 Timing Calculator.exe**. Python is bundled. Neither Steam nor a running game is required.
2. On first use, the app checks for matching local Awpy data. If needed, it downloads about 55 MB from GitHub, verifies the files and keeps seven maps under `maps/2000955`. Subsequent queries run offline.
3. Select the start and target on the map. Choose 到达终点 for arrival or 首次枪线 for first sightline. Adjust the weapon, stance, initial speed, view direction and braking method. Click 计算时间 to calculate and 导出结果 to export JSON.

For manual setup, download `callouts.json`, `navs.zip` and `geometry.zip` from [Awpy Data 2000955](https://github.com/pnxenopoulos/awpy-data/releases/tag/2000955). Put the three original files in a folder named `input` next to the executable. Run `.\prepare-maps.cmd --from-dir .\input` in PowerShell.

## Try it without opening the interface

```powershell
.\cs2calc.cmd --map de_mirage --start Stairs --end BombsiteB --deadline 17.6 --json-out
.\cs2demo.cmd -i
```

The second command accepts a local uncompressed CS2 demo, an absolute tick or round-relative time, a player and a target. Demo files never need to be uploaded. The target's position is held fixed at the selected tick. Recorded gunfire does not identify the intended target.

## Reading the result

| Field | Meaning |
| --- | --- |
| `answer.model` | Model timing for the selected action and route, including the first predicted shot opportunity when available |
| `answer.fastest_los` | Earliest sightline among the candidates evaluated |
| `answer.observation` | Matched historical dedicated-server evidence, when available |
| `answer.deadline` | Selected event, remaining time and repeatability where measured |
| `timeline` and `candidates` | Concurrent actions, alternate routes and rejection reasons |

First sight, readiness and firing are different events. A measured shot means a discharge was recorded. Hits and damage are outside the scope of the calculator. In the Mirage example, the fixed-input median shot was 17.516 s. Only 30 of 48 independent perturbation groups met the 17.6 s deadline in every repetition.

The maps are Mirage, Inferno, Dust II, Anubis, Nuke, Ancient and Overpass. Geometry is pinned to a specific build. Later game updates, moving targets and dynamic smoke can change the real outcome.
