"""Collect one osu!standard score by modern score ID or URL."""
import argparse
import csv
import hashlib
import json
import lzma
import os
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from tempfile import NamedTemporaryFile

import requests
from dotenv import dotenv_values
from slider import Replay
from slider.utils import consume_int, consume_long, consume_string

ROOT = Path(__file__).resolve().parent
SITE = "https://osu.ppy.sh"
API = SITE + "/api/v2/"
TYPES = ("relax", "aim_assist", "timewarp", "replay_stealing", "key_macro", "multiaccount", "unknown")


def score_id(value):
    match = re.fullmatch(r"(?:https://osu\.ppy\.sh/scores/)?([1-9][0-9]*)/?(?:[?#].*)?", value)
    if not match:
        raise argparse.ArgumentTypeError("Use a score ID or https://osu.ppy.sh/scores/<id>")
    return match[1]


def authenticate():
    env = {**dotenv_values(ROOT / ".env"), **os.environ}
    if not env.get("OSU_CLIENT_ID") or not env.get("OSU_CLIENT_SECRET"):
        raise ValueError("Set OSU_CLIENT_ID and OSU_CLIENT_SECRET in .env or the environment")
    response = requests.post(SITE + "/oauth/token", timeout=30, allow_redirects=False, data={
        "client_id": env["OSU_CLIENT_ID"], "client_secret": env["OSU_CLIENT_SECRET"],
        "grant_type": "client_credentials", "scope": "public",
    })
    response.raise_for_status()
    return {"Authorization": "Bearer " + response.json()["access_token"], "x-api-version": "20220705"}


def get(url, headers=None, optional=False):
    response = requests.get(url, headers=headers, timeout=45)
    if optional and response.status_code in (403, 404):
        return {}
    response.raise_for_status()
    return response.content if headers is None or url.endswith("/download") else response.json()


def replay_info(data, sid, score):
    """slider parses the play but stops just before the online IDs and lazer data."""
    replay = Replay.parse(data, retrieve_beatmap=False)
    if replay.mode.value != 0 or not replay.actions:
        raise ValueError("Expected a nonempty osu!standard replay")
    buf = bytearray(data[5:])  # mode and version
    for _ in range(3):
        consume_string(buf)
    del buf[:23]  # judgement counts, score, combo, perfect flag and mods
    consume_string(buf)  # life bar
    del buf[:8]  # timestamp
    size = consume_int(buf)
    del buf[:size]
    legacy = consume_long(buf)
    if score.get("legacy_score_id") and legacy not in (0, 2**64 - 1, score["legacy_score_id"]):
        raise ValueError("Legacy score ID mismatch")
    extra = {}
    if replay.version >= 30000001:
        size = consume_int(buf)
        if not size or len(buf) < size:
            raise ValueError("Missing lazer score metadata")
        extra = json.loads(lzma.decompress(buf[:size]))
        if str(extra.get("online_id")) != sid:
            raise ValueError("Embedded score ID mismatch")
        if score.get("user_id") and extra.get("user_id") != score["user_id"]:
            raise ValueError("Replay player ID mismatch")
    return replay, extra


def mod_names(replay, extra, score):
    if extra:
        names = [m["acronym"] for m in extra["mods"]]
    elif "mods" in score:
        # The API adds Classic to stable scores, including unmodded plays.
        names = [m["acronym"] for m in score["mods"] if m["acronym"] != "CL"]
    else:
        flags = dict(NF="no_fail", EZ="easy", HD="hidden", HR="hard_rock", SD="sudden_death",
                     DT="double_time", RX="relax", HT="half_time", NC="nightcore", FL="flashlight",
                     SO="spun_out", AP="auto_pilot", PF="perfect", V2="scoreV2")
        names = [name for name, attr in flags.items() if getattr(replay, attr)]
    if "NC" in names and "DT" in names:
        names.remove("DT")
    if "PF" in names and "SD" in names:
        names.remove("SD")
    return " ".join(names) or "NM"


def rounded(value, precision):
    if value is None:
        return ""
    return str(Decimal(str(value)).quantize(Decimal(precision), rounding=ROUND_HALF_UP))


def save_file(path, data):
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"Refusing to replace different file: {path}")
        return
    path.parent.mkdir(exist_ok=True)
    with path.open("xb") as f:
        f.write(data)


def collect(sid, labels, root=ROOT):
    inventory = root / "replays.csv"
    with inventory.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        rows = list(reader)
    matches = [r for r in rows if r["score_id"] == sid]
    if len(matches) > 1:
        raise ValueError(f"Duplicate score {sid} in replays.csv")
    old = matches[0] if matches else {}
    for key, value in labels.items():
        if old.get(key) and old[key] != value:
            raise ValueError(f"Existing {key} differs. Review the row before changing it.")

    endpoint = API + "scores/" + sid
    paths = list((root / "replays").glob(f"solo-replay-osu_*_{sid}.osr"))
    if len(paths) > 1:
        raise ValueError(f"Multiple local replays for score {sid}")
    local = root / old["replay_path"] if old.get("replay_path") else next(iter(paths), None)
    cached = local is not None and local.is_file()
    complete = (cached and old.get("replay_path") and old.get("local_map_path")
                and (root / old["local_map_path"]).is_file())
    headers = None if complete else authenticate()
    score = {} if complete else get(endpoint, headers, optional=True)
    if score and (str(score["id"]) != sid or score["ruleset_id"] != 0):
        raise ValueError("Unexpected score ID or ruleset")
    data = local.read_bytes() if cached else get(endpoint + "/download", headers)
    sha = hashlib.sha256(data).hexdigest()
    if old.get("replay_sha256") and sha != old["replay_sha256"]:
        raise ValueError("Replay SHA-256 differs from inventory")
    replay, extra = replay_info(data, sid, score)
    md5 = replay.beatmap_md5
    if not re.fullmatch("[a-f0-9]{32}", md5 or ""):
        raise ValueError("Invalid beatmap MD5 in replay")
    if old.get("beatmap_md5") and md5 != old["beatmap_md5"]:
        raise ValueError("Replay beatmap MD5 differs from inventory")

    bid = str(score.get("beatmap_id") or old.get("beatmap_id") or "")
    beatmap = {}
    if not complete:
        lookup = bid or "lookup?checksum=" + md5
        beatmap = get(API + "beatmaps/" + lookup, headers)
        if bid and str(beatmap["id"]) != bid:
            raise ValueError("Beatmap lookup returned a different ID")
        bid = str(beatmap["id"])
    if not bid.isdecimal() or (old.get("beatmap_id") and old["beatmap_id"] != bid):
        raise ValueError("Missing or inconsistent beatmap ID")
    if cached and local.name.startswith("solo-replay-osu_") and local.name != f"solo-replay-osu_{bid}_{sid}.osr":
        raise ValueError("Local filename does not match score and beatmap IDs")
    rp = local if cached else root / "replays" / f"solo-replay-osu_{bid}_{sid}.osr"
    mp = root / (old.get("local_map_path") or f"maps/{bid}.osu")
    map_url = SITE + "/osu/" + bid
    if not mp.exists():
        mp = next((p for p in (root / "maps").glob("*.osu")
                   if hashlib.md5(p.read_bytes()).hexdigest() == md5), mp)
    map_data = mp.read_bytes() if mp.is_file() else get(map_url)
    if hashlib.md5(map_data).hexdigest() != md5:
        raise ValueError(f"Beatmap {bid} does not match the replay MD5. Check for an older revision.")
    if complete and old.get("replay_sha256") and old.get("beatmap_md5") and all(
        old.get(k) == v for k, v in labels.items()
    ):
        return "Verified", old

    row = dict.fromkeys(fields, "")
    row.update(old)
    if not complete:
        if beatmap.get("checksum") and beatmap["checksum"] != md5:
            raise ValueError("API beatmap revision differs from replay")
        values = dict(
            score_id=sid, player_username=replay.player_name, beatmap_id=bid,
            beatmapset_title=beatmap["beatmapset"]["title"], difficulty_name=beatmap["version"],
            star_rating=rounded(beatmap["difficulty_rating"], ".01"), pp=rounded(score.get("pp"), "1"),
            mods=mod_names(replay, extra, score),
            max_combo=replay.max_combo, played_at=replay.timestamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
            client=extra.get("client_version", replay.version), player_id=extra.get("user_id", score.get("user_id", "")),
            score_url=SITE + "/scores/" + sid, beatmap_url=SITE + "/beatmaps/" + bid,
            inventory_date=date.today().isoformat(), source=endpoint + "/download" if not cached else "",
            local_map_download_url=map_url if not mp.exists() else "",
            local_map_beatmapset_id=beatmap["beatmapset_id"],
        )
        for key, value in values.items():
            if not row[key]:
                row[key] = value
        if not score:
            note = "Score lookup unavailable. Replay verified against the beatmap."
            if note not in row["notes"]:
                row["notes"] = (row["notes"] + " " + note).strip()
    row.update(labels, replay_path=rp.relative_to(root).as_posix(), local_map_path=mp.relative_to(root).as_posix(),
               replay_sha256=sha, beatmap_md5=md5)
    save_file(rp, data)
    save_file(mp, map_data)
    if matches:
        old.update(row)
    else:
        rows.append(row)
    with NamedTemporaryFile("w", dir=root, encoding="utf-8", newline="", delete=False) as temp:
        writer = csv.DictWriter(temp, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    replacement = Path(temp.name)
    replacement.chmod(inventory.stat().st_mode)
    replacement.replace(inventory)
    return "Updated" if matches else "Added", row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("score", type=score_id)
    parser.add_argument("--label", choices=["legitimate", "suspected_cheating", "verified_cheating"])
    parser.add_argument("--type", choices=TYPES, nargs="+")
    parser.add_argument("--evidence")
    parser.add_argument("--notes")
    args = parser.parse_args()
    labels = {}
    if args.type and args.label not in ("suspected_cheating", "verified_cheating"):
        parser.error("--type requires a suspected or verified cheating label")
    if args.type and "unknown" in args.type and len(args.type) > 1:
        parser.error("Use unknown only when no method is reported")
    if args.label:
        labels["label_classification"] = args.label
        if args.label != "legitimate":
            labels["suspected_cheat_type"] = " ".join(args.type or ["unknown"])
        if args.label == "suspected_cheating":
            labels["label_confidence"] = "unverified"
    if args.evidence:
        labels["label_evidence_url"] = args.evidence
        if re.match(r"https://(?:www\.)?reddit\.com/r/osureport/", args.evidence, re.I):
            labels["label_source"] = "r/osureport"
    if args.notes:
        labels["notes"] = args.notes
    try:
        status, row = collect(args.score, labels)
    except (requests.RequestException, OSError, ValueError, IndexError, KeyError, lzma.LZMAError) as exc:
        parser.exit(1, f"Collection failed: {exc}\n")
    print(f"{status} {args.score} · {row['player_username']} · {row['beatmapset_title']} [{row['difficulty_name']}]")
    print(row["replay_path"], row["local_map_path"])


if __name__ == "__main__":
    main()
