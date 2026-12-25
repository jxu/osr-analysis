# Replay review heuristics

Use these checks to decide which replay moments deserve closer inspection. Keep findings separate from the provenance labels in [replays.csv](replays.csv). The analyzer never classifies plays. See [Running the analysis](README.md#running-the-analysis) for commands and report paths.

| Status | What it means | Checks |
|---|---|---|
| Implemented | The analyzer calculates the measurements. A reviewer interprets them. | [Timing and Relax](#timing-and-relax), [key holds](#key-hold-distributions), [slider releases](#slider-release-synchronization), [aim](#aim-assistance-and-cursor-centering), [movement](#cursor-movement), [history](#player-history) |
| Manual review | A reviewer examines raw input, exported offsets or account context. | [Input rotation, repeated offsets and account progression](#manual-review) |
| Proposed | The analyzer does not perform the comparison. | [Replay stealing](#future-research) |

The examples below motivated the checks. Their percentages are exploratory, and the same plays cannot independently validate a threshold. Only unstable rate has a proposed replay-level cutoff.

## Reading the measurements

Press alignment requires mutually nearest timestamps within 50 map ms and excludes ties. For slider releases, require exactly one press within ±40 map ms and a recorded release of that same button. The end time includes repeats and rounds the full slider duration to the nearest millisecond. The percentage denominator is matched releases. Blank timing fields indicate missing data. These estimates do not reconstruct game judgements. Misses and extra presses can bias them.

Map milliseconds follow the beatmap clock. Divide by the playback rate for real milliseconds. A radius fraction of 0 is the target center and 1 is the boundary. Use the stacked, mod-adjusted target position and effective circle radius. Check sample sizes and compare similar maps, clients, mods and skill levels.

## Timing and Relax

### Extremely low unstable rate

Unstable rate (UR) measures how much press timing varies around the player's average timing error. Lower values mean more consistent timing. A player who taps consistently early can have a low UR. A UR of 110 corresponds to a timing standard deviation of 11 real milliseconds.

The proposed manual criterion for **blatant Relax cheating** is a rate-adjusted UR strictly below 40. Exactly 40 falls outside this criterion. The analyzer reports `estimated_ur` from aligned presses, which can include mismatches. Check the underlying hit errors before applying the criterion.

For a constant playback rate, calculate `10 × standard deviation of hit errors in map milliseconds ÷ playback rate`. Use the actual speed multiplier, such as 1.5 for default Double Time. If UR already uses real-world timing, as in current osu!lazer results, use it directly.

Score 8136862600 had an estimated UR of 7.19. By comparison, score 8073759401 had an estimated UR of 110.01 despite the release and hold patterns in the [Avery_ example](#avery_-example).

### Frequent edge hits

An edge hit is a successful hit with the cursor just inside the circle boundary at the moment of judgement. Humans occasionally hit the edge. The hypothesis is that Relax can produce many more edge hits by triggering a press as soon as the cursor enters a hittable circle.

The analyzer counts matched circle presses in the inclusive band `0.95 ≤ radius_fraction ≤ 1` as `circles_edge`. Score 8073759401 had 85 such presses among 1,049 matched circles. Check `circles_outside` separately for possible position or timing mismatches. These counts approximate edge hits. Confirm successful judgements and inspect whether the cursor was entering or leaving before interpreting the frequency.

### Late presses as the cursor enters a circle

Use matched circle presses inside or on the effective radius, with a recorded release and a preceding cursor sample. Divide the signed press error by the actual playback rate. Among presses **more than 15 real ms late**, count how often the cursor was outside the same circle at the preceding distinct timestamp. Report the count, total late presses and percentage. Check stacking and mods as for edge hits.

This measures whether a late press coincides with the first recorded sample inside after an outside sample. The cursor may have crossed the boundary between samples. Inspect `previous_radius_fraction` and `previous_gap_real_ms` in `hits.csv` for gaps and compare similar cursor speeds and sampling intervals before interpreting the result as evidence of Relax.

#### Estimated delay from entry to press

For an eligible in-radius circle hold with a late press, walk backward from the press frame through consecutive inside samples. Find the last outside-to-inside segment and interpolate along the straight segment to the circle boundary. Keep only crossings **after the scheduled start**, including those followed by several inside frames before the press. Exclude crossings with zero elapsed sample time and traces with gaps over 40 map ms. This check has no 15 ms minimum lateness.

Report mean and median delay and the share within 2 real ms of entry among qualifying crossings. Inspect `entry_after_start_real_ms`, `entry_delay_real_ms` and `entry_gap_map_ms` in the hit rows. Sub-frame timing is an estimate sensitive to sampling cadence, path curvature and how the client records presses.

In `summary.csv`, `late_entries_pct` uses `late_entries` out of `late_circles`. The interpolated check uses `entry_within_2ms` out of `entry_crossings`. See the [who are example](#who-are-example) for the first check and the [Avery_ example](#avery_-example) for the second.

## Key-hold distributions

### Extremely consistent key hold times

Nearly identical hold durations across changing rhythms may indicate a key macro or DKMS use. Pair each press with the next release of the same key and measure elapsed time in real-world milliseconds. Analyze each key separately and keep circle taps separate from slider and spinner holds.

The analyzer reports each button’s median and sample count. For further manual review, use `hits.csv` to calculate median absolute deviation and the fraction of taps at the most common recorded duration. Check whether the pattern persists across tempos and note spacings. Timestamp rounding and input polling can make distinct holds appear identical.

For matched circle presses inside or on the effective radius with a recorded release, count holds **within ±2 real ms of that button's median**, including the endpoints. Calculate each median separately within each replay, then sum the counts across buttons and divide by the total eligible holds. In `summary.csv`, `holds_within_2ms_pct` reports `holds_within_2ms` as a percentage of `circle_holds`. A high concentration can also occur with a key macro. Review late circle entries alongside hold durations when assessing Relax.

#### who are example

| Score | Playback rate | Estimated UR | Holds within ±2 ms | Late presses with preceding sample outside |
|---|---:|---:|---:|---:|
| 7960181807 · NE PLACH' | 1× | 108.56 | 463/511 (90.6%) | 22/77 (28.6%) |
| 8138921290 · prygay, dura! | 1.2× NC | 110.37 | 366/390 (93.8%) | 8/50 (16.0%) |
| 8138836638 · Euphoria | 1× | 111.41 | 1,643/1,669 (98.4%) | 44/126 (34.9%) |

The 11 legitimate-labeled replays in the initial comparison had 1,627/8,815 holds (18.5%) within the window and 5/799 late presses (0.6%) with a preceding sample outside. These pooled counts give more weight to longer plays. The maps and players differ, and this small sample motivated both measurements. Neither percentage has a validated cutoff. The reports remain unverified.

### Bounded circle holds and rhythm changes

Some inputs vary enough to escape the ±2 ms median check while staying inside sharp limits. For the same eligible circle holds, pool both buttons and report the minimum, 5th percentile, median, 95th percentile and maximum in real ms. Count holds below 41 ms, within **41–92 ms inclusive** and above 92 ms. This particular band came from a [comment on the Avery_ report](https://www.reddit.com/r/osureport/comments/1yr3y3k/osustd_avery_relax_cheating_aim_assist_fast/). To look for other bands, `hold_99_low_ms` and `hold_99_high_ms` give the shortest observed interval covering at least 99% of holds. Small samples can make an interval look artificially narrow.

Check whether typical hold length and spread change as the next object gets farther away in time. Group each eligible tap by the real time between its scheduled start and the next scheduled circle or slider head, even if that next object was missed. Skip nonpositive intervals, final objects and intervals into spinners. Long holds can overlap other objects and skew means. Inspect medians, sample counts and individual hits together.

In `hold_spacing.csv`, compare counts, means, medians and population standard deviations across next-object intervals in real ms. Brackets include an endpoint and parentheses exclude it. Spread requires at least two holds. See the [Avery_ example](#avery_-example) for the pooled band counts.

## Slider release synchronization

### Slider releases synchronized with the end time

Look for a large share of button releases at exactly 0 or +1 map ms relative to the rounded slider end. Compare the spread of press and release errors. Precise releases across many slider lengths despite variable press timing can indicate automated input even when UR looks ordinary. Report the count, denominator and percentage. Check for small samples, client timing effects, button switches and early releases before drawing conclusions. There is no validated percentage cutoff.

For example, score 8143737514 had 145 of 162 releases in this window (89.5%) with an estimated UR of 101.93. Score 8138960058 had 1 of 677 on the same client build and a different map. This comparison motivated the heuristic and does not independently validate it.

Also measure releases **within ±2 map ms**, including both endpoints, on the same matched sliders. This wider window captures small early and late offsets. For comparison, three legitimate-labeled No Mod lazer plays (8138960058, 8145463656 and 8145428541) had 30 of 1,583 releases in this window across different maps.

#### Releases clustered at a nonzero offset

A tight cluster can fall entirely outside the end-time window. Compute the median signed release error in map ms for each replay, then count releases within ±2 map ms of that median. Use the same matched releases as above. Check the median alongside the concentration and compare sliders of different lengths. A consistent offset alone can reflect client timing or technique.

Inspect `release_median_map_ms`, `releases_near_median` and `releases_near_median_pct` together. The [Bobrov plays](#unusually-centered-presses) illustrate how a narrow release distribution can escape both windows around zero.

## Aim assistance and cursor centering

### Unusually centered presses

Compare the median and 95th percentile of distance from the stacked, mod-adjusted target center. Keep both playfield units and fractions of the effective radius. Compare circles and slider heads separately. Check streams and jumps to see whether the result depends on pattern type. A high proportion within 40% of the radius or within one playfield unit warrants a closer look at the full distribution and sample size. These exploratory bands came from the Bobrov plays.

Use all mutually matched starts including outside presses. Check coverage against all targets. To test sensitivity to sampling, compare distance to the same target one recorded timestamp before, at and one after each press. Skip duplicate press timestamps, missing neighbors and gaps over 40 map ms for this comparison. The neighboring timestamps can be unevenly spaced. Check their median real-time gaps. Review signed offsets in `hits.csv` for a persistent directional bias.

In the three originally reported Bobrov scores (8105577117, 8105604076 and 8105640234), 259 of 265 slider heads were within one playfield unit. Two additional scores (8086565335 and 8105715387) had 221 of 224 within the same band. All 489 releases across the five plays were 24–28 map ms late. The 14 legitimate-labeled replays available for comparison had 35 of 5,719 slider heads within one unit and 470 of 5,633 releases within ±2 map ms of their respective medians. These are pooled counts from different maps and players. The examples motivate review and cannot establish a validated threshold or identify specific software.

In `centering.csv`, use `matched` as the denominator for `within_40pct_radius` and `within_1_unit`. Use `triples` for the neighboring sample comparison. Streams and jumps are subsets of circles.

### Stream and jump differences

Compare timing and aim on two groups defined from the mod-adjusted map before looking at presses. These exploratory definitions favor compact streams and widely spaced jumps.

- A stream contains at least eight consecutive circles with each gap greater than zero and at most 100 real ms and each center distance at most three effective radii.
- A jump target follows another circle by more than zero and at most 200 real ms, with centers at least four radii apart. A stream’s first circle takes precedence if it also qualifies as a jump. Sliders and spinners break both patterns.

For each group, compare total targets, matched presses, in-radius presses and presses both in radius and inside the OD 300 timing window. The last percentage uses **all group targets**, including unmatched ones. Mean radius fraction uses all matches and group UR uses only in-radius matches. The 50 map ms alignment limit still applies. Fast patterns can have ambiguous matches, and a player may specialize in one skill. These counts approximate timing and aim coverage without reconstructing game judgements.

## Cursor movement

Every 10 ms within a continuous segment, the script compares net displacement in the preceding and following 50 ms using linear interpolation. Speeds are osu! playfield units per replay second, without clock rate adjustment. A curved path or reversal can reduce net speed even during continuous motion.

- **fast** ranks incoming speed.
- **stop** ranks speed drops of at least 80%.
- **reversal** ranks turns of at least 135 degrees by the slower of the two speeds. Both legs must cover at least one unit.
- **straight** ranks 150 ms segments spanning at least 100 units with at least five recorded samples by span divided by one plus maximum distance from the straight segment. The summary counts eligible windows and those within half a unit.

By default, the analyzer selects up to five examples per category per replay, spaced at least 300 ms apart within each category. Windows overlap and categories can highlight the same movement. Counts are not independent events. Use movement scores to prioritize manual review. Sampling cadence, input resolution, client, mods and beatmap geometry can all influence them. Compare against other plays of the same map with similar settings.

### Sudden changes in cursor direction

Look for repeated sharp turns at high speed. Measure the angle between incoming and outgoing movements over short, equal time windows. Report the angle, elapsed time and speed on both sides of the turn. Check the raw frames for a slowdown or pause that the window averages could hide.

Exclude tiny movements where jitter dominates the angle. Compare turns with the path the beatmap requires, especially at slider reversals and jumps back to a previous target. Calibrate the time windows and flag thresholds against trusted replays with similar sampling rates.

For example, score 8073759401 had a 137.8° reversal at 52,045 map ms. Inspect the corresponding beatmap objects and raw frames before drawing conclusions.

### Extremely straight jumps

Look for repeated long jumps where the recorded cursor samples stay very close to the straight line between endpoints. The analyzer ranks straight windows using the formula above. For a manual check on a specific jump, divide its maximum perpendicular deviation by jump length. Inspect jumps with enough distinct samples, exclude slider following and spinner movement, and check whether coordinate rounding explains horizontal or vertical paths.

In score 8073759401, 10 of 15,419 eligible movement windows stayed within half a unit of the segment. Overlapping windows can describe the same jump.

## Player history

### Changes across a player's available replays

Look for simultaneous shifts in accuracy, hold duration, hold concentration, release precision and entry delay. Compare the same client, rate and similar maps when possible. A change in input device, map selection or replay sampling can affect several measures together.

`history.csv` groups by exact replay header name and orders by UTC play time. Renames can split a history and reused names can combine players. Deltas subtract the previous available play in this run, with percentage changes expressed in percentage points. Missing measurements stay blank. Classic accuracy uses header 300/100/50/miss counts with weights 6/2/1/0 divided by six times the total count. Lazer score accuracy can differ because of slider scoring. Header mod flags may omit lazer settings, so check the playback rate separately.

#### Avery_ example

| Score | Slider releases within ±2 map ms | Circle holds in 41–92 real ms | Median hold | Entry delay ≤2 real ms | Mean delay | Stream in radius and 300 window | Jump in radius and 300 window |
|---|---:|---:|---:|---:|---:|---:|---:|
| 8073759401 · Image Material | 693/711 | 1,025/1,032 | 64 ms | 40/49 | 1.49 ms | 392/405 | 17/26 |
| 8087169284 · The Deceit | 386/387 | 1,049/1,052 | 63 ms | 34/40 | 2.08 ms | 379/390 | 29/42 |

A [comment on the Avery_ report](https://www.reddit.com/r/osureport/comments/1yr3y3k/osustd_avery_relax_cheating_aim_assist_fast/) reported a December 11 change across 94 earlier and 85 later replays, including a median hold shift from 164 to 64 ms and mean entry delay from 18.77 to 1.10 ms. Both local plays are later. They cannot verify that change, and the commenter's filters may differ. The comment also used 41–91 ms before the split and 41–92 ms afterward. The analyzer uses the same inclusive band throughout. These two plays motivated the checks and provide no independent validation of a cutoff.

## Manual review

### Unusual input patterns

Look for a fixed rotation across keyboard and mouse channels that persists through rhythm changes, pauses and overlapping presses. Check the full input sequence alongside presses matched to objects. Record the cycle, how long it lasts and any exceptions. In stable replays, K1 and K2 also set their corresponding mouse bits. Count each such press once.

In score 5428130126, all 398 matched circle and slider starts followed `M2 → K1 → K2 → M1` in order. The raw replay also contained one extra K2 press overlapping K1 at 75.613 seconds. The analyzer groups these four channels into two buttons, so this check requires the raw replay. Input flags alone cannot distinguish a practiced technique, hardware or software remapping, and automation.

### Repeated hits at the same relative position

For each hit, subtract the target center from the cursor position and divide both signed offsets by the effective radius. Look for a tight cluster around one point across many targets, including points away from center. Preserve both coordinates because hits at the same distance can fall on opposite sides of a circle. Check whether the cluster persists across different approach directions.

Use `dx` and `dy` in `hits.csv`. For example, equal offsets to the left and right of center have identical radius fractions. A distance histogram alone would hide the two clusters.

### Account history and skill level

An exceptionally difficult play may warrant closer review if the account was only a few months to a year old or had very few plays when the score was submitted. Both are circumstantial clues. A player may have substantial experience outside the account’s recorded history.

The current analysis does not use account age or playcount.

For example, the [Bobrov report](https://www.reddit.com/r/osureport/comments/1yqyc56/osustd_bobrov_suspicious_rank_progression/) cited a rapid rank change over 14 days. Verify the dates and account history separately from the replay measurements.

## Future research

### Replay stealing

A player could submit someone else’s legitimately performed replay, so the movement and timing may look natural. To investigate, compare the replay with available top 50 scores on the same difficulty. Look for long stretches of nearly identical cursor movement and key presses. A close match warrants review of the submission history before drawing conclusions about who played the original.

The scripts do not compare cursor paths between replays. Existing replay comparison tools can help investigate suspected copies.
