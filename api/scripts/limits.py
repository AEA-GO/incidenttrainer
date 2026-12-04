"""The CONFIG/LIMITS item (data-model.md): the caps we can change without a deploy.

    uv run --with "botocore[crt]" python scripts/limits.py show
    uv run --with "botocore[crt]" python scripts/limits.py set --monthly-games 400 --max-running 5
    uv run --with "botocore[crt]" python scripts/limits.py set --monthly-games 400 --max-running 5 --yes

`set` is a dry run without --yes. Only the fields you pass are written; a field that was
never written has the API's default (DEFAULT_LIMITS). A change counts from the next
request. 0 for --monthly-games, --max-running or --games-per-day stops new games.
"""

import argparse
import os

from itr_api.games import DEFAULT_LIMITS, plain

REGION = os.environ.get("AWS_REGION", "eu-central-1")
KEY = {"pk": "CONFIG", "sk": "LIMITS"}

# The fields the API reads: option -> (field, smallest value, help). idle_timeout_s is
# also in the item, but nothing reads it (the gateway has its own constant), so no option.
OPTIONS = {
    "--monthly-games": ("max_games_month", 0, "games per calendar month (UTC), all"),
    "--max-running": (
        "max_running",
        0,
        (
            "games not yet ended at the same time (a just-ended game's server can live "
            "a few minutes longer)"
        ),
    ),
    "--games-per-day": ("games_per_day", 0, "per invite code per day (Kyiv)"),
    "--games-per-code": (
        "games_per_code",
        0,
        (
            "only changes the number shown for a code without games_total; the start "
            "check uses the games_total on the code (set by invite_codes.py)"
        ),
    ),
    "--boot-timeout-s": (
        "boot_timeout_s",
        1,
        (
            "cleanup (every 5 min) fails a game still booting after this many seconds "
            "plus 60"
        ),
    ),
}
UNREAD = ("idle_timeout_s",)


def table(name: str):
    import boto3

    return boto3.resource("dynamodb", region_name=REGION).Table(name)


def stored(tbl) -> dict:
    """The item's own fields (without the key); {} if there is no item."""
    item = plain(tbl.get_item(Key=KEY, ConsistentRead=True).get("Item")) or {}
    return {name: value for name, value in item.items() if name not in KEY}


def show(item: dict) -> list[str]:
    """What the API would use now, and where each value comes from."""
    lines = []
    for name in [*DEFAULT_LIMITS, *sorted(set(item) - set(DEFAULT_LIMITS))]:
        value = item.get(name, DEFAULT_LIMITS.get(name))
        where = "table" if name in item else "default, not in the table"
        if name in UNREAD or name not in DEFAULT_LIMITS:
            where += "; nothing reads it"
        lines.append(f"{name:<16} {value!s:>6}  ({where})")
    return lines


def changes(item: dict, new: dict) -> list[str]:
    """Before -> after for each field passed."""
    lines = []
    for name, value in new.items():
        before = item.get(name, DEFAULT_LIMITS[name])
        note = "" if name in item else " (before: default, not in the table)"
        lines.append(f"{name:<16} {before} -> {value}{note}")
    return lines


def write(tbl, new: dict) -> None:
    """Set these fields only (creates the item if it isn't there yet)."""
    names = {f"#f{i}": name for i, name in enumerate(new)}
    values = {f":v{i}": value for i, value in enumerate(new.values())}
    tbl.update_item(
        Key=KEY,
        UpdateExpression="SET " + ", ".join(f"#f{i} = :v{i}" for i in range(len(new))),
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values,
    )


def at_least(smallest: int):
    def number(text: str) -> int:
        value = int(text)
        if value < smallest:
            raise argparse.ArgumentTypeError(f"must be {smallest} or more")
        return value

    return number


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="CONFIG/LIMITS (data-model.md).")
    parser.add_argument("--table", default=os.environ.get("ITR_TABLE", "itr-main"))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("show")
    setting = sub.add_parser("set")
    for option, (field, smallest, text) in OPTIONS.items():
        setting.add_argument(
            option, dest=field, type=at_least(smallest), metavar="N", help=text
        )
    setting.add_argument("--yes", action="store_true", help="write (else dry run)")
    args = parser.parse_args(argv)

    new = {}
    if args.command == "set":
        for field, _, _ in OPTIONS.values():
            if getattr(args, field) is not None:
                new[field] = getattr(args, field)
        if not new:
            setting.error("nothing to set: pass at least one of " + ", ".join(OPTIONS))

    tbl = table(args.table)
    item = stored(tbl)
    if args.command == "show":
        print("\n".join(show(item)))
        return
    print("\n".join(changes(item, new)))
    if not args.yes:
        print("Dry run: nothing written. Add --yes to write.")
        return
    write(tbl, new)
    print("Written. Now:")
    print("\n".join(show(stored(tbl))))


if __name__ == "__main__":
    main()
