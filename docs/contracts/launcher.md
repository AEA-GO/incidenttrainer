# Contract 4: server launcher

Version: **v0.2 (draft)**. Changes freely until v1; after v1, through a reviewed PR.

The API and the cleanup Lambda start, find and delete game servers **only** through this interface. Today it is one EC2 instance per game; later it can be a pre-booted pool, Spot, Firecracker or several games per host without touching the API.

## Interface

```python
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

ServerState = Literal["starting", "running", "stopping", "gone"]


@dataclass(frozen=True)
class ServerSpec:
    game_id: str  # 22 chars, also the idempotency key
    world: str  # e.g. "teapot-basic"
    expires_at: datetime  # UTC; start + 45 min


@dataclass(frozen=True)
class Server:
    server_id: str  # "i-0abc..." for EC2
    game_id: str
    world: str
    address: str | None  # private IPv4; None until known
    state: ServerState
    launched_at: datetime
    expires_at: datetime
    instance_type: str | None = None  # which size it got
    zone: str | None = None  # availability zone


class LaunchError(Exception):
    kind: Literal["capacity", "quota", "config", "unknown"]
    retryable: bool


class Launcher(Protocol):
    def start(self, spec: ServerSpec) -> Server: ...
    def stop(self, server_id: str) -> None: ...
    def address(self, server_id: str) -> str | None: ...
    def list(self) -> list[Server]: ...
```

## Rules every implementation follows

| Method | Must |
| --- | --- |
| `start` | Be **idempotent per `game_id`**: calling it twice for the same game returns the same server, never a second one. Return within 10 s. Raise `LaunchError` on failure; never return a half-started server. |
| `stop` | Be idempotent: stopping a server that is already gone is not an error. Never stop a server it didn't start (one without a game tag). Return within 5 s (deletion continues in the background). |
| `address` | Return the private IPv4 once known, `None` if the server is gone. |
| `list` | Return every server it started that isn't fully gone, including ones stuck starting or stopping. Used by the cleanup Lambda, so it must not depend on DynamoDB. |

What the launcher does **not** do: check limits or invite codes (the API's transaction does), talk to the agent (the gateway does), or decide when a game ends.

How the API uses it (data-model.md, "Start shift"): transaction first, then `start`. If `start` raises or times out, the API calls `start` **once more with the same spec** (safe because it is idempotent); if that fails too, it gives the game back and ends it as `failed`.

## Implementations

| Name | Used | Where |
| --- | --- | --- |
| `Ec2Launcher` | AWS | `api/src/itr_api/launcher/ec2.py` |
| `LocalLauncher` | laptop milestone (stage 4) | runs the world's `docker compose` on the laptop; one game at a time; address `127.0.0.1` |
| `FakeLauncher` | unit tests | in memory; can be told to fail with each `LaunchError` kind |

Chosen by the environment variable `ITR_LAUNCHER` (`ec2`, `local`, `fake`). `ec2` also reads `ITR_SANDBOX_SUBNETS` (subnet ids, zone a first) and `ITR_TEMPLATE_PREFIX` (default `itr-main-`).

## `Ec2Launcher`

### `start`

First it looks for a `pending` or `running` server tagged with the game id and returns it if there is one. Otherwise it tries, in this order, until one launch works:

1. `t4g.medium` in the sandbox subnet of zone a, then b, then c
2. `m7g.medium` in a, b, c
3. `m6g.medium` in a, b, c

Only a `capacity` error moves on to the next try; any other error is raised at once. No new try starts after 9 s. `n` is the number of the try, from 0.

```python
ec2.run_instances(
    LaunchTemplate={
        "LaunchTemplateName": f"itr-main-{spec.world}",
        "Version": "$Default",
    },
    MinCount=1,
    MaxCount=1,
    ClientToken=f"{spec.game_id}-{n}",  # same try again -> same instance
    InstanceType=instance_type,  # overrides the template
    SubnetId=subnet_id,  # the template has no subnet
    TagSpecifications=[
        {
            "ResourceType": rt,
            "Tags": [
                {"Key": "itr-game", "Value": spec.game_id},
                {"Key": "itr-world", "Value": spec.world},
                {
                    "Key": "itr-expires-at",
                    "Value": spec.expires_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                },
                {"Key": "env", "Value": "main"},
                {"Key": "cost", "Value": "game"},
                {"Key": "Name", "Value": f"itr-game-{spec.game_id}"},
            ],
        }
        for rt in ("instance", "volume")
    ],
)
```
- Nothing else is passed: everything else comes from the launch template. IAM allows only these sizes and the sandbox subnets (below).
- `PrivateIpAddress` is already in the response, so `start` returns the address immediately.
- Launch-time tags merge with the template's tags (same key: launch-time value wins).
- boto3 client settings: connect timeout 3 s, read timeout 8 s. `run_instances` gets no SDK retries (1 attempt), so a capacity error moves on at once; the other calls use retry mode `standard`, 3 attempts.

### Launch template `itr-main-<world>` (Terraform, `infra/modules/sandbox`)

| Setting | Value | Why |
| --- | --- | --- |
| Image | `resolve:ssm:/itr/worlds/<world>/ami` | labs CI updates the parameter (data type `aws:ec2:image`); no template change per image |
| Instance type | `t4g.medium` | ~2.5 GB used of 4 GB. `start` may pick a fallback size (above) |
| Network | sandbox security group, no subnet in the template (`start` picks one of the three), no public IP | no internet, only the gateway may connect |
| IAM instance profile | none | nothing to steal |
| Metadata | IMDSv2 required, hop limit 1, instance tags in metadata **off** | containers can't reach it; tags not exposed |
| Shutdown behaviour | terminate | the self-destruct timer deletes the server, not just stops it |
| Disks | root 16 GB gp3 + `/data` 4 GB gp3, both encrypted (AWS-managed key), delete on termination | labs can fill `/data` without breaking the OS |
| User data | **none** | the self-destruct timer is a systemd unit baked into the image (`shutdown -h +45` at boot), so there is nothing to read in user data |
| CPU credits | unlimited (the default) | no throttling during boot; worst case a few extra cents per game, to be measured in the beta |
| Tags (instance, volume) | `env=main`, `cost=game`, `Name=itr-game` | |

### `stop`

`terminate_instances(InstanceIds=[id])`. `InvalidInstanceID.NotFound` counts as success.

### `address`, `list`

`describe_instances` with filters `tag-key=itr-game` and `instance-state-name` in `pending, running, shutting-down, stopping, stopped`. EC2 states map to `starting` (pending), `running`, `stopping` (shutting-down, stopping, stopped) and `gone` (terminated, not listed).

### Errors

| EC2 error code | `LaunchError.kind` | Retryable |
| --- | --- | --- |
| `InsufficientInstanceCapacity`, `InsufficientCapacity`, `Unsupported` | `capacity` | yes; raised only when no try worked (above) |
| `VcpuLimitExceeded`, `InstanceLimitExceeded` | `quota` | no |
| `InvalidLaunchTemplate*`, `InvalidAMIID*`, `InvalidParameter*`, `InvalidSubnetID.NotFound`, `InvalidGroup.NotFound`, `UnauthorizedOperation` | `config` | no, and it alerts Telegram: our setup is broken |
| anything else | `unknown` | yes |

The API shows the player `start_failed` ("We couldn't start a server. Your game wasn't used.") in every case.

### IAM for the API and cleanup roles

The exact policy is in `infra/modules/api/main.tf`. What it allows the launcher:

| Action | Only |
| --- | --- |
| `ec2:RunInstances`: instance | from our launch templates, size `t4g.medium`, `m7g.medium` or `m6g.medium`, with an `itr-game` tag |
| `ec2:RunInstances`: launch template | our game templates |
| `ec2:RunInstances`: subnet, network interface | the three sandbox subnets |
| `ec2:RunInstances`: security group | the one in our template |
| `ec2:RunInstances`: disks | from our templates |
| `ec2:RunInstances`: image | images owned by our account |
| `ec2:CreateTags` | on instances and volumes, only while launching |
| `ssm:GetParameters` | `/itr/worlds/*` |
| `ec2:TerminateInstances` | instances tagged `itr-game` and `env=main` |
| `kms` (keys for the encrypted disks) | only through EC2 |
| `ec2:DescribeInstances` | any |

The cleanup role needs only `DescribeInstances` and `TerminateInstances`. The `itr-guardrails` policy still applies on top (region, instance sizes). Terraform `plan` plus one real launch from the `main` environment are the real check of this policy; EC2's IAM evaluation for `RunInstances` touches many resource types, so expect one or two rounds of fixing.

## Required tests

- `FakeLauncher` and `Ec2Launcher` (with moto) pass the same test set: `start` twice with the same game returns one server; `stop` twice is fine; `stop` of an unknown id is fine; `list` shows started servers and not stopped ones; each `LaunchError` kind is raised for its EC2 error.
- A test that `start` sends nothing but the template, counts, client token, subnet, instance type and tags (guards against someone adding more overrides).
- Tests for the fallback: the order of tries, the error when none works, and the time limit.

## Cost

The launch template, the SSM parameter (standard tier) and the IAM policy are free. Each game server is ~3 cents (t4g.medium ≈ $0.04/hour for up to 45 min, plus disks), as before. A fallback `m7g.medium` game is ~4 cents; a server outside zone a adds ~0.1 cent of cross-zone traffic.

## Changes to this contract

New optional fields on `ServerSpec` or `Server` (e.g. `instance_type`, `zone`): minor version. Changing method meaning after v1: a reviewed PR.
