"""One protocol for "write the file, insert the row, undo the loser".

Three paths publish a track (generation, take, import confirmation). The tests
below pin the two failure modes the shared helper exists for: a row that loses
a race must not leave a second file behind, and a file write that fails must not
leave a row behind.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.models.generated_track import GeneratedTrack
from app.models.imported_track import ImportedTrack
from app.models.user import User
from app.services import publishing, storage


def _generated(owner_id: int, config_hash: str) -> GeneratedTrack:
    return GeneratedTrack(
        id=str(uuid.uuid4()),
        owner_id=owner_id,
        title="Am - aa - 96 BPM",
        notes_count=8,
        secs=12.0,
        seed=1,
        bpm=96,
        key="A",
        mode="minor",
        form="aa",
        bars=8,
        strings=4,
        borrowed="off",
        n16=None,
        total_bars=8,
        lo="A3",
        hi="E5",
        config_hash=config_hash,
    )


def _imported(owner_id: int, import_hash: str) -> ImportedTrack:
    return ImportedTrack(
        id=str(uuid.uuid4()),
        owner_id=owner_id,
        title="song",
        notes_count=8,
        secs=12.0,
        original_name="song.mid",
        sha256="a" * 64,
        selection_json='{"include": ["0:0"], "display": "0:0"}',
        display_index=0,
        source_voices=1,
        bpm=120.0,
        time_signature="4/4",
        import_hash=import_hash,
    )


def _owner(db) -> User:
    user = db.scalar(select(User).order_by(User.id))
    assert user is not None, "the test needs a registered user"
    return user


def _find_generated(db, owner_id: int, config_hash: str):
    return db.scalar(
        select(GeneratedTrack).where(
            GeneratedTrack.owner_id == owner_id,
            GeneratedTrack.config_hash == config_hash,
        )
    )


def _find_imported(db, owner_id: int, import_hash: str):
    return db.scalar(
        select(ImportedTrack).where(
            ImportedTrack.owner_id == owner_id,
            ImportedTrack.import_hash == import_hash,
        )
    )


@pytest.mark.parametrize(
    "make_row,find,key_field",
    [
        (_generated, _find_generated, "config_hash"),
        (_imported, _find_imported, "import_hash"),
    ],
)
def test_a_lost_duplicate_race_leaves_no_second_file(
    authed_client, db, make_row, find, key_field
) -> None:
    """The row that lost the unique insert is undone together with its file."""
    user = _owner(db)
    winner = make_row(user.id, "same-key")
    created, found = publishing.publish(
        db,
        winner,
        write_file=lambda: storage.write_bytes(storage.midi_path(winner.id), b"winner"),
        find=lambda: find(db, user.id, "same-key"),
    )
    assert created is True
    assert found is None
    db.commit()

    loser = make_row(user.id, "same-key")
    created, found = publishing.publish(
        db,
        loser,
        write_file=lambda: storage.write_bytes(storage.midi_path(loser.id), b"loser"),
        find=lambda: find(db, user.id, getattr(loser, key_field)),
    )
    assert created is False
    assert found is not None
    assert found.id == winner.id

    db.rollback()
    assert storage.midi_path(winner.id).is_file()
    assert not storage.midi_path(loser.id).exists(), "the losing file is orphaned"
    assert db.scalar(select(func.count()).select_from(winner.__class__)) == 1


def test_a_failed_file_write_leaves_no_row(authed_client, db) -> None:
    """A write that raises propagates and the row is never handed to the session."""
    user = _owner(db)
    row = _generated(user.id, "never-written")

    def explode() -> None:
        raise OSError("disk is full")

    with pytest.raises(OSError):
        publishing.publish(
            db,
            row,
            write_file=explode,
            find=lambda: _find_generated(db, user.id, "never-written"),
        )

    db.rollback()
    assert db.scalar(select(func.count()).select_from(GeneratedTrack)) == 0
    assert not storage.midi_path(row.id).exists()
