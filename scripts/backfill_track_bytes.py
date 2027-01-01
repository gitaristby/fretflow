#!/usr/bin/env python
"""Fill `tracks.bytes` for rows stored before the column existed.

The migration adds the column with `0`; a database that already held tracks has
their size on disk as the truth. The sweep is idempotent: it only visits rows
with `bytes = 0`, and a row whose file is gone stays at `0` (nothing to account
for). One commit at the end, because a script is neither a service nor a
request.

    python scripts/backfill_track_bytes.py             # write the sizes
    python scripts/backfill_track_bytes.py --dry-run   # report only

Run it once after upgrading an old database; a fresh one has nothing to do.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fill tracks.bytes from the stored MIDI files."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="report what would change, commit nothing",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    # Relative settings (`data/`) are rooted at the repository, like `run.py`.
    os.chdir(ROOT)
    sys.path.insert(0, str(BACKEND))
    try:
        from sqlalchemy import select
        from sqlalchemy.exc import SQLAlchemyError

        from app.core.db import SessionLocal
        from app.models.track import Track
        from app.services import storage
    except ImportError as exc:
        print(f"[backfill] cannot import the hub: {exc}", file=sys.stderr)
        print("[backfill] run the script with the project virtualenv", file=sys.stderr)
        return 2

    updated = 0
    missing = 0
    try:
        with SessionLocal() as db:
            for row in db.scalars(select(Track).where(Track.bytes == 0)):
                try:
                    size = storage.midi_path(row.id).stat().st_size
                except OSError:
                    missing += 1
                    continue
                updated += 1
                if not args.dry_run:
                    row.bytes = size
            if not args.dry_run:
                db.commit()
    except SQLAlchemyError as exc:
        print(f"[backfill] cannot read tracks: {exc}", file=sys.stderr)
        print(
            "[backfill] upgrade the schema first: "
            "alembic -c backend/alembic.ini upgrade head",
            file=sys.stderr,
        )
        return 1

    verb = "would update" if args.dry_run else "updated"
    print(f"[backfill] rows with bytes = 0: {updated + missing}")
    print(f"[backfill] {verb}: {updated}, no file: {missing}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
