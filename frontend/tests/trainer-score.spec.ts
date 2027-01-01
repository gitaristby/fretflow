// Song model of the practice screen (`frontend/src/trainer/model/score.ts`).
//
// The demo file is parsed, the conductor is dropped, the tracks are split by
// `(program, channel)`, the tempo override re-times seconds only and the
// overrides never break the chosen part.

import { Midi } from "@tonejs/midi";
import { describe, expect, it } from "vitest";

import {
  chordAt,
  findMelodyTrack,
  makeTitle,
  prepareSong,
  validBpmOverride,
  validTrackOverride,
} from "@/trainer/model/score";

import {
  TITLE_LABELS,
  demoSong,
  markerBytes,
  melodyTracksBytes,
  spots,
} from "./trainer-fixtures";

const MELODY = 0;

describe("prepareSong", () => {
  it("parses the demo file into three playable tracks", () => {
    const song = demoSong();

    expect(song.bpm).toBe(75);
    expect(song.timeSignature).toEqual([4, 4]);
    expect(song.keySignature?.key).toBe("F");
    // 57.6 s of content plus the short release tail of the model.
    expect(song.duration).toBeCloseTo(57.9, 1);
    expect(song.contentDuration).toBeCloseTo(57.6, 1);
    expect(song.tracks).toHaveLength(3);
    expect(song.melodyTrackIndex).toBe(MELODY);
  });

  it("drops the conductor track the parser writes", () => {
    // `toArray()` writes the header as its own track; a parsed file must not
    // show it, so a one-part MIDI survives as one part.
    const midi = new Midi();
    midi.header.setTempo(90);
    const part = midi.addTrack();
    part.name = "Guitar";
    part.instrument.number = 25;
    part.channel = 0;
    part.addNote({ midi: 60, ticks: 0, durationTicks: 480, velocity: 0.8 });
    part.addNote({ midi: 64, ticks: 480, durationTicks: 480, velocity: 0.8 });

    const bytes = midi.toArray();
    const song = prepareSong({
      midi: bytes.buffer.slice(
        bytes.byteOffset,
        bytes.byteOffset + bytes.byteLength,
      ) as ArrayBuffer,
      bpm: 90,
      titleLabels: TITLE_LABELS,
      fileName: "игра.mid",
    });

    expect(song.tracks).toHaveLength(1);
    expect(song.tracks[0].name).toBe("Guitar");
    expect(song.tracks[0].notes).toHaveLength(2);
    expect(song.bpm).toBeCloseTo(90, 3);
  });

  it("splits the parts by (program, channel)", () => {
    const song = demoSong();
    const keys = song.tracks.map((track) => `${track.program}/${track.channel}`);

    // The piano and the drums share program 0 and stay apart by channel; the
    // guitar differs by program as well.
    expect(keys).toEqual(["25/0", "0/1", "0/9"]);
    expect(new Set(keys).size).toBe(3);
    expect(song.tracks.map((track) => track.name)).toEqual([
      "Guitar",
      "Piano",
      "Drums",
    ]);
    expect(song.tracks[0].isDrums).toBe(false);
    expect(song.tracks[2].isDrums).toBe(true);
    expect(song.tracks.map((track) => track.isMelody)).toEqual([true, false, false]);
  });

  it("lays the displayed part out and leaves the others as parsed", () => {
    const song = demoSong();
    const [guitar, piano] = song.tracks;

    expect(guitar.notes.every((note) => Number.isInteger(note.lane))).toBe(true);
    expect(guitar.notes.every((note) => note.fallback === false)).toBe(true);
    expect(guitar.notes[0].finger).toBeGreaterThan(0);
    // Only the fretboard part gets a neck position.
    expect(piano.notes.every((note) => note.lane === undefined)).toBe(true);
  });

  it("auto-picks the first guitar part", () => {
    const song = demoSong();

    expect(findMelodyTrack(song.tracks)).toBe(MELODY);
    expect(findMelodyTrack(song.tracks.map((track) => ({ ...track, isMelody: false })))).toBe(
      null,
    );
  });

  it("uses the requested tempo for the title", () => {
    const song = demoSong({
      fileName: "melody_Dm_75bpm_16b_aa_plagal_5str_half_s47282.mid",
    });

    expect(song.title).toBe("Melody Dm · 75 BPM");
  });
});

describe("tempo override", () => {
  it("scales every time by fileBpm/tempo and keeps the layout", () => {
    const file = demoSong();
    const fast = demoSong({ bpm: 150 });
    const fileNotes = file.tracks[MELODY].notes;
    const fastNotes = fast.tracks[MELODY].notes;

    expect(fast.bpm).toBe(150);
    expect(fast.duration).toBeCloseTo(file.duration / 2, 2);
    expect(fast.contentDuration).toBeCloseTo(file.contentDuration / 2, 2);

    expect(fastNotes.length).toBe(fileNotes.length);
    expect(fastNotes[0].time).toBeCloseTo(fileNotes[0].time / 2, 4);
    const last = fastNotes.length - 1;
    expect(fastNotes[last].time).toBeCloseTo(fileNotes[last].time / 2, 4);
    expect(fastNotes[last].duration).toBeCloseTo(fileNotes[last].duration / 2, 4);
    expect(fast.tracks[MELODY].duration).toBeCloseTo(file.tracks[MELODY].duration / 2, 4);

    // Ticks stay the file's own: the hub answers its layout in them.
    expect(fastNotes.map((note) => note.ticks)).toEqual(
      fileNotes.map((note) => note.ticks),
    );
    // The neck does not depend on the tempo.
    expect(spots(fastNotes)).toBe(spots(fileNotes));
    expect(fastNotes.map((note) => note.finger)).toEqual(
      fileNotes.map((note) => note.finger),
    );
  });

  it("keeps the file tempo for an out-of-range or broken value", () => {
    const file = demoSong();

    for (const value of [0, 19.9, 300.5, 999, Number.NaN, Number.POSITIVE_INFINITY]) {
      const song = demoSong({ bpm: value });
      expect(song.bpm, `bpm=${value}`).toBe(75);
      expect(song.duration, `duration для bpm=${value}`).toBeCloseTo(file.duration, 6);
    }
  });

  it("accepts a fractional tempo inside 20–300", () => {
    const file = demoSong();
    const song = demoSong({ bpm: 112.5, fileName: "melody_Dm_75bpm.mid" });

    expect(song.bpm).toBe(112.5);
    expect(song.duration).toBeCloseTo(file.duration * (75 / 112.5), 2);
    expect(song.title).toBe("Melody Dm · 113 BPM");
  });

  it("validates a URL-shaped tempo", () => {
    expect(validBpmOverride("150")).toBe(150);
    expect(validBpmOverride(112.5)).toBe(112.5);
    expect(validBpmOverride("75")).toBe(75);
    for (const value of ["abc", "", " ", "0", "19.9", "300.5", "999", null, undefined]) {
      expect(validBpmOverride(value), `bpm=${String(value)}`).toBeNull();
    }
  });
});

describe("track override", () => {
  it("shows the picked part", () => {
    const song = demoSong({ trackIndex: 1 });

    expect(song.melodyTrackIndex).toBe(1);
    expect(song.tracks.map((track) => track.isMelody)).toEqual([false, true, false]);
    // The piano is not a guitar, so it keeps the raw notes: the layout is only
    // computed for the part the fretboard shows.
    expect(song.tracks[1].notes.every((note) => Number.isInteger(note.lane))).toBe(true);
  });

  it("rejects drums, empty and missing tracks", () => {
    for (const trackIndex of [2, 99, -1]) {
      const song = demoSong({ trackIndex });
      expect(song.melodyTrackIndex, `index=${trackIndex}`).toBe(MELODY);
    }
  });

  it("validates a URL-shaped index", () => {
    expect(validTrackOverride("2")).toBe(2);
    expect(validTrackOverride(" 3 ")).toBe(3);
    expect(validTrackOverride(0)).toBe(0);
    for (const value of ["", " ", "2.5", "-1", "abc", null, undefined]) {
      expect(validTrackOverride(value), `track=${String(value)}`).toBeNull();
    }
  });
});

describe("makeTitle", () => {
  it("prefers the requested tempo over the one in a generated name", () => {
    const name = "melody_Dm_75bpm_16b_aa.mid";

    expect(makeTitle(name, 150, null, true, TITLE_LABELS)).toBe("Melody Dm · 150 BPM");
    expect(makeTitle(name, 75, null, false, TITLE_LABELS)).toBe("Melody Dm · 75 BPM");
  });

  it("uses the labels the page passes", () => {
    const labels = { melody: "Мелодия", midi: "MIDI", bpm: "уд/мин" };

    expect(makeTitle("melody_Dm_75bpm.mid", 75, null, false, labels)).toBe(
      "Мелодия Dm · 75 уд/мин",
    );
    expect(makeTitle("", 96, null, true, labels)).toBe("MIDI · 96 уд/мин");
  });

  it("cleans a plain file name", () => {
    expect(makeTitle("C:\\songs\\my_song.mid", 75, null, false, TITLE_LABELS)).toBe(
      "my song",
    );
    const long = `${"a".repeat(70)}.mid`;
    const title = makeTitle(long, 75, null, false, TITLE_LABELS);
    expect(title).toHaveLength(55);
    expect(title.endsWith("…")).toBe(true);
  });

  it("falls back to the key signature and to plain MIDI", () => {
    expect(makeTitle("", 96, { key: "F", scale: "minor" }, true, TITLE_LABELS)).toBe(
      "F minor · 96 BPM",
    );
    expect(makeTitle("", 96, null, true, TITLE_LABELS)).toBe("MIDI · 96 BPM");
  });

  it("does not leak a generated name into the song title", () => {
    const song = demoSong({ fileName: "melody_Dm_75bpm_16b.mid", bpm: 150 });

    expect(song.title).toContain("150 BPM");
    expect(song.title.startsWith("melody_")).toBe(false);
  });
});

describe("note model", () => {
  it("keeps the parser's note fields and adds the neck ones", () => {
    const melody = demoSong().tracks[MELODY];
    const first = melody.notes[0];

    expect(first.time).toBe(0);
    expect(first.ticks).toBe(0);
    expect(first.midi).toBe(60);
    expect(first.name).toBe("C4");
    expect(typeof first.lane).toBe("number");
    expect(typeof first.fret).toBe("number");
    // The demo is fully playable on the six-string neck.
    expect(melody.notes.every((note) => !note.fallback)).toBe(true);
  });

  it("reproduces the trainer's local layout and fingers", () => {
    // Reference values: the model must reproduce them note for note.
    const melody = demoSong().tracks[MELODY];

    expect(spots(melody.notes.slice(0, 10))).toBe(
      "4:1 5:1 5:5 4:6 5:5 4:6 3:7 2:8 1:8 2:0",
    );
    expect(melody.notes.slice(0, 10).map((note) => note.finger)).toEqual([
      1, 2, 1, 2, 1, 2, 3, 4, 3, 0,
    ]);
    expect(melody.notes).toHaveLength(115);
  });
});


describe("melody marker", () => {
  function markedSong(
    overrides: Partial<Parameters<typeof prepareSong>[0]> = {},
  ) {
    return prepareSong({
      midi: melodyTracksBytes(),
      bpm: 120,
      titleLabels: TITLE_LABELS,
      ...overrides,
    });
  }

  it("picks the marked base guitar over earlier extra guitars", () => {
    const song = markedSong();

    expect(song.melodyTrackIndex).toBe(2);
    expect(song.tracks.map((track) => track.name)).toEqual([
      "Acoustic Guitar (nylon)",
      "Electric Guitar (clean)",
      "Guitar",
      "Piano",
    ]);
    expect(song.tracks.map((track) => track.isMelody)).toEqual([
      false,
      false,
      true,
      false,
    ]);
    expect(findMelodyTrack(song.tracks)).toBe(2);
    expect(song.tracks[2].notes.every((note) => Number.isInteger(note.lane))).toBe(
      true,
    );
    // Extra guitars keep their parsed notes for the mix, with no neck layout.
    expect(song.tracks[0].notes.every((note) => note.lane === undefined)).toBe(true);
    expect(song.tracks[1].notes.every((note) => note.lane === undefined)).toBe(true);
  });

  it("keeps the old guitar heuristic when a file has no marker", () => {
    const song = markedSong({ midi: melodyTracksBytes({ marker: false }) });

    expect(song.melodyTrackIndex).toBe(0);
    expect(song.tracks.map((track) => track.isMelody)).toEqual([
      true,
      false,
      false,
      false,
    ]);
    expect(song.tracks[0].name).toBe("Acoustic Guitar (nylon)");
  });

  it("lets an explicit imported voice win over the marker", () => {
    const song = markedSong({ trackIndex: 1 });

    expect(song.melodyTrackIndex).toBe(1);
    expect(song.tracks.map((track) => track.isMelody)).toEqual([
      false,
      true,
      false,
      false,
    ]);
  });

  it("never treats the marker text as a chord marker", () => {
    const song = prepareSong({
      midi: markerBytes([
        { ticks: 0, text: "[FF-MELODY]" },
        { ticks: 0, text: "C" },
        { ticks: 960, text: "[FF-MELODY]" },
        { ticks: 1920, text: "Am7" },
      ]),
      bpm: 120,
      titleLabels: TITLE_LABELS,
    });

    expect(song.chords.map((chord) => chord.symbol)).toEqual(["C", "Am7"]);
  });
});

describe("chord markers", () => {
  function chordSong(
    markers: Parameters<typeof markerBytes>[0],
    bpm = 120,
    endTicks = 3840,
  ) {
    return prepareSong({
      midi: markerBytes(markers, { bpm, endTicks }),
      bpm,
      titleLabels: TITLE_LABELS,
    });
  }

  it("reads chord markers in the time base of the melody", () => {
    const song = chordSong([
      { ticks: 0, text: "C" },
      { ticks: 960, text: "Am7" },
      { ticks: 1920, text: "F#dim" },
    ]);

    expect(song.chords.map((chord) => chord.symbol)).toEqual([
      "C",
      "Am7",
      "F#dim",
    ]);
    expect(song.chords.map((chord) => chord.ticks)).toEqual([0, 960, 1920]);
    expect(song.chords.map((chord) => chord.time)).toEqual([0, 1, 2]);
    // The last chord lasts until the end of the musical material.
    expect(song.chords.map((chord) => chord.duration)).toEqual([1, 1, 2]);
    expect(song.contentDuration).toBeCloseTo(4, 5);
  });

  it("merges a repeated chord marker into one", () => {
    const song = chordSong([
      { ticks: 0, text: "C" },
      { ticks: 480, text: "C" },
      { ticks: 960, text: "G" },
      { ticks: 1440, text: "G7" },
    ]);

    expect(song.chords.map((chord) => chord.symbol)).toEqual(["C", "G", "G7"]);
    expect(song.chords[0].time).toBe(0);
    expect(song.chords[0].duration).toBe(1);
  });

  it("ignores markers outside the chord grammar", () => {
    const song = chordSong([
      { ticks: 0, text: "Intro" },
      { ticks: 0, text: "C" },
      { ticks: 480, text: "Cmaj" },
      { ticks: 480, text: "Hdim" },
      { ticks: 960, text: "Am7" },
      { ticks: 1440, text: "Bbmaj7", type: "text" },
    ]);

    expect(song.chords.map((chord) => chord.symbol)).toEqual(["C", "Am7"]);
  });

  it("re-times chords with the tempo override", () => {
    const markers: Parameters<typeof markerBytes>[0] = [
      { ticks: 0, text: "C" },
      { ticks: 960, text: "Am" },
    ];
    const normal = chordSong(markers, 120);
    const fast = chordSong(markers, 240);

    expect(fast.chords[1].time).toBeCloseTo(normal.chords[1].time / 2, 5);
    expect(fast.chords[0].duration).toBeCloseTo(normal.chords[0].duration / 2, 5);
    expect(fast.chords[1].duration).toBeCloseTo(normal.chords[1].duration / 2, 5);
  });

  it("keeps a track without markers free of chords", () => {
    const song = demoSong();

    expect(song.chords).toEqual([]);
    expect(chordAt(song.chords, 0)).toBeNull();
  });
});

describe("chordAt", () => {
  const song = prepareSong({
    midi: markerBytes(
      [
        { ticks: 0, text: "C" },
        { ticks: 960, text: "Am7" },
      ],
      { bpm: 120, endTicks: 2880 },
    ),
    bpm: 120,
    titleLabels: TITLE_LABELS,
  });

  it("picks the chord under the playhead", () => {
    expect(chordAt(song.chords, 0)?.symbol).toBe("C");
    expect(chordAt(song.chords, 0.99)?.symbol).toBe("C");
    expect(chordAt(song.chords, 1)?.symbol).toBe("Am7");
    expect(chordAt(song.chords, 2.5)?.symbol).toBe("Am7");
  });

  it("returns null outside the chords", () => {
    expect(chordAt(song.chords, -1)).toBeNull();
    expect(chordAt(song.chords, 3)).toBeNull();
    expect(chordAt(song.chords, 10)).toBeNull();
  });
});
