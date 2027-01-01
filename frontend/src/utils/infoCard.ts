// Only one track info card ("i" popover) may be open at a time. Opening another
// one closes the previous one, so a pinned card or a card holding an unanswered
// delete confirmation never stays on screen next to the card of another track.
// The registry lives at module level because popovers are siblings at different
// depths of the page (library rows, generator result, practice header).
type CloseFn = () => void;

let activeClose: CloseFn | null = null;

// Called right before a card opens (hover, click, tap or focus). The previous
// owner is closed synchronously; its own `releaseInfoCard` becomes a no-op.
export function claimInfoCard(close: CloseFn): void {
  if (activeClose !== null && activeClose !== close) activeClose();
  activeClose = close;
}

export function releaseInfoCard(close: CloseFn): void {
  if (activeClose === close) activeClose = null;
}
