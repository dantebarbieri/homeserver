# ABRP bridge (`abrp-bridge`)

Sends the IONIQ 5's battery level from Hyundai Bluelink (US) to
[A Better Routeplanner](https://abetterrouteplanner.com), so trips are planned
from the real charge. It uses ABRP's Generic live data connection, which works
on a free account. ABRP's own Hyundai connection and CarPlay need Premium.

## Behaviour

- Reads the state the car last reported to Hyundai: every 15 minutes while
  parked, 5 while charging and 2 while driving. It never wakes the car, so it
  does not drain the 12 V battery, but readings are only as fresh as the car's
  last report.
- The car reports by itself while on. On a 156-mile drive (2026-12-30), all 35
  polls found a new report, at most 78 seconds old. While parked it can go hours
  without one; a remote unlock from the Bluelink app prompts one.
- Asking Hyundai for a fresh reading (`refresh: true`) returned the saved state
  while the car was parked, from the bridge and BetterBlue alike, so the bridge
  does not use it.
- Sends each new reading once, with the time the car reported it. Sends battery
  level, charging, parked, range and odometer. Never requests or sends location.
- Bluelink access is unofficial and can break. Failures back off from 15 minutes
  to 6 hours. A rejected login stops it until a restart, to avoid locking the
  account. It never needs the Bluelink PIN.
- Readings are kept in `/srv/docker/data/abrp-bridge/readings.jsonl`. `utc` is
  when the car reported; `polled` is when the bridge saw it. `plug` (0 is
  unplugged), `locked` and `door_open` are kept only here, to learn what makes
  the car report. Hyundai exposes only the latest report, so any others between
  two polls are missed.
- `plug` does not identify the charger. The same portable Level 1 charger reported
  `2` while charging and `4` while plugged in with a full battery, at different
  outlets (2026-12-30). `4` may mean plugged in but not charging; unconfirmed.

## Setup

Create the state directory before the first start, or Docker creates it as root:

```bash
install -d -m 2770 -o danteb -g docker /srv/docker/data/abrp-bridge
```

1. Set `BLUELINK_USERNAME` and `BLUELINK_PASSWORD` in `.env`
   ([workflow](ENVIRONMENT.md)), then `docker compose up -d abrp-bridge`. With no
   ABRP keys it only records readings.
2. Create a free telemetry key from
   [ABRP's API page](https://abetterrouteplanner.com/resources/api) and set
   `ABRP_API_KEY`.
3. In the ABRP phone app, save the car, open its live data settings, choose the
   Generic (custom) connection and copy the token into `ABRP_TOKEN`. A free
   account holds one car.
4. Run `docker compose up -d abrp-bridge` again and check
   `docker logs abrp-bridge` for `sent to ABRP`.

With several cars on the Bluelink account, also pass `BLUELINK_VIN` through in
`compose.utilities.yml`.

## CarPlay events

iPhone automations announce when CarPlay connects (`depart`) and disconnects
(`arrive`) by publishing to the private ntfy topic `abrp-bridge`. The bridge
checks the topic every 30 seconds, so it needs no inbound port. It saves the times in `events.jsonl`,
polls at once, then every 2 minutes for the drive (6 hours at most), and checks 2
minutes after arrival. A stop with the car left on logs nothing, because CarPlay
stays connected.

The topic reveals when the car is away, and this ntfy server lets anyone read
other topics, so it must stay denied to `everyone`. The phone's token can only
publish to it and the bridge's can only read it:

```bash
docker exec ntfy ntfy access everyone abrp-bridge deny
docker exec ntfy ntfy access abrp-phone abrp-bridge write-only
docker exec ntfy ntfy access abrp-bridge abrp-bridge read-only
```

Tokens are in `/srv/docker/data/abrp-bridge/`: `ntfy-token` for the bridge and
`phone-token` for the iPhone. To revoke one, use `ntfy token remove`.

On the iPhone, in Shortcuts > Automation, add a CarPlay automation for
**Connects**, set to **Run Immediately**, with one **Get Contents of URL** action:

- URL: `https://ntfy.danteb.com/abrp-bridge/publish?message=depart`
- Method: GET
- Header: `Authorization` = `Bearer <phone-token>`

Add a second one for **Disconnects** with `message=arrive`.

## Tests

```bash
uv run --no-project --python 3.13 \
  --with-requirements docker/dockerfiles/abrp-bridge/requirements.txt \
  python -m unittest docker/tests/test_abrp_bridge.py
```
