#!/usr/bin/env python3
"""Daily lows and highs from archived weather-model runs.

Reads Open-Meteo's open archive (s3://openmeteo, CC BY 4.0, business use allowed with
credit) and keeps one small table, model/history.csv: for each model run, the low and
high it gave each town for the next 10 days.
"""
import csv
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import s3fs
from omfiles import OmFileReader
from pyproj import CRS, Transformer

from score import LOCAL, low_high

HERE = Path(__file__).resolve().parent
SITES = {"steamboat": (40.5153, -106.8677), "hayden": (40.4833, -107.2167)}
# Grid spacing: degrees for the global models, metres for the US blend.
MODELS = {"ncep_gfs013": None, "ecmwf_ifs025": 0.25, "ecmwf_aifs025_single": 0.25,
          "cmc_gem_gdps_15km": 0.15, "ncep_nbm_conus": 2539.703}
fs = s3fs.S3FileSystem(anon=True, client_kwargs={"region_name": "us-west-2"},
                       config_kwargs={"max_pool_connections": 32, "retries": {"max_attempts": 6}})
_grid = {}


def meta_of(path):
    return json.loads(fs.cat(f"{path}/meta.json"))


def cells(model, meta, shape):
    """Row and column of the grid cell holding each town."""
    if model not in _grid:
        wkt = meta["crs_wkt"]
        south, west, north, east = map(float, re.search(r"BBOX\[([^\]]+)\]", wkt).group(1).split(","))
        out = {}
        if "PROJCRS" in wkt:
            to = Transformer.from_crs(CRS.from_epsg(4326), CRS.from_wkt(wkt), always_xy=True)
            x0, y0 = to.transform(west, south)
            for s, (lat, lon) in SITES.items():
                x, y = to.transform(lon, lat)
                out[s] = (round((y - y0) / MODELS[model]), round((x - x0) / MODELS[model]))
        else:
            dy = (north - south) / (shape[0] - 1)
            dx = MODELS[model] or 360 / shape[1]
            for s, (lat, lon) in SITES.items():
                out[s] = (round((lat - south) / dy), round((lon - west) / dx))
        _grid[model] = out
    return _grid[model]


def run_values(model, run):
    """[(site, what, day, value)] for one run, or None if it isn't there."""
    path = f"openmeteo/data_run/{model}/{run:%Y/%m/%d/%H%M}Z"
    try:
        meta = meta_of(path)
        reader = OmFileReader.from_fsspec(fs, f"{path}/temperature_2m.om")
    except FileNotFoundError:
        return None
    at = np.array([datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp() for t in meta["valid_times"]])
    rows = []
    for site, (r, c) in cells(model, meta, reader.shape).items():
        v = np.asarray(reader[r:r + 1, c:c + 1, :]).ravel()
        n = min(len(v), len(at))
        good = np.isfinite(v[:n])
        if good.sum() < 8:
            continue
        t, v = at[:n][good], v[:n][good] * 9 / 5 + 32
        hours = np.arange(t[0], t[-1] + 1, 3600)
        # Straight lines between 3- and 6-hourly steps; the correction absorbs what that clips.
        hourly = {datetime.fromtimestamp(h, timezone.utc): x for h, x in zip(hours, np.interp(hours, t, v))}
        for ahead in range(0, 11):
            day = run.date() + timedelta(days=ahead)
            for what, x in zip(("low", "high"), low_high(hourly, day)):
                if x is not None:
                    rows.append((site, what, day, round(float(x), 2)))
    return rows


def update(days=94):
    """Fetch any 00Z and 12Z run not yet in the table."""
    path = HERE / "model" / "history.csv"
    old = list(csv.reader(open(path, newline="")))[1:] if path.exists() else []
    seen = {(r[0], r[1]) for r in old}
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    first = now.replace(hour=0) - timedelta(days=days if not old else 5)
    jobs = [(m, first + timedelta(hours=12 * k)) for m in MODELS for k in range((days + 1) * 2)
            if first + timedelta(hours=12 * k) <= now]
    jobs = [(m, r) for m, r in jobs if (f"{r:%Y-%m-%dT%H}", m) not in seen]
    for m in MODELS:   # settle each grid once, before the threads start
        for r in [r for mm, r in jobs if mm == m][:12]:
            try:
                if run_values(m, r):
                    break
            except Exception as e:
                print(f"  {m} {r:%Y-%m-%d %H}Z: {type(e).__name__}: {str(e)[:120]}")

    def one(job):
        for _ in range(3):
            try:
                return job, run_values(*job)
            except Exception as e:
                err = e
        return job, err
    new, missing, failed = [], {}, {}
    with ThreadPoolExecutor(12) as pool:
        for (m, r), got in pool.map(one, jobs):
            if isinstance(got, Exception):
                failed[m] = f"{type(got).__name__}: {str(got)[:100]}"
            elif got is None:
                missing[m] = missing.get(m, 0) + 1
            else:
                new += [[f"{r:%Y-%m-%dT%H}", m, *map(str, row)] for row in got]
    rows = sorted(old + new)
    path.parent.mkdir(exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["run_utc", "model", "town", "what", "day", "value"])
        w.writerows(rows)
    print(f"Runs: {len({(a[0], a[1]) for a in new})} new; missing {missing}; failed {failed}")
    return rows


if __name__ == "__main__":
    update()
    print("cells", _grid)
