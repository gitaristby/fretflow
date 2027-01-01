// Track builders shared by the store and prefill tests.
//
// Every field is filled: the hub types are complete interfaces, and a test that
// cares about one field must not repeat the other twenty. Overrides go last, so
// a test reads as "this track, but with `n16: null`".

import type {
  GeneratedTrack,
  ImportDetails,
  ImportedTrack,
  Track,
} from "@/api/types";

type GeneratedOverrides = Partial<GeneratedTrack>;
type ImportedOverrides = Partial<Omit<ImportedTrack, "import">> & {
  import?: Partial<ImportDetails>;
};

export function generated(overrides: GeneratedOverrides = {}): GeneratedTrack {
  return {
    id: "generated-1",
    kind: "generated",
    title: "A minor",
    owner: { id: 1, username: "guitarist" },
    visibility: "public",
    saved: true,
    bpm: 96,
    notes_count: 120,
    secs: 25,
    created_at: "2026-01-01T00:00:00Z",
    midi_url: "/api/tracks/generated-1/midi/download",
    musicxml_url: "/api/tracks/generated-1/musicxml",
    gp_url: "/api/tracks/generated-1/gp",
    layout_url: "/api/tracks/generated-1/layout",
    soundfont_url: "http://localhost:8000/soundfont/gen-0123abcd.sf2",
    likes_count: 0,
    liked: false,
    seed: "7",
    key: "A",
    mode: "minor",
    form: "aa",
    bars: 8,
    strings: 4,
    borrowed: "off",
    n16: null,
    total_bars: 8,
    lo: "E2",
    hi: "A5",
    extra_instruments: [],
    extra_instruments_selected: null,
    ...overrides,
  };
}

export function imported(overrides: ImportedOverrides = {}): ImportedTrack {
  const { import: details, ...rest } = overrides;
  return {
    id: "imported-1",
    kind: "imported",
    title: "Uploaded",
    owner: { id: 1, username: "guitarist" },
    visibility: "public",
    saved: true,
    bpm: 90,
    notes_count: 40,
    secs: 18,
    created_at: "2026-01-02T00:00:00Z",
    midi_url: "/api/tracks/imported-1/midi/download",
    musicxml_url: "/api/tracks/imported-1/musicxml",
    gp_url: "/api/tracks/imported-1/gp",
    layout_url: "/api/tracks/imported-1/layout",
    soundfont_url: null,
    likes_count: 0,
    liked: false,
    import: {
      original_name: "upload.mid",
      source_voices: 2,
      included_voices: 1,
      display_index: 1,
      time_signature: "4/4",
      ...details,
    },
    ...rest,
  };
}

export function track(overrides: GeneratedOverrides = {}): Track {
  return generated(overrides);
}
