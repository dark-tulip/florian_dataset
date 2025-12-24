#!/usr/bin/env python3

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import numpy as np
import os
import pandas as pd
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta, date

def parse_time_hours_mins(x: str) -> int:
    parts = x.strip().split(":")
    if len(parts) == 2:
        h, m = parts
        s = "0"
    elif len(parts) == 3:
        h, m, s = parts
    else:
        raise ValueError(f"Incorrent time range: {x}")
    return int(h) * 3600 + int(m) * 60 + int(s)

def seconds_to_hhmm(sec: int) -> str:
    sec = int(sec) % (24 * 3600)
    h = sec // 3600
    m = (sec % 3600) // 60
    return f"{h:02d}:{m:02d}"

def haversine_m(lat1, lon1, lat2, lon2) -> float:
    R = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))

def expand_dates(start_date: date, end_date: date) -> list[date]:
    if end_date < start_date:
        raise ValueError("end_date must be >= start_date")
    out = []
    d = start_date
    while d <= end_date:
        out.append(d)
        d += timedelta(days=1)
    return out


@dataclass
class Window:
    start_s: int
    end_s: int

    def contains(self, t: int) -> bool:
        if self.end_s >= self.start_s:
            return self.start_s <= t < self.end_s
        return t >= self.start_s or t < self.end_s

    @property
    def duration_s(self) -> int:
        if self.end_s >= self.start_s:
            return self.end_s - self.start_s
        return (24 * 3600 - self.start_s) + self.end_s


def _clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    df.columns = [str(c).strip().lstrip("\ufeff") for c in df.columns]
    return df


def _sniff_sep(sample: str) -> str:
    # Your feed is TSV, so we bias to tab.
    head = sample.splitlines()[0] if sample else ""
    if "\t" in head:
        return "\t"
    # fallback for csv sniffer
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=[",", "\t", ";", "|"])
        return dialect.delimiter
    except Exception:
        return ","


def read_csv_bytes_with_fallback(raw: bytes) -> pd.DataFrame:
    # Try decode
    for enc in ("utf-8", "utf-8-sig", "cp1251", "windows-1251", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            sep = _sniff_sep(text[:4096])
            df = pd.read_csv(io.StringIO(text), sep=sep, dtype=str)
            return _clean_columns(df)
        except UnicodeDecodeError:
            continue
    text = raw.decode("latin-1", errors="replace")
    sep = _sniff_sep(text[:4096])
    df = pd.read_csv(io.StringIO(text), sep=sep, dtype=str)
    return _clean_columns(df)


def read_gtfs_from_zip(gtfs_zip: str) -> dict[str, pd.DataFrame]:
    required = ["stops.txt", "routes.txt", "trips.txt", "stop_times.txt"]
    optional = ["calendar.txt", "calendar_dates.txt", "agency.txt"]
    dfs: dict[str, pd.DataFrame] = {}

    with zipfile.ZipFile(gtfs_zip) as z:
        names = z.namelist()

        def find_member(basename: str):
            for n in names:
                if n == basename or n.endswith("/" + basename):
                    return n
            return None

        for fname in required + optional:
            member = find_member(fname)
            if member is None:
                continue
            raw = z.read(member)
            dfs[fname] = read_csv_bytes_with_fallback(raw)

    for req in required:
        if req not in dfs:
            raise FileNotFoundError(f"GTFS is missing required file: {req}")
    return dfs


def pick_timezone(dfs: dict[str, pd.DataFrame]) -> str | None:
    if "agency.txt" in dfs and "agency_timezone" in dfs["agency.txt"].columns:
        tz = dfs["agency.txt"]["agency_timezone"].dropna().astype(str)
        return tz.iloc[0] if len(tz) else None
    return None


def active_service_ids(dfs: dict[str, pd.DataFrame], target_date: date) -> set[str]:
    svc: set[str] = set()
    if "calendar.txt" in dfs:
        cal = dfs["calendar.txt"].copy()
        for c in ["start_date", "end_date"]:
            if c in cal.columns:
                cal[c] = pd.to_datetime(cal[c], errors="coerce").dt.date
        dow = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        dname = dow[target_date.weekday()]
        cal[dname] = cal.get(dname, "0").astype(str)
        mask = (cal["start_date"] <= target_date) & (cal["end_date"] >= target_date) & (cal[dname] == "1")
        svc |= set(cal.loc[mask, "service_id"].dropna().astype(str))
    if "calendar_dates.txt" in dfs:
        cd = dfs["calendar_dates.txt"].copy()
        cd["date"] = pd.to_datetime(cd["date"], errors="coerce").dt.date
        cd = cd[cd["date"] == target_date]
        if not cd.empty:
            add = set(cd.loc[cd["exception_type"].astype(str) == "1", "service_id"].dropna().astype(str))
            rem = set(cd.loc[cd["exception_type"].astype(str) == "2", "service_id"].dropna().astype(str))
            svc |= add
            svc -= rem
    return svc


def build_supply_dataset(
    dfs: dict[str,pd.DataFrame],
    service_dates: list[date],
    window: Window,
    agg: str,
    walk_threshold_m: float,
    walk_speed_mps: float,
    walk_penalty_s: float,
    out_dir: str
) -> dict:
    os.makedirs(out_dir, exist_ok=True)

    stops = dfs["stops.txt"].copy()
    stops = _clean_columns(stops)

    if "stop_lat" not in stops.columns and "stop_lon" not in stops.columns:
        raise RuntimeError(f"stops.txt parsed columns look wrong: {list(stops.columns)[:5]} (check delimiter/encoding)")

    stops["stop_lat"] = stops["stop_lat"].astype(float)
    stops["stop_lon"] = stops["stop_lon"].astype(float)
    stops_out = stops[["stop_id", "stop_name", "stop_lat", "stop_lon"]].copy()

    # mem store, may cause in large scales of data
    routes = _clean_columns(dfs["routes.txt"].copy())
    trips = _clean_columns(dfs["trips.txt"].copy())
    st = _clean_columns(dfs["stop_times.txt"].copy())

    time_col = "departure_time" if "departure_time" in st.columns else "arrival_time"
    if time_col not in st.columns:
        raise ValueError("stop_times.txt has neither departure_time nor arrival_time")

    st = st[["trip_id", "stop_id", "stop_sequence", time_col]].copy()
    st["stop_sequence"] = st["stop_sequence"].astype(int)
    st["t_s"] = st[time_col].astype(str).apply(parse_time_hours_mins)

    st_first = st.sort_values(["trip_id", "stop_sequence"]).groupby("trip_id", as_index=False).first()[
        ["trip_id", "t_s", "stop_id"]]
    st_first = st_first.rename(columns={"t_s": "start_time_s", "stop_id": "first_stop_id"})

    trips2 = trips.merge(st_first, on="trip_id", how="left")
    if "direction_id" not in trips2.columns:
        trips2["direction_id"] = "0"
    trips2["direction_id"] = trips2["direction_id"].fillna("0").astype(str)

    all_trip_day = []
    for d in service_dates:
        active = active_service_ids(dfs, d)
        if not active:
            continue
        td = trips2[trips2["service_id"].astype(str).isin(active)].copy()
        if td.empty:
            continue
        td["service_date"] = d.isoformat()
        all_trip_day.append(td[["trip_id", "route_id", "direction_id", "service_id", "service_date", "start_time_s"]])

    if not all_trip_day:
        raise RuntimeError("No active trips found for the provided dates. Try dates present in calendar_dates.txt.")
    trip_day = pd.concat(all_trip_day, ignore_index=True)

    routes_cols = ["route_id", "route_short_name", "route_long_name", "route_type", "agency_id"]
    for c in routes_cols:
        if c not in routes.columns:
            routes[c] = np.nan
    trip_day = trip_day.merge(routes[routes_cols], on="route_id", how="left")
    trip_day["route_short_name"] = trip_day["route_short_name"].fillna(trip_day["route_id"]).astype(str)
    trip_day["line_id"] = trip_day["route_short_name"].astype(str) + "_" + trip_day["direction_id"].astype(str)

    def per_line_day(g: pd.DataFrame) -> pd.Series:
        times = g["start_time_s"].dropna().astype(int).tolist()
        times = [t for t in times if window.contains(t)]
        times.sort()
        n = len(times)
        headway = float(np.mean(np.diff(times))) if n >= 2 else np.nan
        freq_per_hr = float(n) / (window.duration_s / 3600.0) if window.duration_s > 0 else np.nan
        return pd.Series({"n_trips_window": n, "headway_s": headway, "freq_per_hr": freq_per_hr})

    line_day = trip_day.groupby(
        ["line_id", "route_id", "direction_id", "route_short_name", "route_long_name", "route_type", "agency_id",
         "service_date"],
        dropna=False
    ).apply(per_line_day).reset_index()

    if agg not in {"mean", "median"}:
        raise ValueError("--agg must be mean or median")
    aggfunc = np.mean if agg == "mean" else np.median

    def agg_line(g: pd.DataFrame) -> pd.Series:
        freq_agg = float(aggfunc(g["freq_per_hr"].astype(float).values))
        head_from_freq = (3600.0 / freq_agg) if freq_agg and freq_agg > 0 else np.nan
        return pd.Series({
            "n_days": int(g["service_date"].nunique()),
            "n_trips_0700_1000": float(np.sum(g["n_trips_window"].astype(float).values)),
            "freq_per_hr_0700_1000": freq_agg,
            "headway_s_0700_1000": head_from_freq
        })

    lines = line_day.groupby(
        ["line_id", "route_id", "direction_id", "route_short_name", "route_long_name", "route_type", "agency_id"],
        dropna=False
    ).apply(agg_line).reset_index()

    # srdout for data
    st_for_trips = st.merge(trips2[["trip_id", "route_id", "direction_id"]], on="trip_id", how="left")
    st_for_trips["direction_id"] = st_for_trips["direction_id"].fillna("0").astype(str)
    trip_ids_union = set(trip_day["trip_id"].astype(str))
    st_for_trips = st_for_trips[st_for_trips["trip_id"].astype(str).isin(trip_ids_union)].copy()
    st_for_trips = st_for_trips.sort_values(["trip_id", "stop_sequence"])

    patterns = st_for_trips.groupby("trip_id")["stop_id"].apply(lambda x: "|".join(x.astype(str))).reset_index(
        name="pattern_key")
    trip_meta = trips2[["trip_id", "route_id", "direction_id"]].copy()
    trip_meta["direction_id"] = trip_meta["direction_id"].fillna("0").astype(str)
    patterns = patterns.merge(trip_meta, on="trip_id", how="left")
    patterns = patterns.merge(routes[["route_id", "route_short_name"]], on="route_id", how="left", suffixes=("", "_r"))
    patterns["route_short_name"] = patterns["route_short_name"].fillna(patterns["route_id"]).astype(str)
    patterns["line_id"] = patterns["route_short_name"].astype(str) + "_" + patterns["direction_id"].astype(str)

    pat_counts = patterns.groupby(["line_id", "pattern_key"], as_index=False).size().rename(columns={"size": "n_trips"})
    pat_counts = pat_counts.sort_values(["line_id", "n_trips"], ascending=[True, False])
    top_pat = pat_counts.groupby("line_id", as_index=False).first().rename(columns={"n_trips": "n_trips_top_pattern"})
    lines = lines.merge(top_pat[["line_id", "pattern_key", "n_trips_top_pattern"]], on="line_id", how="left")

    def explode_pattern(row):
        stops_list = str(row["pattern_key"]).split("|") if pd.notna(row["pattern_key"]) else []
        return pd.DataFrame({
            "line_id": [row["line_id"]] * len(stops_list),
            "stop_sequence": list(range(1, len(stops_list) + 1)),
            "stop_id": stops_list
        })

    line_stops = pd.concat([explode_pattern(r) for _, r in lines.iterrows()], ignore_index=True)
    line_stops = line_stops.merge(lines[["line_id", "route_id", "direction_id"]], on="line_id", how="left")

    trip_to_pat = patterns.merge(top_pat[["line_id", "pattern_key"]], on=["line_id", "pattern_key"], how="inner")[
        ["trip_id", "line_id"]]
    top_trip_ids = set(trip_to_pat["trip_id"].astype(str))

    st_top = st[st["trip_id"].astype(str).isin(top_trip_ids)].copy()
    st_top = st_top.sort_values(["trip_id", "stop_sequence"])
    st_top["next_stop_id"] = st_top.groupby("trip_id")["stop_id"].shift(-1)
    st_top["next_t_s"] = st_top.groupby("trip_id")["t_s"].shift(-1)
    st_top["seg_time_s"] = st_top["next_t_s"] - st_top["t_s"]
    seg_obs = st_top.dropna(subset=["next_stop_id", "seg_time_s"]).copy()
    seg_obs = seg_obs[(seg_obs["seg_time_s"] > 0) & (seg_obs["seg_time_s"] < 6 * 3600)]
    seg_obs = seg_obs.merge(trip_to_pat, on="trip_id", how="left")
    seg_obs = seg_obs.rename(
        columns={"stop_id": "from_stop_id", "next_stop_id": "to_stop_id", "stop_sequence": "from_seq"})

    seg_grp = seg_obs.groupby(["line_id", "from_seq", "from_stop_id", "to_stop_id"], as_index=False).agg(
        in_vehicle_time_s=("seg_time_s", "mean"),
        samples=("seg_time_s", "count")
    )
    seg_grp = seg_grp.merge(
        lines[["line_id", "route_id", "direction_id", "headway_s_0700_1000", "freq_per_hr_0700_1000"]], on="line_id",
        how="left")
    segments = seg_grp[
        ["line_id", "route_id", "direction_id", "from_seq", "from_stop_id", "to_stop_id", "in_vehicle_time_s",
         "samples", "headway_s_0700_1000", "freq_per_hr_0700_1000"]].copy()

    stop_line_frequency = line_stops.merge(lines[["line_id", "headway_s_0700_1000", "freq_per_hr_0700_1000"]],
                                           on="line_id", how="left")

    # transfers with grid-bucket example
    stops_xy = stops_out[["stop_id", "stop_lat", "stop_lon"]].copy()
    grid = float(walk_threshold_m) / 111000.0
    stops_xy["gx"] = (stops_xy["stop_lat"] / grid).astype(int)
    stops_xy["gy"] = (stops_xy["stop_lon"] / grid).astype(int)

    buckets = {}
    for r in stops_xy.itertuples(index=False):
        buckets.setdefault((r.gx, r.gy), []).append((r.stop_id, float(r.stop_lat), float(r.stop_lon)))
    neighbor = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
    links = []
    for (gx, gy), pts in buckets.items():
        cand = []
        for dx, dy in neighbor:
            cand.extend(buckets.get((gx + dx, gy + dy), []))
        for sid, lat, lon in pts:
            for tid, lat2, lon2 in cand:
                if sid == tid:
                    continue
                d_m = haversine_m(lat, lon, lat2, lon2)
                if d_m <= walk_threshold_m:
                    w_s = float(walk_penalty_s + d_m / walk_speed_mps)
                    links.append((sid, tid, d_m, w_s))
    transfers = pd.DataFrame(links, columns=["from_stop_id", "to_stop_id", "distance_m", "walk_time_s"])
    if not transfers.empty:
        transfers = transfers.groupby(["from_stop_id", "to_stop_id"], as_index=False).agg(
            distance_m=("distance_m", "min"),
            walk_time_s=("walk_time_s", "min")
        )

    # store the results
    stops_out.to_csv(os.path.join(out_dir, "stops.csv"), index=False)
    lines_out = lines[[
        "line_id", "route_id", "route_short_name", "route_long_name", "direction_id", "route_type", "agency_id",
        "n_trips_top_pattern", "n_trips_0700_1000", "headway_s_0700_1000", "freq_per_hr_0700_1000", "n_days"
    ]].copy()
    lines_out.to_csv(os.path.join(out_dir, "lines.csv"), index=False)
    line_stops[["line_id", "route_id", "direction_id", "stop_sequence", "stop_id"]].to_csv(
        os.path.join(out_dir, "line_stops.csv"), index=False)
    segments.to_csv(os.path.join(out_dir, "segments.csv"), index=False)
    stop_line_frequency[["line_id", "stop_id", "stop_sequence", "headway_s_0700_1000", "freq_per_hr_0700_1000"]].to_csv(
        os.path.join(out_dir, "stop_line_frequency.csv"), index=False)
    transfers.to_csv(os.path.join(out_dir, "transfers_walk_200m.csv"), index=False)

    meta = {
        "source": "GTFS zip",
        "agency_timezone": pick_timezone(dfs),
        "analysis_dates": [d.isoformat() for d in service_dates],
        "n_dates_requested": len(service_dates),
        "analysis_window_local": {
            "start_hhmm": seconds_to_hhmm(window.start_s),
            "end_hhmm": seconds_to_hhmm(window.end_s),
            "duration_s": window.duration_s
        },
        "frequency_aggregation": agg,
        "walk_transfer_threshold_m": walk_threshold_m,
        "walk_speed_mps": walk_speed_mps,
        "walk_penalty_s": walk_penalty_s
    }
    with open(os.path.join(out_dir, "metadata.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gtfs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--start-date")
    ap.add_argument("--end-date")
    ap.add_argument("--dates", nargs="*")
    ap.add_argument("--window", nargs=2, default=["07:00", "10:00"])
    ap.add_argument("--agg", choices=["mean", "median"], default="mean")
    ap.add_argument("--walk-threshold-m", type=float, default=200.0)
    ap.add_argument("--walk-speed-mps", type=float, default=1.4)
    ap.add_argument("--walk-penalty-s", type=float, default=30.0)
    args = ap.parse_args()

    if args.dates and len(args.dates):
        service_dates = [datetime.strptime(d, "%Y-%m-%d").date() for d in args.dates]
    elif args.start_date and args.end_date:
        service_dates = expand_dates(
            datetime.strptime(args.start_date, "%Y-%m-%d").date(),
            datetime.strptime(args.end_date, "%Y-%m-%d").date(),
        )
    else:
        raise SystemExit("Sys error. Please, Provide either --dates ... OR --start-date and --end-date")

    window = Window(parse_time_hours_mins(args.window[0]), parse_time_hours_mins(args.window[1]))
    dfs = read_gtfs_from_zip(args.gtfs)
    meta = build_supply_dataset(
        dfs=dfs,
        service_dates=service_dates,
        window=window,
        agg=args.agg,
        walk_threshold_m=args.walk_threshold_m,
        walk_speed_mps=args.walk_speed_mps,
        walk_penalty_s=args.walk_penalty_s,
        out_dir=args.out
    )
    print("Done. Wrote dataset to:", args.out)
    print(json.dumps(meta, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
