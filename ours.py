#!/usr/bin/env python3
"""Our own forecast: five weather models, corrected for how each has been missing here.

Every 6 hours, for Steamboat and Hayden and each of the next 10 days:
  1. take each model's newest low and high
  2. subtract how far off that model has been here lately, at the same number of days
     ahead (recent days count more)
  3. average the models, trusting the ones with steadier misses more
Saves
  data/ours/YYYY-MM-DD/HHMMSS.csv   the forecast as made; never edited afterwards
  public/forecast.json              what the web page shows
Corrections use airport readings, so they fit the airports best.
"""
import csv
import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np

import backtest
import runs
import score

HERE = Path(__file__).resolve().parent
AIRPORT = {"steamboat": "SBS", "hayden": "HDN"}
BLEND = "ncep_nbm_conus"
HALF_LIFE, SHRINK, MIN_DAYS, MIN_MODELS = 20, 2, 14, 3


def actuals(today):
    """{(town, what): {day: value}}, remembered between runs in model/actual.csv."""
    path, out = HERE / "model" / "actual.csv", defaultdict(dict)
    if path.exists():
        for t, w, d, v in list(csv.reader(open(path, newline="")))[1:]:
            out[t, w][date.fromisoformat(d)] = float(v)
    backtest.START, backtest.END = today - timedelta(days=80), today + timedelta(days=1)
    for town, code in AIRPORT.items():
        try:
            for what, days in zip(("low", "high"), backtest.observed(code)):
                # Today's high isn't settled until evening.
                out[town, what].update({d: v for d, v in days.items() if d < today or what == "low" and d == today})
        except Exception as e:
            print(f"Airport readings for {town} unavailable, using saved ones: {e}")
    keep = today - timedelta(days=100)
    path.parent.mkdir(exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["town", "what", "day", "actual"])
        w.writerows([t, k, d, round(v, 1)] for (t, k), s in sorted(out.items()) for d, v in sorted(s.items()) if d > keep)
    return out


def table(rows):
    """{(town, what, model, run hour, days ahead): {day: value}} and each model's newest run."""
    out, newest = defaultdict(dict), {}
    for run, model, town, what, day, value in rows:
        d, r = date.fromisoformat(day), datetime.strptime(run, "%Y-%m-%dT%H").replace(tzinfo=timezone.utc)
        out[town, what, model, r.hour, (d - r.date()).days][d] = float(value)
        newest[model] = max(newest.get(model, r), r)
    return out, newest


def correct(series, actual, day, known):
    """This model's corrected value for a day, and how steady its misses have been."""
    past = [d for d in series if d in actual and d <= known and d < day]
    if day not in series or len(past) < MIN_DAYS:
        return None
    miss = np.array([series[d] - actual[d] for d in past])
    weight = 0.5 ** (np.array([(day - d).days for d in past]) / HALF_LIFE)
    bias = (weight * miss).sum() / (weight.sum() + SHRINK)
    return series[day] - bias, 1 / max(np.mean((miss - bias) ** 2), 1)


def blend(parts):
    parts = [p for p in parts if p]
    if len(parts) < MIN_MODELS:
        return None
    return float(np.average([p[0] for p in parts], weights=[p[1] for p in parts]))


def typical_miss(tab, actual, town, what, ahead):
    """Average miss had this method been used over the past weeks, and the US blend's."""
    ours, theirs = [], []
    truth = actual[town, what]
    for day in sorted(truth)[-55:]:
        known = day - timedelta(days=ahead + 1)
        v = blend([correct(tab[town, what, m, 0, ahead], truth, day, known) for m in runs.MODELS])
        raw = tab[town, what, BLEND, 0, ahead].get(day)
        if v is not None and raw is not None:
            ours.append(abs(v - truth[day]))
            theirs.append(abs(raw - truth[day]))
    return (np.mean(ours), np.mean(theirs), len(ours)) if len(ours) >= 20 else None


def main():
    now = datetime.now(timezone.utc)
    today = now.astimezone(score.LOCAL).date()
    tab, newest = table(runs.update(80))
    fresh = {m: r for m, r in newest.items() if now - r < timedelta(hours=36)}
    print("Newest runs:", {m: f"{r:%d %HZ}" for m, r in newest.items()})
    actual, out, page = actuals(today), [], {}
    for town in AIRPORT:
        page[town] = []
        for ahead in range(0, 11):
            day, entry = today + timedelta(days=ahead), {}
            for what in ("low", "high"):
                truth = actual[town, what]
                parts = [correct(tab[town, what, m, r.hour, (day - r.date()).days], truth, day, today)
                         for m, r in fresh.items()]
                v = blend(parts)
                if v is None:
                    continue
                if ahead:
                    out.append([town, what, day, "ours", round(v, 1)])
                    r = fresh.get(BLEND)
                    raw = r and tab[town, what, BLEND, r.hour, (day - r.date()).days].get(day)
                    if raw is not None:
                        out.append([town, what, day, "nbm", round(raw, 1)])
                check = typical_miss(tab, actual, town, what, max(ahead, 1))
                entry[what] = round(v)
                if check:
                    entry[what + "_miss"] = round(float(check[0]), 1)
                    if ahead in (1, 3, 7):
                        print(f"{town} {what} {ahead} days ahead: {v:.1f}, usual miss {check[0]:.1f} "
                              f"(US blend {check[1]:.1f}) over {check[2]} days")
            if entry:
                page[town].append({"day": str(day), **entry})
    if len(out) < 20:
        raise SystemExit("Too little data for a forecast; keeping the last one")
    folder = HERE / "data" / "ours" / f"{now:%Y-%m-%d}"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / f"{now:%H%M%S}.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["town", "what", "day", "forecast", "value"])
        w.writerows(out)
    (HERE / "public").mkdir(exist_ok=True)
    (HERE / "public" / "forecast.json").write_text(json.dumps(
        {"issued": f"{now:%Y-%m-%dT%H:%M:%SZ}", "towns": page}, indent=1))
    print(f"Saved {len(out)} predictions")


if __name__ == "__main__":
    main()
