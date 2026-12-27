#!/usr/bin/env python3
"""Would local corrections have beaten the big weather models here?

Compares archived forecasts (issued 1-7 days ahead) with what the Steamboat and
Hayden airports measured, using only information available before each forecast.
Writes results/backtest.md. Forecasts: Open-Meteo.com. Observations: Iowa
Environmental Mesonet.
"""
import csv
import io
import json
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

SITES = {"Steamboat": ("SBS", 40.5153, -106.8677, 2100), "Hayden": ("HDN", 40.4833, -107.2167, 2012)}
MODELS = ["gfs_seamless", "ecmwf_ifs025", "icon_seamless", "gem_seamless"]
LEADS = [1, 3, 5, 7]
START, END = date(2024, 2, 1), date(2026, 12, 24)
LOCAL = ZoneInfo("America/Denver")


def fetch(url, params):
    url += "?" + urllib.parse.urlencode(params, doseq=True, safe=",/")
    for i in range(8):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "yampa-weather-backtest"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode()
        except Exception as e:
            err = e
            print(f"    retry {i + 1}: {e}", flush=True)
            time.sleep(4 * (i + 1))
    raise RuntimeError(f"{url[:80]}: {err}")


def daily(series):
    """{utc hour: temp} -> {day: (low overnight into that day, high that day)}"""
    nights, days = {}, {}
    for t, v in series.items():
        loc = t.astimezone(LOCAL)
        if loc.hour >= 18:
            nights.setdefault(loc.date() + timedelta(days=1), []).append(v)
        elif loc.hour <= 9:
            nights.setdefault(loc.date(), []).append(v)
        if 10 <= loc.hour <= 18:
            days.setdefault(loc.date(), []).append(v)
    return ({d: min(v) for d, v in nights.items() if len(v) >= 14},
            {d: max(v) for d, v in days.items() if len(v) >= 8})


def observed(code):
    text = fetch("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py", {
        "station": code, "data": "tmpf", "year1": START.year, "month1": START.month, "day1": START.day,
        "year2": END.year, "month2": END.month, "day2": END.day, "tz": "Etc/UTC", "format": "onlycomma",
        "latlon": "no", "missing": "empty", "trace": "empty", "report_type": [1, 3, 4]})
    best = {}
    for r in csv.DictReader(io.StringIO(text)):
        if r["tmpf"]:
            t = datetime.strptime(r["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            hour = (t + timedelta(minutes=30)).replace(minute=0)
            gap = abs((t - hour).total_seconds())
            if gap <= 1500 and gap < best.get(hour, (9999,))[0]:
                best[hour] = (gap, float(r["tmpf"]))
    return daily({h: v for h, (_, v) in best.items()})


def forecast(lat, lon, elev, model):
    names = [f"temperature_2m_previous_day{n}" for n in LEADS]
    out = {n: {} for n in LEADS}
    a = START
    while a <= END:
        b = min(a + timedelta(days=180), END)
        h = json.loads(fetch("https://previous-runs-api.open-meteo.com/v1/forecast", {
            "latitude": lat, "longitude": lon, "elevation": elev, "hourly": ",".join(names),
            "models": model, "start_date": a, "end_date": b, "temperature_unit": "fahrenheit",
            "timezone": "UTC"}))["hourly"]
        for n, name in zip(LEADS, names):
            for t, v in zip(h["time"], h[name]):
                if v is not None:
                    out[n][datetime.fromisoformat(t).replace(tzinfo=timezone.utc)] = v
        a = b + timedelta(days=1)
        time.sleep(2)
    return {n: daily(s) for n, s in out.items()}


def evaluate(obs, fc, lead):
    """fc: {model: {day: value}}. Returns the days tested and each method's errors."""
    days = sorted(d for d in obs if all(d in fc[m] for m in fc))
    X = np.array([[fc[m][d] for m in fc] for d in days])
    y = np.array([obs[d] for d in days])
    mean = X.mean(1)
    when = np.array([d.toordinal() for d in days])
    season = 2 * np.pi * np.array([d.timetuple().tm_yday for d in days]) / 365.25
    F = np.column_stack([X, X.max(1) - X.min(1), np.cos(season), np.sin(season),
                         mean * np.cos(season)])
    recent, learned = np.full(len(y), np.nan), np.full(len(y), np.nan)
    for i in range(len(y)):
        # Only days already observed when this forecast was issued.
        past = np.where(when <= when[i] - lead - 1)[0]
        if len(past) < 200:
            continue
        last = past[-30:]
        recent[i] = mean[i] + (y[last] - mean[last]).mean()
        A, m, s = F[past], F[past].mean(0), F[past].std(0) + 1e-9
        Z, target = (A - m) / s, y[past] - mean[past]
        w = np.linalg.solve(Z.T @ Z + 10 * np.eye(Z.shape[1]), Z.T @ (target - target.mean()))
        learned[i] = mean[i] + target.mean() + (F[i] - m) / s @ w
    ok = ~np.isnan(learned)
    err = {m: X[ok, k] - y[ok] for k, m in enumerate(fc)}
    err.update({"average of models": mean[ok] - y[ok], "last-30-day fix": recent[ok] - y[ok],
                "learned fix": learned[ok] - y[ok]})
    return [d for d, k in zip(days, ok) if k], err


def main():
    lines = ["# Backtest: local corrections against the big models", "",
             "Average miss in °F (lower is better). Each fix only uses days before the forecast was issued.", ""]
    for site, (code, lat, lon, elev) in SITES.items():
        obs = observed(code)
        print(f"{site}: observed {len(obs[0])} lows, {len(obs[1])} highs", flush=True)
        fc = {}
        for m in MODELS:
            began = time.time()
            got = forecast(lat, lon, elev, m)
            counts = [len(got[n][0]) for n in LEADS]
            print(f"  {m}: lows by lead {counts} in {time.time() - began:.0f}s", flush=True)
            if counts[0] >= 400:
                fc[m] = got
        if len(fc) < 2 or len(obs[0]) < 400:
            raise SystemExit(f"Not enough data for {site}")
        used = list(fc)
        lines += [f"{site} uses: {', '.join(used)}", ""]
        for k, what in enumerate(["overnight low", "daytime high"]):
            for label, months in [("all year", range(1, 13)), ("Nov-Mar", (11, 12, 1, 2, 3))]:
                rows = []
                for lead in LEADS:
                    have = [m for m in used if len(fc[m][lead][k]) >= 400]
                    days, err = evaluate(obs[k], {m: fc[m][lead][k] for m in have}, lead)
                    pick = np.array([d.month in months for d in days])
                    mae = {n: np.abs(e[pick]).mean() for n, e in err.items()}
                    best = min(have, key=mae.get)
                    base, fix = np.abs(err["average of models"][pick]), np.abs(err["learned fix"][pick])
                    # Uncertainty from resampling whole weeks, since neighbouring days are alike.
                    weeks = np.array([d.toordinal() // 7 for d in days])[pick]
                    groups = [np.where(weeks == w)[0] for w in np.unique(weeks)]
                    rng = np.random.default_rng(0)
                    boot = []
                    for _ in range(1000):
                        idx = np.concatenate([groups[j] for j in rng.integers(0, len(groups), len(groups))])
                        boot.append((base - fix)[idx].mean())
                    lo, hi = np.percentile(boot, [2.5, 97.5])
                    rows.append(f"| {lead} | {pick.sum()} | {mae[best]:.1f} ({best.split('_')[0]}) | "
                                f"{mae['average of models']:.1f} | {err['average of models'][pick].mean():+.1f} | "
                                f"{mae['last-30-day fix']:.1f} | {mae['learned fix']:.1f} | "
                                f"{(base - fix).mean():.1f} ({lo:.1f} to {hi:.1f}) |")
                lines += [f"## {site}, {what}, {label}", "",
                          "| Days ahead | Days tested | Best single model | Average of models | Average bias | "
                          "Last-30-day fix | Learned fix | Gain over average (95% range) |",
                          "|---|---|---|---|---|---|---|---|", *rows, ""]
    Path("results").mkdir(exist_ok=True)
    Path("results/backtest.md").write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
