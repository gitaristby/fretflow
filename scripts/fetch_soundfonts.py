#!/usr/bin/env python
"""Provision the pinned SoundFont banks into `data/soundfonts/banks/`.

Neither bank is part of the repository: this script copies or downloads them and
refuses anything whose size or SHA-256 does not match the values recorded in
`docs/soundfonts.md`. The library is a plain folder, so any other full bank can
be dropped into it by hand; the hub sounds with the one named by
`FRETFLOW_SOUNDFONT_BANK`.

    python scripts/fetch_soundfonts.py                        # both pinned banks
    python scripts/fetch_soundfonts.py --only chaos           # 12 MB, CC0 GM
    python scripts/fetch_soundfonts.py --only magic           # 71 MB, richer GM
    python scripts/fetch_soundfonts.py --only chaos --from <path|url>
    python scripts/fetch_soundfonts.py --only chaos --force   # re-provision anyway

Both banks come from their pinned upstream URLs; `--from` accepts a local copy
when the download is not reachable. `magic` has no other source, and its terms
differ from the CC0 of `chaos` (see `docs/soundfonts.md`).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import struct
import sys
import tempfile
import urllib.request
from pathlib import Path

import soundfont_paths

# Chaos Bank v1.9, General MIDI, CC0 (see docs/soundfonts.md).
CHAOS_BYTES = 12_038_662
CHAOS_SHA256 = "0a107e182fee704ad9b91cbbad2febf97f55cf778ff656ed49415c6a5addd01e"

# MagicSFver2.sf2 from the archive.org item `free-soundfonts-sf2-2019-04`.
MAGIC_BYTES = 71_183_704
MAGIC_SHA256 = "ded4cc54347b5e6c8b157988ec1116676ddae944b84b527088c92a2fd8262c3f"

# Pinned banks: key -> (file name, size, sha256).
_SPECS: dict[str, tuple[str, int, str]] = {
    "chaos": ("ChaosBank.sf2", CHAOS_BYTES, CHAOS_SHA256),
    "magic": ("MagicSFver2.sf2", MAGIC_BYTES, MAGIC_SHA256),
}

CHAOS_URL = (
    "https://raw.githubusercontent.com/bratpeki/soundfonts/main/SF2/GM/ChaosBank.sf2"
)
ARCHIVE_ITEM = "free-soundfonts-sf2-2019-04"
MAGIC_URL = f"https://archive.org/download/{ARCHIVE_ITEM}/MagicSFver2.sf2"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def matches(name: str, data: bytes) -> bool:
    _, size, digest = _SPECS[name]
    return len(data) == size and sha256(data) == digest


def read_source(source: str) -> bytes:
    if source.startswith(("http://", "https://")):
        print(f"[soundfont] downloading {source}")
        with urllib.request.urlopen(source) as response:  # noqa: S310 - explicit URL
            return response.read()
    path = Path(source).expanduser()
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    print(f"[soundfont] reading {path}")
    return path.read_bytes()


def default_sources(name: str) -> list[str]:
    return [MAGIC_URL] if name == "magic" else [CHAOS_URL]


def write_atomic(target: Path, data: bytes, name: str) -> None:
    """A half-written bank must never replace a good one."""
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(
        dir=target.parent, prefix=f".{name}-", suffix=".sf2"
    )
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, target)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def is_soundfont(data: bytes) -> bool:
    return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"sfbk"


def provision(name: str, target: Path, sources: list[str], force: bool) -> int:
    _, expected_bytes, expected_sha = _SPECS[name]
    if target.is_file() and not force:
        existing = target.read_bytes()
        if matches(name, existing):
            print(f"[soundfont] {name} bank already provisioned: {target}")
            return 0
        print(f"[soundfont] {target} does not match the pinned bank, replacing it")

    failures = []
    for source in sources:
        try:
            data = read_source(source)
        except Exception as error:  # noqa: BLE001 - try the next source
            failures.append(f"{source}: {error}")
            continue
        if not is_soundfont(data):
            failures.append(f"{source}: not a RIFF/sfbk SoundFont")
            continue
        if not matches(name, data):
            failures.append(
                f"{source}: size {len(data):,} bytes, sha256 {sha256(data)} "
                f"(expected {expected_bytes:,} / {expected_sha})"
            )
            continue
        write_atomic(target, data, name)
        print(f"[soundfont] wrote {target} ({len(data):,} bytes, {expected_sha[:8]})")
        return 0

    print(f"[soundfont] could not provision the {name} bank:", file=sys.stderr)
    for failure in failures:
        print(f"  - {failure}", file=sys.stderr)
    return 1


def describe(path: Path) -> None:
    """Cheap sanity print: a bank the parser cannot read is not worth serving."""
    data = path.read_bytes()
    if not is_soundfont(data):
        print("[soundfont] warning: file is not a SoundFont", file=sys.stderr)
        return
    header = struct.unpack_from("<I", data, 4)[0]
    print(f"[soundfont] RIFF size {header:,}, file size {len(data):,}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--only",
        choices=sorted(_SPECS),
        help="provision one bank instead of both (magic is ~71 MB)",
    )
    parser.add_argument(
        "--from", dest="source", help="path or URL of the bank, with --only"
    )
    parser.add_argument("--out", help="target file instead of the default one")
    parser.add_argument(
        "--force", action="store_true", help="re-provision even if the file is valid"
    )
    args = parser.parse_args(argv)

    if args.source and not args.only:
        parser.error("--from needs --only chaos|magic: the banks differ")
    if args.out and not args.only:
        parser.error("--out needs --only chaos|magic")

    names = [args.only] if args.only else list(_SPECS)
    code = 0
    for name in names:
        filename = _SPECS[name][0]
        target = soundfont_paths.bank_path(filename, args.out if args.only else None)
        sources = [args.source] if args.source else default_sources(name)
        result = provision(name, target, sources, args.force)
        if result != 0:
            code = result
            break
        describe(target)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
