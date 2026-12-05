#!/usr/bin/env python3
"""Fake GPS: a map on this computer that moves the iPhone's location.

It runs a small web server reachable only from this computer (127.0.0.1) and talks to the
iPhone through one of two backends:

- devicectl (Mac with Xcode): `xcrun devicectl device simulate location ...`.
- pymobiledevice3 (Windows, or any computer without Xcode): phone_helper.py sends the same
  requests to the phone's CoreDevice location service.

Either way the phone plays trips by itself and keeps the fake location after the cable is
unplugged, until it's cleared or the phone restarts.

Start it with "Open Fake GPS.command" (Mac), "Open Fake GPS (Windows).bat", or `python3 server.py`.
"""

import collections
import contextlib
import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
PORT = int(os.environ.get("FAKEGPS_PORT", "8765"))
URL = "http://%s:%d/" % (HOST, PORT)
HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")
USER_AGENT = "fakegps-local/1.0"
# The TomTom key lives outside the project folder, readable only by you.
if sys.platform == "win32":
    CONFIG_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Fake GPS")
elif sys.platform == "darwin":
    CONFIG_DIR = os.path.expanduser("~/Library/Application Support/Fake GPS")
else:
    CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "fake-gps")
TOMTOM_KEY_FILE = os.path.join(CONFIG_DIR, "tomtom-key.txt")
MAX_WAYPOINTS = 400       # long road routes are thinned to this many points
MAX_TRIP_POINTS = 2000    # most waypoints sent to the phone; longer trips get slower ticks
ROUTER_SPEED_SHARE = 0.8  # the route service plans car trips at 80% of the posted speed limit
SNAP_LIMIT_M = 1500       # a road farther than this from a picked spot means "no road route"
PROFILES = {"walk": "routed-foot", "bike": "routed-bike", "car": "routed-car"}
ALLOWED_HOSTS = {"%s:%d" % (HOST, PORT), "localhost:%d" % PORT}
ALLOWED_ORIGINS = {"http://" + h for h in ALLOWED_HOSTS}

lock = threading.RLock()
state = {"position": None, "label": None, "trip": None, "notice": None}
device_cache = {"at": 0.0, "value": None}
routes = collections.OrderedDict()   # planned routes by id, newest last
route_counter = 0


class DeviceError(Exception):
    """The phone command failed, or no iPhone is available."""


class NetworkError(Exception):
    """A map service (search or routing) could not be reached."""


class TomTomKeyError(NetworkError):
    """TomTom refused the API key."""


# ---------------------------------------------------------------- state file

def load_state():
    try:
        with open(STATE_FILE) as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return
    for key in ("position", "label", "trip"):
        state[key] = saved.get(key)
    if state["trip"] and "interval" not in state["trip"]:   # saved by an older version
        state["trip"] = None


def save_state():
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump({k: state[k] for k in ("position", "label", "trip")}, f)
    os.replace(tmp, STATE_FILE)


# ---------------------------------------------------------------- geometry

def distance_m(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * 6371008.8 * math.asin(min(1.0, math.sqrt(h)))


def cumulative(points):
    cum = [0.0]
    for a, b in zip(points, points[1:]):
        cum.append(cum[-1] + distance_m(a, b))
    return cum


def point_along(points, cum, d):
    if d <= 0:
        return list(points[0])
    if d >= cum[-1]:
        return list(points[-1])
    lo, hi = 0, len(cum) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if cum[mid] <= d:
            lo = mid
        else:
            hi = mid
    seg = cum[hi] - cum[lo]
    t = 0.0 if seg == 0 else (d - cum[lo]) / seg
    a, b = points[lo], points[hi]
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]


def rdp(points, eps_m):
    """Ramer-Douglas-Peucker, iterative, distances in metres (local projection)."""
    kx = 111320.0 * math.cos(math.radians(points[0][0]))
    ky = 110540.0
    xy = [(p[1] * kx, p[0] * ky) for p in points]
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        i, j = stack.pop()
        (x1, y1), (x2, y2) = xy[i], xy[j]
        dx, dy = x2 - x1, y2 - y1
        norm = math.hypot(dx, dy)
        best, idx = -1.0, -1
        for k in range(i + 1, j):
            x, y = xy[k]
            d = math.hypot(x - x1, y - y1) if norm == 0 else abs(dy * (x - x1) - dx * (y - y1)) / norm
            if d > best:
                best, idx = d, k
        if idx != -1 and best > eps_m:
            keep[idx] = True
            stack.append((i, idx))
            stack.append((idx, j))
    return [p for p, k in zip(points, keep) if k]


def simplify(points, limit=MAX_WAYPOINTS):
    if len(points) <= limit:
        return points
    eps = 3.0
    while True:
        kept = rdp(points, eps)
        if len(kept) <= limit:
            return kept
        eps *= 2


def unwrap(points):
    """Keep longitudes continuous across the 180th meridian (they may go past ±180)."""
    out = [list(points[0])]
    for p in points[1:]:
        lon = p[1]
        while lon - out[-1][1] > 180:
            lon -= 360
        while lon - out[-1][1] < -180:
            lon += 360
        out.append([p[0], lon])
    return out


def wrap_lon(lon):
    return (lon + 180.0) % 360.0 - 180.0


def great_circle(a, b, step_m=20000.0, max_points=300):
    """The flight path from a to b, as points about every 20 km."""
    d = distance_m(a, b)
    n = int(min(max_points, max(1, math.ceil(d / step_m))))
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    angle = d / 6371008.8
    if n == 1 or angle < 1e-9:
        return [list(a), list(b)]
    pts = []
    for i in range(n + 1):
        f = i / n
        ka, kb = math.sin((1 - f) * angle) / math.sin(angle), math.sin(f * angle) / math.sin(angle)
        x = ka * math.cos(lat1) * math.cos(lon1) + kb * math.cos(lat2) * math.cos(lon2)
        y = ka * math.cos(lat1) * math.sin(lon1) + kb * math.cos(lat2) * math.sin(lon2)
        z = ka * math.sin(lat1) + kb * math.sin(lat2)
        pts.append([math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))])
    pts[0], pts[-1] = list(a), list(b)
    return unwrap(pts)


def densify(points, max_seg):
    """Split segments longer than max_seg metres, so distances along the path are exact."""
    out = [list(points[0])]
    for a, b in zip(points, points[1:]):
        n = max(1, int(math.ceil(distance_m(a, b) / max_seg)))
        for i in range(1, n + 1):
            t = i / n
            out.append([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t])
    return out


def travel_time(points, seg_speed):
    times = [0.0]
    for (a, b), v in zip(zip(points, points[1:]), seg_speed):
        times.append(times[-1] + distance_m(a, b) / max(v, 0.3))
    return times


def timed_waypoints(points, seg_speed, interval):
    """Waypoints one tick apart in time, driving segment i at seg_speed[i] m/s.

    The phone's route player moves to the next waypoint once per tick (even a short
    segment costs a full tick), so spacing the waypoints by time sets the phone's
    speed road by road. Returns the waypoints, the input segment each one lies on,
    and the total time.
    """
    times = travel_time(points, seg_speed)
    ticks = max(1, int(math.ceil(times[-1] / interval - 1e-9)))
    out, segs, j = [], [], 0
    for k in range(ticks):
        t = k * interval
        while j < len(times) - 2 and times[j + 1] <= t:
            j += 1
        span = times[j + 1] - times[j]
        f = 0.0 if span <= 0 else min(1.0, (t - times[j]) / span)
        a, b = points[j], points[j + 1]
        out.append([a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f])
        segs.append(j)
    out.append(list(points[-1]))
    return out, segs, times[-1]


def trip_progress(trip, now=None):
    """(waypoint index, fraction of the way to the next one) right now."""
    now = time.time() if now is None else now
    ticks = (now - trip["started"]) / trip["interval"]
    last = len(trip["points"]) - 1
    if ticks >= last:
        return last, 0.0
    if ticks <= 0:
        return 0, 0.0
    i = int(ticks)
    return i, ticks - i


def current_position():
    trip = state["trip"]
    if trip:
        i, f = trip_progress(trip)
        pts = trip["points"]
        if f == 0:
            return list(pts[i])
        a, b = pts[i], pts[i + 1]
        return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]
    return state["position"]


# ---------------------------------------------------------------- outside commands

def run(cmd, timeout):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None


def short_error(text):
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    picked = [l for l in lines if l.lower().startswith("error")] or lines[-3:]
    msg = " ".join(picked) or "Unknown error"
    return msg[:400]


def devicectl(args, timeout=40):
    cmd = ["xcrun", "devicectl"] + args
    if args[:1] != ["list"]:
        print("  $ " + " ".join(cmd), flush=True)
    p = run(cmd, timeout)
    if p is None:
        raise DeviceError("The iPhone didn't answer in time. Check the cable and unlock the phone.")
    if p.returncode != 0:
        raise DeviceError(short_error(p.stderr or p.stdout))
    return p.stdout


def fetch_json(url, timeout=20):
    # curl instead of urllib: the macOS system Python can't open TLS to some of these servers.
    p = run(["curl", "-sS", "--fail", "--max-time", str(timeout), "-A", USER_AGENT, url], timeout + 5)
    if p is None or p.returncode != 0:
        raise NetworkError("Couldn't reach the map service. Check the internet connection.")
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise NetworkError("The map service sent back something unexpected.")


# ---------------------------------------------------------------- iPhone: picking a backend

def pick_backend():
    forced = os.environ.get("FAKEGPS_BACKEND")
    if forced in ("devicectl", "pymobiledevice3"):
        return forced
    if sys.platform == "darwin" and shutil.which("xcrun"):
        p = run(["xcrun", "--find", "devicectl"], 20)
        if p is not None and p.returncode == 0:
            return "devicectl"
    return "pymobiledevice3"


BACKEND = pick_backend()


def find_device(force=False):
    if BACKEND == "devicectl":
        return devicectl_find_device(force)
    return helper.find_device()


def device_udid():
    info = find_device()
    if not info["found"]:
        info = find_device(force=True)
    if not info["found"]:
        raise DeviceError(info.get("error") or "No paired iPhone found. Plug it in with the cable and unlock it.")
    return info["udid"]


def device_set(point):
    if BACKEND == "devicectl":
        devicectl(["device", "simulate", "location", "coordinate", "--device", device_udid(),
                   "--latitude=%.7f" % point[0], "--longitude=%.7f" % wrap_lon(point[1])])
    else:
        helper.set(point)


def device_clear():
    if BACKEND == "devicectl":
        devicectl(["device", "simulate", "location", "clear", "--device", device_udid()])
    else:
        helper.clear()


def device_route(waypoints, interval, speed):
    """The phone moves to the next waypoint once per `interval` seconds, by itself."""
    if BACKEND == "devicectl":
        devicectl_route(waypoints, interval, speed)
    else:
        helper.route(waypoints, interval, speed)


# ---------------------------------------------------------------- iPhone: devicectl (Mac)

def devicectl_find_device(force=False):
    now = time.time()
    if not force and device_cache["value"] is not None and now - device_cache["at"] < 3:
        return device_cache["value"]
    info = {"found": False, "connected": False, "name": None, "udid": None, "error": None}
    try:
        data = json.loads(devicectl(["list", "devices", "--json-output", "-"], timeout=20))
        wanted = os.environ.get("FAKEGPS_DEVICE")
        candidates = []
        for d in data.get("result", {}).get("devices", []):
            hw = d.get("hardwareProperties", {})
            conn = d.get("connectionProperties", {})
            name = d.get("deviceProperties", {}).get("name")
            if hw.get("platform") != "iOS" or hw.get("reality", "physical") != "physical":
                continue
            if conn.get("pairingState") != "paired":
                continue
            if wanted and wanted not in (hw.get("udid"), name):
                continue
            candidates.append((conn.get("tunnelState") == "connected", name, hw.get("udid")))
        candidates.sort(key=lambda c: not c[0])
        if candidates:
            connected, name, udid = candidates[0]
            info.update(found=True, connected=connected, name=name, udid=udid)
    except (DeviceError, ValueError) as e:
        info["error"] = str(e)
    device_cache.update(at=now, value=info)
    return info


def devicectl_route(waypoints, interval, speed):
    route = {
        "mode": "interval",
        "interval": interval,
        "speed": speed,
        "waypoints": [{"latitude": p[0], "longitude": wrap_lon(p[1])} for p in waypoints],
    }
    fd, path = tempfile.mkstemp(prefix="fakegps-route-", suffix=".json")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(route, f)
        devicectl(["device", "simulate", "location", "route", "--device", device_udid(), "--route-file", path])
    finally:
        os.unlink(path)


# ---------------------------------------------------------------- iPhone: pymobiledevice3 (Windows)

class PhoneHelper:
    """Runs phone_helper.py and talks to it over its stdin/stdout (one JSON object per line).

    The helper keeps a connection to the phone open, so commands are quick. It exits when that
    connection breaks (or the phone is unplugged), and the next command starts a fresh one.
    """

    def __init__(self):
        self.python = os.environ.get("FAKEGPS_HELPER_PYTHON") or sys.executable
        self.proc = None
        self.cmd_lock = threading.Lock()    # one command at a time (may wait minutes for the phone)
        self.start_lock = threading.Lock()  # starting the helper; never held while waiting for the phone
        self.pending = {}
        self.next_id = 0
        self.devices = []
        self.devices_error = None
        self.session_open = False
        self.started_at = 0.0

    def ensure_running(self):
        """The running helper process, started if needed."""
        with self.start_lock:
            if self.proc is not None and self.proc.poll() is None:
                return self.proc
            if time.time() - self.started_at < 1.0:
                time.sleep(1.0)              # don't spin if it keeps dying
            self.started_at = time.time()
            self.session_open = False
            self.proc = subprocess.Popen(
                [self.python, "-u", os.path.join(HERE, "phone_helper.py")],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, bufsize=1, encoding="utf-8")
            threading.Thread(target=self.read_replies, args=(self.proc,), daemon=True).start()
            threading.Thread(target=self.forward_log, args=(self.proc,), daemon=True).start()
            return self.proc

    def read_replies(self, proc):
        for line in proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("event") == "devices":
                self.devices, self.devices_error = msg.get("devices") or [], msg.get("error")
            elif msg.get("event") == "session":
                self.session_open = bool(msg.get("open"))
            elif msg.get("id") in self.pending:
                self.pending[msg["id"]].put(msg)
        # The helper has ended: fail whatever was still waiting, and forget its state.
        if proc is self.proc:
            self.session_open = False
            self.devices = []
        for q in list(self.pending.values()):
            q.put({"ok": False, "error": "The connection to the iPhone was lost."})

    def forward_log(self, proc):
        for line in proc.stderr:
            sys.stderr.write("  [phone] " + line)

    def call(self, cmd, **args):
        with self.cmd_lock:
            for attempt in (1, 2):
                proc = self.ensure_running()
                # Opening the connection can take a while after a phone restart (developer disk image).
                reply = self.ask(proc, cmd, args, 45 if self.session_open else 300)
                if reply.get("ok"):
                    return reply
                # A helper that died under this command had a broken connection, e.g. the phone was
                # unplugged and plugged back in: try once more with a fresh one.
                if attempt == 1 and self.has_ended(proc):
                    continue
                raise DeviceError(reply.get("error") or "The iPhone refused the command.")

    def ask(self, proc, cmd, args, timeout):
        self.next_id += 1
        rid = self.next_id
        reply_box = queue.Queue()
        self.pending[rid] = reply_box
        try:
            proc.stdin.write(json.dumps(dict(args, id=rid, cmd=cmd)) + "\n")
            proc.stdin.flush()
            return reply_box.get(timeout=timeout)
        except queue.Empty:
            proc.kill()
            raise DeviceError("The iPhone didn't answer in time. Check the cable and unlock the phone.")
        except OSError:
            return {"ok": False, "error": "The connection to the iPhone was lost."}
        finally:
            self.pending.pop(rid, None)

    @staticmethod
    def has_ended(proc):
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(2)
        return proc.poll() is not None

    def set(self, point):
        self.call("set", lat=point[0], lon=wrap_lon(point[1]))

    def route(self, waypoints, interval, speed):
        self.call("route", interval=interval, speed=speed, waypoints=[[p[0], wrap_lon(p[1])] for p in waypoints])

    def clear(self):
        self.call("clear")

    def find_device(self):
        self.ensure_running()
        info = {"found": False, "connected": False, "name": None, "udid": None, "error": None}
        wanted = os.environ.get("FAKEGPS_DEVICE")
        devs = [d for d in self.devices if not wanted or wanted in (d.get("udid"), d.get("name"))]
        trusted = [d for d in devs if d.get("trusted")]
        if trusted:
            d = trusted[0]
            info.update(found=True, connected=True, name=d.get("name"), udid=d.get("udid"))
        elif devs:
            info["error"] = "Unlock the iPhone and tap Trust."
        elif self.devices_error:
            info["error"] = ("Apple's iPhone service isn't running. On Windows, install the Apple Devices app "
                             "from the Microsoft Store, then plug the iPhone in again.")
        return info

    def stop(self):
        with contextlib.suppress(Exception):
            if self.proc is not None and self.proc.poll() is None:
                self.proc.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
                self.proc.stdin.flush()
                self.proc.wait(5)


helper = PhoneHelper() if BACKEND == "pymobiledevice3" else None


# ---------------------------------------------------------------- actions

def check_point(value):
    """[lat, lon]. Longitudes past ±180 are allowed (paths crossing the 180th meridian)."""
    try:
        lat, lon = float(value[0]), float(value[1])
    except (TypeError, ValueError, IndexError, KeyError):
        raise ValueError("Bad coordinates")
    if not (-90 <= lat <= 90 and -540 <= lon <= 540):
        raise ValueError("Coordinates out of range")
    return [lat, lon]


def check_label(value):
    if not isinstance(value, str):
        return None
    return value.strip()[:200] or None


def act_set(body):
    point = check_point(body.get("at"))
    point = [point[0], wrap_lon(point[1])]
    device_set(point)
    with lock:
        state.update(position=point, label=check_label(body.get("label")), trip=None, notice=None)
        save_state()
    return {}


def number(value, low, high, what):
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError("Bad " + what)
    if not (low <= v <= high):
        raise ValueError("The %s is out of range" % what)
    return v


def densify_with(points, arrays, max_seg):
    """densify(), carrying per-segment values (lists, or None) onto the new pieces."""
    out, new = [list(points[0])], [[] if arr is not None else None for arr in arrays]
    for i, (a, b) in enumerate(zip(points, points[1:])):
        n = max(1, int(math.ceil(distance_m(a, b) / max_seg)))
        for k in range(1, n + 1):
            t = k / n
            out.append([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t])
        for arr, dst in zip(arrays, new):
            if arr is not None:
                dst.extend([arr[i]] * n)
    return out, new


def act_trip(body):
    with lock:
        planned = routes.get(str(body.get("route_id")))
    if not planned:
        raise ValueError("That route has expired. Click the spot again.")
    use_limits = bool(planned["limits"]) and body.get("mode") == "limits"
    if use_limits:
        factor = number(body.get("factor"), 0.2, 2.0, "share of the speed limit")
    else:
        speed = number(body.get("speed"), 0.3, 350, "speed")
    points, (limits, jam) = densify_with(planned["points"], [planned["limits"], planned["jam"]], 1000)
    if cumulative(points)[-1] < 1:
        raise ValueError("The start and the destination are the same spot")
    base = [v * factor for v in limits] if use_limits else [speed] * (len(points) - 1)
    # In a traffic jam you can't go faster than the traffic.
    seg_speed = [min(v, j) if j else v for v, j in zip(base, jam)] if jam else base
    if not use_limits:
        limits = None

    # One waypoint per tick: about 1 s apart, slower ticks only for very long trips.
    total_time = travel_time(points, seg_speed)[-1]
    interval = max(1.0, math.ceil(10 * total_time / MAX_TRIP_POINTS) / 10)
    waypoints, segs, _ = timed_waypoints(points, seg_speed, interval)
    cum = cumulative(waypoints)
    gaps = [cum[k + 1] - cum[k] for k in range(len(cum) - 1)]
    # Fast enough that every gap, even the longest, takes exactly one tick.
    device_route(waypoints, interval, max(0.5, max(gaps) / interval / 0.98))
    with lock:
        state["trip"] = {
            "points": waypoints, "cum": cum, "total": cum[-1],
            "interval": interval, "duration": (len(waypoints) - 1) * interval,
            # What the phone does in each gap: its speed, and the road's limit (km/h).
            "kmh": [round(g / interval * 3.6) for g in gaps],
            "limit": [int(5 * round(limits[s] * 3.6 / 5)) for s in segs] if limits else None,
            "jam": [1 if jam[s] else 0 for s in segs] if jam else None,
            "jams": planned["jams"],
            "started": time.time(), "label": check_label(body.get("label")),
        }
        state["notice"] = None
        save_state()
    return {}


def act_stop(_body):
    with lock:
        if not state["trip"]:
            return {}
        point = current_position()
        point = [point[0], wrap_lon(point[1])]
    device_set(point)
    with lock:
        state.update(position=point, label=None, trip=None, notice=None)
        save_state()
    return {}


def act_clear(_body):
    device_clear()
    with lock:
        state.update(position=None, label=None, trip=None, notice=None)
        save_state()
    return {}


def remember_route(points, limits, kind, note, jam=None, jams=None, traffic=None):
    """Keep the full route on the server; the page gets a thinned copy to draw and an id.

    limits: the speed limit of each segment (m/s), or None.
    jam: the traffic speed of each segment (m/s) where traffic is slow, else None.
    """
    global route_counter
    with lock:
        route_counter += 1
        rid = str(route_counter)
        routes[rid] = {"points": points, "limits": limits, "jam": jam, "jams": jams or []}
        while len(routes) > 30:
            routes.popitem(last=False)
    reply = {"route_id": rid, "points": simplify(points), "distance": cumulative(points)[-1],
             "kind": kind, "note": note, "free_time": None, "jam_time": 0.0,
             "jams": jams or [], "traffic": traffic}
    if limits:
        # Time at the limits outside traffic, and time stuck in traffic (that part doesn't
        # change with the "% of the limit" setting).
        free = jam_t = 0.0
        for i, (a, b) in enumerate(zip(points, points[1:])):
            d = distance_m(a, b)
            if jam and jam[i]:
                jam_t += d / max(0.3, jam[i])
            else:
                free += d / max(0.3, limits[i])
        reply["free_time"], reply["jam_time"] = free, jam_t
    return reply


# ---------------------------------------------------------------- TomTom (speed limits + live traffic)

def tomtom_key():
    try:
        with open(TOMTOM_KEY_FILE) as f:
            return f.read().strip() or None
    except OSError:
        return None


def tomtom_get(path_and_query, key, timeout=25):
    """GET from api.tomtom.com. The key goes to curl on stdin, so it never shows in a process list."""
    url = "https://api.tomtom.com%s&key=%s" % (path_and_query, urllib.parse.quote(key, safe=""))
    try:
        p = subprocess.run(
            ["curl", "-sS", "--max-time", str(timeout), "-A", USER_AGENT, "-w", "\n%{http_code}", "-K", "-"],
            input='url = "%s"\n' % url, capture_output=True, text=True, timeout=timeout + 5)
    except subprocess.TimeoutExpired:
        p = None
    if p is None or p.returncode != 0:
        raise NetworkError("Couldn't reach TomTom. Check the internet connection.")
    body, _, code = p.stdout.rpartition("\n")
    code = int(code) if code.strip().isdigit() else 0
    if code in (401, 403):
        raise TomTomKeyError("TomTom didn't accept the API key.")
    if code == 429:
        raise NetworkError("TomTom's free request limit is used up for now.")
    try:
        data = json.loads(body)
    except ValueError:
        data = {}
    if code != 200:
        detail = (data.get("detailedError") or {}).get("message") or (data.get("error") or {}).get("description")
        raise NetworkError("TomTom couldn't plan this route%s." % (" (%s)" % detail if detail else ""))
    return data


def tomtom_route_path(a, b):
    return ("/routing/1/calculateRoute/%.6f,%.6f:%.6f,%.6f/json?traffic=true&travelMode=car&routeType=fastest"
            "&sectionType=traffic&sectionType=speedLimit&routeRepresentation=polyline&computeTravelTimeFor=all") % (
        a[0], wrap_lon(a[1]), b[0], wrap_lon(b[1]))


def tomtom_car_route(a, b, key):
    """Road points, speed limit per segment (m/s), traffic speed per segment (m/s or None),
    the traffic sections to draw, and a summary of the delay."""
    r = tomtom_get(tomtom_route_path(a, b), key)["routes"][0]
    road = [[p["latitude"], p["longitude"]] for leg in r["legs"] for p in leg["points"]]
    n = len(road) - 1
    if n < 1:
        raise NetworkError("TomTom sent back an empty route.")
    dist = [distance_m(p, q) for p, q in zip(road, road[1:])]
    sections = [s for s in r.get("sections", [])
                if isinstance(s.get("startPointIndex"), int) and isinstance(s.get("endPointIndex"), int)]
    span = lambda s: range(max(0, min(n, s["startPointIndex"])), max(0, min(n, s["endPointIndex"])))

    limits = [None] * n
    for s in sections:
        kmh = s.get("maxSpeedLimitInKmh")
        if s.get("sectionType") == "SPEED_LIMIT" and kmh:
            for i in span(s):
                limits[i] = kmh / 3.6
    # Segments TomTom gave no limit for take the nearest known one.
    summary = r.get("summary", {})
    fallback = summary.get("lengthInMeters", 0) / max(1, summary.get("noTrafficTravelTimeInSeconds")
                                                      or summary.get("travelTimeInSeconds") or 1) or 50 / 3.6
    last = None
    for i in range(n):
        limits[i] = last = limits[i] or last
    last = None
    for i in reversed(range(n)):
        limits[i] = last = limits[i] or last
    limits = [max(5 / 3.6, v or fallback) for v in limits]

    jam = [None] * n
    jams = []
    for s in sections:
        if s.get("sectionType") != "TRAFFIC":
            continue
        idx = list(span(s))
        if not idx:
            continue
        length = sum(dist[i] for i in idx)
        delay = s.get("delayInSeconds") or 0
        if s.get("effectiveSpeedInKmh"):
            v = s["effectiveSpeedInKmh"] / 3.6
        else:
            free = sum(dist[i] / limits[i] for i in idx)
            v = length / (free + delay) if free + delay > 0 else None
        if not v:
            continue
        v = max(3 / 3.6, v)
        for i in idx:
            jam[i] = min(v, limits[i])
        # Only stretches that really slow you down are counted and drawn red
        # (TomTom also reports e.g. road works where traffic still flows at the limit).
        limit_here = length / max(1e-9, sum(dist[i] / limits[i] for i in idx))
        if not (delay > 0 or s.get("simpleCategory") == "JAM" or v < 0.8 * limit_here):
            continue
        jams.append({"points": simplify(road[idx[0]:idx[-1] + 2], 80), "kmh": round(v * 3.6),
                     "delay": delay, "length": round(length),
                     "category": s.get("simpleCategory") or "JAM"})
    traffic = {
        "source": "TomTom", "delay": summary.get("trafficDelayInSeconds", 0), "sections": len(jams),
        # For checking TomTom's reply: what came back, and how many limits were read.
        "limit_sections": sum(1 for s in sections if s.get("sectionType") == "SPEED_LIMIT" and s.get("maxSpeedLimitInKmh")),
        "section_types": sorted({str(s.get("sectionType")) for s in r.get("sections", [])}),
    }
    return road, limits, jam, jams, traffic


def act_settings(body):
    if "tomtom_key" not in body:
        raise ValueError("Nothing to change")
    key = str(body.get("tomtom_key") or "").strip()
    if not key:
        try:
            os.remove(TOMTOM_KEY_FILE)
        except OSError:
            pass
        return {"traffic": False}
    if not re.fullmatch(r"[A-Za-z0-9_\-]{16,128}", key):
        raise ValueError("That doesn't look like a TomTom API key. Copy it again from my.tomtom.com.")
    try:   # try it on a short route in Lugano before saving it
        tomtom_get(tomtom_route_path([46.0040, 8.9510], [46.0109, 8.9582]), key)
    except TomTomKeyError:
        raise ValueError("TomTom didn't accept this key. Check that you copied all of it, and that the key "
                         "has the Routing API enabled on my.tomtom.com.")
    os.makedirs(CONFIG_DIR, exist_ok=True)
    fd = os.open(TOMTOM_KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(key)
    return {"traffic": True}


def act_route(body):
    a, b = check_point(body.get("from")), check_point(body.get("to"))
    mode = body.get("mode")
    note = None
    key = tomtom_key() if mode == "car" else None
    if key:
        try:
            road, limits, jam, jams, traffic = tomtom_car_route(a, b, key)
            return remember_route(unwrap([a] + road + [b]), [limits[0]] + limits + [limits[-1]], "road", None,
                                  jam=[None] + jam + [None], jams=jams, traffic=traffic)
        except TomTomKeyError:
            note = "TomTom didn't accept the saved key, so this route has no live traffic. Check the key under Live traffic."
        except (NetworkError, KeyError, IndexError, TypeError, ValueError) as e:
            note = "No live traffic for this route (%s) – using OpenStreetMap speeds instead." % (
                str(e).rstrip(".") if isinstance(e, NetworkError) else "TomTom sent something unexpected")
    if mode in PROFILES:
        url = ("https://routing.openstreetmap.de/%s/route/v1/driving/%.6f,%.6f;%.6f,%.6f"
               "?overview=full&geometries=geojson&annotations=speed") % (
            PROFILES[mode], wrap_lon(a[1]), a[0], wrap_lon(b[1]), b[0])
        try:
            data = fetch_json(url)
            snaps = [w.get("distance", 0) for w in data.get("waypoints", [])]
            if data.get("code") == "Ok" and data.get("routes") and max(snaps or [0]) <= SNAP_LIMIT_M:
                r = data["routes"][0]
                road = [[c[1], c[0]] for c in r["geometry"]["coordinates"]]
                limits = None
                if mode == "car":
                    # The route service drives at 80% of each road's posted limit, so dividing
                    # gives the limit back (on roads without a posted limit: a typical speed).
                    speeds = [s for leg in r["legs"] for s in leg.get("annotation", {}).get("speed", [])]
                    if speeds and len(speeds) == len(road) - 1:
                        limits = [max(5 / 3.6, s / ROUTER_SPEED_SHARE) for s in speeds]
                        limits = [limits[0]] + limits + [limits[-1]]   # the bits to and from the road
                return remember_route(unwrap([a] + road + [b]), limits, "road", note)
            note = "There's no road route between these spots, so the trip goes in a straight line."
        except NetworkError:
            note = "The route service didn't answer, so the trip goes in a straight line."
    return remember_route(great_circle(a, b), None, "straight", note)


def short_place(display_name):
    return ", ".join((display_name or "").split(", ")[:3]) or None


def search(q):
    q = q.strip()[:200]
    if not q:
        return []
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": q, "format": "jsonv2", "limit": 6})
    return [{"name": r.get("display_name"), "label": short_place(r.get("display_name")),
             "at": [float(r["lat"]), float(r["lon"])]} for r in fetch_json(url)]


def reverse(point):
    url = "https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode(
        {"lat": "%.6f" % point[0], "lon": "%.6f" % point[1], "format": "jsonv2", "zoom": 18})
    data = fetch_json(url)
    return short_place(data.get("display_name")) if isinstance(data, dict) else None


def status_payload(have=None):
    """`have` is the trip id the page already has; its long arrays aren't sent again."""
    device = find_device()
    with lock:
        trip = state["trip"]
        public_trip = None
        if trip:
            public_trip = {k: trip[k] for k in ("total", "interval", "duration", "started", "label")}
            public_trip["id"] = repr(trip["started"])
            if have != public_trip["id"]:
                public_trip.update(
                    points=[[round(p[0], 6), round(p[1], 6)] for p in trip["points"]],
                    cum=[round(c, 1) for c in trip["cum"]],
                    kmh=trip["kmh"], limit=trip["limit"], jam=trip.get("jam"), jams=trip.get("jams") or [])
        return {
            "ok": True,
            "device": device,
            "position": current_position(),
            "label": state["label"],
            "trip": public_trip,
            "notice": state["notice"],
            "traffic": tomtom_key() is not None,
            "backend": BACKEND,
            "now": time.time(),
        }


def watch_trips():
    """Pin the destination when a trip ends, so the phone stays there.

    If the phone is unplugged by then, that's fine: it finishes the route by itself and stays
    at the last waypoint, which is the destination.
    """
    while True:
        time.sleep(1.0)
        with lock:
            trip = state["trip"]
            if not trip:
                continue
            remaining_s = trip["duration"] - (time.time() - trip["started"])
            if remaining_s > 2.0:
                continue
            end = [trip["points"][-1][0], wrap_lon(trip["points"][-1][1])]
            state.update(position=end, label=trip.get("label"), trip=None)
            save_state()
        if not find_device()["found"]:
            print("  Trip finished while the iPhone is unplugged; it stays at the destination by itself.", flush=True)
            continue
        try:
            device_set(end)
            print("  Trip finished, pinned the destination.", flush=True)
        except DeviceError as e:
            print("  Trip finished; pinning the destination didn't work (%s). "
                  "The phone stays at the end of the route by itself." % e, flush=True)


# ---------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    server_version = "FakeGPS/1.0"

    def log_message(self, fmt, *args):
        if self.path.startswith("/api/status"):
            return
        sys.stderr.write("%s\n" % (fmt % args))

    def allowed(self):
        if self.headers.get("Host", "") not in ALLOWED_HOSTS:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin in ALLOWED_ORIGINS

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def handle_errors(self, fn):
        try:
            result = fn()
            if isinstance(result, dict):
                result.setdefault("ok", True)
            return self.send(200, result)
        except ValueError as e:
            return self.send(400, {"ok": False, "error": str(e)})
        except (DeviceError, NetworkError) as e:
            return self.send(502, {"ok": False, "error": str(e)})
        except Exception as e:  # keep the server alive and show the reason on the page
            return self.send(500, {"ok": False, "error": "Unexpected error: %s" % e})

    def do_GET(self):
        if not self.allowed():
            return self.send(403, {"ok": False, "error": "Forbidden"})
        url = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(url.query)
        if url.path in ("/", "/index.html"):
            try:
                with open(os.path.join(HERE, "web", "index.html"), "rb") as f:
                    page = f.read()
            except OSError as e:
                print("Couldn't read the page: %r" % e, file=sys.stderr, flush=True)
                hint = ""
                if isinstance(e, PermissionError):
                    hint = ("<p>macOS blocked Terminal from reading the Desktop folder. Open System Settings &gt; "
                            "Privacy &amp; Security &gt; Files and Folders &gt; Terminal, turn on "
                            "<b>Desktop Folder</b>, then close Terminal and double-click "
                            "<b>Open Fake GPS.command</b> again.</p>")
                msg = "<h1>Fake GPS couldn't load its page</h1><p>%s</p>%s" % (
                    str(e).replace("<", "&lt;"), hint)
                return self.send(500, msg.encode(), "text/html; charset=utf-8")
            return self.send(200, page, "text/html; charset=utf-8")
        if url.path == "/api/status":
            return self.handle_errors(lambda: status_payload(query.get("have", [None])[0]))
        if url.path == "/api/search":
            return self.handle_errors(lambda: {"results": search(query.get("q", [""])[0])})
        if url.path == "/api/reverse":
            return self.handle_errors(lambda: {"label": reverse(
                check_point([query.get("lat", [""])[0], query.get("lon", [""])[0]]))})
        return self.send(404, {"ok": False, "error": "Not found"})

    def do_POST(self):
        if not self.allowed():
            return self.send(403, {"ok": False, "error": "Forbidden"})
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self.send(415, {"ok": False, "error": "Send JSON"})
        actions = {"/api/set": act_set, "/api/trip": act_trip, "/api/stop": act_stop,
                   "/api/clear": act_clear, "/api/route": act_route, "/api/settings": act_settings}
        action = actions.get(urllib.parse.urlsplit(self.path).path)
        if not action:
            return self.send(404, {"ok": False, "error": "Not found"})
        length = int(self.headers.get("Content-Length") or 0)
        if length > 1_000_000:
            return self.send(413, {"ok": False, "error": "Too big"})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self.send(400, {"ok": False, "error": "Bad JSON"})
        return self.handle_errors(lambda: action(body))


def log_to_file():
    """Windows: keep what this window prints in a log file too (on the Mac the launcher does it)."""
    if sys.platform != "win32":
        return
    # The Windows console can't print every character; replace those instead of crashing.
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(Exception):
            stream.reconfigure(errors="replace")
    folder = os.path.join(os.environ.get("LOCALAPPDATA") or CONFIG_DIR, "Fake GPS")
    with contextlib.suppress(OSError):
        os.makedirs(folder, exist_ok=True)
        log = open(os.path.join(folder, "fake-gps.log"), "a", encoding="utf-8", buffering=1)

        class Tee:
            def __init__(self, stream):
                self.stream = stream

            def write(self, text):
                self.stream.write(text)
                with contextlib.suppress(Exception):
                    log.write(text)
                return len(text)

            def flush(self):
                self.stream.flush()

        sys.stdout, sys.stderr = Tee(sys.stdout), Tee(sys.stderr)


def main():
    log_to_file()
    load_state()
    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        print("Fake GPS already seems to be running. Opening " + URL)
        webbrowser.open(URL)
        return
    threading.Thread(target=watch_trips, daemon=True).start()
    print("Fake GPS map: " + URL)
    print("Phone backend: %s." % ("Xcode devicectl" if BACKEND == "devicectl" else "pymobiledevice3"))
    print("Keep this window open while you use the map. Press Ctrl+C to stop.", flush=True)
    if helper:
        helper.ensure_running()   # starts watching for the iPhone
    if "--no-browser" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(URL)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        if helper:
            helper.stop()
        print("\nStopped. The iPhone keeps its current fake location.")


if __name__ == "__main__":
    main()
