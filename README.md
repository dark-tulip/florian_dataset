# Florian (Optimal Strategies) dataset - prepared from GTFS

This package contains a *supply-side* dataset derived from the provided GTFS feed.

> Due to internal regulations, we took data for 1 day

## Chosen representative day / service

- service_id: `service_2024-08-20`
- date: 2024-08-20 (Tuesday)
- analysis window (local): 07:00–10:00

Headways/frequencies are computed from trip `start_time` within the analysis window.

## Files

- `stops.csv` - stop coordinates and names
- `lines.csv` - one row per (route, direction) with headway/frequency
- `line_stops.csv` - stop sequence for each line (using the most common stop pattern)
- `segments.csv` - directed in-vehicle links between consecutive stops for each line, with average travel time
- `stop_line_frequency.csv` - convenience table: frequency/headway for every (stop, line)
- `transfers_walk_200m.csv` - synthetic walking transfer links between nearby stops (<= 200 m)
- `metadata.json` - how the dataset was built

## Missing pieces you must add to run an assignment

- OD matrix (demand)
- zones/centroids + access/egress connectors to stops

If your implementation expects a specific schema (e.g., boarding links, alighting links, hypergraph format), you can
build it directly from:

- stop_line_frequency (boarding + expected wait = headway/2)
- segments (in-vehicle links)
- transfers_walk_200m (transfer walking links)


---

## Data dictionary (field annotations)

## stops.csv
| Field | Description | Unit | Type/example |
|---|---|---:|---|
| `stop_id` | Stop identifier from GTFS `stops.stop_id` | — | string |
| `stop_name` | Stop name from GTFS `stops.stop_name` | — | string |
| `stop_lat` | Stop latitude | degrees | float |
| `stop_lon` | Stop longitude | degrees | float |

## lines.csv
One row = one transit line **(route_id + direction_id)**.

| Field | Description | Unit | Type/example |
|---|---|---:|---|
| `line_id` | Synthetic line ID: `{route_short_name}_{direction_id}` | — | string, e.g. `46_1` |
| `route_id` | Route identifier from GTFS `routes.route_id` | — | string |
| `route_short_name` | Short route name from GTFS `routes.route_short_name` | — | string/int |
| `route_long_name` | Long route name from GTFS `routes.route_long_name` | — | string |
| `direction_id` | Direction (as in GTFS) | — | int (in this feed: 1/2) |
| `route_type` | Route type from GTFS `routes.route_type` (e.g., 3=bus) | — | int |
| `agency_id` | Agency identifier from GTFS `routes.agency_id` | — | string |
| `n_trips_top_pattern` | Number of trips on the selected date that match the **top stop pattern** (see `line_stops.csv`) | trips | int |
| `n_trips_0700_1000` | Number of trips whose first departure falls within 07:00–10:00 | trips | float/int |
| `headway_s_0700_1000` | Estimated average headway (mean time between departures) in 07:00–10:00 | seconds | float |
| `freq_per_hr_0700_1000` | Frequency in 07:00–10:00 (approx. `3600 / headway_s`) | 1/hour | float |

## line_stops.csv
Stop sequence for each line. Uses the **most frequent stop_sequence pattern** (by number of trips) on the selected date.

| Field | Description | Unit | Type/example |
|---|---|---:|---|
| `line_id` | Foreign key to `lines.line_id` | — | string |
| `route_id` | Foreign key to `lines.route_id` | — | string |
| `direction_id` | Foreign key to `lines.direction_id` | — | int |
| `stop_sequence` | Stop order index in the pattern (as in GTFS) | — | int |
| `stop_id` | Stop identifier (foreign key to `stops.stop_id`) | — | string |

## segments.csv
Directed segments between **adjacent** stops in `line_stops` (i.e., `stop_sequence` and `stop_sequence+1`).

| Field | Description | Unit | Type/example |
|---|---|---:|---|
| `line_id` | Foreign key to `lines.line_id` | — | string |
| `route_id` | Foreign key to GTFS `routes.route_id` | — | string |
| `direction_id` | Direction | — | int |
| `from_seq` | `stop_sequence` of the origin stop | — | int |
| `from_stop_id` | Origin stop | — | string |
| `to_stop_id` | Next stop | — | string |
| `in_vehicle_time_s` | Mean in-vehicle travel time between `from_stop_id` and `to_stop_id` from `stop_times` (computed over trips of the top pattern) | seconds | float |
| `samples` | Number of observations (trips) used to compute `in_vehicle_time_s` | trips | int |
| `headway_s_0700_1000` | Duplicated from `lines` for convenience | seconds | float |
| `freq_per_hr_0700_1000` | Duplicated from `lines` for convenience | 1/hour | float |

## stop_line_frequency.csv
Helper table for computing stop-level waiting/boarding components.

| Field | Description | Unit | Type/example |
|---|---|---:|---|
| `line_id` | Line identifier | — | string |
| `stop_id` | Stop identifier | — | string |
| `stop_sequence` | Stop position within the line’s top pattern | — | int |
| `headway_s_0700_1000` | Line headway in the analysis window | seconds | float |
| `freq_per_hr_0700_1000` | Line frequency in the analysis window | 1/hour | float |

## transfers_walk_200m.csv
Synthetic walking links between stops within ≤ 200 m.

`walk_time_s` is computed as:
`walk_penalty_s + distance_m / walk_speed_mps`  
(parameters `walk_penalty_s` and `walk_speed_mps` are stored in `metadata.json`).

| Field | Description | Unit | Type/example |
|---|---|---:|---|
| `from_stop_id` | Origin stop | — | string |
| `to_stop_id` | Destination stop | — | string |
| `distance_m` | Great-circle distance between stops | meters | float |
| `walk_time_s` | Walking time plus fixed penalty | seconds | float |

## metadata.json
| Field | Description |
|---|---|
| `source` | Input source (GTFS archive) |
| `agency_timezone` | Feed timezone |
| `analysis_service_id` / `analysis_date` | Selected service_id and date |
| `analysis_window_local` | Analysis time window |
| `walk_transfer_threshold_m` | Distance threshold for walk transfers |
| `walk_speed_mps`, `walk_penalty_s` | Parameters used to compute walking time |
| `notes` | Important notes on the computation methodology |

---

## How to use this for the Florian / Optimal Strategies algorithm
The dataset contains the required components to build the assignment graph:
- **waiting/boarding** at stops from `stop_line_frequency.csv` (often approximated as `headway/2`)
- **in-vehicle travel** from `segments.csv`
- **walking transfers** from `transfers_walk_200m.csv`

OD demand matrices and zone-to-stop connectors must be provided separately.

---

Из предыдущего датасета https://doi.org/10.5281/zenodo.15769359 был собран новый `supply`-датасет под Florian-а:
- линии (`route+direction`),
- последовательности остановок,
- сегменты между остановками с усреднённым временем в пути,
- частоты/хедвеи и пешеходные трансферы между близкими остановками.

Что внутри (`florian_dataset/`):
- `stops.csv`  остановки (id, name, lat, lon)
- `lines.csv`  линии (route_id + direction_id) + headway/frequency в окне
- `line_stops.csv` последовательность остановок для каждой линии (взял самый частый паттерн по stop_sequence)
- `segments.csv` -  from_stop -> to_stop + in_vehicle_time_s (среднее по рейсам этого паттерна) + headway
- `stop_line_frequency.csv` — удобная таблица (stop, line) → headway/frequency
- `transfers_walk_200m.csv` — синтетические walk-переходы между остановками ≤200 м


Для датасета был выбран день в фиде: `service_2024-08-20`
- окно для частот от `07:00–10:00` (локальное время фида)
- `headway` оценен по факту `start_time` рейсов в этом окне
- `walk`-трансферы сделаны по геодистанции (`V=1.4 м/с + 30с` штраф)

Единственное, тут нет OD-матриц (матриц корреспонденций), их нужно добавить отдельно (спрос + доступ к остановкам