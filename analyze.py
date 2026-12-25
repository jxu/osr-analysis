"""Review cursor movements and input timing in standard osu! replays for manual review."""
import argparse
import csv
import hashlib
from pathlib import Path

import numpy as np
from slider import Replay
from slider.mod import Mod

from replay_metadata import score_metadata
from hit_timing import HIT_FIELDS, frames, hold_spacing, load_map, plot_sliders, timing


def clean(actions):
    rows = {}
    duplicates = 0
    last = None
    previous = None
    for frame in actions:
        t = round(frame.offset.total_seconds() * 1000)
        x, y = frame.position
        if t < 0 or (x, y) == (256, -500):
            continue
        if last is not None and t < last:
            # Stable can emit a redundant idle sample 1 ms out of order after skipping an intro.
            if (t == last - 1 and rows[last] == (x, y)
                    and not (previous.key1 or previous.key2 or frame.key1 or frame.key2)):
                continue
            raise ValueError("Unexpected backwards timestamp")
        if not np.isfinite([x, y]).all():
            raise ValueError("Invalid cursor coordinate")
        duplicates += t in rows
        rows[t] = (x, y)
        last = t
        previous = frame
    return np.array(list(rows)), np.array(list(rows.values())), duplicates


def length(v):
    return np.linalg.norm(v, axis=-1)


CENTER_FIELDS = [
    'file', 'group', 'targets', 'matched', 'radius_units', 'p50_units', 'p95_units',
    'p50_radius', 'p95_radius', 'within_40pct_radius', 'within_1_unit', 'triples',
    'median_before_gap_real_ms', 'median_after_gap_real_ms', 'median_before_units',
    'median_press_units', 'median_after_units',
]


def centering(hits, t, xy, radius, rate):
    """Compare the recorded press to neighboring samples of the same target."""
    for group in ('circle', 'slider', 'stream', 'jump'):
        targets = [h for h in hits if h['kind'] == group or h.get('pattern') == group]
        matched = [h for h in targets if 'button' in h]
        distances = np.array([np.hypot(h['dx'], h['dy']) for h in matched])
        fractions = distances / radius
        # Only use unambiguous press positions and continuous samples on both sides.
        triples = []
        for h in matched:
            ms = h['start_ms'] + h['press_error_ms']
            i = np.searchsorted(t, ms)
            if i == 0 or i >= len(t)-1 or t[i] != ms:
                continue
            before, after = ms - t[i-1], t[i+1] - ms
            if max(before, after) > 40 or h['duplicate_press_ms']:
                continue
            center = xy[i] - (h['dx'], h['dy'])
            triples.append([before / rate, after / rate, *length(xy[i-1:i+2] - center)])
        medians = np.median(triples, axis=0) if triples else [None] * 5
        n = len(matched)
        yield dict(group=group, targets=len(targets), matched=n, radius_units=radius,
                   p50_units=np.median(distances) if n else None,
                   p95_units=np.percentile(distances, 95) if n else None,
                   p50_radius=np.median(fractions) if n else None,
                   p95_radius=np.percentile(fractions, 95) if n else None,
                   within_40pct_radius=int(sum(fractions <= .4)),
                   within_1_unit=int(sum(distances <= 1)),
                   triples=len(triples), median_before_gap_real_ms=medians[0],
                   median_after_gap_real_ms=medians[1], median_before_units=medians[2],
                   median_press_units=medians[3], median_after_units=medians[4])


def measure(t, xy):
    # Evaluate on a common clock. Never interpolate across a recording gap.
    centers = np.arange(t[0] + 75, t[-1] - 74, 10)

    def at(times):
        return np.column_stack([np.interp(times, t, axis) for axis in xy.T])

    middle = at(centers)
    incoming = middle - at(centers - 50)
    outgoing = at(centers + 50) - middle
    before, after = length(incoming), length(outgoing)
    cosine = (incoming * outgoing).sum(axis=1) / np.maximum(before * after, 1e-10)
    angle = np.degrees(np.arccos(cosine.clip(-1, 1)))
    angle[(before < 1) | (after < 1)] = 0
    start, end = at(centers - 75), at(centers + 75)
    chords = end - start
    spans = length(chords)
    for i, ms in enumerate(centers):
        a, b = before[i], after[i]
        turn = angle[i]
        deviation = None
        lo, hi = np.searchsorted(t, [ms - 75, ms + 75])
        if spans[i] >= 100 and hi - lo >= 5:
            # Distance to the finite segment, using original samples.
            points = xy[lo:hi] - start[i]
            u = (points @ chords[i] / spans[i] ** 2).clip(0, 1)
            deviation = length(points - u[:, None] * chords[i]).max()
        yield dict(
            time_ms=ms, speed=a * 20, next_speed=b * 20, turn_deg=turn,
            span=spans[i], max_deviation=deviation,
            fast=a * 20,
            stop=(a - b) * 20 if b <= 0.2 * a else 0,
            reversal=min(a, b) * 20 if turn >= 135 else 0,
            straight=spans[i] / (1 + deviation) if deviation is not None else 0,
        )


KINDS = ("fast", "stop", "reversal", "straight")


def rank(windows, count):
    for kind in KINDS:
        selected = []
        for row in sorted(windows, key=lambda w: w[kind], reverse=True):
            if row[kind] <= 0 or len(selected) >= count:
                break
            if all(abs(row["time_ms"] - ms) >= 300 for ms in selected):
                selected.append(row["time_ms"])
                yield dict(kind=kind, rank=len(selected), **row)


def plot(path, t, xy, events):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig = Figure(figsize=(12, 3.4), layout="constrained")
    FigureCanvasAgg(fig)
    for ax, kind in zip(fig.subplots(1, 4), KINDS):
        ax.set_title(kind.capitalize())
        event = next((e for e in events if e["kind"] == kind), None)
        if event is None:
            ax.set_axis_off()
            continue
        ms = event["time_ms"]
        gaps = np.flatnonzero(np.diff(t) > 40)
        left = max([t[j+1] for j in gaps if t[j+1] <= ms] + [ms - 150])
        right = min([t[j] for j in gaps if t[j] >= ms] + [ms + 150])
        mask = (t >= left) & (t <= right)
        x, y = xy[mask].T
        ax.plot(x, y, color="#a4b4c6", lw=1)
        ax.scatter(x, y, c=t[mask] - ms, cmap="viridis", s=22)
        ax.scatter(*(np.interp(ms, t, axis) for axis in xy.T),
                   facecolors="none", edgecolors="red", s=95)
        ax.set_aspect("equal", adjustable="datalim")
        ax.invert_yaxis()
        ax.set_xlabel(f"{ms / 1000:.3f} s")
    fig.suptitle(f"{path.stem}    |    300 ms trails, purple to yellow    |    red ring at review time")
    fig.savefig(path, dpi=145)


def load_replay(path, rate=None):
    data = path.read_bytes()
    replay = Replay.parse(data, retrieve_beatmap=False)
    if rate is None and replay.version >= 30000001:
        _, extra = score_metadata(data, replay.version)
        for mod in extra.get("mods", []):
            if mod["acronym"] in ("DT", "NC", "HT", "DC"):
                default = 1.5 if mod["acronym"] in ("DT", "NC") else 0.75
                rate = float(mod.get("settings", {}).get("speed_change", default))
                if not np.isfinite(rate) or rate <= 0:
                    raise ValueError("Invalid replay playback rate")
    return replay, rate


def analyze(path, out, count, name, maps, rate=None, centers=None):
    replay, rate = load_replay(path, rate)
    if replay.mode.value != 0:
        raise ValueError("Only osu!standard supported")
    actions = frames(replay)
    t, xy, duplicates = clean(actions)
    dt = np.diff(t)
    breaks = np.flatnonzero(dt > 40) + 1
    windows = []
    for idx in np.split(np.arange(len(t)), breaks):
        if len(idx) and t[idx[-1]] - t[idx[0]] >= 150:
            windows.extend(measure(t[idx], xy[idx]))
    if not windows:
        raise ValueError("No continuous 150 ms of movement recorded")
    events = list(rank(windows, count))
    if events:
        plot(out / (name + ".png"), t, xy, events)
    deviations = np.array([w["max_deviation"] for w in windows if w["max_deviation"] is not None])
    judged = replay.count_300 + replay.count_100 + replay.count_50 + replay.count_miss
    points = 6 * replay.count_300 + 2 * replay.count_100 + replay.count_50
    flags = [name for name in Mod.__members__ if getattr(replay, name, False)]
    summary = dict(file=str(path), version=replay.version, samples=len(t),
                   player=replay.player_name or '', played_utc=replay.timestamp.isoformat(timespec='microseconds') + 'Z',
                   header_mods=' '.join(flags) or 'NM', judged=judged,
                   classic_accuracy_pct=100 * points / (6 * judged) if judged else None,
                   duplicate_ms=duplicates, long_windows=len(deviations),
                   within_0_5_units=int(sum(deviations <= 0.5)), gaps=len(breaks), median_dt_ms=np.median(dt),
                   speed_p99=np.percentile([w["speed"] for w in windows], 99))
    summary.update({kind + "_max": max(w[kind] for w in windows) for kind in KINDS})
    hits = []
    map_path = maps.get(replay.beatmap_md5)
    summary['map_path'] = str(map_path) if map_path else ''
    if map_path:
        metrics, hits = timing(replay, load_map(map_path, replay), rate)
        summary.update(metrics)
        if centers is not None:
            groups = centering(hits, t, xy, metrics['radius_units'], metrics['rate'])
            centers.extend(dict(file=str(path), **row) for row in groups)
        plot_sliders(out / (name + "-sliders.png"), hits)
    return summary, [dict(file=str(path), **event) for event in events], hits


def write_csv(path, rows, fields):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()})


HISTORY_METRICS = ['classic_accuracy_pct', 'estimated_ur', 'hold_p50_ms', 'holds_41_92ms_pct',
                   'releases_within_2ms_pct', 'entry_delay_mean_ms', 'entry_within_2ms_pct']
HISTORY_FIELDS = ['player', 'played_utc', 'file', 'map_path', 'version', 'header_mods', 'rate',
                  'judged', 'matched', 'circle_holds', 'releases_matched', 'entry_crossings',
                  *HISTORY_METRICS, *['delta_' + key for key in HISTORY_METRICS]]


def history(summaries):
    previous = None
    for row in sorted(summaries, key=lambda r: (r['player'], r['played_utc'], r['file'])):
        record = {key: row.get(key) for key in HISTORY_FIELDS}
        if previous and row['player'] and previous['player'] == row['player']:
            for key in HISTORY_METRICS:
                if row.get(key) is not None and previous.get(key) is not None:
                    record['delta_' + key] = row[key] - previous[key]
        yield record
        previous = row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="*", type=Path, default=[Path("replays")])
    parser.add_argument("--out", type=Path, default=Path("reports"))
    parser.add_argument("--top", type=int, default=5)
    parser.add_argument("--maps", type=Path, default=Path("maps"), help="Folder of .osu files")
    parser.add_argument("--rate", type=float, help="Override default mod playback rate for all inputs")
    args = parser.parse_args()
    if args.rate is not None and (not np.isfinite(args.rate) or args.rate <= 0):
        parser.error("--rate must be positive and finite")
    maps = {hashlib.md5(p.read_bytes()).hexdigest(): p for p in args.maps.rglob("*.osu")}
    files = sorted({p for root in args.inputs for p in (root.rglob("*.osr") if root.is_dir() else [root])})
    if not files or args.top < 1:
        parser.error("Provide replay files and a positive --top")
    args.out.mkdir(parents=True, exist_ok=True)
    summaries, events, hits, spacing = [], [], [], []
    centers = []
    for number, path in enumerate(files, 1):
        name = path.stem
        if sum(p.stem == name for p in files) > 1:
            name = f"{number}-{name}"
        summary, found, aligned = analyze(path, args.out, args.top, name, maps, args.rate, centers)
        hits.extend(dict(file=str(path), **h) for h in aligned)
        summaries.append(summary)
        events.extend(found)
        detail = "no matching beatmap"
        if summary["map_path"]:
            detail = f"slider releases at 0/+1 ms {summary['releases_0_1ms']}/{summary['releases_matched']}"
            spacing.extend(dict(file=str(path), **row) for row in hold_spacing(aligned))
            detail += (f", within ±2 map ms {summary['releases_within_2ms']}/{summary['releases_matched']}"
                       f", holds 41–92 ms {summary['holds_41_92ms']}/{summary['circle_holds']}"
                       f", entry delay ≤2 ms {summary['entry_within_2ms']}/{summary['entry_crossings']}"
                       f", holds within ±2 ms {summary['holds_within_2ms']}/{summary['circle_holds']}"
                       f", late entries {summary['late_entries']}/{summary['late_circles']}")
            if summary['estimated_ur'] is not None:
                detail += f", estimated UR {summary['estimated_ur']:.2f}"
        print(f"{path}  p99 speed {summary['speed_p99']:.0f} units/s, {len(found)} review windows, {detail}")
    fields = list(dict.fromkeys(key for summary in summaries for key in summary))
    write_csv(args.out / "summary.csv", summaries, fields)
    write_csv(args.out / "centering.csv", centers, CENTER_FIELDS)
    write_csv(args.out / "history.csv", history(summaries), HISTORY_FIELDS)
    write_csv(args.out / "hold_spacing.csv", spacing,
              ["file", "next_gap_real_ms", "holds", "mean_ms", "median_ms", "std_ms"])
    write_csv(args.out / "hits.csv", hits, ["file", *HIT_FIELDS])
    write_csv(args.out / "events.csv", events, [
        "file", "kind", "rank", "time_ms", "speed", "next_speed", "turn_deg",
        "span", "max_deviation", *KINDS])


if __name__ == "__main__":
    main()
