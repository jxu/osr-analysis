# Cursor replay review

## Replay provenance

[provenance.csv](provenance.csv) is the source of truth for replay metadata and classifications. Each row represents one score, keyed by `score_id`. A blank `replay_path` identifies a lead without a local file. Other blank fields indicate missing information. List mods separated by spaces or use `NM` for no mods.

- **Legitimate** plays were recorded by the collector or by players the collector knows are legitimate. The collector confirmed this for the group without specifying which applies to each play.
- **Suspected cheating** reflects community assessments. The two initial entries have no individual report links or independent confirmation.

Keep movement findings, account restrictions and score availability separate from labels. Record the acquisition date, original download URL, label source, supporting evidence and dated revisions when available. The initial inventory date is the date the files were catalogued. Acquisition dates and download routes were unknown. Score URLs are lookup references. No online scores were independently verified. HTTP 403 on score 8022574844 indicates a browser verification challenge and leaves score availability unknown.

The initial files follow `solo-replay-osu_<beatmap ID>_<score ID>.osr`. Both IDs come from filenames. The two lazer files also confirm their score IDs through embedded `online_id` values and supply client builds, user IDs and mods. The stable-style replay supplies a version number and legacy mod flags. Play times come from replay headers in UTC to the second.

SHA-256 identifies each replay file. Beatmap MD5 matches the replay to an exact difficulty. Only score 8139631778 matched a local difficulty in the initial inventory. That file omits the numeric beatmap ID. Its archive filename suggests beatmapset 28796.

## Relax timing heuristic

For this research, flag a replay as **blatant Relax cheating** when its **rate-adjusted unstable rate (UR) is strictly below 40**. A UR of exactly 40 does not trigger the flag.

For a constant playback rate, calculate `10 × standard deviation of hit errors in map milliseconds ÷ playback rate`. Use the actual speed multiplier, such as 1.5 for default Double Time. If UR already uses real-world timing, as in current osu!lazer results, use it directly.

This threshold is an exploratory heuristic. Keep the flag separate from provenance labels and review the replay before drawing conclusions.

## Running the analysis

Run with Python 3.10+ from this directory.

```sh
python -m pip install -r requirements.txt
python analyze.py
python -m unittest
```

The default inputs are all osu!standard `.osr` files under `replays/`. Keep classifications in `provenance.csv`. The analyzer ignores labels. You can specify files or folders with `python analyze.py folder replay.osr --top 10 --out review`.

Open reports/events.csv for replay timestamps in ms and reports/summary.csv for distributions. Each PNG shows the highest ranked example per category. Dots show recorded positions with duplicate timestamps collapsed to the last position. The ring marks the interpolated review time. Negative times, the startup placeholder and terminal seed are excluded. Gaps over 40 ms split the trace.

Every 10 ms within a continuous segment, the script compares net displacement in the preceding and following 50 ms using linear interpolation. Speeds are osu! playfield units per replay second, without clock rate adjustment. A curved path or reversal can reduce net speed even during continuous motion.

- **fast** ranks incoming speed.
- **stop** ranks speed drops of at least 80%.
- **reversal** ranks turns of at least 135 degrees by the slower of the two speeds. Both legs must cover at least one unit.
- **straight** ranks 150 ms segments spanning at least 100 units with at least five recorded samples by span divided by one plus maximum distance from the straight segment. The summary counts eligible windows and those within half a unit.

These exploratory settings select up to five examples per category per replay, spaced at least 300 ms apart within each category. Windows overlap and categories can highlight the same movement. Counts are not independent events. Scores are for manual review, not probabilities of cheating. Sampling cadence, input resolution, client, mods and beatmap geometry can all influence them. Compare against other plays of the same map with similar settings.

## Possible browser frontend

A TypeScript web app could use [osu-parsers](https://github.com/kionell/osu-parsers) to read `.osr` replays and `.osu` beatmaps locally, letting users inspect flagged events on an interactive timeline without installing software or uploading files. The Python analysis could serve as a reference when checking the browser results.
