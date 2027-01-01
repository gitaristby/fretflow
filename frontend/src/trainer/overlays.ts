// Overlay plumbing of the practice page: dismissing a popover without letting
// the dismissing click through, closing by Escape and collapsing the implicit
// settings drawer when its focus goes idle.

import { bindListeners } from "./dom";

/** A drag or pointercancel may yield no click; drop the guard after this. */
const CLICK_SWALLOW_TIMEOUT_MS = 500;
/** A control keeps the focus-driven drawer open; a couple of idle seconds close it. */
const FOCUS_IDLE_MS = 2000;
const FOCUS_ACTIVITY = ["keydown", "focusin", "input", "change"] as const;

export interface DismissableOverlayOptions {
  /** True while the overlay is open. */
  isOpen: () => boolean;
  /** Close the overlay; the caller owns its state and focus cleanup. */
  close: () => void;
  /** Pointerdown on a target matching this predicate is not outside. */
  inside?: (target: Element) => boolean;
  /** Off for a drawer that only Escape or its toggle closes. */
  dismissOnOutside?: boolean;
  /** Close on Escape while open (default true). */
  closeOnEscape?: boolean;
  /**
   * Eat the click that follows an outside pointerdown (default true), so the
   * click only closes the overlay instead of activating what is underneath.
   */
  swallowClick?: boolean;
}

/**
 * Wire one overlay to the window events that dismiss it. Returns a disposer.
 */
export function setupDismissableOverlay(
  options: DismissableOverlayOptions,
): () => void {
  let swallow = false;
  let swallowTimer = 0;

  function clearSwallow(): void {
    swallow = false;
    if (swallowTimer) {
      window.clearTimeout(swallowTimer);
      swallowTimer = 0;
    }
  }

  const dispose = bindListeners((on) => {
    if (options.dismissOnOutside !== false) {
      on(
        window,
        "pointerdown",
        (event) => {
          clearSwallow();
          if (!options.isOpen()) return;

          const target = event.target as Element | null;
          if (target && options.inside?.(target)) return;

          options.close();
          event.stopPropagation();

          if (options.swallowClick === false) return;
          swallow = true;
          swallowTimer = window.setTimeout(
            clearSwallow,
            CLICK_SWALLOW_TIMEOUT_MS,
          );
        },
        true,
      );

      if (options.swallowClick !== false) {
        on(
          window,
          "click",
          (event) => {
            if (!swallow) return;
            clearSwallow();
            event.preventDefault();
            event.stopImmediatePropagation();
          },
          true,
        );
      }
    }

    if (options.closeOnEscape !== false) {
      on(window, "keydown", (event) => {
        if (event.code !== "Escape" || !options.isOpen()) return;
        event.preventDefault();
        options.close();
      });
    }
  });

  return () => {
    clearSwallow();
    dispose();
  };
}

export interface FocusIdleCollapseOptions {
  /** Root whose focus keeps the implicit overlay visible. */
  root: () => HTMLElement | null;
  /** True while the overlay must stay open (toggle, popover, another panel). */
  isPinned: () => boolean;
  /** True during a drag or a slider gesture that delays the idle timer. */
  isBusy?: () => boolean;
  /** Focus that belongs to another overlay is not this drawer's focus. */
  ignoreFocus?: (element: HTMLElement) => boolean;
  /** Called after the focus is dropped. */
  onCollapse?: () => void;
  idleMs?: number;
}

/**
 * Collapse an overlay that CSS opens on `:hover`/`:focus-within` once no
 * control inside `root` has been touched for a while. Only focus is dropped:
 * the overlay keeps its state and its controls stay in the DOM.
 */
export function setupFocusIdleCollapse(
  options: FocusIdleCollapseOptions,
): () => void {
  const idleMs = options.idleMs ?? FOCUS_IDLE_MS;
  let timer = 0;
  let pointerHeld = false;

  function activeElement(): HTMLElement | null {
    return document.activeElement as HTMLElement | null;
  }

  function hasFocus(): boolean {
    const active = activeElement();
    const root = options.root();
    if (!root || !active || !root.contains(active)) return false;
    return !options.ignoreFocus?.(active);
  }

  function isBusy(): boolean {
    return pointerHeld || Boolean(options.isBusy?.());
  }

  function stop(): void {
    if (!timer) return;
    window.clearTimeout(timer);
    timer = 0;
  }

  function collapse(): void {
    timer = 0;
    if (isBusy() || options.isPinned() || !hasFocus()) return;

    activeElement()?.blur?.();
    options.onCollapse?.();
  }

  function schedule(): void {
    stop();
    if (options.isPinned() || !hasFocus()) return;
    timer = window.setTimeout(collapse, idleMs);
  }

  function releasePointer(): void {
    pointerHeld = false;
    schedule();
  }

  const dispose = bindListeners((on) => {
    const root = options.root();
    if (!root) return;

    on(root, "pointerdown", () => {
      pointerHeld = true;
      schedule();
    });
    // A native select popup or a release outside the window can swallow
    // `pointerup`, so a move without pressed buttons also drops the hold.
    on(root, "pointermove", (event) => {
      if (event.buttons === 0) pointerHeld = false;
      schedule();
    });
    on(root, "pointerleave", (event) => {
      if (event.buttons === 0) pointerHeld = false;
      schedule();
    });
    for (const type of FOCUS_ACTIVITY) on(root, type, schedule);
    on(window, "pointerup", releasePointer, true);
    on(window, "pointercancel", releasePointer, true);
    on(window, "blur", releasePointer);
  });

  return () => {
    stop();
    dispose();
  };
}

/** Blur the active element when it sits inside `root` under `selector`. */
export function blurInside(
  root: ParentNode | null | undefined,
  selector: string,
): void {
  const active = document.activeElement as HTMLElement | null;
  if (!active || !root || !root.contains(active)) return;
  if (!active.closest?.(selector)) return;
  active.blur?.();
}
