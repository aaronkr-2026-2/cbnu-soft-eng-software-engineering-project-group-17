"""Anonymous visitor sandbox: who owns the data in a request.

There are no accounts yet (see ADR 004). Instead, the first response to a new browser sets a
random id in a cookie, and every document that browser creates is stored with that id as
`owner_id`. A visitor therefore only sees and deletes their own nights.

This is isolation, not authentication: whoever has the cookie has the data, and clearing the
cookie starts a new, empty sandbox. It is enough for a public demo; real accounts are on the
roadmap.
"""
import uuid

from fastapi import Request

from . import config

COOKIE = "sc_owner"
COOKIE_MAX_AGE = 30 * 24 * 3600  # longer than config.DATA_TTL_DAYS: the cookie lasts at least as long as the data it points to


def _valid(owner: str | None) -> bool:
    """Only accept ids this server could have issued: anything else is replaced, never stored."""
    try:
        return owner is not None and str(uuid.UUID(owner)) == owner
    except ValueError:
        return False


async def owner_cookie_middleware(request: Request, call_next):
    owner = request.cookies.get(COOKIE)
    is_new = not _valid(owner)
    if is_new:
        owner = str(uuid.uuid4())
    request.state.owner = owner
    response = await call_next(request)
    if is_new:
        response.set_cookie(COOKIE, owner, max_age=COOKIE_MAX_AGE, httponly=True, secure=config.COOKIE_SECURE, samesite="lax")
    return response


def get_owner(request: Request) -> str:
    """FastAPI dependency: the visitor id set by the middleware."""
    return request.state.owner
