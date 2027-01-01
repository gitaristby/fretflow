"""Visibility values shared by both track kinds.

`tracks` keeps one column for both kinds, so the values are declared once: the
catalog, the feed, the library listing and the API filter on them, and none of
them may disagree with the models about the spelling.

`public` — the track is in a library: it shows up in the owner's library, the
catalog, the profile and the feed. `draft` — a freshly generated melody that is
only a preview for its owner: it can be played, practised, renamed and
downloaded, but it is not in anybody's library until `POST
/api/tracks/{id}/save` flips it to `public`, and it is not social (no likes, no
"take"). Only the newest draft of a user is kept, and drafts older than
`services.tracks.previews.DRAFT_TTL` are swept with their files.
"""

from __future__ import annotations

VISIBILITY_PUBLIC = "public"
VISIBILITY_DRAFT = "draft"

__all__ = ["VISIBILITY_DRAFT", "VISIBILITY_PUBLIC"]
