"""The MVP beta numbers, read from the table (data-model.md). Read-only.

    uv run --with "botocore[crt]" python scripts/success_numbers.py --since 2026-12-07
    uv run --with "botocore[crt]" python scripts/success_numbers.py --since 2026-12-07 \
        --until 2026-12-20 --exclude-code K7QM-4XPA

--since and --until are whole days in Europe/Kyiv, both included. A game belongs to the
day it was started (GAME#<id>/META created_at). --exclude-code (repeatable) leaves out
our own test codes; games made by gateway/scripts/hand_game.py are always left out.

Game data is deleted 30 days after it is written (TTL), so run this before the oldest
games you want are 30 days old. It scans the whole table: fine for a small table.
"""

import argparse
import json
import os
import statistics
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta

from itr_api import codes
from itr_api.games import GAME_TTL_S, KYIV

REGION = os.environ.get("AWS_REGION", "eu-central-1")
HAND_CODE = "HANDGAME"  # the code gateway/scripts/hand_game.py puts on its games
# game-states.md. `resolved` = reached a passed Resolve, `unresolved` = the time limit.
END_REASONS = ("resolved", "unresolved", "gave_up", "abandoned", "failed")
REACHED_END = ("resolved", "unresolved")


def table(name: str):
    import boto3

    return boto3.resource("dynamodb", region_name=REGION).Table(name)


def window(since: date, until: date | None) -> tuple[datetime, datetime | None]:
    """[start, end) as aware times: midnight in Kyiv, `until` included."""
    start = datetime.combine(since, time(), KYIV)
    end = None
    if until is not None:
        end = datetime.combine(until + timedelta(days=1), time(), KYIV)
    return start, end


def read_games(tbl) -> dict[str, dict]:
    """{game_id: {"META": item, "RESULT": item, "FEEDBACK": item}} (those that exist)."""
    args: dict = {
        "FilterExpression": "begins_with(pk, :game) AND sk IN (:meta, :result, :fb)",
        "ExpressionAttributeValues": {
            ":game": "GAME#",
            ":meta": "META",
            ":result": "RESULT",
            ":fb": "FEEDBACK",
        },
    }
    games: dict[str, dict] = {}
    while True:
        reply = tbl.scan(**args)
        for item in reply["Items"]:
            game_id = item["pk"].removeprefix("GAME#")
            games.setdefault(game_id, {})[item["sk"]] = item
        if "LastEvaluatedKey" not in reply:
            return games
        args["ExclusiveStartKey"] = reply["LastEvaluatedKey"]


def summarise(
    games: dict[str, dict],
    start: datetime,
    end: datetime | None = None,
    exclude: set[str] = frozenset(),
) -> dict:
    """The numbers for the games started in [start, end). `exclude`: stored codes."""
    started, excluded = [], 0
    for items in games.values():
        meta = items.get("META")
        if not meta or not meta.get("created_at"):
            continue
        created = datetime.fromisoformat(meta["created_at"])
        if created < start or (end is not None and created >= end):
            continue
        if meta.get("code") in exclude | {HAND_CODE}:
            excluded += 1
            continue
        started.append(items)

    reasons: Counter = Counter()
    scores, replays = [], []
    for items in started:
        meta = items["META"]
        if meta.get("state") == "ended":
            reasons[str(meta.get("end_reason") or "unknown")] += 1
        result = items.get("RESULT")
        if result:
            output = json.loads(result["result_json"])  # score()'s output
            if output.get("scored"):
                scores.append(output["score"])
        if "FEEDBACK" in items:
            replays.append(int(items["FEEDBACK"]["replay"]))

    ended = sum(reasons.values())
    return {
        "started": len(started),
        "excluded": excluded,
        "running": len(started) - ended,
        "ended": ended,
        "reasons": dict(reasons),
        "reached_end": sum(reasons[r] for r in REACHED_END),
        "gave_up": reasons["gave_up"],
        "failed": reasons["failed"],
        "feedback": len(replays),
        "play_again": sum(1 for r in replays if r >= 4),
        "codes": len({items["META"].get("code") for items in started}),
        "scored": len(scores),
        "median_score": statistics.median(scores) if scores else None,
        "labs": dict(Counter(str(i["META"].get("lab_id")) for i in started)),
    }


def share(part: int, whole: int) -> str:
    return f"{part}/{whole} ({100 * part / whole:.0f}%)" if whole else "n/a (0/0)"


def report(numbers: dict) -> list[str]:
    n = numbers
    ended, played = n["ended"], n["ended"] - n["failed"]
    median = "n/a" if n["median_score"] is None else f"{n['median_score']:g}"
    reasons = [*END_REASONS, *sorted(set(n["reasons"]) - set(END_REASONS))]
    labs = sorted(n["labs"].items(), key=lambda lab: (-lab[1], lab[0]))
    games = (
        f"{n['started']} ({n['running']} still running, {n['failed']} failed to start"
    )
    reached = n["reached_end"]
    lines = [
        f"Games started: {games}; {n['excluded']} more excluded as test games)",
        f"Reached Resolve or the time limit: {share(reached, ended)} of ended games",
        "  counting gave up too (not abandoned, not failed): "
        + share(reached + n["gave_up"], ended),
        f"  without failed starts: {share(reached, played)}",
    ]
    answers = share(n["play_again"], n["feedback"])
    lines += [
        f"'Play another lab?' 4 or 5: {answers} of feedback answers",
        f"Distinct invite codes: {n['codes']}",
        f"Median score: {median} (over {n['scored']} scored games)",
        "End reasons (ended games):",
    ]
    lines += [f"  {reason:<12} {n['reasons'].get(reason, 0)}" for reason in reasons]
    lines.append("Games per lab (started):")
    lines += [f"  {lab:<30} {count}" for lab, count in labs]
    return lines


def header(start: datetime, end: datetime | None, now: datetime) -> list[str]:
    def stamp(moment: datetime) -> str:
        return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")

    until = "now"
    if end is not None:
        until = f"the end of {(end - timedelta(days=1)).date()}"
    days = f"Games started from {start.date()} 00:00 to {until}, Europe/Kyiv days"
    lines = [f"{days} ({stamp(start)} to {stamp(end or now)})."]
    oldest = now - timedelta(seconds=GAME_TTL_S)
    if start < oldest:
        lines.append(
            f"WARNING: game data lives 30 days. Games started before {stamp(oldest)} "
            "may already be deleted, so these numbers can be incomplete."
        )
    return lines


def stored_code(typed: str) -> str:
    code = codes.normalise(typed)
    if code is None:
        raise argparse.ArgumentTypeError(f"{typed!r} isn't an invite code")
    return code


def main(argv: list[str] | None = None, now: datetime | None = None) -> None:
    parser = argparse.ArgumentParser(description="MVP beta numbers (read-only).")
    parser.add_argument("--table", default=os.environ.get("ITR_TABLE", "itr-main"))
    parser.add_argument(
        "--since", required=True, type=date.fromisoformat, help="YYYY-MM-DD (Kyiv)"
    )
    parser.add_argument(
        "--until", type=date.fromisoformat, help="YYYY-MM-DD (Kyiv), included"
    )
    parser.add_argument(
        "--exclude-code",
        action="append",
        default=[],
        type=stored_code,
        help="leave out this code's games (repeatable), e.g. K7QM-4XPA",
    )
    args = parser.parse_args(argv)
    if args.until and args.until < args.since:
        parser.error("--until is before --since")

    start, end = window(args.since, args.until)
    games = read_games(table(args.table))
    print("\n".join(header(start, end, now or datetime.now(UTC))))
    print("\n".join(report(summarise(games, start, end, set(args.exclude_code)))))


if __name__ == "__main__":
    main()
