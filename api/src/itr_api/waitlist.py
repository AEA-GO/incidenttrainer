"""Contract 3, POST /api/waitlist: one item per email address (data-model.md).

Public: no invite code. The email is personal data, so it is never logged and never sent
back: errors carry fixed messages, and a failed write logs only the error's type.
"""

import re
from typing import Any

from botocore.exceptions import ClientError
from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict

from itr_api.errors import NO_STORE, ApiError
from itr_api.sessions import DepsArg, log

router = APIRouter(prefix="/api")

# Names the checkbox text the person agreed to. Change it together with CONSENT_TEXT in
# web/src/components/Waitlist.tsx.
CONSENT_TEXT_VERSION = "2026-12-v1"
MAX_EMAIL = 254
EMAIL = re.compile(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)+")  # plausible, not RFC 5322


class WaitlistBody(BaseModel):
    # Any: the checks are ours, so a wrong type gets the same 422 as a wrong value.
    model_config = ConfigDict(extra="forbid")
    email: Any = None
    consent: Any = None
    referral_note: Any = None  # honeypot: the form hides it, so people leave it empty


def plausible_email(value: Any) -> str | None:
    """The address as we store it (trimmed, lower-cased), or None."""
    if not isinstance(value, str):
        return None
    email = value.strip().lower()
    if len(email) > MAX_EMAIL or not email.isprintable():
        return None
    return email if EMAIL.fullmatch(email) else None


def refused(message: str) -> ApiError:
    return ApiError("bad_request", message=message, status=422)


@router.post("/waitlist", status_code=204)
def join_waitlist(body: WaitlistBody, deps: DepsArg) -> Response:
    if body.consent is not True:
        raise refused("Tick the box to join the list.")
    email = plausible_email(body.email)
    if email is None:
        raise refused("Enter a valid email address.")
    done = Response(status_code=204, headers=NO_STORE)
    if body.referral_note not in (None, ""):
        return done  # a bot: same answer, nothing stored
    try:
        deps.store.join_waitlist(email, CONSENT_TEXT_VERSION)
    except Exception as error:  # noqa: BLE001 - an error's text may quote the item
        aws_code = (
            error.response.get("Error", {}).get("Code")
            if isinstance(error, ClientError)
            else None
        )
        log("waitlist_failed", kind=type(error).__name__, aws_code=aws_code)
        raise ApiError("internal") from None
    return done
