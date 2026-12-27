#!/usr/bin/env python3
"""Snow: save what was forecast, then compare it with what fell.

Runs hourly after collect.py. Every 6 hours it saves the National Weather Service snow and
water forecast for five places in data/snow/YYYY-MM-DD/HHMMSS.csv. Each finished day is
then scored in scores/snow.csv, with a summary in scores/SNOW.md.

A snow day runs 5 am to 5 am and is named for the morning it ends, like a resort report.
Rabbit Ears and Buffalo Pass are scored against the sensor there: gain in depth, and gain
in the weight of the snow as water. Snow settles, so depth gain runs a little under true
snowfall. The resort has no public sensor, and its website doesn't allow bots, so resort
days are scored only when a figure is in data/resort.csv (day,place,snow_in).
"""
import csv
import re
import sys
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from collect import NWS, get, iso

HERE = Path(__file__).resolve().parent
DATA, OUT = HERE / "data", HERE / "scores"
LOCAL = ZoneInfo("America/Denver")
PLACES = {"resort_base": (40.4572, -106.8045), "resort_mid": (40.4577, -106.7720),
          "resort_upper": (40.4551, -106.7443), "rabbit_ears": (40.3674, -106.7412),
          "buffalo_pass": (40.5374, -106.6766)}
NAMES = {"resort_upper": "Resort, upper mountain", "resort_mid": "Resort, mid-mountain",
         "resort_base": "Resort, base", "rabbit_ears": "Rabbit Ears Pass", "buffalo_pass": "Buffalo Pass"}
SENSOR = {"snotel:709:CO:SNTL": "rabbit_ears", "snotel:825:CO:SNTL": "buffalo_pass"}
LAYERS = {"snowfallAmount": "snow_in", "quantitativePrecipitation": "water_in"}
FIELDS = ["day", "place", "what", "days_ahead", "forecast", "predicted", "actual", "miss", "issued_utc"]
HOUR = timedelta(hours=1)


def utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def stamp_of(path):
    return datetime.strptime(path.parent.name + path.name[:6], "%Y-%m-%d%H%M%S").replace(tzinfo=timezone.utc)


def periods(layer):
    """[(start, hours, inches)] from a Weather Service grid layer, given in mm."""
    out = []
    for v in layer.get("values", []):
        start, length = v["validTime"].split("/")
        d, h = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?)?", length).groups()
        if v["value"] is not None:
            out.append((utc(start), int(d or 0) * 24 + int(h or 0), v["value"] / 25.4))
    return out


def collect(now):
    saved = sorted(DATA.glob("snow/*/*.csv"))
    if saved and now - stamp_of(saved[-1]) < timedelta(hours=5, minutes=50):
        return "not due yet"
    rows, failed = [], []
    for place, (lat, lon) in PLACES.items():
        try:
            grid = get(get(f"{NWS}/points/{lat},{lon}")["properties"]["forecastGridData"])["properties"]
            got = [(place, iso(s), h, name, round(v, 3))
                   for layer, name in LAYERS.items() for s, h, v in periods(grid.get(layer, {}))]
            if not got:
                raise RuntimeError("empty")
            rows += got
        except (RuntimeError, KeyError) as e:
            failed.append(f"{place}: {e}")
    if not rows:
        raise RuntimeError("; ".join(failed))
    path = DATA / "snow" / f"{now:%Y-%m-%d}" / f"{now:%H%M%S}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["place", "start_utc", "hours", "variable", "value"])
        w.writerows(rows)
    return f"{len(rows)} values saved" + (f", failed: {'; '.join(failed)}" if failed else "")


def window(day):
    """5 am the day before to 5 am, in UTC."""
    return tuple(datetime.combine(d, time(5), LOCAL).astimezone(timezone.utc) for d in (day - timedelta(days=1), day))


def total(pieces, start, end):
    """Sum forecast amounts inside the window, or None unless they cover all of it."""
    amount, covered = 0.0, 0.0
    for s, hours, v in pieces:
        share = (min(end, s + hours * HOUR) - max(start, s)) / HOUR
        if share > 0:
            amount += v * share / hours
            covered += share
    return amount if covered >= (end - start) / HOUR - 0.01 else None


def read_forecast(path):
    out = defaultdict(list)
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            out[r["place"], r["variable"]].append((utc(r["start_utc"]), int(r["hours"]), float(r["value"])))
    return out


def sensors(first):
    out = defaultdict(dict)
    for folder in sorted(DATA.glob("obs/*")):
        if folder.name < str(first):
            continue
        for path in sorted(folder.glob("*.csv")):
            with open(path, newline="") as f:
                for r in csv.DictReader(f):
                    if r["station"] in SENSOR and r["variable"] in ("snow_depth_in", "swe_in"):
                        out[SENSOR[r["station"]], r["variable"]][utc(r["time_utc"])] = float(r["value"])
    return out


def gain(readings, start, end):
    """Rise between the two ends, each the middle of the readings within 2 hours."""
    ends = []
    for t in (start, end):
        near = [readings[t + k * HOUR] for k in range(-2, 3) if t + k * HOUR in readings]
        if len(near) < 3:
            return None
        ends.append(median(near))
    return max(0.0, ends[1] - ends[0])


def score(now):
    OUT.mkdir(exist_ok=True)
    book = OUT / "snow.csv"
    rows = list(csv.DictReader(open(book, newline=""))) if book.exists() else []
    done = {(r["day"], r["place"], r["what"]) for r in rows}
    local = now.astimezone(LOCAL)
    last = local.date() - timedelta(days=0 if local.hour >= 9 else 1)
    days = [last - timedelta(days=n) for n in range(7)]
    seen = sensors(min(days) - timedelta(days=2))
    truth = {}
    for day in days:
        for place in SENSOR.values():
            truth[day, place, "snow_in"] = gain(seen[place, "snow_depth_in"], *window(day))
            truth[day, place, "water_in"] = gain(seen[place, "swe_in"], *window(day))
    report = DATA / "resort.csv"
    if report.exists():
        with open(report, newline="") as f:
            for r in csv.DictReader(f):
                truth[date.fromisoformat(r["day"]), r["place"], "snow_in"] = float(r["snow_in"])
    files = {stamp_of(p): p for p in DATA.glob("snow/*/*.csv")}
    cache, new = {}, []
    for (day, place, what), actual in sorted(truth.items()):
        if actual is None or (str(day), place, what) in done:
            continue
        start, end = window(day)
        for ahead in range(1, 8):
            by = datetime.combine(day - timedelta(days=ahead), time(5), LOCAL).astimezone(timezone.utc)
            usable = [t for t in files if by - timedelta(hours=12) <= t <= by]
            if not usable:
                continue
            issued = max(usable)
            if issued not in cache:
                cache[issued] = read_forecast(files[issued])
            said = total(cache[issued].get((place, what), []), start, end)
            if said is not None:
                new.append(dict(zip(FIELDS, [str(day), place, what, str(ahead), "nws", f"{said:.2f}", f"{actual:.2f}",
                                             f"{said - actual:+.2f}", issued.strftime("%Y-%m-%dT%H:%MZ")])))
    rows += new
    with open(book, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    summary(rows)
    return f"{len(new)} new, {len(rows)} in total"


def summary(rows):
    lines = ["# Snow: predicted against actual", "",
             "Days run 5 am to 5 am. Days when under half an inch was both forecast and measured are left out, "
             "because getting a dry day right says little. Ahead means days before the morning report.", ""]
    snow = [r for r in rows if r["what"] == "snow_in" and max(float(r["predicted"]), float(r["actual"])) >= 0.5]
    if not snow:
        lines.append("No finished snow days yet.")
    else:
        lines += ["| Place | Days ahead | Snow days | Average miss | Leans |", "|---|---|---|---|---|"]
        for place, name in NAMES.items():
            for ahead in range(1, 8):
                m = [float(r["miss"]) for r in snow if r["place"] == place and r["days_ahead"] == str(ahead)]
                if m:
                    lean = sum(m) / len(m)
                    lines.append(f'| {name} | {ahead} | {len(m)} | {sum(map(abs, m)) / len(m):.1f}" | '
                                 f'{abs(lean):.1f}" too {"much" if lean > 0 else "little"} |')
    (OUT / "SNOW.md").write_text("\n".join(lines) + "\n")


def main():
    now, bad = datetime.now(timezone.utc), 0
    for name, job in (("Snow forecasts", collect), ("Snow scores", score)):
        try:
            print(f"{name}: {job(now)}", flush=True)
        except Exception as e:
            bad = 1
            print(f"{name}: FAILED ({type(e).__name__}: {e})", flush=True)
    sys.exit(bad)


if __name__ == "__main__":
    main()
