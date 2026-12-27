#!/usr/bin/env python3
"""Yampa Valley weather collector.

GitHub runs this once an hour (.github/workflows/collect.yml). Each run saves only
what is new:
  data/obs/YYYY-MM-DD/HHMMSS.csv         sensor readings (station, time_utc, variable, value)
  data/forecasts/YYYY-MM-DD/HHMMSS.csv.gz  forecasts, every 6 hours, to score later
  data/stations.csv                      where each sensor is

Folder and file names are the UTC time of the run. If a reading appears twice, the
later file wins, because agencies revise their numbers. Readings are stored as
received, faulty sensors included, so check them before use.

    python3 collect.py           collect now
    python3 collect.py status    summarise the last three days

Python 3.9+, nothing to install. Model forecasts: Open-Meteo.com (CC BY 4.0). Its free
service is for non-commercial use, so don't publish them on a business site without a plan.
"""
import csv
import gzip
import json
import math
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

TOWNS = {"steamboat": (40.4850, -106.8317), "hayden": (40.4953, -107.2573),
         "oak_creek": (40.2750, -106.9584), "yampa": (40.1525, -106.9084),
         "clark": (40.7058, -106.9192)}
RADIUS_MILES = 20
MODELS = ["gfs_seamless", "ecmwf_ifs025", "icon_seamless", "gem_seamless"]
FORECAST_EVERY_HOURS = 6

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
NWS = "https://api.weather.gov"
AWDB = "https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1"
METEO = "https://api.open-meteo.com/v1/forecast"

SCHEMA = """
CREATE TABLE IF NOT EXISTS stations(id TEXT PRIMARY KEY, source TEXT, name TEXT,
  lat REAL, lon REAL, elev_ft REAL, miles REAL);
CREATE TABLE IF NOT EXISTS obs(station TEXT, time_utc TEXT, variable TEXT, value REAL,
  PRIMARY KEY(station, time_utc, variable)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS forecasts(fetched_utc TEXT, town TEXT, model TEXT, valid_utc TEXT,
  variable TEXT, value REAL,
  PRIMARY KEY(fetched_utc, town, model, valid_utc, variable)) WITHOUT ROWID;
"""


def get(url, **params):
    if params:
        url += "?" + urllib.parse.urlencode(params, safe=":,*")
    req = urllib.request.Request(url, headers={
        "User-Agent": "yampa-valley-personal-weather-collector",
        "Accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429:
                raise RuntimeError(f"HTTP {e.code}") from None
            err = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError) as e:
            err = str(getattr(e, "reason", e))
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(err)


def miles(lat, lon):
    """Distance to the nearest town."""
    return min(distance(*town, lat, lon) for town in TOWNS.values())


def distance(*points):
    a, b, c, d = map(math.radians, points)
    h = math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def c2f(v):
    return None if v is None else round(v * 9 / 5 + 32, 2)


def scale(k):
    return lambda v: None if v is None else round(v * k, 4)


def save_obs(db, rows):
    rows = [r for r in rows if r[3] is not None]
    # Replace, because agencies revise provisional readings.
    db.executemany("INSERT OR REPLACE INTO obs VALUES(?,?,?,?)", rows)
    return len(rows)


def save_station(db, *row):
    db.execute("INSERT OR REPLACE INTO stations VALUES(?,?,?,?,?,?,?)", row)


def collect_nws(db):
    fields = {"temperature": ("temp_f", c2f), "dewpoint": ("dewpoint_f", c2f),
              "relativeHumidity": ("humidity_pct", scale(1)),
              "windSpeed": ("wind_mph", scale(0.621371)),
              "windGust": ("gust_mph", scale(0.621371)),
              "windDirection": ("wind_deg", scale(1)),
              "seaLevelPressure": ("slp_inhg", scale(0.0002953))}
    found = {}
    for lat, lon in TOWNS.values():
        url = get(f"{NWS}/points/{lat},{lon}")["properties"]["observationStations"]
        for f in get(url)["features"]:
            found[f["properties"]["stationIdentifier"]] = f
    n = used = failed = 0
    for f in found.values():
        lon, lat = f["geometry"]["coordinates"][:2]
        dist = miles(lat, lon)
        if dist > RADIUS_MILES:
            continue
        p = f["properties"]
        sid = p["stationIdentifier"]
        elev = (p.get("elevation") or {}).get("value")
        save_station(db, f"nws:{sid}", "nws", p.get("name"), lat, lon,
                     None if elev is None else round(elev * 3.28084), round(dist, 1))
        start = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            features = get(f"{NWS}/stations/{sid}/observations", start=start)["features"]
        except RuntimeError:
            failed += 1
            continue
        rows = []
        for o in features:
            q = o["properties"]
            t = iso(datetime.fromisoformat(q["timestamp"].replace("Z", "+00:00")))
            for key, (name, conv) in fields.items():
                m = q.get(key) or {}
                if m.get("qualityControl") not in ("X", "B"):   # failed NWS checks
                    rows.append((f"nws:{sid}", t, name, conv(m.get("value"))))
        got = save_obs(db, rows)
        n, used = n + got, used + bool(got)
        time.sleep(0.3)
    return f"{used} stations reporting, {n} readings" + (f", {failed} failed" if failed else "")


def collect_snotel(db):
    names = {"TOBS": "temp_f", "SNWD": "snow_depth_in", "WTEQ": "swe_in",
             "PREC": "precip_accum_in"}
    ids = []
    for s in get(f"{AWDB}/stations", stationTriplets="*:CO:SNTL", activeOnly="true"):
        dist = miles(s["latitude"], s["longitude"])
        if dist <= RADIUS_MILES:
            ids.append(s["stationTriplet"])
            save_station(db, f"snotel:{s['stationTriplet']}", "snotel", s["name"],
                         s["latitude"], s["longitude"], s.get("elevation"), round(dist, 1))
    if not ids:
        return "no sites found in range"
    now = datetime.now(timezone.utc)
    data = get(f"{AWDB}/data", stationTriplets=",".join(ids), elements=",".join(names),
               duration="HOURLY", beginDate=(now - timedelta(days=2)).strftime("%Y-%m-%d"),
               endDate=(now + timedelta(days=1)).strftime("%Y-%m-%d"))
    pst = timezone(timedelta(hours=-8))   # SNOTEL reports in Pacific Standard Time
    rows = []
    for st in data:
        for el in st["data"]:
            name = names.get(el["stationElement"]["elementCode"])
            for v in el["values"] if name else []:
                t = datetime.strptime(v["date"], "%Y-%m-%d %H:%M").replace(tzinfo=pst)
                rows.append((f"snotel:{st['stationTriplet']}", iso(t), name, v.get("value")))
    return f"{len(ids)} sites, {save_obs(db, rows)} readings"


def collect_forecasts(db):
    now = datetime.now(timezone.utc)
    saved = sorted(DATA.glob("forecasts/*/*.csv.gz"))
    # 10 minutes of slack so an hourly schedule doesn't slip to every 7 hours.
    due = timedelta(hours=FORECAST_EVERY_HOURS) - timedelta(minutes=10)
    if saved:
        last = datetime.strptime(saved[-1].parent.name + saved[-1].name[:4], "%Y-%m-%d%H%M")
        if now - last.replace(tzinfo=timezone.utc) < due:
            return "not due yet"
    names = {"temperature_2m": "temp_f", "precipitation": "precip_in", "snowfall": "snow_in",
             "wind_speed_10m": "wind_mph", "cloud_cover": "cloud_pct"}
    done, failed, n = 0, [], 0
    for town, (lat, lon) in TOWNS.items():
        for model in MODELS + ["nws"]:
            try:
                if model == "nws":
                    rows = nws_forecast(lat, lon)
                else:
                    h = get(METEO, latitude=lat, longitude=lon, hourly=",".join(names),
                            models=model, forecast_days=11, temperature_unit="fahrenheit",
                            wind_speed_unit="mph", precipitation_unit="inch",
                            timezone="UTC")["hourly"]
                    rows = [(t + ":00Z", name, v) for key, name in names.items()
                            for t, v in zip(h["time"], h.get(key) or [])]
            except RuntimeError as e:
                failed.append(f"{town} {model}: {e}")
                continue
            rows = [(iso(now), town, model, *r) for r in rows if r[2] is not None]
            db.executemany("INSERT OR REPLACE INTO forecasts VALUES(?,?,?,?,?,?)", rows)
            done += 1
            n += len(rows)
    if not done:
        raise RuntimeError(failed[0])
    return f"{done} forecasts, {n} values" + (f" (failed: {'; '.join(failed)})" if failed else "")


def nws_forecast(lat, lon):
    url = get(f"{NWS}/points/{lat},{lon}")["properties"]["forecastHourly"]
    rows = []
    for p in get(url)["properties"]["periods"]:
        t = iso(datetime.fromisoformat(p["startTime"]))
        rows += [(t, "temp_f", p["temperature"]),
                 (t, "precip_chance_pct", (p.get("probabilityOfPrecipitation") or {}).get("value"))]
    return rows


def status(db):
    print(f"{'station':<22}{'name':<30}{'elev ft':>8}{'miles':>7}{'readings':>10}  latest (UTC)")
    for r in db.execute("""SELECT s.id, s.name, s.elev_ft, s.miles, COUNT(o.value), MAX(o.time_utc)
                           FROM stations s LEFT JOIN obs o ON o.station=s.id
                           GROUP BY s.id ORDER BY s.miles"""):
        elev = "-" if r[2] is None else f"{r[2]:.0f}"
        print(f"{r[0]:<22}{(r[1] or '')[:28]:<30}{elev:>8}{"-" if r[3] is None else r[3]:>7}{r[4]:>10}  {r[5] or '-'}")
    print(f"\nForecast snapshots saved: {len(list(DATA.glob('forecasts/*/*.csv.gz')))}")


def load_recent(db):
    if (DATA / "stations.csv").exists():
        with open(DATA / "stations.csv", newline="") as f:
            for r in list(csv.reader(f))[1:]:
                save_station(db, *[v or None for v in r])
    for day in sorted(DATA.glob("obs/*"))[-3:]:
        for path in sorted(day.glob("*.csv")):
            with open(path, newline="") as f:
                save_obs(db, [(a, b, c, float(d)) for a, b, c, d in list(csv.reader(f))[1:]])
    return set(db.execute("SELECT * FROM obs"))


def write(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with (gzip.open if path.suffix == ".gz" else open)(path, "wt", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(header)
        out.writerows(rows)


def main():
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA)
    known = load_recent(db)
    if sys.argv[1:] == ["status"]:
        return status(db)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d/%H%M%S")
    failures = 0
    for name, job in [("Forecasts", collect_forecasts), ("SNOTEL", collect_snotel),
                      ("NWS", collect_nws)]:
        try:   # one source being down must not stop the others
            print(f"{name}: {job(db)}", flush=True)
            db.commit()
        except Exception as e:
            db.rollback()
            failures += 1
            print(f"{name}: FAILED ({type(e).__name__}: {e})", flush=True)
    new = sorted(set(db.execute("SELECT * FROM obs")) - known)
    if new:
        write(DATA / "obs" / f"{stamp}.csv", ["station", "time_utc", "variable", "value"], new)
    forecasts = db.execute("SELECT * FROM forecasts ORDER BY 1,2,3,4,5").fetchall()
    if forecasts:
        write(DATA / "forecasts" / f"{stamp}.csv.gz",
              ["fetched_utc", "town", "model", "valid_utc", "variable", "value"], forecasts)
    write(DATA / "stations.csv", ["id", "source", "name", "lat", "lon", "elev_ft", "miles"],
          db.execute("SELECT * FROM stations ORDER BY id"))
    print(f"Saved {len(new)} new readings and {len(forecasts)} forecast values")
    sys.exit(1 if failures == 3 else 0)


if __name__ == "__main__":
    main()
