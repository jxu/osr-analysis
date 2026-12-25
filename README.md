# Cursor replay review

This project collects osu!standard replays and matching beatmaps for manual review. The analyzer measures input timing and cursor movement and highlights moments to inspect.

See [HEURISTICS.md](HEURISTICS.md) for the implemented measurements, manual checks, proposed research and examples from the dataset.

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

## Running the analysis

Run with Python 3.10+ from this directory.

```sh
python -m pip install -r requirements.txt
python analyze.py
python -m unittest
```

The default inputs are all osu!standard `.osr` files under `replays/`. Keep classifications in `replays.csv`. The analyzer ignores labels. You can specify files or folders with `python analyze.py folder replay.osr --top 10 --out review`.

The analyzer matches replay MD5 headers against `.osu` files in `maps/` (override with `--maps DIR`). Without a match it still reports cursor movement. Timing uses the embedded lazer speed for DT, NC, HT and DC when available and otherwise uses the default mod rates. Use `--rate 1.2` to override playback speed for all inputs in a run. Variable rates and custom difficulty settings are unsupported.

### Reading the reports

| Output in `reports/` | Contents |
|---|---|
| `summary.csv` | One row per replay with movement, timing, hold, release and aim measurements |
| `hits.csv` | Each circle and slider head, including unmatched objects, with timing errors and cursor offsets |
| `centering.csv` | Distance from center at and around the press, grouped by circles, slider heads, streams and jumps |
| `hold_spacing.csv` | Circle hold durations grouped by time to the next object |
| `history.csv` | Available plays by player and changes since the preceding play |
| `events.csv` | Ranked movement windows with replay timestamps in ms |
| `<replay>.png` | Highest-ranked movement example in each category |
| `<replay>-sliders.png` | Press and release errors for the same matched sliders |

Signed errors use map milliseconds, with negative values indicating early input. Hold durations use real milliseconds. Cursor offsets use playfield units. A blank indicates a missing or inapplicable value. In the hit rows, `hold_within_2ms` and `late_entry` use 1 for a match and 0 otherwise.

In movement plots, dots show recorded positions and the ring marks the interpolated review time. Duplicate timestamps collapse to the last position. The analyzer excludes negative times, the startup placeholder and the terminal seed, and splits traces at gaps over 40 ms. `review_hits.py` uses the same parser for timing and aim histograms.

See [the heuristic guide](HEURISTICS.md#reading-the-measurements) for alignment rules, sample selection, calculations and limitations.

## Possible browser frontend

A TypeScript web app could use [osu-parsers](https://github.com/kionell/osu-parsers) to read `.osr` replays and `.osu` beatmaps locally, letting users inspect flagged events on an interactive timeline without installing software or uploading files. The Python analysis could serve as a reference when checking the browser results.
