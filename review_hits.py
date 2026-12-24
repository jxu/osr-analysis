"""Exploratory press alignment in map time. This does not simulate osu! scoring."""
import csv
import hashlib
from pathlib import Path

import numpy as np
from matplotlib.figure import Figure
from slider import Beatmap, Replay, Spinner


def align(record):
    replay = Replay.from_path(record["replay_path"], retrieve_beatmap=False)
    path = Path(record["local_map_path"])
    if hashlib.md5(path.read_bytes()).hexdigest() != replay.beatmap_md5:
        raise ValueError(f"Replay/map mismatch: {path}")
    beatmap = Beatmap.from_path(path)
    objects = beatmap.hit_objects(hard_rock="HR" in record["mods"].split())
    targets = np.array([(round(o.time.total_seconds()*1000), *o.position)
                        for o in objects if not isinstance(o, Spinner)])
    # slider 0.8.4 passes the two primary button mask bits to key1/key2.
    presses = []
    previous = (False, False)
    frames = replay.actions
    if len(frames) > 1 and (frames[-1].offset-frames[-2].offset).total_seconds() == -12.345:
        frames = frames[:-1]
    for frame in frames:
        current = (frame.key1, frame.key2)
        if any(now and not old for now, old in zip(current, previous)):
            presses.append((round(frame.offset.total_seconds()*1000), *frame.position))
        previous = current
    clicks = np.array(presses)
    pairs = []
    # Mutual nearest timestamps prevent assigning one click to multiple objects.
    for i, (ms, x, y) in enumerate(targets):
        time, cx, cy = clicks[np.abs(clicks[:, 0] - ms).argmin()]
        if abs(time-ms) <= 50 and np.abs(targets[:, 0]-time).argmin() == i:
            pairs.append((ms, time-ms, cx-x, cy-y))
    return np.array(pairs), len(targets), len(presses)


def main():
    with open("provenance.csv", encoding="utf-8", newline="") as source:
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
            writer.writerow([r["beatmap_id"], targets, presses, len(ms), int(dt.min()),
                             int(dt.max()), round(dt.std(), 3), sum(abs(dt) <= 3), sum(band), sum(abs(dx-dy) < 1)])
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
