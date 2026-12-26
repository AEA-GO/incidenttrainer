"""The waitlist (WAITLIST / EMAIL#<lower-case email>). Read-only.

    uv run --with "botocore[crt]" python scripts/waitlist.py list

Sign-ups are deleted 30 days after joining (TTL), so list them before then.
Prints each email with the day it joined (UTC), oldest first. A line is marked if there
is no consent or its expires_at has passed (TTL deletion can lag): don't mail those.
Emails are personal data: never paste the output into the repo, a PR or a public chat.
"""

import argparse
import os
import time

REGION = os.environ.get("AWS_REGION", "eu-central-1")


def table(name: str):
    import boto3

    return boto3.resource("dynamodb", region_name=REGION).Table(name)


def entries(tbl) -> list[dict]:
    args: dict = {
        "KeyConditionExpression": "pk = :waitlist AND begins_with(sk, :email)",
        "ExpressionAttributeValues": {":waitlist": "WAITLIST", ":email": "EMAIL#"},
    }
    found = []
    while True:
        reply = tbl.query(**args)
        found += reply["Items"]
        if "LastEvaluatedKey" not in reply:
            return found
        args["ExclusiveStartKey"] = reply["LastEvaluatedKey"]


def listing(tbl, now: float) -> list[str]:
    rows = []
    for item in sorted(
        entries(tbl), key=lambda i: (str(i.get("created_at", "")), i["sk"])
    ):
        email = item["sk"].removeprefix("EMAIL#")
        if not email.isprintable():  # typed by a stranger: no terminal control codes
            email = ascii(email)
        day = str(item.get("created_at", ""))[:10] or "no date"
        marks = []
        if item.get("consent") is not True:
            marks.append("NO CONSENT")
        if "expires_at" in item and int(item["expires_at"]) <= now:
            marks.append("EXPIRED")
        rows.append("  ".join([day, email, *marks]))
    return rows


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="The waitlist (read-only).")
    parser.add_argument("--table", default=os.environ.get("ITR_TABLE", "itr-main"))
    parser.add_subparsers(dest="command", required=True).add_parser("list")
    args = parser.parse_args(argv)

    rows = listing(table(args.table), time.time())
    print("\n".join(rows) or "The waitlist is empty.")
    if rows:
        print(f"{len(rows)} email(s).")


if __name__ == "__main__":
    main()
