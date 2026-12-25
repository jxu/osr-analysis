"""Exploratory press alignment in map time. This does not simulate osu! scoring."""
import csv
from pathlib import Path

import numpy as np
from matplotlib.figure import Figure
from slider import Replay

from hit_timing import load_map, timing


def align(record):
    replay = Replay.from_path(record["replay_path"], retrieve_beatmap=False)
    path = Path(record["local_map_path"])
    summary, hits = timing(replay, load_map(path, replay))
    pairs = [(h["start_ms"], h["press_error_ms"], h["dx"], h["dy"])
             for h in hits if "button" in h]
    return np.asarray(pairs).reshape(-1, 4), summary["targets"], summary["presses"]


def main():
    with open("replays.csv", encoding="utf-8", newline="") as source:
        ready = [r for r in csv.DictReader(source) if r["local_map_path"] and r["replay_path"]]
    fig = Figure(figsize=(3.4*len(ready), 6), layout="constrained")
    axes = fig.subplots(2, len(ready), squeeze=False)
    Path("reports").mkdir(exist_ok=True)
    with open("reports/hit_review.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["beatmap_id", "targets", "presses", "matched", "min_ms",
                         "max_ms", "sd_ms", "within_3ms", "radius_4.5_to_5.5", "abs_dx_minus_dy_under_1"])
        for r, (hist, aim) in zip(ready, axes.T):
            pairs, targets, presses = align(r)
            ms, dt, dx, dy = pairs.T
            radius = np.hypot(dx, dy)
            band = (radius >= 4.5) & (radius <= 5.5)
            writer.writerow([r["beatmap_id"], targets, presses, len(ms), min(dt, default=None),
                             max(dt, default=None), round(dt.std(), 3) if len(dt) else None, sum(abs(dt) <= 3), sum(band), sum(abs(dx-dy) < 1)])
            hist.hist(dt, bins=np.arange(-50.5, 51), color="#146e87")
            hist.set_title(f"{r['beatmap_id']} · {r['mods'] or 'NM'}\n{len(ms)}/{targets} matched")
            hist.set_xlabel("Press − object time (ms)")
            hist.set_ylabel("Count")
            hist.set_xlim(-51, 51)
            aim.scatter(dx, dy, s=4, alpha=.36, color="#146e87", linewidths=0)
            aim.set(xlim=(-36,36), ylim=(36,-36), aspect="equal", xlabel="Horizontal offset",
                    ylabel="Vertical offset")
            aim.grid(alpha=.18)
    fig.suptitle("Press timing and cursor position relative to target center · map time and playfield units")
    fig.savefig("reports/hit_review.png", dpi=145)


if __name__ == "__main__":
    main()
