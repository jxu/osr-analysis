"""Exploratory osu!standard input alignment, independent of provenance labels."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
import hashlib
from math import ceil, dist, sqrt

import numpy as np
from slider import Beatmap, Slider, Spinner
from slider.mod import circle_radius, od_to_ms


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
    frame_index: int | None = None


def button_presses(actions):
    # slider 0.8.4 exposes the primary mouse/keyboard mask bits as key1/key2.
    # Preserve frame order even when several transitions share a timestamp.
    active = {}
    presses = []
    last = previous = None
    for index, frame in enumerate(actions):
        ms = round(frame.offset.total_seconds() * 1000)
        if ms < 0 or tuple(frame.position) == (256, -500):
            continue
        # Keep the last sample at the preceding distinct timestamp.
        if last is not None and ms != last[0]:
            previous = last
        last = (ms, frame.position)
        for button, down in enumerate((frame.key1, frame.key2), 1):
            if down and button not in active:
                active[button] = Press(ms, button, frame.position, previous=previous, frame_index=index)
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
              'previous_radius_fraction', 'previous_gap_real_ms', 'late_entry',
              'entry_after_start_real_ms', 'entry_delay_real_ms', 'entry_gap_map_ms',
              'next_gap_real_ms', 'pattern', 'inside_300_window', 'duplicate_press_ms']


def trace_entry(row, p, actions, center, radius, rate):
    """Trace the final continuous visit to the circle back from the press frame."""
    end, inside = p.start, p.position
    for index in range(p.frame_index - 1, -1, -1):
        frame = actions[index]
        start = round(frame.offset.total_seconds() * 1000)
        gap = end - start
        if start < 0 or tuple(frame.position) == (256, -500) or not 0 <= gap <= 40:
            return
        if dist(frame.position, center) > radius:
            if not gap:
                return
            # Solve |inside - center + u * (outside - inside)| = radius.
            v = np.subtract(frame.position, inside)
            q = np.subtract(inside, center)
            a, b = v @ v, q @ v
            u = (sqrt(max(0, b*b + a*(radius**2 - q @ q))) - b) / a
            crossing = end - gap * u
            if crossing > row['start_ms']:
                row.update(entry_after_start_real_ms=(crossing - row['start_ms']) / rate,
                           entry_delay_real_ms=(p.start - crossing) / rate,
                           entry_gap_map_ms=gap)
            return
        if start <= row['start_ms']:
            return
        end, inside = start, frame.position


def align(objects, presses, radius, rate, actions=None):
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
            if actions is not None:
                row['duplicate_press_ms'] = int(any(
                    0 <= k < len(actions) and actions[k].offset == actions[p.frame_index].offset
                    for k in (p.frame_index - 1, p.frame_index + 1)))
            dx, dy = np.subtract(p.position, obj.position)
            row.update(button=p.button, press_error_ms=p.start-ms, dx=dx, dy=dy,
                       radius_fraction=np.hypot(dx, dy) / radius)
            if p.end is not None:
                row['hold_real_ms'] = (p.end - p.start) / rate
                if not slider and p.previous is not None and row['radius_fraction'] <= 1:
                    prev_ms, position = p.previous
                    row['previous_radius_fraction'] = np.linalg.norm(np.subtract(position, obj.position)) / radius
                    row['previous_gap_real_ms'] = (p.start - prev_ms) / rate
                    if actions is not None and row['press_error_ms'] > 0:
                        trace_entry(row, p, actions, obj.position, radius, rate)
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
    holds = sorted(h['hold_real_ms'] for h in circles)
    below = sum(ms < 41 for ms in holds)
    above = sum(ms > 92 for ms in holds)
    within = len(holds) - below - above
    result.update(holds_below_41ms=below, holds_above_92ms=above, holds_41_92ms=within,
                  holds_41_92ms_pct=100 * within / len(holds) if holds else None)
    for pct in (0, 5, 50, 95, 100):
        result[f'hold_p{pct}_ms'] = np.percentile(holds, pct) if holds else None
    # Shortest observed interval covering at least 99% of eligible holds.
    width = ceil(.99 * len(holds)) - 1
    best = min(range(len(holds) - width), key=lambda i: holds[i+width] - holds[i]) if holds else None
    result['hold_99_low_ms'] = holds[best] if holds else None
    result['hold_99_high_ms'] = holds[best+width] if holds else None
    delays = [h['entry_delay_real_ms'] for h in circles if 'entry_delay_real_ms' in h]
    prompt = sum(d <= 2 + 1e-9 for d in delays)
    result.update(entry_crossings=len(delays), entry_within_2ms=prompt,
                  entry_within_2ms_pct=100 * prompt / len(delays) if delays else None,
                  entry_delay_mean_ms=np.mean(delays) if delays else None,
                  entry_delay_median_ms=np.median(delays) if delays else None)
    return result


def pattern_metrics(objects, hits, radius, rate, window):
    """Group by map geometry before inspecting presses. Spinners have no hit row."""
    rows = iter(hits)
    aligned = [None if isinstance(o, Spinner) else next(rows) for o in objects]
    run = []
    for i, h in enumerate(aligned):
        if h is None or h['kind'] != 'circle':
            run = []
            continue
        if i + 1 < len(aligned) and aligned[i+1] is not None:
            h['next_gap_real_ms'] = (aligned[i+1]['start_ms'] - h['start_ms']) / rate
        if run:
            gap = run[-1]['next_gap_real_ms']
            span = dist(objects[i-1].position, objects[i].position) / radius
            if 0 < gap <= 200 and span >= 4:
                h['pattern'] = 'jump'
            if not (0 < gap <= 100 and span <= 3):
                run = []
        run.append(h)
        if len(run) == 8:
            for member in run:
                member['pattern'] = 'stream'
        elif len(run) > 8:
            h['pattern'] = 'stream'
        if 'button' in h:
            h['inside_300_window'] = int(h['radius_fraction'] <= 1 and abs(h['press_error_ms']) <= window)

    result = {}
    for kind in ('stream', 'jump'):
        group = [h for h in hits if h.get('pattern') == kind]
        matched = [h for h in group if 'button' in h]
        inside = [h for h in matched if h['radius_fraction'] <= 1]
        top = sum(h['inside_300_window'] for h in matched)
        errors = [h['press_error_ms'] for h in inside]
        stats = dict(targets=len(group), matched=len(matched), inside=len(inside),
                     inside_300=top, inside_300_pct=100 * top / len(group) if group else None,
                     mean_radius_fraction=np.mean([h['radius_fraction'] for h in matched]) if matched else None,
                     estimated_ur=10 * np.std(errors) / rate if len(errors) >= 2 else None)
        result.update({f'{kind}_{key}': value for key, value in stats.items()})
    return result


def hold_spacing(hits):
    groups = [[] for _ in range(7)]
    for h in hits:
        gap = h.get('next_gap_real_ms')
        if gap is None or gap <= 0 or 'hold_within_2ms' not in h:
            continue
        index = bisect_right([75, 150, 200, 250, 300], gap) if gap <= 400 else 6
        groups[index].append(h['hold_real_ms'])
    for label, values in zip(('(0,75)', '[75,150)', '[150,200)', '[200,250)',
                              '[250,300)', '[300,400]', '(400,inf)'), groups):
        yield dict(next_gap_real_ms=label, holds=len(values),
                   mean_ms=np.mean(values) if values else None,
                   median_ms=np.median(values) if values else None,
                   std_ms=np.std(values) if len(values) >= 2 else None)


def timing(replay, beatmap, rate=None):
    if rate is None:
        rate = 1.5 if replay.double_time or replay.nightcore else 0.75 if replay.half_time else 1
    mods = dict(hard_rock=replay.hard_rock, easy=replay.easy)
    actions = frames(replay)
    presses = button_presses(actions)
    radius = circle_radius(beatmap.cs(**mods))
    objects = beatmap.hit_objects(**mods)
    hits = list(align(objects, presses, radius, rate, actions))
    errors = [h['press_error_ms'] for h in hits if 'press_error_ms' in h]
    releases = [h['release_error_ms'] for h in hits if 'release_error_ms' in h]
    circles = [h['radius_fraction'] for h in hits if h['kind'] == 'circle' and 'button' in h]
    close = sum(e in (0, 1) for e in releases)
    near = sum(abs(e) <= 2 for e in releases)
    release_median = np.median(releases) if releases else None
    clustered = sum(abs(e - release_median) <= 2 for e in releases)
    summary = dict(
        radius_units=radius, release_median_map_ms=release_median,
        releases_near_median=clustered,
        releases_near_median_pct=100 * clustered / len(releases) if releases else None,
        rate=rate, targets=len(hits), presses=len(presses), matched=len(errors),
        estimated_ur=10 * np.std(errors) / rate if len(errors) >= 2 else None,
        circles_matched=len(circles), circles_edge=sum(0.95 <= d <= 1 for d in circles),
        circles_outside=sum(d > 1 for d in circles),
        sliders=sum(h['kind'] == 'slider' for h in hits), releases_matched=len(releases),
        releases_within_2ms=near, releases_within_2ms_pct=100 * near / len(releases) if releases else None,
        releases_0_1ms=close, releases_0_1ms_pct=100 * close / len(releases) if releases else None,
    )
    summary.update(circle_metrics(hits))
    summary.update(pattern_metrics(objects, hits, radius, rate, od_to_ms(beatmap.od(**mods)).hit_300))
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
        near = sum(abs(e) <= 2 for e in errors)
        ax.set(title=f'{title}\n{close}/{len(errors)} at 0 or +1 ms · {near}/{len(errors)} within ±2 ms', xlabel='Map time (seconds)')
        ax.grid(alpha=.15)
    axes[0].set_ylabel('Timing error (map ms) · negative = early')
    fig.suptitle(path.stem)
    fig.savefig(path, dpi=145)
