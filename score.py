#!/usr/bin/env python3
"""Compare what was predicted with what happened.

For each finished day, looks up what every forecast said 1-10 days earlier (the last one
saved by noon that day) and what the town's sensor then measured. Results are added to
  scores/scores.csv   one row per prediction; never edited afterwards
  scores/README.md    average misses so far

"average" is the plain average of the weather models. Temperatures only: the low is for
6 pm to 9 am, ending that morning; the high is for 10 am to 6 pm. Oak Creek and Yampa have
no sensor in town, so they can't be scored yet.
"""
import csv
import gzip
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
DATA, OUT = HERE / "data", HERE / "scores"
LOCAL = ZoneInfo("America/Denver")
SENSOR = {"steamboat": "nws:KSBS", "hayden": "nws:KHDN", "clark": "nws:CSU81"}
FIELDS = ["day", "town", "what", "days_ahead", "forecast", "predicted", "actual", "miss", "issued_utc"]
NAMES = {"ours": "**Our forecast**", "nws": "National Weather Service", "gfs_seamless": "US model (GFS)",
         "ecmwf_ifs025": "European model (ECMWF)", "icon_seamless": "German model (ICON)",
         "gem_seamless": "Canadian model (GEM)", "average": "Average of the models",
         "nbm": "US blend (NBM)"}


def utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def low_high(hourly, day):
    """hourly: {utc hour: temp}. Missing hours beyond a small allowance give None."""
    def span(start, hours, need):
        first = start.astimezone(timezone.utc)
        got = [hourly[t] for t in (first + timedelta(hours=h) for h in range(hours)) if t in hourly]
        return got if len(got) >= need else None
    night = span(datetime.combine(day - timedelta(days=1), time(18), LOCAL), 16, 14)
    light = span(datetime.combine(day, time(10), LOCAL), 9, 8)
    return min(night) if night else None, max(light) if light else None


def observed(days):
    """Reading nearest each hour, within 25 minutes."""
    towns = {s: t for t, s in SENSOR.items()}
    raw = {}
    for folder in sorted(DATA.glob("obs/*")):
        if folder.name < str(min(days) - timedelta(days=1)):
            continue
        for path in sorted(folder.glob("*.csv")):
            with open(path, newline="") as f:
                for r in csv.DictReader(f):
                    if r["variable"] == "temp_f" and r["station"] in towns:
                        raw[towns[r["station"]], r["time_utc"]] = float(r["value"])
    best = defaultdict(dict)
    for (town, t), v in raw.items():
        t = utc(t)
        hour = (t + timedelta(minutes=30)).replace(minute=0, second=0)
        gap = abs((t - hour).total_seconds())
        if gap <= 1500 and gap < best[town].get(hour, (9999,))[0]:
            best[town][hour] = (gap, v)
    return {town: {h: v for h, (_, v) in hours.items()} for town, hours in best.items()}


def snapshots():
    out = {}
    for path in DATA.glob("forecasts/*/*.csv.gz"):
        stamp = datetime.strptime(path.parent.name + path.name[:4], "%Y-%m-%d%H%M")
        out[stamp.replace(tzinfo=timezone.utc)] = path
    return out


def ours():
    """Our own forecasts: {issue time: {(town, what, day): {name: value}}}"""
    out = {}
    for path in DATA.glob("ours/*/*.csv"):
        stamp = datetime.strptime(path.parent.name + path.name[:4], "%Y-%m-%d%H%M").replace(tzinfo=timezone.utc)
        out[stamp] = defaultdict(dict)
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                out[stamp][r["town"], r["what"], r["day"]][r["forecast"]] = float(r["value"])
    return out


def read(path):
    out = defaultdict(dict)
    with gzip.open(path, "rt", newline="") as f:
        for r in csv.DictReader(f):
            if r["variable"] == "temp_f" and r["town"] in SENSOR:
                out[r["town"], r["model"]][utc(r["valid_utc"])] = float(r["value"])
    return out


def main(now=None):
    now = now or datetime.now(timezone.utc)
    OUT.mkdir(exist_ok=True)
    book = OUT / "scores.csv"
    rows = list(csv.DictReader(open(book, newline=""))) if book.exists() else []
    done = {(r["day"], r["town"], r["what"]) for r in rows}
    today = now.astimezone(LOCAL)
    # A day is finished at 8 pm; look back a week in case readings arrived late.
    last = today.date() - timedelta(days=0 if today.hour >= 20 else 1)
    days = [last - timedelta(days=n) for n in range(7)]
    actual, saved, cache, new = observed(days), snapshots(), {}, []
    mine = ours()
    for day in sorted(days):
        for ahead in range(1, 11):
            noon = datetime.combine(day - timedelta(days=ahead), time(12), LOCAL)
            usable = [t for t in saved if noon - timedelta(hours=12) <= t <= noon]
            if not usable:
                continue
            issued = max(usable)
            own = max((t for t in mine if noon - timedelta(hours=12) <= t <= noon), default=None)
            if issued not in cache:
                cache[issued] = read(saved[issued])
            for town in SENSOR:
                truth = low_high(actual.get(town, {}), day)
                said = {m: low_high(h, day) for (t, m), h in cache[issued].items() if t == town}
                for k, what in enumerate(["low", "high"]):
                    if truth[k] is None or (str(day), town, what) in done:
                        continue
                    values = {m: v[k] for m, v in said.items() if v[k] is not None}
                    models = [v for m, v in values.items() if m != "nws"]
                    if len(models) >= 3:
                        values["average"] = sum(models) / len(models)
                    if own:
                        values.update(mine[own][town, what, str(day)])
                    for m, v in sorted(values.items()):
                        new.append(dict(zip(FIELDS, [day, town, what, ahead, m, f"{v:.1f}", f"{truth[k]:.1f}",
                                                     f"{v - truth[k]:+.1f}", (own if m in ("ours", "nbm") else issued).strftime("%Y-%m-%dT%H:%MZ")])))
    rows += [{k: str(v) for k, v in r.items()} for r in new]
    with open(book, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    summary(rows)
    print(f"Scored {len(new)} new predictions, {len(rows)} in total")


def summary(rows):
    lines = ["# Predicted against actual", "",
             "Average miss in °F, lower is better. The number of predictions is in brackets; "
             "don't read much into anything under about 30.", ""]
    if not rows:
        lines += ["No finished days yet. The first scores arrive once a day has passed since a saved forecast."]
    for what in ["low", "high"] if rows else []:
        groups = [("1 day", 1, 1), ("2-3 days", 2, 3), ("4-7 days", 4, 7), ("8-10 days", 8, 10)]
        lines += [f"## {'Overnight low' if what == 'low' else 'Daytime high'}", "",
                  "| Forecast | " + " | ".join(g[0] + " ahead" for g in groups) + " | Runs warm or cold |",
                  "|---|" + "---|" * 5]
        for m, name in NAMES.items():
            mine = [r for r in rows if r["what"] == what and r["forecast"] == m]
            cells = []
            for _, a, b in groups:
                e = [abs(float(r["miss"])) for r in mine if a <= int(r["days_ahead"]) <= b]
                cells.append(f"{sum(e) / len(e):.1f} ({len(e)})" if e else "-")
            bias = [float(r["miss"]) for r in mine]
            lines.append(f"| {name} | " + " | ".join(cells) + f" | {f'{sum(bias) / len(bias):+.1f}' if bias else '-'} |")
        lines.append("")
    (OUT / "README.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
