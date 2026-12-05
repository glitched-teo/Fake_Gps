#!/usr/bin/env python3
"""Phone helper for computers without Xcode, such as Windows (pymobiledevice3).

server.py starts this as a child process, under a Python that has pymobiledevice3 installed.
It talks to the iPhone's CoreDevice location service, the same one Xcode's `devicectl` uses
on a Mac, so the phone behaves the same way: a location stays after the cable is unplugged,
and the phone plays trips by itself. No administrator rights are needed.

pymobiledevice3 allows one tunnel per process, and a broken one can't be reopened. So after an
error with an open connection this process exits, and server.py starts a fresh one.

Protocol, one JSON object per line:
  stdin:  {"id": 1, "cmd": "set", "lat": 46.0, "lon": 8.95}
          {"id": 2, "cmd": "route", "interval": 1.0, "speed": 20.0, "waypoints": [[lat, lon], ...]}
          {"id": 3, "cmd": "clear"}
          {"cmd": "quit"}                       (or end of input: the server has gone)
  stdout: {"id": 1, "ok": true}
          {"id": 1, "ok": false, "error": "..."}
          {"event": "devices", "devices": [{"udid": "...", "name": "...", "trusted": true}], "error": null}
          {"event": "session", "open": true, "udid": "..."}
"""

import asyncio
import contextlib
import json
import os
import sys
import threading

# The protocol gets its own copy of stdout; anything the library prints goes to stderr.
PROTO = os.fdopen(os.dup(sys.stdout.fileno()), "w", buffering=1)
sys.stdout = sys.stderr

from pymobiledevice3 import usbmux  # noqa: E402
from pymobiledevice3.exceptions import AlreadyMountedError  # noqa: E402
from pymobiledevice3.lockdown import create_using_usbmux  # noqa: E402
from pymobiledevice3.remote.core_device.location_service import LocationService  # noqa: E402
from pymobiledevice3.remote.userspace_tunnel import UserspaceRsdTunnel  # noqa: E402
from pymobiledevice3.services.mobile_image_mounter import auto_mount  # noqa: E402

# The phone's CoreDevice location feature and its actions (as used by Xcode's devicectl).
FEATURE = "com.apple.coredevice.feature.simulatelocation"
ACTION = "com.apple.coredevice.action."
LOCATION_SERVICE = LocationService.SERVICE_NAME

OPEN_TIMEOUT = 240     # first time after a phone restart: downloads and mounts the developer disk image
COMMAND_TIMEOUT = 30
WANTED = os.environ.get("FAKEGPS_DEVICE")
devices = []           # the last list sent to the server
session_udid = None    # the phone the open connection goes to
inbox = None           # commands from the server (set up in main)
LOST = "__lost__"      # put in the inbox when the connected phone is unplugged


def send(obj):
    PROTO.write(json.dumps(obj) + "\n")
    PROTO.flush()


def describe(e):
    # CoreDevice errors carry a readable reason; the rest of the message is a long binary dump.
    text = str(e)
    if "NSDebugDescription" in text or "NSLocalizedDescription" in text:
        for key in ("NSLocalizedDescription", "NSDebugDescription"):
            marker = "'%s': '" % key
            if marker in text:
                return text.split(marker, 1)[1].split("'", 1)[0][:300]
    return (text.strip() or type(e).__name__)[:300]


async def watch_devices():
    """Tell the server which iPhones are plugged in, whenever that changes."""
    global devices
    names = {}
    last = None
    while True:
        found, error = [], None
        try:
            for d in await usbmux.list_devices():
                if not d.is_usb:
                    continue
                if names.get(d.serial) is None:
                    try:
                        lockdown = await create_using_usbmux(d.serial, autopair=False, connection_type=d.connection_type)
                        names[d.serial] = lockdown.short_info.get("DeviceName") or "iPhone"
                        with contextlib.suppress(Exception):
                            await lockdown.close()
                    except Exception:
                        names[d.serial] = None   # plugged in but not trusted yet
                found.append({"udid": d.serial, "name": names[d.serial], "trusted": names[d.serial] is not None})
        except Exception as e:
            error = "Can't talk to Apple's iPhone service (%s)." % describe(e)
        devices = found
        if session_udid is not None and error is None and session_udid not in [d["udid"] for d in found]:
            # The phone with the open connection was unplugged: that connection is dead. Exit, so the
            # next command (after plugging back in) gets a fresh process and a fresh connection.
            inbox.put_nowait(LOST)
        payload = {"event": "devices", "devices": found, "error": error}
        if payload != last:
            send(payload)
            last = payload
        await asyncio.sleep(2)


def offers_location(rsd):
    return LOCATION_SERVICE in ((rsd.peer_info or {}).get("Services") or {})


class Session:
    """One open connection to the phone's CoreDevice location service."""

    def __init__(self, udid):
        self.udid = udid
        self.stack = contextlib.AsyncExitStack()
        self.service = None

    async def open(self):
        rsd = await self.stack.enter_async_context(UserspaceRsdTunnel(serial=self.udid))
        if not offers_location(rsd):
            # The service comes with the developer disk image, which a phone restart unmounts.
            # Mount it, then reconnect so the phone lists the service.
            with contextlib.suppress(AlreadyMountedError):
                await auto_mount(rsd)
            await self.stack.aclose()
            self.stack = contextlib.AsyncExitStack()
            rsd = await self.stack.enter_async_context(UserspaceRsdTunnel(serial=self.udid))
            if not offers_location(rsd):
                raise RuntimeError("The iPhone doesn't offer location simulation. "
                                   "Check that Developer Mode is on (Settings > Privacy & Security).")
        self.service = await self.stack.enter_async_context(LocationService(rsd))
        global session_udid
        session_udid = self.udid
        send({"event": "session", "open": True, "udid": self.udid})

    async def invoke(self, action, input_):
        return await self.service.invoke(FEATURE, input_, action_identifier=ACTION + action)

    async def close(self):
        with contextlib.suppress(Exception):
            await asyncio.wait_for(self.stack.aclose(), 10)


def pick_device():
    usable = [d for d in devices if d["trusted"] and (not WANTED or WANTED in (d["udid"], d["name"]))]
    if usable:
        return usable[0]["udid"]
    if any(not d["trusted"] for d in devices):
        raise RuntimeError("Unlock the iPhone and tap Trust, then try again.")
    raise RuntimeError("No iPhone found. Plug it in with the cable and unlock it.")


def request(msg):
    """The CoreDevice action and its input for one command from the server."""
    cmd = msg.get("cmd")
    if cmd == "set":
        return "setsimulatedlocation", {"latitude": float(msg["lat"]), "longitude": float(msg["lon"])}
    if cmd == "route":
        return "startlocationsimulation", {
            "pacing": {"interval": {"_0": float(msg["interval"])}},
            "speed": float(msg["speed"]),
            "waypoints": [{"latitude": float(p[0]), "longitude": float(p[1])} for p in msg["waypoints"]],
        }
    if cmd == "clear":
        return "clearsimulatedlocation", {}
    raise RuntimeError("Unknown command %r" % cmd)


async def main():
    global inbox
    loop = asyncio.get_running_loop()
    inbox = asyncio.Queue()

    def read_stdin():   # a thread: reading pipes with asyncio isn't portable to Windows
        for line in sys.stdin:
            loop.call_soon_threadsafe(inbox.put_nowait, line)
        loop.call_soon_threadsafe(inbox.put_nowait, None)

    threading.Thread(target=read_stdin, daemon=True).start()
    watcher = asyncio.create_task(watch_devices())
    session = None
    exit_code = 0
    try:
        while True:
            line = await inbox.get()
            if line is None:
                break
            if line == LOST:
                send({"event": "session", "open": False, "udid": session_udid})
                exit_code = 4
                break
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("cmd") == "quit":
                break
            rid = msg.get("id")
            try:
                action, input_ = request(msg)
                if session is None:
                    session = Session(pick_device())
                    await asyncio.wait_for(session.open(), OPEN_TIMEOUT)
                await asyncio.wait_for(session.invoke(action, input_), COMMAND_TIMEOUT)
                send({"id": rid, "ok": True})
            except Exception as e:
                send({"id": rid, "ok": False, "error": describe(e)})
                if session is not None:
                    # The connection may be broken; only a fresh process can open a new one.
                    exit_code = 3
                    break
    finally:
        watcher.cancel()
        if session is not None:
            await session.close()
    return exit_code


if __name__ == "__main__":
    code = asyncio.run(main())
    PROTO.flush()
    os._exit(code)
