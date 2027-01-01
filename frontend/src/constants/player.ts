// Playback rate of the catalog's inline MIDI player. The slider is a percentage
// of the track's own tempo; the default 100 % is exactly the stored BPM.

export const PLAYER_RATE_MIN = 0.5;
export const PLAYER_RATE_MAX = 1.5;
export const PLAYER_RATE_STEP = 0.05;

export function clampRate(value: number): number {
  if (!Number.isFinite(value)) return 1;
  return Math.min(PLAYER_RATE_MAX, Math.max(PLAYER_RATE_MIN, value));
}

// Master volume of the floating player dock. The value is a share of the
// engine's full gain and is remembered between visits.
export const PLAYER_VOLUME_DEFAULT = 0.8;
export const PLAYER_VOLUME_STEP = 0.05;
export const PLAYER_VOLUME_KEY = "fretflow.player.volume";

export function clampVolume(value: number): number {
  if (!Number.isFinite(value)) return PLAYER_VOLUME_DEFAULT;
  return Math.min(1, Math.max(0, value));
}

// Landscape phone: about 390 px of height, so the floating dock would cover the
// content it plays. The transport moves into the top bar instead (play/pause +
// progress indicator) and the full player opens as a sheet under the header.
// The same query is written in `styles/player.css`; keep the two in sync.
export const PLAYER_COMPACT_QUERY =
  "(orientation: landscape) and (max-height: 520px) and (max-width: 991.98px)";
