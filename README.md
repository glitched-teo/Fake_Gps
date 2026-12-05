# Fake GPS

A map on your Mac that sets where your iPhone thinks it is. Click a spot to jump there, or
drive there along real roads at each road's speed limit. With a free TomTom key, the trip also
slows down in live traffic jams.

Every app on the phone sees the fake location, including Apple Maps, Find My and WhatsApp live
location. Nothing is installed on the iPhone: the Mac controls it over the cable using Xcode's
`devicectl` tool.

- **Jump**: move the phone to any spot instantly.
- **Trips**: walk, bike, drive or fly there. Car trips follow each road's speed limit.
- **Live traffic** (optional, TomTom): jams on the route are drawn in red and slow the trip down to the traffic's real speed.
- **Your real location** (from the Mac's location) shows on the map, and trips can start from it.
- **Stop** a trip wherever the dot is, or **go back to your real location** at any time.
- Once a trip has started, the cable can be unplugged: the phone keeps moving on its own and stays at the destination.

## Requirements

| | |
|---|---|
| Mac | macOS with **Xcode 27** (tested with `devicectl` 642.16). Older Xcode versions may not have `devicectl device simulate location`. |
| Python | The Python 3 that comes with macOS (`/usr/bin/python3`, 3.9 is fine). No packages to install. |
| iPhone | Connected by cable, trusted by the Mac, with **Developer Mode** on. Tested on iOS 27.2.1. |
| Internet | For map tiles, search and routes. |

It does **not** work on Windows or Linux: `devicectl` exists only on macOS.

## One-time iPhone setup

1. Connect the iPhone to the Mac with a cable, unlock it and tap **Trust**.
2. Open Xcode once with the phone connected (**Window → Devices and Simulators**), so the
   phone shows the Developer Mode switch.
3. On the iPhone: **Settings → Privacy & Security → Developer Mode**, turn it on, and confirm after the restart.

To check that the Mac sees the phone:

```bash
xcrun devicectl list devices
```

The phone should be listed as `connected`.

## Start the map

Double-click **`Map/Open Fake GPS.command`**. A Terminal window opens, then the map opens in
your browser at <http://127.0.0.1:8765>. Keep the Terminal window open while you use the map;
closing it stops the map, but the phone keeps its current fake location.

From a terminal instead:

```bash
python3 Map/server.py
```

The first time, macOS may ask to let Terminal access files in the Desktop folder: click
**Allow**. Chrome will ask to use your location; allow it to see your real location on the map.

Don't open `Map/web/index.html` directly from Finder. The page needs the server, and the map
tiles are blocked for pages opened from a file.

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
   the requests come from your Mac, not from a website, so a whitelist would block them.
3. On the map: **Live traffic → Add TomTom key**, paste the key, **Save key**. The map tries
   the key with TomTom before saving it.

With a key, car routes come from TomTom: real speed limits, and red stretches where traffic is
slow. The traffic is a snapshot taken when you press **Go there**. The free plan covers 20,000
route requests a month, and each spot you pick by car uses one.

## How it works

```
Browser (web/index.html)  ──HTTP──▶  server.py on 127.0.0.1:8765  ──▶  xcrun devicectl  ──cable──▶  iPhone
   Leaflet map, panel                   routes, trip timing, state
                                        ├─ OpenStreetMap: search (Nominatim), routes and road speeds
                                        └─ TomTom (optional): speed limits and live traffic
```

- **Jump** runs `devicectl device simulate location coordinate`.
- **Trips** run `devicectl device simulate location route` with a list of waypoints. The phone
  plays the route itself, which is why trips keep going after the cable is unplugged.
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
| `Map/Open Fake GPS.command` | Double-click launcher. Logs to `~/Library/Logs/fake-gps.log`. |
| `Map/server.py` | The local server: talks to the phone, plans routes, times trips. Python standard library only. |
| `Map/web/index.html` | The map page: Leaflet, OpenStreetMap tiles, the side panel. |
| `Map/state.json` | Where the phone currently is (written at run time, not in git). |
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

## Privacy

- The server listens only on `127.0.0.1` and refuses requests from other sites, so nothing on
  your network or the web can move your phone.
- The TomTom key is saved in `~/Library/Application Support/Fake GPS/tomtom-key.txt`, readable
  only by you and outside this folder, so it never ends up in git. It's never sent back to the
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

To set or clear a location by hand, without the map:

```bash
xcrun devicectl device simulate location coordinate --device <UDID> --latitude=46.0109 --longitude=8.9582
xcrun devicectl device simulate location clear --device <UDID>
```

Use `--longitude=-118.24` with an `=`: with a space, `devicectl` reads a negative number as an option.

## Limitations

- macOS only.
- The speed changes instantly where the limit changes. There's no braking, and no stopping at lights or junctions.
- Traffic is a snapshot from when the trip starts. On a long trip, a jam far ahead may be gone by the time you'd get there, and new jams don't appear.
- Restarting the iPhone brings back its real location.
- Some apps and games forbid faking your location in their terms of use.

## Credits

Map data © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.
Maps by [Leaflet](https://leafletjs.com). Search by [Nominatim](https://nominatim.org).
Routes by [routing.openstreetmap.de](https://routing.openstreetmap.de) (FOSSGIS).
Speed limits and live traffic by [TomTom](https://developer.tomtom.com), when a key is set.
