"""Local view for the frozen calculator. No timing, route or LOS logic lives here."""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import threading
import time
import traceback
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import numpy as np

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "web"
if (HERE.parent / "maps").is_dir():
    os.environ["AWPY_DATA_DIR"] = str(HERE.parent / "maps")

from cs2_timing import __version__
from cs2_timing.atlas import AtlasQuery, TimingAtlasCalculator
from cs2_timing.atlas.auto_calibrate import ACTIVE_DUTY_MAPS
from cs2_timing.atlas.inputs import OutOfScope
from cs2_timing.geometry import load_map_context
from cs2_timing.geometry.callouts import list_map_callouts
from cs2_timing.geometry.engine_visibility import BUILD
from cs2_timing.physics.weapons import get_weapon_spec, list_weapons

# The page makes one local request per user selection. Serialize calls to the
# shared native geometry and caches. Heartbeats and the page stay responsive.
LOCK = threading.Lock()
TYPES = {
    ".html": "text/html",
    ".css": "text/css",
    ".js": "text/javascript",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
}
WEB = {"/" + p.name: p for p in ASSETS.iterdir() if p.is_file() and p.suffix in TYPES}
WEB["/"] = ASSETS / "index.html"


def encoded(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf8")


def config():
    return {
        "version": __version__,
        "build": BUILD,
        "maps": list(ACTIVE_DUTY_MAPS),
        "weapons": {
            k: {"scope": spec.scope_time > 0, "slot": spec.slot, "speed": spec.max_speed}
            for k in list_weapons()
            if (spec := get_weapon_spec(k)).slot != "utility"
        },
    }


def wall_drawing(ctx):
    """Faint architectural context, never used for placement, timing or visibility.

    Build 2000955 ships indexed AWMH v1. Draw the longest projected edge of
    near-vertical faces. Unknown formats simply omit this decorative layer.
    """
    raw = Path(ctx.vis.path).read_bytes()
    magic, version, vertices, triangles = struct.unpack_from("<4sIII", raw)
    if magic != b"AWMH" or version != 1 or 16 + 12 * (vertices + triangles) != len(raw):
        return []
    pts = np.frombuffer(raw, "<f4", offset=16, count=vertices * 3).reshape(-1, 3)
    indices = np.frombuffer(raw, "<u4", offset=16 + vertices * 12).reshape(-1, 3)
    tri = pts[indices]
    norm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    span = np.ptp(tri, axis=1)
    bounds = ctx.centroids[ctx.playable_start_mask]
    keep = (
        (np.abs(norm[:, 2]) < 0.08 * np.linalg.norm(norm, axis=1))
        & (span[:, 2] > 22)
        & (np.hypot(span[:, 0], span[:, 1]) > 27)
        & (tri.max(axis=1) >= bounds.min(axis=0) - [350, 350, 32]).all(axis=1)
        & (tri.min(axis=1) <= bounds.max(axis=0) + [350, 350, 150]).all(axis=1)
    )
    xy = tri[keep, :, :2]
    end = np.roll(xy, -1, axis=1)
    ix = np.arange(len(xy)), np.argmax(np.sum((xy - end) ** 2, axis=2), axis=1)
    edges = np.rint(np.stack([xy[ix], end[ix]], axis=1)).astype(np.int32)
    reverse = (edges[:, 0, 0] > edges[:, 1, 0]) | (
        (edges[:, 0, 0] == edges[:, 1, 0]) & (edges[:, 0, 1] > edges[:, 1, 1])
    )
    edges[reverse] = edges[reverse, ::-1]
    return np.unique(edges.reshape(-1, 4), axis=0).tolist()


@lru_cache(maxsize=7)
def surface(level):
    """Return walkable 3D polygons and both sets of callout representatives."""
    if level not in ACTIVE_DUTY_MAPS:
        raise OutOfScope("地图不在本地七图范围内")
    ctx = load_map_context(level)
    names = sorted(set(ctx.area_callouts))
    indices = {name: i for i, name in enumerate(names)}
    faces = []
    for i, area in enumerate(ctx.area_ids):
        if not ctx.playable_start_mask[i]:
            continue
        corners = ctx.nav.area(int(area))["corners"]
        if len(corners) >= 3:
            faces.append([indices[ctx.area_callouts[i]], int(ctx.main_scc_mask[i]), *corners])
    return encoded(
        {
            "level": level,
            "names": names,
            "faces": faces,
            "walls": wall_drawing(ctx),
            "start": list_map_callouts(level, include_one_way_starts=True),
            "end": list_map_callouts(level),
        }
    )


@lru_cache(maxsize=1)
def calculator():
    return TimingAtlasCalculator()


def calculate(body):
    q = AtlasQuery.model_validate_json(body)
    # Preserve the public result unchanged, including null values and all failure records.
    result = calculator().calculate(q)
    return encoded(result.model_dump(mode="json"))


class LocalApp(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, port=0):
        super().__init__(("127.0.0.1", port), Request)
        self.host = f"127.0.0.1:{self.server_port}"
        self.url = "http://" + self.host
        self.last_seen = time.monotonic()
        self.leases = set()
        self.last_close = None
        self.guard = threading.Lock()

    def visit(self, client, closing=False):
        if not client or not client.isalnum() or len(client) > 48:
            return
        with self.guard:
            if closing:
                if client not in self.leases:
                    return
                self.leases.discard(client)
                if not self.leases:
                    self.last_close = time.monotonic()
            else:
                self.leases.add(client)
                self.last_close = None

    def active(self, idle):
        if not idle:
            return True
        now = time.monotonic()
        # A normal page close gets a short reload grace period. An abrupt browser
        # shutdown is covered by the independent idle timeout.
        return now - self.last_seen < idle and (self.last_close is None or now - self.last_close < 8)

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)) and sys.stderr:
            super().handle_error(request, client_address)


class Request(BaseHTTPRequestHandler):
    timeout = 12

    def log_message(self, *_):
        pass

    def respond(self, status, data, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime if mime == "image/webp" else mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def error(self, status, code, text):
        self.respond(status, encoded({"status": code, "message": text}))

    def allowed(self):
        good = (
            self.headers.get("Host") == self.server.host
            and self.headers.get("Origin", self.server.url) == self.server.url
            and self.headers.get("Sec-Fetch-Site", "none") in ("same-origin", "none")
        )
        if not good:
            self.error(403, "forbidden", "仅支持本机页面访问")
        return good

    def api(self, fn, *args):
        try:
            with LOCK:
                value = fn(*args)
            self.respond(200, value)
        except OutOfScope as e:
            self.error(422, "out_of_scope", str(e))
        except ValueError as e:
            self.error(400, "invalid_input", str(e)[:350])
        except FileNotFoundError:
            self.error(503, "missing_assets", "本地地图文件不完整，请将完整的便携包解压后再启动。")
        except (ConnectionError, TimeoutError):
            pass
        except (RuntimeError, ArithmeticError, OSError, LookupError, TypeError, struct.error):
            if sys.stderr:
                traceback.print_exc()
            self.error(500, "error", "计算未完成。请更换选点，或使用命令行核对该组输入。")

    def do_GET(self):
        if not self.allowed():
            return
        uri = urlsplit(self.path)
        path = uri.path
        if path in WEB:
            p = WEB[path]
            self.respond(200, p.read_bytes(), TYPES[p.suffix])
        elif path == "/api/config":
            self.respond(200, encoded(config()))
        elif path.startswith("/api/maps/"):
            self.api(surface, path[len("/api/maps/") :])
        elif path == "/api/ping":
            self.server.visit(parse_qs(uri.query).get("page", [""])[0])
            self.respond(200, b'{"ok":true}')
        else:
            self.error(404, "missing", "未找到该页面")
            return
        self.server.last_seen = time.monotonic()

    def do_POST(self):
        if not self.allowed():
            return
        if self.path.startswith("/api/leave?"):
            self.server.visit(parse_qs(urlsplit(self.path).query).get("page", [""])[0], closing=True)
            self.respond(200, b"{}")
            return
        if self.path != "/api/calculate":
            self.error(404, "missing", "未找到该接口")
            return
        if self.headers.get_content_type() != "application/json":
            self.error(415, "invalid_input", "需要 JSON")
            return
        count = self.headers.get("Content-Length", "")
        if not count.isascii() or not count.isdigit() or len(count) > 5 or not 0 < int(count) <= 16384:
            self.error(413, "invalid_input", "请检查输入长度")
            return
        self.server.last_seen = time.monotonic()
        self.api(calculate, self.rfile.read(int(count)))


def app_size():
    import ctypes
    from ctypes.wintypes import RECT

    bounds = RECT()
    if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(bounds), 0):
        width = max(320, min(1490, bounds.right - bounds.left - 24))
        height = max(360, min(944, bounds.bottom - bounds.top - 24))
        return f"--window-size={width},{height}"
    return "--window-size=1280,820"


def open_window(url):
    import subprocess

    if sys.platform == "win32":
        for root in ["ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"]:
            for relative in ["Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"]:
                if not os.getenv(root):
                    continue
                browser = Path(os.environ[root]) / relative
                if browser.is_file():
                    try:
                        subprocess.Popen([str(browser), "--app=" + url, app_size()])
                        return
                    except OSError:
                        pass
        os.startfile(url)
    else:
        import webbrowser

        webbrowser.open(url)


def main():
    parser = argparse.ArgumentParser(description="CS2 Timing Calculator · local interface")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--idle", type=int, default=210, help="Exit after N idle seconds, 0 to stay open")
    args = parser.parse_args()
    with LocalApp(args.port) as server:
        if sys.stdout:
            print(server.url, flush=True)
        if not args.no_browser:
            open_window(server.url)
        server.timeout = 1
        while server.active(args.idle):
            server.handle_request()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
