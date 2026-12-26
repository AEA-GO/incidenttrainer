"""The beta ops scripts (limits, success numbers, waitlist) against moto's DynamoDB.
Games are written by the API's own GameStore, so the item shapes are the real ones."""

import importlib.util
from datetime import UTC, date, datetime
from pathlib import Path

import boto3
import pytest
from itr_api.games import DEFAULT_LIMITS, GameStore, NewGame, Refused
from itr_api.labs import LabCard
from moto import mock_aws

SCRIPTS = Path(__file__).parent.parent / "scripts"
CODE, OTHER, TEST_CODE = "K7QM4XPA", "ABCD2345", "WXYZ6789"


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def tbl():
    with mock_aws():
        db = boto3.resource("dynamodb", region_name="eu-central-1")
        yield db.create_table(
            TableName="t",
            KeySchema=[
                {"AttributeName": "pk", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "pk", "AttributeType": "S"},
                {"AttributeName": "sk", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )


class SmallPages:
    """The table, but one item per page: every reader must follow LastEvaluatedKey."""

    def __init__(self, table):
        self.table, self.pages = table, 0

    def scan(self, **args):
        self.pages += 1
        return self.table.scan(Limit=1, **args)

    def query(self, **args):
        self.pages += 1
        return self.table.query(Limit=1, **args)


# ----- limits --------------------------------------------------------------------------
def item(tbl):
    return tbl.get_item(Key={"pk": "CONFIG", "sk": "LIMITS"}).get("Item")


@pytest.fixture
def limits(tbl, monkeypatch):
    script = load("limits")
    monkeypatch.setattr(script, "table", lambda _name: tbl)
    return script


def test_limits_options_are_fields_the_api_has(limits):
    fields = {field for field, _, _ in limits.OPTIONS.values()}
    assert fields | set(limits.UNREAD) == set(DEFAULT_LIMITS)


def test_limits_show_without_an_item(limits, capsys):
    limits.main(["show"])
    out = capsys.readouterr().out
    assert "max_games_month     400  (default, not in the table)" in out
    assert "nothing reads it" in out


def test_limits_set_is_a_dry_run_without_yes(limits, tbl, capsys):
    limits.main(["set", "--monthly-games", "250"])
    out = capsys.readouterr().out
    assert "400 -> 250" in out and "Dry run" in out
    assert item(tbl) is None


def test_limits_set_writes_only_what_was_passed(limits, tbl, capsys):
    tbl.put_item(
        Item={"pk": "CONFIG", "sk": "LIMITS", "games_per_day": 2, "something": "kept"}
    )
    limits.main(["set", "--monthly-games", "250", "--max-running", "0", "--yes"])
    assert item(tbl) == {
        "pk": "CONFIG",
        "sk": "LIMITS",
        "games_per_day": 2,
        "something": "kept",
        "max_games_month": 250,
        "max_running": 0,
    }
    assert "Written" in capsys.readouterr().out
    # The API reads what we wrote, defaults for the rest, and 0 stops new games.
    store = GameStore(tbl)
    now = store.limits()
    assert (now["max_games_month"], now["games_per_day"]) == (250, 2)
    assert now["boot_timeout_s"] == DEFAULT_LIMITS["boot_timeout_s"]
    with pytest.raises(Refused):
        store.begin(new_game("g" * 22, CODE, "example-lab", at(8)), now)


def test_limits_set_creates_the_item(limits, tbl):
    limits.main(["set", "--games-per-code", "4", "--boot-timeout-s", "200", "--yes"])
    assert item(tbl) == {
        "pk": "CONFIG",
        "sk": "LIMITS",
        "games_per_code": 4,
        "boot_timeout_s": 200,
    }


@pytest.mark.parametrize(
    "args",
    [
        ["set"],
        ["set", "--yes"],
        ["set", "--max-running", "-1"],
        ["set", "--boot-timeout-s", "0"],
        ["set", "--monthly-games", "many"],
    ],
)
def test_limits_set_refuses_bad_input(limits, tbl, args):
    with pytest.raises(SystemExit):
        limits.main(args)
    assert item(tbl) is None


# ----- success numbers -----------------------------------------------------------------
def at(day, hour=12, month=12):
    return datetime(2026, month, day, hour, tzinfo=UTC).timestamp()


def new_game(game_id, code, lab_id, started):
    lab = LabCard(
        id=lab_id,
        version=1,
        world="teapot-basic",
        card={"title": "Tuesday afternoon errors", "level": "intern"},
        scoring={"target_time_s": 300},
    )
    return NewGame(game_id=game_id, code=code, lab=lab, nickname="n", now=started)


def play(
    tbl,
    number,
    code=CODE,
    lab="example-lab",
    started=None,
    end=None,
    score=None,
    replay=None,
):
    started = started or at(8)
    tbl.put_item(
        Item={
            "pk": f"CODE#{code}",
            "sk": "META",
            "active": True,
            "games_total": 99,
        }
    )
    store = GameStore(tbl, clock=lambda: started + 600)
    game = new_game(f"game{number:018d}", code, lab, started)
    roomy = DEFAULT_LIMITS | {
        "max_running": 99,
        "games_per_day": 99,
        "max_games_month": 99,
    }
    store.begin(game, roomy)
    store.event(game.game_id, "game_created", {"lab_id": lab})
    if end:
        store.end_game(game.game_id, code, game.created_at, end)
        result = (
            {"scored": False, "why": "failed"}
            if score is None
            else {"scored": True, "score": score, "grade": "B"}
        )
        store.save_result(game.game_id, store.meta(game.game_id), result)
    if replay:
        store.save_feedback(game.game_id, {"replay": replay})


@pytest.fixture
def numbers():
    return load("success_numbers")


def test_success_numbers(numbers, tbl):
    play(tbl, 1, end="resolved", score=90, replay=5)
    play(tbl, 2, end="unresolved", score=40, replay=4)
    play(tbl, 3, code=OTHER, end="gave_up", score=30, replay=3)
    play(tbl, 4, code=OTHER, lab="example-lab-2", end="abandoned", score=11)
    play(tbl, 5, end="failed")
    play(tbl, 6)  # still running
    play(tbl, 7, code=TEST_CODE, end="resolved", score=100, replay=1)
    play(tbl, 8, code=numbers.HAND_CODE, end="resolved", score=100)
    pages = SmallPages(tbl)
    games = numbers.read_games(pages)
    assert pages.pages > len(games) == 8

    start, end = numbers.window(date(2026, 12, 7), None)
    got = numbers.summarise(games, start, end, {TEST_CODE})
    assert got == {
        "started": 6,
        "excluded": 2,
        "running": 1,
        "ended": 5,
        "reasons": {
            "resolved": 1,
            "unresolved": 1,
            "gave_up": 1,
            "abandoned": 1,
            "failed": 1,
        },
        "reached_end": 2,
        "gave_up": 1,
        "failed": 1,
        "feedback": 3,
        "play_again": 2,
        "codes": 2,
        "scored": 4,
        "median_score": 35,  # of 90, 40, 30, 11
        "labs": {"example-lab": 5, "example-lab-2": 1},
    }
    text = "\n".join(numbers.report(got))
    assert "Reached Resolve or the time limit: 2/5 (40%)" in text
    assert "(not abandoned, not failed): 3/5 (60%)" in text
    assert "without failed starts: 2/4 (50%)" in text
    assert "4 or 5: 2/3 (67%)" in text
    assert "Median score: 35 (over 4 scored games)" in text


def test_success_numbers_days_are_kyiv_days_both_included(numbers, tbl):
    # Kyiv is UTC+2 in December: the 7th starts at 22:00 UTC on the 6th.
    for number, (day, hour) in enumerate([(6, 21), (6, 22), (8, 21), (8, 22)]):
        play(tbl, number, started=at(day, hour), end="resolved", score=50)
    start, end = numbers.window(date(2026, 12, 7), date(2026, 12, 8))
    got = numbers.summarise(numbers.read_games(tbl), start, end)
    assert got["started"] == 2


def test_success_numbers_empty(numbers):
    start, end = numbers.window(date(2026, 12, 7), None)
    text = "\n".join(numbers.report(numbers.summarise({}, start, end)))
    assert "Games started: 0" in text and "n/a" in text


def test_success_numbers_warns_about_deleted_data(numbers):
    start, end = numbers.window(date(2026, 12, 7), None)
    early = numbers.header(start, end, datetime(2027, 1, 5, tzinfo=UTC))
    assert not any("WARNING" in line for line in early)
    late = numbers.header(start, end, datetime(2027, 1, 7, tzinfo=UTC))
    assert any("WARNING" in line for line in late)


def test_success_numbers_command(numbers, tbl, monkeypatch, capsys):
    play(tbl, 1, end="resolved", score=90)
    play(tbl, 2, code=OTHER, end="resolved", score=70)
    monkeypatch.setattr(numbers, "table", lambda _name: tbl)
    numbers.main(
        ["--since", "2026-12-07", "--until", "2026-12-20"]
        + ["--exclude-code", "abcd-2345"],  # as typed: any case, with the dash
        now=datetime(2026, 12, 21, tzinfo=UTC),
    )
    out = capsys.readouterr().out
    assert "Games started: 1" in out and "1 more excluded as test games" in out
    assert "(2026-12-06 22:00 UTC to 2026-12-20 22:00 UTC)" in out


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--since", "7 Dec"],
        ["--since", "2026-12-07", "--until", "2026-12-06"],
        ["--since", "2026-12-07", "--exclude-code", "nope"],
    ],
)
def test_success_numbers_refuses_bad_input(numbers, args):
    with pytest.raises(SystemExit):
        numbers.main(args)


# ----- waitlist ------------------------------------------------------------------------
def join(tbl, email, created, consent=True, expires=2_000_000_000):
    tbl.put_item(
        Item={
            "pk": "WAITLIST",
            "sk": f"EMAIL#{email}",
            "consent": consent,
            "consent_text_version": "v1",
            "created_at": created,
            "expires_at": expires,
        }
    )


def test_waitlist_list(tbl):
    script = load("waitlist")
    join(tbl, "b@example.com", "2026-12-09T10:00:00Z")
    join(tbl, "a@example.com", "2026-12-10T10:00:00.000Z")
    join(tbl, "c@example.com", "2026-12-11T10:00:00Z", consent=False)
    join(tbl, "d@example.com", "2026-12-12T10:00:00Z", expires=100)
    join(tbl, "e\x1b[2J@example.com", "2026-12-13T10:00:00Z")
    tbl.put_item(Item={"pk": "CONFIG", "sk": "LIMITS"})
    pages = SmallPages(tbl)
    rows = script.listing(pages, now=at(14))
    assert pages.pages >= 5
    assert rows[:4] == [
        "2026-12-09  b@example.com",
        "2026-12-10  a@example.com",
        "2026-12-11  c@example.com  NO CONSENT",
        "2026-12-12  d@example.com  EXPIRED",
    ]
    assert "\x1b" not in rows[4]


def test_waitlist_command_when_empty(tbl, monkeypatch, capsys):
    script = load("waitlist")
    monkeypatch.setattr(script, "table", lambda _name: tbl)
    script.main(["list"])
    assert capsys.readouterr().out == "The waitlist is empty.\n"
