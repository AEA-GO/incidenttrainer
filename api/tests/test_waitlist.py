"""Contract 3, POST /api/waitlist, against moto's DynamoDB. Addresses are made up."""

import json
import logging

import boto3
import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from itr_api import main, sessions
from itr_api.games import GameStore
from itr_api.labs import DictLabs
from itr_api.launcher.fake import FakeLauncher
from itr_api.waitlist import CONSENT_TEXT_VERSION
from moto import mock_aws

NOW = 1796755500.0  # 2026-12-08T18:45:00Z
DAY = 86400
SECRET = "someone.private"  # must never show up in logs or answers
EMAIL = f"{SECRET}@example.com"


@pytest.fixture
def env():
    with mock_aws():
        db = boto3.resource("dynamodb", region_name="eu-central-1")
        table = db.create_table(
            TableName="itr-test",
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
        clock = [NOW]
        deps = sessions.Deps(
            store=GameStore(table, clock=lambda: clock[0]),
            labs=DictLabs([]),
            launcher=FakeLauncher(),
        )
        main.app.dependency_overrides[sessions.get_deps] = lambda: deps
        try:
            yield table, clock, TestClient(main.app)
        finally:
            main.app.dependency_overrides.clear()


def join(client, **body):
    payload = {"email": EMAIL, "consent": True, "referral_note": ""} | body
    return client.post("/api/waitlist", json=payload)


def rows(table):
    return table.scan()["Items"]


def test_stores_exactly_the_contract_item(env):
    table, _, client = env
    reply = join(client, email="  Someone.Private@Example.COM ")
    assert reply.status_code == 204 and reply.content == b""
    assert reply.headers["cache-control"] == "no-store"
    assert rows(table) == [
        {
            "pk": "WAITLIST",
            "sk": f"EMAIL#{EMAIL}",
            "consent": True,
            "consent_text_version": CONSENT_TEXT_VERSION,
            "created_at": "2026-12-08T18:45:00.000Z",
            "expires_at": int(NOW) + 30 * DAY,
        }
    ]


def test_the_honeypot_may_be_left_out(env):
    table, _, client = env
    reply = client.post("/api/waitlist", json={"email": EMAIL, "consent": True})
    assert reply.status_code == 204 and len(rows(table)) == 1


def test_a_repeat_answers_the_same_and_changes_nothing(env):
    table, clock, client = env
    first = join(client)
    before = rows(table)
    clock[0] += 3 * DAY
    again = join(client, email=EMAIL.upper())
    assert (again.status_code, again.content) == (first.status_code, first.content)
    assert again.headers.items() == first.headers.items()
    assert rows(table) == before


def test_an_expired_item_not_yet_removed_is_replaced(env):
    table, clock, client = env
    join(client)
    clock[0] += 31 * DAY
    assert join(client).status_code == 204
    assert [r["expires_at"] for r in rows(table)] == [int(clock[0]) + 30 * DAY]


@pytest.mark.parametrize(
    "body",
    [
        {"consent": False},
        {"consent": "true"},
        {"consent": 1},
        {"consent": None},
        {"email": None},
        {"email": 7},
        {"email": [EMAIL]},
        {"email": ""},
        {"email": SECRET},
        {"email": f"{SECRET}@example"},
        {"email": f"{SECRET}@@example.com"},
        {"email": f"{SECRET} x@example.com"},
        {"email": f"{SECRET}@example..com"},
        {"email": f"{SECRET}\u0000@example.com"},
        {"email": SECRET + "a" * 250 + "@example.com"},
    ],
)
def test_refused_with_422_and_nothing_stored_or_echoed(env, capsys, caplog, body):
    table, _, client = env
    caplog.set_level(logging.INFO)
    reply = join(client, **body)
    assert reply.status_code == 422
    assert reply.json()["error"]["code"] == "bad_request"
    assert SECRET not in reply.text
    assert rows(table) == []
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err + caplog.text


def test_254_characters_is_the_limit(env):
    _, _, client = env
    domain = "@example.com"
    assert join(client, email="a" * (254 - len(domain)) + domain).status_code == 204
    assert join(client, email="a" * (255 - len(domain)) + domain).status_code == 422


def test_a_filled_honeypot_looks_like_success_but_stores_nothing(env):
    table, _, client = env
    reply = join(client, referral_note="buy things")
    assert reply.status_code == 204
    assert rows(table) == []


@pytest.mark.parametrize(
    "raw",
    [
        f'{{"email": "{EMAIL}", "consent": true',  # broken JSON
        f'["{EMAIL}"]',
        f'"{EMAIL}"',
        f'{{"email": "{EMAIL}", "consent": true, "{SECRET}": 1}}',  # unknown field
    ],
)
def test_malformed_bodies_never_echo_or_log(env, capsys, caplog, raw):
    table, _, client = env
    caplog.set_level(logging.INFO)
    reply = client.post(
        "/api/waitlist", content=raw, headers={"Content-Type": "application/json"}
    )
    assert reply.status_code == 400
    assert SECRET not in reply.text
    assert rows(table) == []
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err + caplog.text


@pytest.mark.parametrize(
    "error",
    [
        ClientError(
            {"Error": {"Code": "ValidationException", "Message": f"bad {EMAIL}"}},
            "PutItem",
        ),
        RuntimeError(f"could not write {EMAIL}"),
    ],
)
def test_a_failed_write_logs_no_email(env, monkeypatch, capsys, caplog, error):
    _, _, client = env
    caplog.set_level(logging.INFO)

    def broken(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(GameStore, "join_waitlist", broken)
    reply = join(client)
    assert reply.status_code == 500
    assert reply.json()["error"]["code"] == "internal"
    out = capsys.readouterr()
    assert '"event": "waitlist_failed"' in out.out
    assert SECRET not in reply.text + out.out + out.err + caplog.text


def test_through_the_lambda_handler_nothing_logs_the_email(env, capsys, caplog):
    table, _, _ = env
    caplog.set_level(logging.INFO)
    event = {
        "version": "2.0",
        "rawPath": "/api/waitlist",
        "rawQueryString": "",
        "headers": {"content-type": "application/json", "host": "example.com"},
        "requestContext": {
            "http": {
                "method": "POST",
                "path": "/api/waitlist",
                "sourceIp": "192.0.2.1",
            }
        },
        "body": json.dumps({"email": EMAIL, "consent": True}),
        "isBase64Encoded": False,
    }
    assert main.handler(event, None)["statusCode"] == 204
    assert len(rows(table)) == 1
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err + caplog.text
