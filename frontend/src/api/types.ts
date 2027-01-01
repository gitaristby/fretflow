export interface User {
  id: number;
  username: string;
  email: string;
  created_at: string;
  /** `admin` may open the panel at `admin_path`; everyone else is `user`. */
  role: "user" | "admin";
  /**
   * Random address of the admin panel, regenerated on every server start.
   * Served to admins only; `null` for everyone else.
   */
  admin_path: string | null;
}

export interface TrackOwner {
  id: number;
  username: string;
}

/** Fields shared by generated and imported tracks (`TrackOut` base). */
export interface TrackBase {
  id: string;
  title: string;
  owner: TrackOwner;
  visibility: string;
  /**
   * False for a freshly generated preview: it plays, practises and downloads,
   * but is not in any library until `POST /api/tracks/{id}/save`.
   */
  saved: boolean;

  bpm: number;
  notes_count: number;
  secs: number;

  created_at: string;
  midi_url: string;
  /** Notated export of the same MIDI file (uncompressed MusicXML). */
  musicxml_url: string;
  /** Tablature export of the same MIDI file (GuitarPro 5, opens in TuxGuitar). */
  gp_url: string;
  /** String and fret of every note, the layout the trainer draws (contract B). */
  layout_url: string;
  /** Versioned SoundFont URL for this kind, `null` when no bank is provisioned. */
  soundfont_url: string | null;

  /** Public number of likes on the track. */
  likes_count: number;
  /** Whether the current viewer has liked this track (always false for guests). */
  liked: boolean;
}

/** Result of `POST /api/tracks/{id}/like`. */
export interface LikeState {
  liked: boolean;
  likes_count: number;
}

/**
 * A track produced by the generator core of the backend.
 *
 * `kind` is declared by the two concrete kinds, not by the base: the backend
 * API sends it as the discriminator of the union (`TrackOut`), and only the
 * union members carry it.
 */
export interface GeneratedTrack extends TrackBase {
  kind: "generated";

  /** Decimal string: the seed is a full 64-bit value, not a JS-safe number. */
  seed: string;
  key: string;
  mode: string;
  form: string;
  bars: number;
  strings: number;
  borrowed: string;
  n16: number | null;

  total_bars: number;
  lo: string;
  hi: string;

  /** Extra accompaniment pool keys in MIDI track order; `[]` for old tracks. */
  extra_instruments: string[];
  /**
   * Request parameter that produced the extras: selected pool keys, `[]` for
   * manual "base only", or `null` when the generator picked them at random.
   */
  extra_instruments_selected: string[] | null;
}

/** What an imported track reports instead of generator parameters. */
export interface ImportDetails {
  original_name: string;
  source_voices: number;
  included_voices: number;
  display_index: number;
  time_signature: string;
}

/** A user-uploaded MIDI file; `import` is the key the API sends. */
export interface ImportedTrack extends TrackBase {
  kind: "imported";
  import: ImportDetails;
}

/** Discriminated union: narrow on `kind` before reading kind-only fields. */
export type Track = GeneratedTrack | ImportedTrack;

/** One fret or finger per string, low E to high E; `null` — muted/no finger. */
export type ChordFret = number | null;

/** One guitar voicing of a chord (`GET /api/chords`). */
export interface ChordVoicing {
  frets: ChordFret[];
  fingers: ChordFret[];
}

/** Response of `GET /api/chords`: found symbols keyed by the requested name. */
export interface ChordsResponse {
  chords: Record<string, ChordVoicing[]>;
}

/** One note of `GET /api/tracks/{id}/layout`: an attack and where it is played. */
export interface LayoutNote {
  /** Tick in the file's own time base, the same one `/midi` serves. */
  ticks: number;
  pitch: number;
  /** Tablature string, 1 = high E; `null` when the neck cannot hold the pitch. */
  string: number | null;
  fret: number | null;
}

/** Positions of one melodic track, in the order of the parsed notes. */
export interface LayoutTrack {
  /** Index the hub's parser gives the same track; gaps are expected. */
  index: number;
  notes: LayoutNote[];
}

/**
 * Response of `GET /api/tracks/{id}/layout` (contract B).
 *
 * The hub is the only place the layout is computed, so practice and the `.gp5`
 * export agree; the trainer falls back to its own layout when this is missing
 * or unusable.
 */
export interface TrackLayout {
  tracks: LayoutTrack[];
}

/** Uploaded draft waiting for the import page's selection. */
export interface ImportDraft {
  id: string;
  /** Same-origin URL of the draft bytes; readable only by the owner. */
  src: string;
  /** Display name (upload name without the extension). */
  title: string;
  original_name: string;
  bytes: number;
  created_at: string;
  /** Full GM bank URL, `null` when no bank is provisioned. */
  sf: string | null;
}

/** Full snapshot reported by the import page. */
export interface ImportSelection {
  /** Voice ids (`"{track}:{channel}"`) that go into the track. */
  include: string[];
  /** Voice shown on the fretboard; must be inside `include`. */
  display: string;
}

export interface TrackPage {
  items: Track[];
  total: number;
  limit: number;
  offset: number;
}

/** Per-user budget: generations and stored MIDI. Owner-only on the profile. */
export interface Usage {
  generations_hour: number;
  generations_day: number;
  generations_hour_limit: number;
  generations_day_limit: number;
  disk_bytes: number;
  disk_limit_bytes: number;
  /** Bots of the dev swarm run without the limits. */
  exempt: boolean;
}

/** Public header of `/u/{username}`. */
export interface Profile {
  id: number;
  username: string;
  created_at: string;
  /** Tracks of both kinds: generated and imported. */
  tracks_count: number;
  /** Only the owner receives it; guests and other users get `null`. */
  usage: Usage | null;
}

/** One entry of a user's activity feed; the track is always present. */
export interface FeedEvent {
  /** `action:track_id`; stable while the track exists. */
  id: string;
  action: "created" | "liked";
  created_at: string;
  track: Track;
}

export interface FeedPage {
  items: FeedEvent[];
  total: number;
  limit: number;
  offset: number;
}

/** Filters of the public generated-track catalog. */
export interface CatalogFilters {
  key: string | null;
  mode: string | null;
  /** Inclusive tempo bounds, already resolved from a preset band. */
  bpmMin: number | null;
  bpmMax: number | null;
  /** Empty means "any number of active strings". */
  strings: number[];
}

/** Values that are present in the public catalog right now. */
export interface CatalogFacets {
  keys: string[];
  modes: string[];
  strings: number[];
}

/**
 * Parameters of `POST /api/tracks` and of the generator UI `submit` (contract
 * E). The domains of the text fields belong to the generator build; the hub
 * forwards them and the backend whitelist decides.
 */
export interface GeneratorParams {
  bpm: number;
  key: string;
  mode: string;
  form: string;
  bars: number;
  strings: number;
  borrowed: string;
  /** `null` means automatic 16th density. */
  n16: number | null;
  /**
   * Explicit extra instrument pool keys (unique); `null` lets the generator
   * pick 2-4 at random, an empty list means base tracks only.
   */
  extra_instruments: string[] | null;
  /** Decimal string on the wire; the form keeps it as a `bigint`. */
  seed: string;
}

export interface RegisterPayload {
  username: string;
  email: string;
  password: string;
}

export interface LoginPayload {
  /** E-mail address or username. */
  login: string;
  password: string;
}

export interface TrainerSettings {
  metronome_volume: number;
}

/** Validation details are `{field, reason}`; other payloads are free-form. */
export type ErrorDetails =
  | Array<{ field: string; reason: string }>
  | Record<string, unknown>
  | null;

/**
 * One editable row of the admin panel: the backend spec decides the widget
 * (`kind`), the suffix (`unit`) and the bounds. Bounds are in stored units, so
 * a `mib` row sends bytes while the input shows mebibytes.
 */
export interface AdminField {
  key: string;
  group: "limits" | "imports" | "security" | "sound" | "trainer" | "generator";
  kind: "int" | "bool" | "bank";
  unit: "count" | "days" | "kib" | "mib" | "bank" | "percent" | "level";
  min: number | null;
  max: number | null;
}

/** A section of the panel, in display order. */
export interface AdminGroup {
  id: "limits" | "imports" | "security" | "sound" | "trainer" | "generator";
  fields: AdminField[];
}

/** Who changed a key and when; `by` is `null` after the account is gone. */
export interface AdminChange {
  at: string;
  by: string | null;
}

/**
 * Everything the panel needs in one answer: `values` are effective, `defaults`
 * the `.env` ones behind the reset hint, `overridden` the keys a row covers.
 */
export interface AdminSettings {
  groups: AdminGroup[];
  values: Record<string, number | boolean | string>;
  defaults: Record<string, number | boolean | string>;
  overridden: string[];
  bank_options: string[];
  readonly: Record<string, string>;
  changes: Record<string, AdminChange>;
}

/** Partial update; unset keys stay, `reset` returns keys to the env value. */
export interface AdminSettingsPatch {
  generation_max_per_hour?: number;
  generation_max_per_day?: number;
  disk_max_bytes_per_user?: number;
  limits_exempt_bots?: boolean;
  like_max_per_minute?: number;
  import_max_per_hour?: number;
  import_max_tracks_per_user?: number;
  import_max_bytes?: number;
  session_ttl_days?: number;
  cookie_secure?: boolean;
  soundfont_bank?: string;
  generator_accompaniment_min?: number;
  generator_accompaniment_max?: number;
  generator_instrument_max_repeats?: number;
  generator_volume_piano?: number;
  generator_volume_steel_guitar?: number;
  generator_volume_nylon_guitar?: number;
  generator_volume_clean_guitar?: number;
  generator_volume_electric_piano?: number;
  generator_volume_finger_bass?: number;
  generator_volume_violin?: number;
  generator_volume_cello?: number;
  generator_volume_pizzicato?: number;
  generator_volume_strings?: number;
  generator_volume_flute?: number;
  generator_volume_clarinet?: number;
  generator_volume_tenor_sax?: number;
  generator_volume_trumpet?: number;
  generator_guitar_base_vel?: number;
  generator_guitar_arc_vel?: number;
  generator_guitar_arc_end?: number;
  generator_piano_vel_scale?: number;
  generator_pan_min?: number;
  generator_pan_max?: number;
  generator_vel_ramp_start?: number;
  generator_vel_fade_end?: number;
  generator_intro_pickup_chance?: number;
  generator_half_chance?: number;
  trainer_metronome_volume?: number;
  reset?: string[];
}
