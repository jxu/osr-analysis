# Cursor replay review

## Replay provenance

[replays.csv](replays.csv) is the source of truth for replay metadata and classifications. Each row represents one score, keyed by `score_id`. A blank `replay_path` identifies a lead without a local file. Other blank fields indicate missing information. List mods separated by spaces or use `NM` for no mods.

- **Legitimate** plays were recorded by the collector or by players the collector knows are legitimate. The collector confirmed this for the group without specifying which applies to each play.
- **Suspected cheating** reflects community or collector assessments. A report linked in `label_evidence_url` may concern the player generally. Use `notes` for score-specific observations.

Use `suspected_cheat_type` for suspicions reported by the community or collector. Separate multiple values with spaces. Use `relax`, `aim_assist`, `timewarp`, `replay_stealing`, `key_macro` or `multiaccount`. The last value describes an account violation and does not imply gameplay automation. Use `unknown` for suspected or verified cheating when no type is reported. Leave legitimate plays blank. Keep heuristic findings separate from this field.

Keep movement findings, account restrictions and score availability separate from labels. Record the acquisition date, original download URL, label source, supporting evidence and dated revisions when available. For the initial files, `inventory_date` records when they were catalogued. Their acquisition dates and download routes were unknown. Use osu! API v2 to check score details and record unusual results in `notes`, such as a replay that remains downloadable when the score lookup returns 404.

The initial files follow `solo-replay-osu_<beatmap ID>_<score ID>.osr`. Both IDs come from filenames. The two lazer files also confirm their score IDs through embedded `online_id` values and supply client builds, user IDs and mods. The stable-style replay supplies a version number and legacy mod flags. Play times come from replay headers in UTC to the second.

SHA-256 identifies each replay file. Beatmap MD5 matches the replay to an exact difficulty. Only score 8139631778 matched a local difficulty in the initial inventory. That file omits the numeric beatmap ID. Its archive filename suggests beatmapset 28796.

### Collecting files from a score link

Run `python -m pip install -r requirements.txt` once. Put `OSU_CLIENT_ID` and `OSU_CLIENT_SECRET` in the gitignored `.env` at the project root or export them in your environment. Use the modern score ID or URL.

```sh
python collect.py 8143737514
python collect.py https://osu.ppy.sh/scores/8143737514 \
  --label suspected_cheating --type relax \
  --evidence https://www.reddit.com/r/osureport/comments/1ysrvvm/osustdfruitsalad3281relaxbot/
```

The collector prints the saved paths. Pass the replay path to `python analyze.py`. New rows default to blank labels and restriction status. Use `--label legitimate`, `suspected_cheating` or `verified_cheating` only when supported by the collector's assessment. Suspected reports default to unverified. Supply one or more types after `--type` and optional context with `--notes`. Repeating the command verifies complete local files offline. Empty fields can be filled, and conflicting annotations require explicit review in the CSV.

If score lookup returns 403 or 404, the collector still tries the replay download and uses the embedded beatmap MD5 for lookup. It checks the lazer online ID or the stable legacy score ID when available. An unavailable score does not establish an account restriction. Failed downloads and hash mismatches leave the inventory unchanged.

#### Manual collection and API details

The public beatmap file requires no token. The collector authenticates API requests with the client credentials grant.

1. Take the score ID from the score URL. To download the `.osr` file into `replays/`, call [osu! API v2](https://osu.ppy.sh/docs/index.html#undocumented-GETapi-v2-scores--score--download) at `GET https://osu.ppy.sh/api/v2/scores/<score_id>/download` with an `Authorization: Bearer <access_token>` header. Use the [OAuth client credentials grant](https://osu.ppy.sh/docs/index.html#client-credentials-grant) with the `public` scope. No interactive login is needed. Keep `OSU_CLIENT_ID` and `OSU_CLIENT_SECRET` in the gitignored `.env` file. The score page also offers a manual download.
2. Follow the beatmap link to find the difficulty’s beatmap ID. This differs from the score ID and beatmapset ID. The public URL `https://osu.ppy.sh/osu/<beatmap_id>` serves the `.osu` file without an API token. For example, run this from the project root to download Ascension to Heaven [Death].

   ```sh
   curl -fsSL https://osu.ppy.sh/osu/111680 -o maps/111680.osu
   ```

3. Check that the file’s MD5 matches the replay’s beatmap hash. Record the paths, URLs and hashes in `replays.csv`.
4. Use osu! API v2 to record the beatmap’s `beatmapset.title`, `version` and unmodified `difficulty_rating` in `beatmapset_title`, `difficulty_name` and `star_rating`. Round `star_rating` to two decimal places. Round the score’s `pp` to the nearest whole number and leave it blank if unavailable.

For [score 8138865524](https://osu.ppy.sh/scores/8138865524), the API replay was byte-for-byte identical to the manual download, and beatmap 111680 matched the replay’s MD5.

## Heuristics for reviewing possible automation

These are exploratory review criteria. Keep flags separate from provenance labels. Only unstable rate has a proposed replay-level cutoff. The scripts do not automatically classify plays.

### Extremely low unstable rate

Unstable rate (UR) measures how much press timing varies around the player's average timing error. Lower values mean more consistent timing. A player who taps consistently early can have a low UR. A UR of 110 corresponds to a timing standard deviation of 11 real milliseconds.

For this research, flag a replay as **blatant Relax cheating** when its **rate-adjusted unstable rate (UR) is strictly below 40**. A UR of exactly 40 does not trigger the flag.

For a constant playback rate, calculate `10 × standard deviation of hit errors in map milliseconds ÷ playback rate`. Use the actual speed multiplier, such as 1.5 for default Double Time. If UR already uses real-world timing, as in current osu!lazer results, use it directly.

### Slider releases synchronized with the end time

Look for a large share of button releases at exactly 0 or +1 map ms relative to the rounded slider end. Compare the spread of press and release errors. Precise releases across many slider lengths despite variable press timing can indicate automated input even when UR looks ordinary. Report the count, denominator and percentage. Check for small samples, client timing effects, button switches and early releases before drawing conclusions. There is no validated percentage cutoff.

For example, score 8143737514 had 145 of 162 releases in this window (89.5%) with an estimated UR of 101.93. Score 8138960058 had 1 of 677 on the same client build and a different map. This comparison motivated the heuristic and does not independently validate it.

### Frequent edge hits

An edge hit is a successful hit with the cursor just inside the circle boundary at the moment of judgement. Humans occasionally hit the edge. The hypothesis is that Relax can produce many more edge hits by triggering a press as soon as the cursor enters a hittable circle.

For each successfully hit circle, divide the cursor's distance from the target center by the effective circle radius. A value of 0 means dead center and 1 means the boundary. Account for stacking, circle size and mods. Review values above 1 for timing or position mismatches before counting them. A press matched by timestamp alone does not establish a successful hit.

Report the fraction of successful circle hits close to 1, along with the count and total. Compare similar maps, mods and skill levels. Calibrate the edge band and the unusually high frequency against trusted plays. Check whether the cursor was entering or leaving the circle at the press to test the proposed mechanism.

### Late presses as the cursor enters a circle

Use matched circle presses inside or on the effective radius, with a recorded release and a preceding cursor sample. Divide the signed press error by the actual playback rate. Among presses **more than 15 real ms late**, count how often the cursor was outside the same circle at the preceding distinct timestamp. Report the count, total late presses and percentage. Check stacking and mods as for edge hits.

This measures whether a late press coincides with the first recorded sample inside after an outside sample. The cursor may have crossed the boundary between samples. Inspect recording gaps and compare similar cursor speeds and sampling intervals before interpreting the result as evidence of Relax.

### Extremely straight jumps

Look for repeated long jumps where the recorded cursor samples stay very close to the straight line between endpoints. Divide the maximum perpendicular deviation by jump length. Inspect jumps with enough distinct samples, exclude slider following and spinner movement, and check whether coordinate rounding explains horizontal or vertical paths.

### Repeated hits at the same relative position

For each hit, subtract the target center from the cursor position and divide both signed offsets by the effective radius. Look for a tight cluster around one point across many targets, including points away from center. Preserve both coordinates because hits at the same distance can fall on opposite sides of a circle. Check whether the cluster persists across different approach directions.

### Extremely consistent key hold times

Nearly identical hold durations across changing rhythms may indicate a key macro or DKMS use. Pair each press with the next release of the same key and measure elapsed time in real-world milliseconds. Analyze each key separately and keep circle taps separate from slider and spinner holds.

Report the median hold duration, median absolute deviation and fraction of taps at the most common recorded duration. Check whether the pattern persists across tempos and note spacings. Timestamp rounding and input polling can make distinct holds appear identical.

For matched circle presses inside or on the effective radius with a recorded release, count holds **within ±2 real ms of that button's median**, including the endpoints. Calculate each median separately within each replay, then sum the counts across buttons and divide by the total eligible holds. A high concentration can also occur with a key macro. Review late circle entries alongside hold durations when assessing Relax.

#### Example from the three reported plays by who are

| Score | Playback rate | Estimated UR | Holds within ±2 ms | Late presses with preceding sample outside |
|---|---:|---:|---:|---:|
| 7960181807 · NE PLACH' | 1× | 108.56 | 463/511 (90.6%) | 22/77 (28.6%) |
| 8138921290 · prygay, dura! | 1.2× NC | 110.37 | 366/390 (93.8%) | 8/50 (16.0%) |
| 8138836638 · Euphoria | 1× | 111.41 | 1,643/1,669 (98.4%) | 44/126 (34.9%) |

The 11 legitimate-labeled replays in the initial comparison had 1,627/8,815 holds (18.5%) within the window and 5/799 late presses (0.6%) with a preceding sample outside. These pooled counts give more weight to longer plays. The maps and players differ, and this small sample motivated both measurements. Neither percentage has a validated cutoff. The reports remain unverified.

### Sudden changes in cursor direction

Look for repeated sharp turns at high speed. Measure the angle between incoming and outgoing movements over short, equal time windows. Report the angle, elapsed time and speed on both sides of the turn. Check the raw frames for a slowdown or pause that the window averages could hide.

Exclude tiny movements where jitter dominates the angle. Compare turns with the path the beatmap requires, especially at slider reversals and jumps back to a previous target. Calibrate the time windows and flag thresholds against trusted replays with similar sampling rates.

## Possible future check for replay stealing

A player could submit someone else’s legitimately performed replay, so the movement and timing may look natural. To investigate, compare the replay with available top 50 scores on the same difficulty. Look for long stretches of nearly identical cursor movement and key presses. A close match warrants review of the submission history before drawing conclusions about who played the original.

The scripts currently analyze each replay independently. Existing replay comparison tools can help investigate suspected copies.

## Account history and skill level

An exceptionally difficult play may warrant closer review if the account was only a few months to a year old or had very few plays when the score was submitted. Both are circumstantial clues. A player may have substantial experience outside the account’s recorded history.

The current analysis does not use account age or playcount.

## Running the analysis

Run with Python 3.10+ from this directory.

```sh
python -m pip install -r requirements.txt
python analyze.py
python -m unittest
```

The default inputs are all osu!standard `.osr` files under `replays/`. Keep classifications in `replays.csv`. The analyzer ignores labels. You can specify files or folders with `python analyze.py folder replay.osr --top 10 --out review`.

The analyzer matches replay MD5 headers against `.osu` files in `maps/` (override with `--maps DIR`). Without a match it still reports cursor movement. Timing uses the embedded lazer speed for DT, NC, HT and DC when available and otherwise uses the default mod rates. Use `--rate 1.2` to override playback speed for all inputs in a run. Variable rates and custom difficulty settings are unsupported.

- `reports/summary.csv` includes estimated rate-adjusted UR, counts of aligned circles in the outermost 5% of the radius and outside the radius, total sliders, matched releases, and the count and percentage at 0 or +1 map ms.
- For circles, the summary gives each button’s median hold time and sample count. `holds_within_2ms_pct` uses all eligible holds as its denominator. `late_entries_pct` uses only eligible presses more than 15 real ms late. The corresponding counts are `holds_within_2ms` out of `circle_holds` and `late_entries` out of `late_circles`. An empty denominator leaves the percentage blank.
- `reports/hits.csv` lists each circle and slider head, including unmatched objects. Signed errors use map milliseconds (negative means early). Hold durations use real milliseconds. Cursor offsets use playfield units and `radius_fraction` uses the effective circle radius. For eligible circles, `hold_within_2ms` and `late_entry` are 1 for a match and 0 otherwise. A blank means the measurement does not apply. Inspect `previous_radius_fraction` and `previous_gap_real_ms` to assess how precisely the replay captured the crossing.
- `*-sliders.png` compares press and release errors for the same sliders. `review_hits.py` uses the same parser for the timing and aim histograms.

Press alignment requires mutually nearest timestamps within 50 map ms and excludes ties. For slider releases, require exactly one press within ±40 map ms and a recorded release of that same button. The end time includes repeats and rounds the full slider duration to the nearest millisecond. The percentage denominator is matched releases. Blank timing fields indicate missing data. These estimates do not reconstruct game judgements. Misses and extra presses can bias them.

Open reports/events.csv for replay timestamps in ms and reports/summary.csv for distributions. Each movement PNG shows the highest ranked example per category. Dots show recorded positions with duplicate timestamps collapsed to the last position. The ring marks the interpolated review time. Negative times, the startup placeholder and terminal seed are excluded. Gaps over 40 ms split the trace.

Every 10 ms within a continuous segment, the script compares net displacement in the preceding and following 50 ms using linear interpolation. Speeds are osu! playfield units per replay second, without clock rate adjustment. A curved path or reversal can reduce net speed even during continuous motion.

- **fast** ranks incoming speed.
- **stop** ranks speed drops of at least 80%.
- **reversal** ranks turns of at least 135 degrees by the slower of the two speeds. Both legs must cover at least one unit.
- **straight** ranks 150 ms segments spanning at least 100 units with at least five recorded samples by span divided by one plus maximum distance from the straight segment. The summary counts eligible windows and those within half a unit.

These exploratory settings select up to five examples per category per replay, spaced at least 300 ms apart within each category. Windows overlap and categories can highlight the same movement. Counts are not independent events. Scores are for manual review, not probabilities of cheating. Sampling cadence, input resolution, client, mods and beatmap geometry can all influence them. Compare against other plays of the same map with similar settings.

## Possible browser frontend

A TypeScript web app could use [osu-parsers](https://github.com/kionell/osu-parsers) to read `.osr` replays and `.osu` beatmaps locally, letting users inspect flagged events on an interactive timeline without installing software or uploading files. The Python analysis could serve as a reference when checking the browser results.
