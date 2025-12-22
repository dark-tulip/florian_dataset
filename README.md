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