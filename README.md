# Fake GPS

A map on your Mac or Windows PC that sets where your iPhone thinks it is. Click a spot to jump there, or
drive there along real roads at each road's speed limit. With a free TomTom key, the trip also
slows down in live traffic jams.

Every app on the phone sees the fake location, including Apple Maps, Find My and WhatsApp live
location. Nothing is installed on the iPhone: the computer controls it over the cable, through
Xcode's `devicectl` tool on a Mac, or through [pymobiledevice3](https://github.com/doronz88/pymobiledevice3)
on Windows.

- **Jump**: move the phone to any spot instantly.
- **Trips**: walk, bike, drive or fly there. Car trips follow each road's speed limit.
- **Live traffic** (optional, TomTom): jams on the route are drawn in red and slow the trip down to the traffic's real speed.
- **Your real location** (from the computer's location) shows on the map, and trips can start from it.
- **Stop** a trip wherever the dot is, or **go back to your real location** at any time.
- Once a trip has started, the cable can be unplugged: the phone keeps moving on its own and stays at the destination.

## Quick start (no experience needed)

You don't need to know how to program. You install one or two free apps, download this
project, and from then on you double-click one file to open the map.

A few words you'll see:

- **Python**: a free program that runs the code behind the map. A Mac already has it. On
  Windows you install it once, and you never have to open it yourself.
- **The black window**: when you open the map, a window full of text appears (Terminal on a
  Mac, Command Prompt on Windows). It's the map's engine. Leave it open while you use the map,
  and don't type in it.
- **Developer Mode**: a switch in the iPhone's settings that lets a computer set its location.
  It's off until you turn it on.

### On a Mac

**Once:**

1. **Install Xcode**, Apple's free app for developers, from the App Store. It's a big download,
   so give it time. Open it once and let it finish installing its extra parts.
2. **Download this project**: on its GitHub page, click the green **Code** button, then
   **Download ZIP**. Double-click the ZIP in your Downloads folder to unzip it, and move the
   folder somewhere you'll find it again, like Documents.
3. **Connect the iPhone** with its cable. Unlock it, and when it asks **Trust This Computer?**,
   tap **Trust** and enter your passcode.
4. **Make Developer Mode appear**: in Xcode, open the menu **Window → Devices and Simulators**
   and click your iPhone in the list. Wait a minute.
5. **Turn Developer Mode on**: on the iPhone, go to **Settings → Privacy & Security**, scroll to
   the bottom, tap **Developer Mode** and turn it on. The iPhone restarts. When it's back on,
   tap **Turn On** to confirm.

**Every time:**

1. Plug in the iPhone and unlock it.
2. Open the project folder, then the **Map** folder, and double-click **Open Fake GPS.command**.
   - The first time, macOS may refuse to open it because it came from the internet. Open
     **System Settings → Privacy & Security**, scroll down, click **Open Anyway** next to the
     message about "Open Fake GPS.command", then double-click the file again.
   - If macOS asks to let Terminal access a folder (Desktop, Documents or Downloads), click **Allow**.
3. A black window opens, then the map opens in your browser. When the browser asks to use
   your location, click **Allow**.

### On Windows

**Once:**

1. **Download this project**: on its GitHub page, click the green **Code** button, then
   **Download ZIP**. In your Downloads folder, right-click the ZIP, choose **Extract All…**,
   then **Extract**. From now on use the extracted folder, not the ZIP.
2. **Install Python** from [python.org/downloads](https://www.python.org/downloads/): click the
   yellow **Download Python** button and open the file you get. On the installer's first
   screen, **tick "Add python.exe to PATH"** at the bottom, then click **Install Now**.
3. **Install Apple Devices**, Apple's app that lets Windows talk to iPhones: open the
   **Microsoft Store**, search for **Apple Devices**, and click **Get**. If you already have
   iTunes, that works too.
4. **Connect the iPhone** with its cable. Unlock it, and when it asks **Trust This Computer?**,
   tap **Trust** and enter your passcode.
5. **Set up the map**: open the extracted folder, then the **Map** folder, and double-click
   **Open Fake GPS (Windows).bat**. The first time, it sets itself up, which takes a minute or
   two. When the map opens in your browser, it's done.
   - If Windows says it protected your PC, click **More info**, then **Run anyway**.
6. **Turn Developer Mode on**: on the iPhone, go to **Settings → Privacy & Security**, scroll to
   the bottom, tap **Developer Mode** and turn it on. If it isn't there, double-click
   **Show Developer Mode (Windows).bat** in the Map folder and look again. The iPhone restarts.
   When it's back on, tap **Turn On** to confirm.

**Every time:**

1. Plug in the iPhone and unlock it.
2. Double-click **Open Fake GPS (Windows).bat** in the Map folder.
3. A black window opens, then the map opens in your browser. When the browser asks to use
   your location, click **Allow**.

### Using the map

1. Click anywhere on the map, or type a place in the search box and press **Enter**.
2. Press **Jump there now** to appear there straight away. Or choose **Walk**, **Bike**,
   **Car** or **Plane** and press **Go there** to travel there.
3. Once you've jumped or started a trip, you can unplug the iPhone and close the black window.
   The iPhone stays at the fake spot, and keeps traveling on its own.
4. To show your real location again, open the map and press **Back to my real location**, or
   simply restart the iPhone.

For live traffic jams on car trips, see [Live traffic](#live-traffic-optional) below. If
something doesn't work, see [Troubleshooting](#troubleshooting).

---

The rest of this README is the detailed reference: the same setup in short, how it works,
and what to do when something goes wrong.

## Requirements

| | Mac | Windows |
|---|---|---|
| System | macOS with **Xcode 27** (tested with `devicectl` 642.16) | Windows 10 or 11 |
| Python | The one that comes with macOS (`/usr/bin/python3`). No packages to install. | **Python 3.10 or newer** from [python.org](https://www.python.org/downloads/), with "Add python.exe to PATH" ticked. The launcher installs pymobiledevice3 by itself. |
| iPhone drivers | Built in | The **Apple Devices** app from the Microsoft Store (or iTunes) |
| Admin rights | No | No |

Both need an iPhone connected by cable, trusted by the computer, with **Developer Mode** on
(tested on iOS 27.2.1), and an internet connection for map tiles, search and routes.

## One-time iPhone setup

1. Connect the iPhone to the computer with a cable, unlock it and tap **Trust**.
2. Make the phone show its Developer Mode switch, which stays hidden until a developer tool has seen the phone:
   - **Mac:** open Xcode once with the phone connected (**Window → Devices and Simulators**).
   - **Windows:** start the map once (below), then double-click `Map/Show Developer Mode (Windows).bat`
     (or run `.venv\Scripts\pymobiledevice3 amfi reveal-developer-mode` in the `Map` folder).
3. On the iPhone: **Settings → Privacy & Security → Developer Mode**, turn it on, and confirm after the restart.

## Start the map

**Mac:** double-click **`Map/Open Fake GPS.command`**. The first time, macOS may ask to let
Terminal access files in the Desktop folder: click **Allow**.

**Windows:** double-click **`Map/Open Fake GPS (Windows).bat`**. The first time it sets itself
up, which takes a minute or two: it creates a Python environment in `Map/.venv` and installs
pymobiledevice3 there.

A window opens, then the map opens in your browser at <http://127.0.0.1:8765>. Keep the window
open while you use the map. Closing it stops the map, but the phone keeps its current fake
location. The browser will ask to use your location; allow it to see your real location on the map.

From a terminal instead: `python3 Map/server.py` (Mac), or `Map\.venv\Scripts\python Map\server.py` (Windows).

Don't open `Map/web/index.html` directly from Finder or Explorer. The page needs the server, and
the map tiles are blocked for pages opened from a file.

## Using it

- **Pick a spot:** click anywhere on the map, or search a place and press Enter.
- **Jump there now** moves the phone instantly.
- **Go there** starts a trip from where the phone currently shows, or from your real location.
  - Choose **Walk**, **Bike**, **Car** or **Plane**. Walk, bike and car follow roads; plane flies the great-circle path.
  - **Car** follows each road's speed limit by default. Set **Drive at … % of the limit**, or untick **Follow speed limits** to use one fixed speed.
  - While driving, the panel shows the current speed, the road's limit and whether you're in traffic.
- **Stop here** freezes the phone where the dot is.
- **Back to my real location** turns the fake location off. It asks first, because anyone you
  share your location with will see where you really are.

Restarting the iPhone also brings back the real location.

### Live traffic (optional)

1. Create a free account at [my.tomtom.com](https://my.tomtom.com/) (no credit card).
2. Create an API key with only the **Routing API** ticked. Leave **Domain whitelisting off**:
   the requests come from your computer, not from a website, so a whitelist would block them.
3. On the map: **Live traffic → Add TomTom key**, paste the key, **Save key**. The map tries
   the key with TomTom before saving it.

With a key, car routes come from TomTom: real speed limits, and red stretches where traffic is
slow. The traffic is a snapshot taken when you press **Go there**. The free plan covers 20,000
route requests a month, and each spot you pick by car uses one.

## How it works

```
Browser (web/index.html)  ──HTTP──▶  server.py on 127.0.0.1:8765  ──▶  Mac:     xcrun devicectl          ──cable──▶  iPhone
   Leaflet map, panel                   routes, trip timing, state       Windows: phone_helper.py
                                        │                                         (pymobiledevice3)
                                        ├─ OpenStreetMap: search (Nominatim), routes and road speeds
                                        └─ TomTom (optional): speed limits and live traffic
```

Both backends talk to the same service on the phone, CoreDevice's location service
(`com.apple.coredevice.locationservice`), with the same three requests:

| Request | Input | Used for |
|---|---|---|
| `com.apple.coredevice.action.setsimulatedlocation` | `{latitude, longitude}` | Jump, Stop, pinning the destination |
| `com.apple.coredevice.action.startlocationsimulation` | `{pacing: {interval: {_0: seconds}}, speed, waypoints: [{latitude, longitude}, …]}` | Trips |
| `com.apple.coredevice.action.clearsimulatedlocation` | `{}` | Back to the real location |

- **Mac:** `devicectl device simulate location coordinate | route | clear` sends these.
- **Windows:** `phone_helper.py` sends them through pymobiledevice3, over a tunnel it builds
  without admin rights. It keeps the connection open so commands are quick, and after a phone
  restart it mounts the developer disk image first, which needs the internet once.
- A location set this way stays after the cable is unplugged, and the phone plays the route
  itself, which is why trips keep going unplugged. (pymobiledevice3's other location API, the
  DVT `simulate-location`, only lasts while its connection stays open, so it isn't used.)
- **Timing.** The phone's route player moves to the next waypoint once per tick: even a very
  short segment costs a full tick. So the server places waypoints **one tick apart in time**,
  farther apart on fast roads and closer together on slow ones. That sets the phone's speed
  road by road, and keeps the dot on the page in sync with the phone. Long trips use longer
  ticks so that at most about 2,000 waypoints are sent.
- **Speed limits without TomTom.** The OpenStreetMap car router plans at 80% of each road's
  posted limit, so dividing its per-road speed by 0.8 gives the limit back. Where a road has no
  posted limit, that's a typical speed for the road type.
- **End of a trip.** If the phone is connected, the server pins the destination about two seconds
  before arrival. Unplugged, the phone stays at the last waypoint by itself.

### Files

| Path | What it is |
|---|---|
| `Map/Open Fake GPS.command` | Mac launcher. Logs to `~/Library/Logs/fake-gps.log`. |
| `Map/Open Fake GPS (Windows).bat` | Windows launcher: sets up `Map/.venv` the first time, then starts the server. Logs to `%LOCALAPPDATA%\Fake GPS\fake-gps.log`. |
| `Map/Show Developer Mode (Windows).bat` | Windows: makes the iPhone show its Developer Mode switch. |
| `Map/server.py` | The local server: plans routes, times trips, picks the backend. Python standard library only. |
| `Map/phone_helper.py` | Windows backend: talks to the phone through pymobiledevice3. Started by the server. |
| `Map/web/index.html` | The map page: Leaflet, OpenStreetMap tiles, the side panel. |
| `Map/state.json` | Where the phone currently is (written at run time, not in git). |
| `Map/.venv/` | Windows: the Python environment with pymobiledevice3 (created by the launcher, not in git). |
| `Fake GPS.xcodeproj`, `Fake GPS/` | An empty iOS app from the first attempt (Xcode's *Simulate Location*). Not used. |

### Server API

All endpoints are on `127.0.0.1` only. POST bodies must be JSON.

| Endpoint | What it does |
|---|---|
| `GET /api/status` | Phone connection, current fake position, active trip, traffic on/off. |
| `GET /api/search?q=` | Place search (Nominatim). |
| `GET /api/reverse?lat=&lon=` | Name of a spot (Nominatim). |
| `POST /api/route` `{from, to, mode}` | Plans a route (`walk`, `bike`, `car`, `straight`) and returns its id, shape, times and traffic. |
| `POST /api/trip` `{route_id, mode, factor \| speed, label}` | Starts a trip on a planned route, at the limits (`factor` = share of the limit) or at a fixed `speed` in m/s. |
| `POST /api/stop` | Stops the trip where the phone is. |
| `POST /api/set` `{at, label}` | Jumps to `[lat, lon]`. |
| `POST /api/clear` | Back to the real location. |
| `POST /api/settings` `{tomtom_key}` | Saves (or, with `""`, removes) the TomTom key. |

### Settings

| Environment variable | Default | Use |
|---|---|---|
| `FAKEGPS_PORT` | `8765` | Port for the map. |
| `FAKEGPS_DEVICE` | first paired iPhone | UDID or name of the iPhone to use, if several are paired. |
| `FAKEGPS_BACKEND` | `devicectl` on a Mac with Xcode, else `pymobiledevice3` | Force a backend, e.g. to try the Windows backend on a Mac. |
| `FAKEGPS_HELPER_PYTHON` | the Python running the server | The Python that runs `phone_helper.py` (it needs pymobiledevice3). |

To try the Windows backend on a Mac:

```bash
cd Map && uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python pymobiledevice3
FAKEGPS_BACKEND=pymobiledevice3 .venv/bin/python server.py
```

## Privacy

- The server listens only on `127.0.0.1` and refuses requests from other sites, so nothing on
  your network or the web can move your phone.
- The TomTom key is saved outside this folder, so it never ends up in git: in
  `~/Library/Application Support/Fake GPS/tomtom-key.txt` on a Mac (readable only by you), or
  `%APPDATA%\Fake GPS\tomtom-key.txt` on Windows. It's never sent back to the
  page, and it's passed to `curl` on stdin so it doesn't show in the process list.
- Searching sends what you type to OpenStreetMap's Nominatim. Planning a route sends its start
  and destination to `routing.openstreetmap.de`, or to TomTom for car routes when a key is
  saved. When a trip starts from your real location, that location is the start.
- Your real location (from the browser) stays in the page, except as the start of a route.

## Troubleshooting

| Problem | Fix |
|---|---|
| Page says **Server stopped** | Double-click `Open Fake GPS.command` again and keep its window open. |
| "Access blocked" map tiles | The page was opened from Finder. Use the launcher instead. |
| Blank page from the launcher | Allow Terminal to access the Desktop folder (System Settings → Privacy & Security → Files and Folders → Terminal), then start again. The log is in `~/Library/Logs/fake-gps.log`. |
| **Plug in the iPhone** / **No iPhone found** | Connect the cable, unlock the phone, check `xcrun devicectl list devices`. |
| Real location not shown | Allow location for the page in Chrome, and for Chrome in System Settings → Privacy & Security → Location Services. |
| "TomTom didn't accept the key" | Copy the key value, not its ID, and make sure the key has the Routing API. |
| Windows: "Apple's iPhone service isn't running" | Install the **Apple Devices** app from the Microsoft Store, then plug the iPhone in again. |
| Windows: "Python isn't installed" | Install Python from python.org with "Add python.exe to PATH" ticked, then run the launcher again. |
| Windows: first jump after a phone restart is slow | It should be mounting the developer disk image, which needs the internet; later jumps are quick. (Not tested yet: the phone's image was already mounted during testing.) |
| Windows: "doesn't offer location simulation" | Developer Mode is off. See the one-time setup. |

To set or clear a location by hand, without the map:

```bash
xcrun devicectl device simulate location coordinate --device <UDID> --latitude=46.0109 --longitude=8.9582
xcrun devicectl device simulate location clear --device <UDID>
```

Use `--longitude=-118.24` with an `=`: with a space, `devicectl` reads a negative number as an option.

## Limitations

- The Windows backend has been tested on a Mac, with `FAKEGPS_BACKEND=pymobiledevice3`, against
  iOS 27.2.1. It hasn't run on a real Windows PC yet. The launcher, the Apple drivers and
  the Windows paths are untested.
- The speed changes instantly where the limit changes. There's no braking, and no stopping at lights or junctions.
- Traffic is a snapshot from when the trip starts. On a long trip, a jam far ahead may be gone by the time you'd get there, and new jams don't appear.
- Restarting the iPhone brings back its real location.
- Some apps and games forbid faking your location in their terms of use.

## Credits

Map data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.
Maps by [Leaflet](https://leafletjs.com). Search by [Nominatim](https://nominatim.org).
Routes by [routing.openstreetmap.de](https://routing.openstreetmap.de) (FOSSGIS).
Speed limits and live traffic by [TomTom](https://developer.tomtom.com), when a key is set.
