// The catalog and the library render the same tracks either as a card grid or
// as a table. The choice is a device preference of one page, not a filter: it
// survives reloads and stays out of the URL, so `apply()` and shared links never
// change it. Each page keeps its own key, so the library can stay a table while
// the catalog browses tiles.

export type TrackView = "grid" | "table";

export type TrackViewScope = "catalog" | "library";

function storageKey(scope: TrackViewScope): string {
  return `fretflow.${scope}.view`;
}

export function readTrackView(scope: TrackViewScope): TrackView {
  try {
    return localStorage.getItem(storageKey(scope)) === "table"
      ? "table"
      : "grid";
  } catch {
    // Storage disabled (private mode): the default view is still usable.
    return "grid";
  }
}

export function saveTrackView(scope: TrackViewScope, view: TrackView): void {
  try {
    localStorage.setItem(storageKey(scope), view);
  } catch {
    // Quota or disabled storage: the toggle keeps working for this visit.
  }
}
