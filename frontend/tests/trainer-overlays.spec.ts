// Focus idle collapse of the settings drawer (`trainer/overlays.ts`): the
// drawer opens on `:focus-within`, so a stale focus inside has to be dropped
// after a couple of idle seconds, even when the pointer release was lost.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setupFocusIdleCollapse } from "@/trainer/overlays";

describe("focus idle collapse", () => {
  let root: HTMLDivElement;
  let select: HTMLSelectElement;
  let stop: (() => void) | null;

  beforeEach(() => {
    vi.useFakeTimers();
    root = document.createElement("div");
    select = document.createElement("select");
    root.appendChild(select);
    document.body.appendChild(root);
    stop = null;
  });

  afterEach(() => {
    stop?.();
    root.remove();
    vi.useRealTimers();
  });

  function collapse(): void {
    stop = setupFocusIdleCollapse({ root: () => root, isPinned: () => false });
  }

  function focusSelect(): void {
    select.focus();
    select.dispatchEvent(new FocusEvent("focusin", { bubbles: true }));
  }

  it("drops focus after the idle delay", () => {
    collapse();
    focusSelect();

    vi.advanceTimersByTime(2000);

    expect(document.activeElement).not.toBe(select);
  });

  it("still collapses when pointerup was swallowed", () => {
    collapse();
    focusSelect();

    root.dispatchEvent(
      new PointerEvent("pointerdown", { bubbles: true, buttons: 1 }),
    );
    // No pointerup: a native select popup ate it. The next hover move without
    // pressed buttons proves the gesture is over.
    root.dispatchEvent(
      new PointerEvent("pointermove", { bubbles: true, buttons: 0 }),
    );
    root.dispatchEvent(new PointerEvent("pointerleave", { buttons: 0 }));

    vi.advanceTimersByTime(2000);

    expect(document.activeElement).not.toBe(select);
  });

  it("keeps focus while the pointer is still held", () => {
    collapse();
    focusSelect();

    root.dispatchEvent(
      new PointerEvent("pointerdown", { bubbles: true, buttons: 1 }),
    );
    root.dispatchEvent(
      new PointerEvent("pointermove", { bubbles: true, buttons: 1 }),
    );

    vi.advanceTimersByTime(5000);

    expect(document.activeElement).toBe(select);
  });
});
