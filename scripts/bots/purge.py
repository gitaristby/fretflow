"""Remove the swarm from a hub database: `python -m scripts.bots.purge`.

Bots carry no marker column; `bot_<first>_<last>_<nn>` is the only label, so
cleanup is a prefix query. The script deletes through the ORM instead of raw
SQL for one reason: deleting a `User` cascades into its tracks and the
`Track.after_delete` listener unlinks `data/midi/{id}.mid`. A plain
`DELETE FROM users` would leave thousands of orphaned files behind. Likes and
sessions follow both the users and the tracks through `ON DELETE CASCADE`, so
the file already has no rows of its own to clean.

Destructive by definition: the run prints what it found and asks for
confirmation; `--dry-run` stops after the report and `--yes` skips the prompt.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .config import BACKEND, BOT_PREFIX, ROOT


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Delete every bot account with its tracks, files and likes.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="report what would be deleted and exit",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="do not ask for confirmation",
    )
    return parser.parse_args(argv)


@dataclass
class Report:
    """Everything a run deletes, counted before the first row goes away."""

    users: int = 0
    tracks: int = 0
    likes: int = 0
    files: int = 0
    track_ids: tuple[str, ...] = ()

    def lines(self) -> list[str]:
        return [
            f"accounts: {self.users}",
            f"tracks:   {self.tracks}",
            f"likes:    {self.likes} (by bots, plus any on bot tracks)",
            f"midi:     {self.files}",
        ]


def _count(db, users) -> Report:  # noqa: ANN001 - session type needs the app
    from app.models import Like, Track  # noqa: PLC0415 - backend is on sys.path only here

    ids = [user.id for user in users]
    if not ids:
        return Report()

    track_ids = [
        row[0] for row in db.query(Track.id).filter(Track.owner_id.in_(ids)).all()
    ]
    report = Report(
        users=len(ids),
        tracks=len(track_ids),
        likes=db.query(Like).filter(Like.user_id.in_(ids)).count(),
        track_ids=tuple(track_ids),
    )
    if track_ids:
        report.likes += (
            db.query(Like)
            .filter(Like.track_id.in_(track_ids), Like.user_id.notin_(ids))
            .count()
        )

    from app.services import storage  # noqa: PLC0415 - reads settings

    directory = storage.midi_dir()
    report.files = sum(
        1 for track_id in track_ids if (directory / f"{track_id}.mid").exists()
    )
    return report


def _verify(db, directory: Path, track_ids: Sequence[str]) -> list[str]:  # noqa: ANN001
    """Invariant of a finished run: no bots, no tracks, no files of theirs."""
    from app.models import Track, User  # noqa: PLC0415 - backend is on sys.path only here

    problems: list[str] = []
    users = _bot_query(db, User).all()
    if users:
        problems.append(f"{len(users)} bot accounts left")
    left = db.query(Track).filter(Track.id.in_(track_ids)).count() if track_ids else 0
    if left:
        problems.append(f"{left} bot tracks left in the library")
    files = sum(1 for track_id in track_ids if (directory / f"{track_id}.mid").exists())
    if files:
        problems.append(f"{files} MIDI files left without rows")
    return problems


def _bot_query(db, model):  # noqa: ANN001, ANN202 - generic helper
    """Accounts whose name starts with `bot_`; `_` is escaped as a literal."""
    pattern = BOT_PREFIX.replace("_", r"\_") + "%"
    return db.query(model).filter(model.username_lower.like(pattern, escape="\\"))


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    # Settings use repository-relative paths (`data/`), like `run.py`.
    os.chdir(ROOT)
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    try:
        from app.core.db import SessionLocal  # noqa: PLC0415 - backend path
        from app.models import User  # noqa: PLC0415 - registers every mapper
        from app.services import storage  # noqa: PLC0415 - reads settings
    except ImportError as exc:
        print(f"[purge] cannot import the hub: {exc}", file=sys.stderr)
        print("[purge] run the script with the project virtualenv", file=sys.stderr)
        return 2

    directory = storage.midi_dir()
    db = SessionLocal()
    try:
        users = _bot_query(db, User).order_by(User.id).all()
        report = _count(db, users)
        for line in report.lines():
            print(f"[purge] {line}")
        if not report.users:
            print("[purge] nothing to delete")
            return 0
        if args.dry_run:
            print("[purge] dry run: no rows deleted")
            return 0
        if not args.yes:
            answer = input(f"[purge] delete {report.users} accounts? [y/N] ")
            if answer.strip().lower() not in {"y", "yes"}:
                print("[purge] cancelled")
                return 0

        deleted = 0
        for user in users:
            try:
                db.delete(user)
                db.commit()
            except Exception as exc:  # noqa: BLE001 - one bad account must not stop the rest
                db.rollback()
                print(f"[purge] {user.username}: failed: {exc}", file=sys.stderr)
                continue
            deleted += 1
            print(f"[purge] {user.username}: deleted")
        print(f"[purge] accounts deleted: {deleted}/{report.users}")

        problems = _verify(db, directory, report.track_ids)
        for problem in problems:
            print(f"[purge] leftover: {problem}", file=sys.stderr)
        return 0 if not problems else 1
    except Exception as exc:  # noqa: BLE001 - one message beats a traceback
        db.rollback()
        print(f"[purge] failed: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
