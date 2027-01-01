"""Filesystem layout for stored MIDI files.

Every track owns exactly one file, named after its id: `data/midi/{id}.mid`.
The id is a UUID the hub generates, so the name is never derived from user
input and two rows can never share a file. A copy of a track ("Забрать") copies
the bytes into its own file; deleting a row deletes the file.

The directory is flat and may hold files of rows that a transaction already
removed; a failed `unlink` is logged instead of turning a finished delete into
a `500`.

The row/file coupling is registered here, not in `models/track.py`: the model
layer must not import a service. Importing this module attaches the listener,
so `main` (and any test that deletes rows) has to import it.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.orm import Mapper

from ..core.config import get_settings
from ..models.track import Track

logger = logging.getLogger(__name__)


def midi_dir() -> Path:
    """Flat directory holding `{id}.mid` files, created on demand."""
    directory = get_settings().midi_dir
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def midi_path(track_id: str) -> Path:
    """Absolute path of a stored MIDI file."""
    return midi_dir() / f"{track_id}.mid"


def _atomic_copy(source: str | Path, target: Path) -> None:
    handle, tmp_name = tempfile.mkstemp(dir=target.parent, suffix=".part")
    os.close(handle)
    tmp_path = Path(tmp_name)
    try:
        shutil.copyfile(source, tmp_path)
        os.replace(tmp_path, target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def write_bytes(target: Path, payload: bytes) -> None:
    """Write `payload` through a temporary file so a reader sees a whole file."""
    handle, tmp_name = tempfile.mkstemp(dir=target.parent, suffix=".part")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(payload)
        os.replace(tmp_path, target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def store(source: str | Path, track_id: str) -> None:
    """Write the file of `track_id`, replacing whatever was there."""
    _atomic_copy(source, midi_path(track_id))


def copy(source_id: str, target_id: str) -> bool:
    """Give the copy of a track its own file; false when the source is lost."""
    source = midi_path(source_id)
    if not source.is_file():
        logger.warning("midi file of track %s is missing; copy has no file", source_id)
        return False
    _atomic_copy(source, midi_path(target_id))
    return True


def remove(track_id: str) -> None:
    """Delete the file of a removed row; a failure is logged, never raised."""
    try:
        midi_path(track_id).unlink(missing_ok=True)
    except OSError:
        logger.warning("cannot remove midi file of track %s", track_id, exc_info=True)
    # Imported lazily: layout_cache is a sibling service that needs no storage.
    from . import layout_cache

    layout_cache.remove(track_id)


@event.listens_for(Track, "after_delete", propagate=True)
def _remove_midi_file(_mapper: Mapper, _connection: object, target: Track) -> None:
    """Drop the file with the row, including a cascade from `users`.

    The listener fires for both kinds through the joined inheritance and also
    when a deleted user cascades into its tracks. The file is not part of the
    transaction, so `remove` only logs a missing file or a failed `unlink`: the
    row is being deleted either way, and a `500` would leave the caller unsure
    whether the track still exists.
    """
    remove(target.id)
