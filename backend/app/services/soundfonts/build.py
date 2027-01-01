"""Trim a full SoundFont bank down to the presets the generator writes.

The generator writes acoustic guitar steel and acoustic grand piano plus two to
four accompaniment tracks drawn from its instrument pool
(`services.generator.core.instruments.POOL`). A full GM bank carries the whole
preset set plus a dozen drum kits, so a generated track would download megabytes
of samples it never plays.

This module rewrites the SF2 chunk tree keeping only those presets, their
instruments and the samples those instruments reference. Samples are cut from
the *same* source and keep their names, rates, loop points and generator
records, so the timbre is bit-identical to the full bank: only the unused data
disappears.

Nothing here runs per request: `services.soundfonts.ensure_gen` builds the
derived bank once per source file at startup and the route streams the result.
"""

from __future__ import annotations

import hashlib
import os
import struct
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ..generator.core.instruments import POOL

# Record sizes of the pdta sub-chunks (SF2.01 spec, section 8.1).
PHDR = 38
PBAG = 4
PMOD = 10
PGEN = 4
INST = 22
IBAG = 4
IMOD = 10
IGEN = 4
SHDR = 46

# Generator opcodes that point at other records instead of at values.
GEN_INSTRUMENT = 41
GEN_SAMPLE_ID = 53

PDTA_TAGS = (
    b"phdr",
    b"pbag",
    b"pmod",
    b"pgen",
    b"inst",
    b"ibag",
    b"imod",
    b"igen",
    b"shdr",
)

# Every melodic preset the generator can write, as (bank, program), read from
# the pool registry so a new pool instrument is never forgotten here. The
# generator has no drum track, so no percussion bank is kept.
GENERATOR_PRESETS: tuple[tuple[int, int], ...] = tuple(
    (0, inst.program) for inst in POOL
)

# The spec asks for at least 46 zero sample points at the start of `smpl` so
# playback engines can interpolate around the first sample.
LEAD_POINTS = 46


class BankError(ValueError):
    """The input is not a readable SF2 file, or lacks a requested preset."""


def chunk(tag: bytes, payload: bytes) -> bytes:
    """A RIFF chunk; every payload is padded to an even length."""
    pad = b"\0" if len(payload) % 2 else b""
    return tag + struct.pack("<I", len(payload)) + payload + pad


def list_chunk(kind: bytes, payload: bytes) -> bytes:
    return chunk(b"LIST", kind + payload)


@dataclass
class Bank:
    """Parsed SF2, still in its bytes form: this module never interprets audio."""

    # INFO sub-chunks as (tag, payload); padding is added back on write.
    info: list[tuple[bytes, bytes]] = field(default_factory=list)
    smpl: bytes = b""
    pdta: dict[bytes, bytes] = field(default_factory=dict)


def _sub_chunks(data: bytes, start: int, end: int):
    """Yield (tag, payload_start, payload_size) of RIFF chunks in [start, end)."""
    position = start
    while position + 8 <= end:
        tag = data[position : position + 4]
        size = struct.unpack_from("<I", data, position + 4)[0]
        yield tag, position + 8, size
        position += 8 + size + (size & 1)


def read_bank(data: bytes) -> Bank:
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"sfbk":
        raise BankError("not a RIFF/sfbk SoundFont")
    bank = Bank()
    for tag, start, size in _sub_chunks(data, 12, len(data)):
        if tag != b"LIST":
            continue
        kind = data[start : start + 4]
        for sub_tag, sub_start, sub_size in _sub_chunks(data, start + 4, start + size):
            payload = data[sub_start : sub_start + sub_size]
            if kind == b"INFO":
                bank.info.append((sub_tag, payload))
            elif kind == b"sdta" and sub_tag == b"smpl":
                bank.smpl = payload
            elif kind == b"pdta":
                bank.pdta[sub_tag] = payload
    missing = [tag.decode() for tag in PDTA_TAGS if tag not in bank.pdta]
    if missing:
        raise BankError(f"missing pdta chunk(s): {', '.join(missing)}")
    return bank


def records(payload: bytes, size: int) -> list[bytes]:
    if len(payload) % size:
        raise BankError(
            f"pdta chunk of {len(payload)} bytes is not a multiple of {size}"
        )
    return [payload[i : i + size] for i in range(0, len(payload), size)]


def _preset_bag(rows: list[bytes], index: int) -> int:
    """A phdr record is name, preset, bank, bag index (offset 24)."""
    return struct.unpack_from("<H", rows[index], 24)[0]


def _instrument_bag(rows: list[bytes], index: int) -> int:
    """An inst record is just name plus bag index (offset 20)."""
    return struct.unpack_from("<H", rows[index], 20)[0]


def _gen_range(bags, gens, bag: int):
    return gens[bags[bag][0] : bags[bag + 1][0]]


def preset_key(header: bytes) -> tuple[int, int]:
    """(bank, program) of a phdr record."""
    program, bank = struct.unpack_from("<HH", header, 20)
    return bank, program


def build_gen(source: Bank, presets=GENERATOR_PRESETS) -> tuple[bytes, dict]:
    """Return (sf2 bytes, stats) with only the requested presets and samples."""
    phdr = records(source.pdta[b"phdr"], PHDR)
    pbag = [struct.unpack("<HH", row) for row in records(source.pdta[b"pbag"], PBAG)]
    pgen = [struct.unpack("<HH", row) for row in records(source.pdta[b"pgen"], PGEN)]
    inst = records(source.pdta[b"inst"], INST)
    ibag = [struct.unpack("<HH", row) for row in records(source.pdta[b"ibag"], IBAG)]
    igen = [struct.unpack("<HH", row) for row in records(source.pdta[b"igen"], IGEN)]
    shdr = records(source.pdta[b"shdr"], SHDR)

    wanted = {(bank, program) for bank, program in presets}
    chosen: list[int] = []
    available: set[tuple[int, int]] = set()
    for index in range(len(phdr) - 1):  # the last phdr record is `EOP`
        key = preset_key(phdr[index])
        available.add(key)
        if key in wanted:
            chosen.append(index)
    missing = wanted - available
    if missing:
        listed = ", ".join(
            f"bank {bank} program {program}" for bank, program in sorted(missing)
        )
        raise BankError(f"source bank has no preset {listed}")

    # Pass 1: which instruments do the kept preset zones reference?
    used_instruments: list[int] = []
    for index in chosen:
        for bag in range(_preset_bag(phdr, index), _preset_bag(phdr, index + 1)):
            for opcode, amount in _gen_range(pbag, pgen, bag):
                if opcode == GEN_INSTRUMENT and amount not in used_instruments:
                    used_instruments.append(amount)
    used_instruments.sort()
    instrument_index = {old: new for new, old in enumerate(used_instruments)}

    # Pass 2: which samples do the kept instrument zones reference?
    used_samples: list[int] = []
    for old in used_instruments:
        zones = range(_instrument_bag(inst, old), _instrument_bag(inst, old + 1))
        for bag in zones:
            for opcode, amount in _gen_range(ibag, igen, bag):
                if opcode == GEN_SAMPLE_ID and amount not in used_samples:
                    used_samples.append(amount)

    # Keep the sample data contiguous and ascending: players assume `smpl` is
    # laid out in the same order as `shdr` ranges.
    starts = {
        sample: struct.unpack_from("<I", shdr[sample], 20)[0] for sample in used_samples
    }
    order = sorted(used_samples, key=lambda sample: starts[sample])
    sample_index = {old: new for new, old in enumerate(order)}

    # ---- smpl + shdr: copy the byte ranges verbatim, shift the addresses
    smpl = bytearray(b"\0\0" * LEAD_POINTS)
    position = LEAD_POINTS
    total_points = len(source.smpl) // 2
    new_shdr: list[bytes] = []
    for sample in order:
        template = shdr[sample]
        start, end, loop_start, loop_end, rate = struct.unpack_from(
            "<IIIII", template, 20
        )
        # Some banks let a loop run past the declared sample end, into the data
        # of the next sample (the steel guitar here does). Copy the loop tail
        # too, otherwise the loop would read whatever now happens to sit there
        # and the timbre would change. One extra point as well: implementations
        # disagree on whether `end` is inclusive, and the surplus word is
        # harmless either way.
        tail = min(max(end, loop_end), total_points - 1)
        payload = source.smpl[start * 2 : (tail + 1) * 2]
        smpl += payload
        new_start = position
        new_end = new_start + (end - start)

        def shift(point: int) -> int:
            inside = start <= point <= tail
            return new_start + (point - start) if inside else point

        link = struct.unpack_from("<H", template, 42)[0]
        new_shdr.append(
            template[:20]
            + struct.pack(
                "<IIIII",
                new_start,
                new_end,
                shift(loop_start),
                shift(loop_end),
                rate,
            )
            # pitchCorrection (i8) stays; sampleLink is remapped to the new index.
            + template[40:42]
            + struct.pack("<H", sample_index.get(link, 0))
            + template[44:46]
        )
        position += len(payload) // 2

    # ---- pdta: rebuild every list and drop the unused records
    new_phdr: list[bytes] = []
    new_pbag: list[tuple[int, int]] = []
    new_pgen: list[tuple[int, int]] = []
    for index in chosen:
        preset_bag = len(new_pbag)
        for bag in range(_preset_bag(phdr, index), _preset_bag(phdr, index + 1)):
            zone_gen = len(new_pgen)
            for opcode, amount in _gen_range(pbag, pgen, bag):
                mapped = (
                    instrument_index[amount] if opcode == GEN_INSTRUMENT else amount
                )
                new_pgen.append((opcode, mapped))
            new_pbag.append((zone_gen, 0))
        new_phdr.append(
            phdr[index][:24] + struct.pack("<H", preset_bag) + phdr[index][26:]
        )

    new_inst: list[bytes] = []
    new_ibag: list[tuple[int, int]] = []
    new_igen: list[tuple[int, int]] = []
    for old in used_instruments:
        instrument_bag = len(new_ibag)
        zones = range(_instrument_bag(inst, old), _instrument_bag(inst, old + 1))
        for bag in zones:
            zone_gen = len(new_igen)
            for opcode, amount in _gen_range(ibag, igen, bag):
                mapped = sample_index[amount] if opcode == GEN_SAMPLE_ID else amount
                new_igen.append((opcode, mapped))
            new_ibag.append((zone_gen, 0))
        new_inst.append(inst[old][:20] + struct.pack("<H", instrument_bag))

    # Terminators of every list (EOP, EOI, EOS and the empty final zones).
    new_pgen.append((0, 0))
    new_pbag.append((len(new_pgen) - 1, 0))
    new_phdr.append(
        b"EOP".ljust(20, b"\0")
        + struct.pack("<HHH", 255, 255, len(new_pbag) - 1)
        + b"\0" * 12
    )
    new_igen.append((0, 0))
    new_ibag.append((len(new_igen) - 1, 0))
    new_inst.append(b"EOI".ljust(20, b"\0") + struct.pack("<H", len(new_ibag) - 1))
    new_shdr.append(b"EOS".ljust(20, b"\0") + b"\0" * (SHDR - 20))

    def pack_pairs(pairs) -> bytes:
        return b"".join(struct.pack("<HH", first, second) for first, second in pairs)

    pdta_body = b"".join(
        [
            chunk(b"phdr", b"".join(new_phdr)),
            chunk(b"pbag", pack_pairs(new_pbag)),
            # Modulators are global in SF2 and reference no zone index.
            chunk(b"pmod", source.pdta[b"pmod"]),
            chunk(b"pgen", pack_pairs(new_pgen)),
            chunk(b"inst", b"".join(new_inst)),
            chunk(b"ibag", pack_pairs(new_ibag)),
            chunk(b"imod", source.pdta[b"imod"]),
            chunk(b"igen", pack_pairs(new_igen)),
            chunk(b"shdr", b"".join(new_shdr)),
        ]
    )

    body = (
        b"sfbk"
        + list_chunk(b"INFO", _info_with_name(source.info, b"FretFlow gen"))
        + list_chunk(b"sdta", chunk(b"smpl", bytes(smpl)))
        + list_chunk(b"pdta", pdta_body)
    )
    data = b"RIFF" + struct.pack("<I", len(body)) + body

    stats = {
        "presets": [preset_key(phdr[index]) for index in chosen],
        "samples": len(order),
        "smpl_bytes": len(smpl),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    return data, stats


def _info_with_name(info: list[tuple[bytes, bytes]], name: bytes) -> bytes:
    """Rewrite `INAM` so the served bank is identifiable in a player's log.

    The padding NUL is counted in the declared size instead of being added after
    it: RIFF calls for a pad byte, but parsers that ignore it (sf2utils among
    them) then read the next tag one byte early and call the file corrupted.
    """
    payload = name + b"\0"
    if len(payload) % 2:
        payload += b"\0"

    out: list[bytes] = []
    replaced = False
    for tag, value in info:
        if tag == b"INAM":
            out.append(chunk(tag, payload))
            replaced = True
        else:
            out.append(chunk(tag, value))
    if not replaced:
        out.insert(0, chunk(b"INAM", payload))
    return b"".join(out)


def inspect_bank(data: bytes) -> dict:
    """Parse a bank back and check the invariants the builder promises."""
    bank = read_bank(data)
    phdr = records(bank.pdta[b"phdr"], PHDR)
    inst = records(bank.pdta[b"inst"], INST)
    ibag = [struct.unpack("<HH", row) for row in records(bank.pdta[b"ibag"], IBAG)]
    igen = [struct.unpack("<HH", row) for row in records(bank.pdta[b"igen"], IGEN)]
    shdr = records(bank.pdta[b"shdr"], SHDR)
    samples = len(shdr) - 1  # last record is `EOS`
    points = len(bank.smpl) // 2

    presets = [preset_key(record) for record in phdr[:-1]]
    used: set[int] = set()
    for old in range(len(inst) - 1):
        for bag in range(_instrument_bag(inst, old), _instrument_bag(inst, old + 1)):
            for opcode, amount in _gen_range(ibag, igen, bag):
                if opcode == GEN_SAMPLE_ID:
                    used.add(amount)
    if any(sample >= samples for sample in used):
        raise BankError("instrument zone points past the last sample")
    for sample in used:
        start, end, loop_start, loop_end = struct.unpack_from("<IIII", shdr[sample], 20)
        # `loop_end` may pass `end` (a loop tail that belongs to the next
        # sample), but every address must still be inside the sample data.
        inside = 0 <= start <= end < points and start <= loop_start <= loop_end < points
        if not inside:
            raise BankError(f"sample {sample} has out-of-range addresses")

    return {
        "presets": presets,
        "samples": samples,
        "used_samples": len(used),
        "smpl_bytes": len(bank.smpl),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def build_gen_bank(source: Path) -> tuple[bytes, dict]:
    """Read `<source>` and return (derived bank bytes, verified stats)."""
    data, stats = build_gen(read_bank(source.read_bytes()))
    stats.update(inspect_bank(data))
    return data, stats


def write_atomic(target: Path, data: bytes) -> None:
    """A half-written bank must never replace a good one."""
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=target.parent, prefix=".gen-", suffix=".sf2")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, target)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


__all__ = [
    "Bank",
    "BankError",
    "GENERATOR_PRESETS",
    "PHDR",
    "SHDR",
    "build_gen",
    "build_gen_bank",
    "inspect_bank",
    "read_bank",
    "records",
    "write_atomic",
]
