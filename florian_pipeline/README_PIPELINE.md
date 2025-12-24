# Multi-day GTFS for Florian dataset pipeline

This Module contains a reproducible pipeline, that builds the dataset for Florian
from a GTFS feed and **supports multiple days**

## What additional included

- Pass **multiple dates** (f ex a whole week) and aggregate:
  - line frequencies within a time window (default 07:00–10:00)
  - segment travel times across all trips that match the **top stop pattern**
- Output schema is compatible with the earlier dataset from the prev folder
  `stops.csv`, `lines.csv`, `line_stops.csv`, `segments.csv`, `stop_line_frequency.csv`,
  `transfers_walk_200m.csv`, `metadata.json`.

## OS env Requirements

- Python 3.10+
- pandas, numpy (`pip install pandas numpy`)

## 2. Usage

### 2.1 Build for a date range (e.g., one week)

```bash
python build_florian_dataset.py \
  --gtfs path/to/gtfs.zip \
  --out out/florian_dataset_week \
  --start-date 2024-08-19 --end-date 2024-08-25 \
  --window 07:00 10:00 \
  --agg mean
```

### 2.2 Build for an explicit list of dates

```bash
python build_florian_dataset.py \
  --gtfs path/to/gtfs.zip \
  --out out/florian_dataset_3days \
  --dates 2024-08-20 2024-08-21 2024-08-22 \
  --window 07:00 10:00 \
  --agg median
```

## 3. Aggregation details

- **Line frequencies/headways**
  - Per date & per line, trip start time is took by **first stop** of the trip
  - Within the analysis window:
    - `freq_per_hr_day = n_trips / window_hours`
    - aggregate by mean across dates
    - `headway_s = 3600 / freq_per_hr` (derived)

- **Top stop pattern**
  - For each line, we select the stop sequence pattern occurring most often across selected dates
  - `line_stops.csv` got from that pattern

- **Segment in-vehicle times**
  - For trips matching the top pattern, segment time is computed as the difference between consecutive `stop_times`
    timestamps and averaged across all observations.

- **Walking transfers**
  - Synthetic links between stops within the threshold (default 200 m):
    `walk_time_s = walk_penalty_s + distance_m / walk_speed_mps`

## Note!

> This pipeline produces *supply-side* inputs. For passenger distributions you still need to find:
- OD matrix (demand)
- zone-to-stop connectors
