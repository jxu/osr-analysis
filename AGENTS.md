# Replay collection

By default, add every replay analyzed or compared in this project to the dataset. Follow the collection steps in README.md. Save the replay in `replays/`, its matching beatmap in `maps/`, and one row per score ID in `replays.csv`. Verify the hashes and reuse existing files and rows when a score is revisited.

Use `python collect.py <score_id_or_url>` from the project root by default. Pass the reported label, type and evidence when supplied (see README.md). Leave unknown classifications and restriction status blank. Use `python analyze.py <replay_path>` for review and keep heuristic results separate from reported labels.
