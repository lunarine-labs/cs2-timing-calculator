"""Console entry point. Works in the source checkout and the offline release."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if not __package__:
    sys.path.insert(0, str(ROOT))
if (ROOT / "maps").is_dir():
    os.environ["AWPY_DATA_DIR"] = str(ROOT / "maps")
    sys.path.insert(0, str(ROOT / "demo_lib"))

from calculator_demo.query import query
from calculator_demo.reader import DemoError, Replay


class Arguments(argparse.ArgumentParser):
    def error(self, message):
        if "--json" in sys.argv or "--json-out" in sys.argv:
            print(
                json.dumps({"kind": "error", "code": "invalid_input", "message": message}, ensure_ascii=False)
            )
            self.exit(2)
        super().error(message)


def parser():
    p = Arguments(
        prog="cs2demo",
        allow_abbrev=False,
        description="从 CS2 Demo 的指定时刻调用离线 V1 计算器。只给文件时列出选手和回合。",
        epilog="例  cs2demo match.dem --tick 85997 --player ay0k --target karnez",
    )
    p.add_argument("--version", action="version", version="CS2 Demo 1.0.2 · Timing Calculator V1.0.0")
    p.add_argument("file", nargs="?", help="本地 .dem 路径")
    p.add_argument(
        "--interactive", "-i", action="store_true", help="在同一终端连续查询，无需反复读取文件索引"
    )
    time = p.add_mutually_exclusive_group()
    time.add_argument("--tick", type=int, help="录像的绝对 Tick")
    time.add_argument("--round", dest="number", type=int, help="计分回合号，从 1 开始")
    p.add_argument("--at", help="该回合解冻后经过秒数或 分:秒，默认 0")
    p.add_argument("--player", "-p", help="起步玩家的完整名字或 SteamID")
    target = p.add_mutually_exclusive_group()
    target.add_argument("--target", "-t", help="同帧另一名玩家，默认算首次枪线")
    target.add_argument("--end", help="报点或 x,y,z 脚底坐标，默认算到点。负坐标可用 --end=-100,50,0")
    target.add_argument("--to-tick", type=int, help="同一玩家在本回合稍后的实录位置，比较到点时间")
    p.add_argument("--goal-mode", dest="goal", choices=["first_los", "arrive_point"], help="计算目标")
    p.add_argument(
        "--stop-mode",
        dest="stop",
        choices=["counter_strafe", "natural_release", "none"],
        help="枪线默认反向急停，到点默认不制动",
    )
    p.add_argument("--deadline", type=float, help="自选定时刻起的截止秒数")
    p.add_argument(
        "--json", "--json-out", action="store_true", help="JSON，包含完整计算结果、实录、输入换算与限制"
    )
    p.add_argument("--details", action="store_true", help="展开路线和动作时间线")
    return p


def safe(value):
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", str(value))


def headline(meta):
    print(f"{safe(meta['file'])}  ·  {safe(meta['map'])}  ·  Demo 补丁 {safe(meta['patch'])}")


def show(data, details=False):
    headline(data["demo"])
    if data["kind"] == "index":
        for r in data["players"]:
            print(f"  {r.get('steamid')}  {safe(r.get('name'))}")
        print("回合       解冻 Tick      结束 Tick")
        for r in data["rounds"]:
            print(f" {r['number']:>3}       {r['live_tick']:>8}       {r['end_tick']:>8}")
        if not data["rounds"]:
            print("没有可确认的完整计分回合。可用 --tick 尝试检查原始帧。")
        print("使用 --tick 查看全员，也可用 --round 2 --at 10 表示第 2 回合解冻后 10 秒。")
        return
    m = data["moment"]
    rd = m["round"]
    print(
        f"Tick {m['tick']}"
        + (f"  ·  第 {rd['number']} 回合  +{m['elapsed_s']:.6f} 秒" if rd else "  ·  未定位到完整计分回合")
    )
    if data["kind"] == "snapshot":
        print(f"该帧读取到 {m['players_in_frame']} 条场上玩家记录，包含已阵亡的玩家。")
        for i, item in enumerate(data["players"], 1):
            a = item["observed"]
            team = "T" if a["team"] == 2 else "CT"
            title = f"{i:>2}  {team:<2}  {safe(a.get('name'))}  {a.get('steamid')}"
            if not a.get("alive"):
                print(f"{title}  未存活")
                continue
            pose = " ".join(
                l
                for k, l in [
                    ("airborne", "腾空"),
                    ("walking", "静步"),
                    ("scoped", "开镜"),
                    ("reloading", "换弹"),
                    ("freeze", "冻结"),
                ]
                if a.get(k)
            )
            if a.get("duck"):
                pose += " 蹲姿" if a["duck"] == 1 else " 蹲起过渡"
            v = item["velocity_hu_s"]
            speed = f"{(v[0] ** 2 + v[1] ** 2) ** 0.5:.1f} hu/s" if v else f"初速未知 ({item['reason']})"
            xyz = ", ".join(f"{a[k]:.1f}" if a.get(k) is not None else "?" for k in "xyz")
            yaw = f"{a['yaw']:.1f}°" if a.get("yaw") is not None else "?"
            print(f"{title}  {safe(a.get('weapon'))}  ({xyz})  朝向 {yaw}  {speed}  {pose}")
        return
    from rich.console import Console

    from cs2_timing.atlas.presentation import print_answer
    from cs2_timing.atlas.schema import AtlasResult

    actor, dest = data["actor"], data["destination"]
    other = dest.get("observed")
    label = dest.get("input") if not other else f"{other['name']} @ {other['tick']}"
    vel = data["derived"]["velocity_hu_s"]
    print(
        f"{safe(actor['name'])} → {safe(label)}  ·  起点 ({actor['x']:.2f}, {actor['y']:.2f}, {actor['z']:.2f})\n"
        f"朝向 {actor['yaw']:.2f}°  俯仰 {actor['pitch']:.2f}°"
        f"  ·  推算水平初速 ({vel[0]:.2f}, {vel[1]:.2f}) hu/s"
    )
    print(
        f"V{data['calculator']['version']} 地图 Build {data['calculator']['map_build']}  ·  静态几何预测，未还原动态烟雾与其他玩家阻挡。"
    )
    for note in data["notes"]:
        print(f"  {note}")
    result = AtlasResult.model_validate(data["prediction"])
    print_answer(Console(highlight=False), result, brief=not details)
    marks = data["estimated_demo_ticks"]
    names = {
        "arrival": "到点",
        "first_los": "首见",
        "ready": "就绪",
        "aim_complete": "瞄准",
        "shot": "首枪机会",
    }
    if marks:
        print(
            "预测对应的录像 Tick（约，仅供定位）  "
            + "  ".join(f"{label} {marks[k]}" for k, label in names.items() if k in marks)
        )
    if dest["kind"] == "later_position":
        print(f"实录两帧相隔 {dest['elapsed_s']:.6f} 秒。终点取自后一帧，未判定首次到达。")
    shot = data["recorded_next_gunfire"]
    if shot:
        print(
            f"Demo 中该玩家下次枪械开火  Tick {shot['tick']}  +{shot['elapsed_s']:.6f} 秒  "
            f"{safe(shot['weapon'])}。此事件不指明射击目标。"
        )
    else:
        print("本回合该玩家余下存活时间内未读取到下一次枪械开火记录。")


def choose_player(players, text):
    if text.isdecimal() and 1 <= int(text) <= len(players):
        a = players[int(text) - 1]
        return a["steamid"] or a["name"]
    return text


def ask(prompt):
    # PowerShell can prefix the first redirected line with a UTF-8 BOM.
    return input(prompt).lstrip("\ufeff").strip()


def session(replay):
    show(replay.index())
    print("输入 Tick 或「回合号 经过秒数」。输入 q 退出。")
    while True:
        line = ask("\n时刻 > ")
        if line.lower() in ("q", "exit", ""):
            return
        try:
            parts = line.split()
            if len(parts) not in (1, 2):
                raise ValueError("请输入 Tick，或回合号与经过秒数。")
            args = {"tick": int(parts[0])} if len(parts) == 1 else {"number": int(parts[0]), "at": parts[1]}
            snap = query(replay, **args)
            show(snap)
            players = [a["observed"] for a in snap["players"]]

            while True:
                who = ask("\n起步玩家序号或名字（回车换时刻）> ")
                if not who:
                    break
                to = ask("目标玩家序号，或报点、坐标、@后续Tick > ")
                if not to:
                    continue
                try:
                    if to.startswith("@"):
                        dest = {"to_tick": int(to[1:])}
                    elif to.isdigit() or any(
                        to.casefold() == (p.get("name") or "").casefold() for p in players
                    ):
                        dest = {"target": choose_player(players, to)}
                    else:
                        dest = {"end": to}
                    show(query(replay, **args, player=choose_player(players, who), **dest))
                except ValueError as exc:
                    print(safe(exc))
        except ValueError as exc:
            print(safe(exc))


def main():
    p = parser()
    args = vars(p.parse_args())
    output_json, details = args.pop("json"), args.pop("details")
    interactive, file = args.pop("interactive"), args.pop("file")
    if interactive and (output_json or details or any(x is not None for x in args.values())):
        p.error("--interactive 仅与文件路径一起使用。")
    if not file and not interactive:
        if output_json:
            p.error("请指定 .dem 文件。")
        p.print_help()
        return 2
    try:
        while True:
            if not file:
                file = ask("请拖入本地 .dem 文件或粘贴路径，再按回车（q 退出）> ")
                if len(file) >= 2 and file[0] in {"'", '"'} and file[-1] == file[0]:
                    file = file[1:-1]
                if file.lower() in ("q", "exit", ""):
                    return 0
            try:
                if interactive:
                    print("正在读取本地录像…", flush=True)
                demo = Replay(file)
                break
            except (DemoError, OSError) as exc:
                if not interactive:
                    raise
                print(safe(exc))
                file = None
        if interactive:
            session(demo)
            return 0
        data = query(demo, **args)
        if output_json:
            print(json.dumps(data, ensure_ascii=False, allow_nan=False))
        else:
            show(data, details)
        return 0
    except (KeyboardInterrupt, EOFError):
        return 130
    except (DemoError, ValueError, OSError, RuntimeError, ImportError) as exc:
        code = getattr(exc, "code", "input_error")
        if output_json:
            print(json.dumps({"kind": "error", "code": code, "message": str(exc)}, ensure_ascii=False))
        else:
            print(f"[{code}] {safe(exc)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
