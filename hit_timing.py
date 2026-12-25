"""Exploratory osu!standard input alignment, independent of provenance labels."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
import hashlib

import numpy as np
from slider import Beatmap, Slider, Spinner
from slider.mod import circle_radius


def frames(replay):
    actions = replay.actions
    if len(actions) >= 2 and (actions[-1].offset - actions[-2].offset).total_seconds() == -12.345:
        return actions[:-1]
    return actions


def load_map(path, replay):
    if hashlib.md5(path.read_bytes()).hexdigest() != replay.beatmap_md5:
        raise ValueError(f"Replay/map mismatch: {path}")
    return Beatmap.from_path(path)


@dataclass
class Press:
    start: int
    button: int
    position: tuple
    end: int | None = None
    previous: tuple | None = None


def button_presses(actions):
    # slider 0.8.4 exposes the primary mouse/keyboard mask bits as key1/key2.
    # Preserve frame order even when several transitions share a timestamp.
    active = {}
    presses = []
    last = previous = None
    for frame in actions:
        ms = round(frame.offset.total_seconds() * 1000)
        if ms < 0 or tuple(frame.position) == (256, -500):
            continue
        # Keep the last sample at the preceding distinct timestamp.
        if last is not None and ms != last[0]:
            previous = last
        last = (ms, frame.position)
        for button, down in enumerate((frame.key1, frame.key2), 1):
            if down and button not in active:
                active[button] = Press(ms, button, frame.position, previous=previous)
                presses.append(active[button])
            elif not down and button in active:
                active.pop(button).end = ms
    return presses


def nearest(times, ms):
    """Return the unique nearest index, excluding ties and duplicate times."""
    i = bisect_left(times, ms)
    if i and (i == len(times) or ms - times[i-1] < times[i] - ms):
        i -= 1
    if not times:
        return None
    for j in (i-1, i+1):
        if 0 <= j < len(times) and abs(times[j] - ms) == abs(times[i] - ms):
            return None
    return i


HIT_FIELDS = ['kind', 'start_ms', 'end_ms', 'button', 'press_error_ms', 'dx', 'dy',
              'radius_fraction', 'hold_real_ms', 'release_error_ms', 'hold_within_2ms',
              'previous_radius_fraction', 'previous_gap_real_ms', 'late_entry']


def align(objects, presses, radius, rate):
    targets = [o for o in objects if not isinstance(o, Spinner)]
    starts = [round(o.time.total_seconds() * 1000) for o in targets]
    clicks = [p.start for p in presses]
    for i, (obj, ms) in enumerate(zip(targets, starts)):
        slider = isinstance(obj, Slider)
        row = dict(kind='slider' if slider else 'circle', start_ms=ms)
        if slider:
            # slider 0.8.4 truncates end_time. Round the full duration including repeats.
            row['end_ms'] = ms + round(obj.num_beats * obj.ms_per_beat)
        j = nearest(clicks, ms)
        if j is not None and abs(clicks[j] - ms) <= 50 and nearest(starts, clicks[j]) == i:
            p = presses[j]
            dx, dy = np.subtract(p.position, obj.position)
            row.update(button=p.button, press_error_ms=p.start-ms, dx=dx, dy=dy,
                       radius_fraction=np.hypot(dx, dy) / radius)
            if p.end is not None:
                row['hold_real_ms'] = (p.end - p.start) / rate
                if not slider and p.previous is not None and row['radius_fraction'] <= 1:
                    prev_ms, position = p.previous
                    row['previous_radius_fraction'] = np.linalg.norm(np.subtract(position, obj.position)) / radius
                    row['previous_gap_real_ms'] = (p.start - prev_ms) / rate
                    if row['press_error_ms'] > 15 * rate:
                        row['late_entry'] = int(row['previous_radius_fraction'] > 1)
                # Use a stricter window for attributing a release to a slider.
                if slider and bisect_right(clicks, ms+40) - bisect_left(clicks, ms-40) == 1:
                    row['release_error_ms'] = p.end - row['end_ms']
        yield row


def circle_metrics(hits):
    """Annotate eligible circles and pool counts after computing per-button medians."""
    circles = [h for h in hits if h['kind'] == 'circle' and 'hold_real_ms' in h
               and h['radius_fraction'] <= 1]
    result = {}
    for button in (1, 2):
        group = [h for h in circles if h['button'] == button]
        median = np.median([h['hold_real_ms'] for h in group]) if group else None
        result[f'button{button}_median_hold_ms'] = median
        result[f'button{button}_holds'] = len(group)
        for h in group:
            # Allow floating-point noise at the inclusive boundary after rate conversion.
            h['hold_within_2ms'] = int(abs(h['hold_real_ms'] - median) <= 2 + 1e-9)
    close = sum(h['hold_within_2ms'] for h in circles)
    late = [h['late_entry'] for h in circles if 'late_entry' in h]
    result.update(circle_holds=len(circles), holds_within_2ms=close,
                  holds_within_2ms_pct=100 * close / len(circles) if circles else None,
                  late_circles=len(late), late_entries=sum(late),
                  late_entries_pct=100 * sum(late) / len(late) if late else None)
    return result


def timing(replay, beatmap, rate=None):
    if rate is None:
        rate = 1.5 if replay.double_time or replay.nightcore else 0.75 if replay.half_time else 1
    mods = dict(hard_rock=replay.hard_rock, easy=replay.easy)
    presses = button_presses(frames(replay))
    radius = circle_radius(beatmap.cs(**mods))
    hits = list(align(beatmap.hit_objects(**mods), presses, radius, rate))
    errors = [h['press_error_ms'] for h in hits if 'press_error_ms' in h]
    releases = [h['release_error_ms'] for h in hits if 'release_error_ms' in h]
    circles = [h['radius_fraction'] for h in hits if h['kind'] == 'circle' and 'button' in h]
    close = sum(e in (0, 1) for e in releases)
    summary = dict(
        rate=rate, targets=len(hits), presses=len(presses), matched=len(errors),
        estimated_ur=10 * np.std(errors) / rate if len(errors) >= 2 else None,
        circles_matched=len(circles), circles_edge=sum(0.95 <= d <= 1 for d in circles),
        circles_outside=sum(d > 1 for d in circles),
        sliders=sum(h['kind'] == 'slider' for h in hits), releases_matched=len(releases),
        releases_0_1ms=close, releases_0_1ms_pct=100 * close / len(releases) if releases else None,
    )
    summary.update(circle_metrics(hits))
    return summary, hits


def plot_sliders(path, hits):
    from matplotlib.figure import Figure

    sliders = [h for h in hits if 'release_error_ms' in h]
    if not sliders:
        return
    fig = Figure(figsize=(10, 5), layout='constrained')
    axes = fig.subplots(1, 2, sharey=True)
    for ax, field, title, color in zip(
        axes, ('press_error_ms', 'release_error_ms'),
        ('Press relative to slider start', 'Release relative to slider end'),
        ('#216c92', '#a13d25'),
    ):
        errors = [h[field] for h in sliders]
        close = sum(e in (0, 1) for e in errors)
        ax.axhline(0, color='#778899', lw=.8)
        ax.scatter([h['start_ms']/1000 for h in sliders], errors, s=14, color=color, alpha=.75)
        ax.set(title=f'{title}\n{close} of {len(errors)} at 0 or +1 ms', xlabel='Map time (seconds)')
        ax.grid(alpha=.15)
    axes[0].set_ylabel('Timing error (map ms) · negative = early')
    fig.suptitle(path.stem)
    fig.savefig(path, dpi=145)
