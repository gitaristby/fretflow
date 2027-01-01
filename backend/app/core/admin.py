"""The random address of the admin panel.

The panel is not at `/admin/...`: its address is one opaque segment in the site
root, generated once per process start (`secrets.token_urlsafe`). Nothing about
it is stable, so there is no path for a bot to probe, and the previous link
stops existing with the process.

The token is a capability, not a stored secret: `/api/auth/me` hands it to an
admin only, and the SPA compares its route segment with it before rendering the
page. Unknown paths and wrong tokens answer exactly like any other unknown path
(the ordinary not-found page), so the address does not announce itself.

There is no server route here yet: while the panel shows nothing, it is a client
route and there is nothing to protect server-side. The `403` gate for
admin-only calls arrives with the first call, and those endpoints will not spell
`admin` in their path either.
"""

from __future__ import annotations

import secrets

# `token_urlsafe(16)` yields 22 URL-safe characters, so the path needs no
# escaping and reads as one random root segment.
_TOKEN: str = secrets.token_urlsafe(16)
PREFIX = "/"


def token() -> str:
    """The capability of this process; a new one on every start."""
    return _TOKEN


def path() -> str:
    """The address of the panel, e.g. `/kJ7r2...xQ`."""
    return f"{PREFIX}{_TOKEN}"


def matches(candidate: str | None) -> bool:
    """Constant-time comparison, so a wrong guess learns nothing about the token."""
    if not candidate:
        return False
    return secrets.compare_digest(candidate, _TOKEN)


__all__ = ["PREFIX", "matches", "path", "token"]
