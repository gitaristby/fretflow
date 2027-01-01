"""Identity of an import: its deduplication hash and the lookup by it.

The hash is what `UNIQUE(owner_id, import_hash)` protects: the same file with
the same voice selection resolves to the existing track instead of a second
row. Upload quotas are hub-wide policy and live in `services/limits/`, so
nothing here counts anything.
"""

from __future__ import annotations

import hashlib

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from ...models.imported_track import ImportedTrack


def build_import_hash(file_sha: str, include: list[str], display: str) -> str:
    """`sha256(bytes + sorted include + display)`.

    The upload bytes are represented by their own sha256: hashing 1 MB again
    adds nothing to identity. The selection is sorted so the order in which the
    import page reported the voices does not matter.
    """
    material = "|".join([file_sha, ",".join(sorted(include)), display])
    return hashlib.sha256(material.encode("ascii")).hexdigest()


def find_duplicate(
    db: OrmSession, owner_id: int, import_hash: str
) -> ImportedTrack | None:
    return db.scalar(
        select(ImportedTrack).where(
            ImportedTrack.owner_id == owner_id,
            ImportedTrack.import_hash == import_hash,
        )
    )


__all__ = ["build_import_hash", "find_duplicate"]
