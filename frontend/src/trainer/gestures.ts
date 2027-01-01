// Жесты сцены и линейки тактов.
//
// Драг по грифу мотает время (короткое движение остаётся кликом play/pause),
// долгое нажатие на такт на тач-экране набирает A–B.
//
// Отличие: модуль ничего не знает про стор и разметку целиком — компонент
// отдаёт корневой элемент и колбэки, поэтому жест можно проверить отдельно от
// страницы.

import { bindListeners } from "./dom";

/** Один пиксель мыши стоит столько пикселей прокрутки: короткий драг — фраза. */
export const STAGE_DRAG_SCALE = 2.5;
/** Дистанция, ниже которой жест считается кликом (play/pause), а не драгом. */
export const STAGE_DRAG_THRESHOLD = 4;
/** Долгое нажатие на такт: без Shift на тач-экране A–B набирается удержанием. */
export const BAR_LONG_PRESS_MS = 500;
/** Палец, прошедший больше, листает линейку, а не нажимает такт. */
export const BAR_LONG_PRESS_MOVE = 10;

/** Секунда, к которой ведёт сдвиг `dx` пикселей от `startTime`. */
export function stageScrubTime(
  startTime: number,
  dx: number,
  pxPerSec: number,
): number {
  const seconds = (dx * STAGE_DRAG_SCALE) / Math.max(1, pxPerSec);
  return startTime - seconds;
}

export interface StageScrubOptions {
  stage: HTMLElement;
  /** Текущее время песни, с которого начинается драг. */
  time: () => number;
  playing: () => boolean;
  /** Остановить воспроизведение перед перемоткой (иначе звук рвётся). */
  pause: () => void;
  seek: (time: number) => void;
  /** Пересчитать сдвиг в секунды: масштаб знает рендерер сцены. */
  scrub: (startTime: number, dx: number) => number;
  /** Короткий жест без движения: клик по грифу. */
  togglePlay: () => void;
}

/**
 * Подписаться на драг по грифу; возвращает функцию отписки.
 *
 * Жест остаётся обычным кликом, пока не прошёл порог, поэтому тап по грифу
 * продолжает включать и выключать игру.
 */
export function setupStageScrub(options: StageScrubOptions): () => void {
  const { stage } = options;
  const drag = {
    active: false,
    pointerId: -1,
    startX: 0,
    startTime: 0,
    moved: false,
    captured: false,
  };

  function stopDrag(): void {
    if (!drag.active) return;
    drag.active = false;
    stage.classList.remove("is-dragging");

    if (drag.captured) {
      try {
        stage.releasePointerCapture?.(drag.pointerId);
      } catch {
        // Pointer may already be gone (pointercancel, tab switch).
      }
      drag.captured = false;
    }
  }

  function onPointerDown(event: PointerEvent): void {
    if (!event.isPrimary || event.button !== 0) return;
    if (
      (event.target as Element | null)?.closest?.(".empty-state, .chord-chip")
    ) {
      return;
    }

    drag.active = true;
    drag.pointerId = event.pointerId;
    drag.startX = event.clientX;
    drag.startTime = options.time();
    drag.moved = false;

    drag.captured = false;
    try {
      stage.setPointerCapture?.(event.pointerId);
      drag.captured = true;
    } catch {
      // Capture is a nicety: dragging still works inside the stage.
    }
  }

  function onPointerMove(event: PointerEvent): void {
    if (!drag.active) return;

    const dx = event.clientX - drag.startX;
    if (!drag.moved && Math.abs(dx) < STAGE_DRAG_THRESHOLD) return;

    if (!drag.moved) {
      drag.moved = true;
      stage.classList.add("is-dragging");

      // Scrubbing while playing would replan audio on every pointermove, so
      // freeze first and rebase the drag on the time that is now on screen.
      if (options.playing()) options.pause();
      drag.startTime = options.time();
    }

    options.seek(options.scrub(drag.startTime, dx));
  }

  function onPointerUp(): void {
    // A release on the stage without a press here (e.g. drag from the
    // transport) must not toggle playback.
    if (!drag.active) return;

    const wasClick = !drag.moved;
    stopDrag();

    // A drag already paused and seeked; a plain click still means play/pause.
    if (wasClick) options.togglePlay();
  }

  function onPointerCancel(): void {
    stopDrag();
  }

  function onPointerLeave(): void {
    // Without pointer capture the drag cannot follow the pointer outside.
    if (!drag.captured) stopDrag();
  }

  const dispose = bindListeners((on) => {
    on(stage, "pointerdown", onPointerDown);
    on(stage, "pointermove", onPointerMove);
    on(stage, "pointerup", onPointerUp);
    on(stage, "pointercancel", onPointerCancel);
    on(stage, "pointerleave", onPointerLeave);
  });

  return () => {
    stopDrag();
    dispose();
  };
}

/** Что жест сообщает обработчику клика по линейке. */
export interface BarPressState {
  /** Клик после завершённого долгого нажатия не должен ещё и перематывать. */
  suppressClick: boolean;
  /** Тип указателя последнего нажатия: мышь оставляет якорь A–B. */
  lastPointerType: "mouse" | "touch";
}

export interface BarPressOptions {
  ruler: HTMLElement;
  /** Долгое нажатие: вернуть закрытый диапазон или `null`, если такт ждёт пары. */
  arm: (index: number) => { from: number; to: number } | null;
  /** Палец ушёл на другой такт, пока начало диапазона ждёт пары. */
  extend: (index: number) => void;
  /** Палец поднят: вернуть закрытый диапазон, если тянули от начала. */
  release: () => { from: number; to: number } | null;
  /** Жест отменён (прокрутка, переключение вкладки): якорь остаётся. */
  cancel: () => void;
  /** Применить закрытый диапазон. */
  apply: (range: { from: number; to: number }) => void;
}

/**
 * Тач/перо: A–B набирается удержанием.
 *
 * Первое долгое нажатие только ставит начало диапазона (без перемотки и без
 * сброса старого повтора), второе закрывает его; вместо второго можно тянуть
 * палец на конечный такт и отпустить там.
 */
export function setupBarTouchPress(options: BarPressOptions): {
  state: BarPressState;
  dispose: () => void;
} {
  const { ruler } = options;

  const press = {
    pointerId: null as number | null,
    timer: 0,
    startX: 0,
    startY: 0,
    longPressed: false,
    extending: false,
  };

  const state: BarPressState = { suppressClick: false, lastPointerType: "mouse" };

  function resetPress(): void {
    if (press.timer) {
      window.clearTimeout(press.timer);
      press.timer = 0;
    }

    press.pointerId = null;
    press.longPressed = false;
    press.extending = false;
  }

  function ownsPointer(event: PointerEvent): boolean {
    return press.pointerId !== null && event.pointerId === press.pointerId;
  }

  function barIndexAt(x: number, y: number): number | null {
    const element = document.elementFromPoint?.(x, y);
    const cell = element?.closest?.(".bar-cell");
    if (!cell || !ruler.contains(cell)) return null;

    const index = Number((cell as HTMLElement).dataset.bar);
    return Number.isInteger(index) ? index : null;
  }

  function finishPress(cancelled: boolean): void {
    const longPressed = press.longPressed;
    const extending = press.extending;

    resetPress();
    if (!longPressed) return;

    // The click that follows a completed long press or drag is not a tap.
    state.suppressClick = true;

    if (cancelled) {
      options.cancel();
      return;
    }

    if (!extending) return;

    const range = options.release();
    if (range) options.apply(range);
  }

  function onPointerDown(event: PointerEvent): void {
    // A completed long press may not produce a click at all; a new press means
    // the stale guard must not swallow the next honest tap.
    state.suppressClick = false;
    state.lastPointerType = event.pointerType === "mouse" ? "mouse" : "touch";

    // A mouse keeps the Shift+click gesture (and its hover hints).
    if (event.pointerType === "mouse") return;
    if (!event.isPrimary || event.button !== 0) return;

    const cell = (event.target as Element | null)?.closest?.(".bar-cell");
    if (!cell || !ruler.contains(cell)) return;

    resetPress();
    press.pointerId = event.pointerId;
    press.startX = event.clientX;
    press.startY = event.clientY;

    press.timer = window.setTimeout(() => {
      press.timer = 0;
      press.longPressed = true;

      const index = Number((cell as HTMLElement).dataset.bar);
      if (!Number.isInteger(index)) {
        resetPress();
        return;
      }

      state.suppressClick = true;
      navigator.vibrate?.(10);

      const range = options.arm(index);
      if (range) {
        options.apply(range);
        return;
      }

      // The start bar is armed: the finger may now be dragged onto the end bar.
      press.extending = true;
      cell.scrollIntoView?.({ block: "nearest", inline: "nearest" });
    }, BAR_LONG_PRESS_MS);
  }

  function onPointerMove(event: PointerEvent): void {
    if (!ownsPointer(event)) return;

    if (!press.longPressed) {
      const dx = event.clientX - press.startX;
      const dy = event.clientY - press.startY;
      if (Math.hypot(dx, dy) > BAR_LONG_PRESS_MOVE) resetPress();
      return;
    }

    if (!press.extending) return;

    const index = barIndexAt(event.clientX, event.clientY);
    if (index !== null) options.extend(index);
  }

  function onPointerUp(event: PointerEvent): void {
    if (!ownsPointer(event)) return;
    finishPress(false);
  }

  function onPointerCancel(event: PointerEvent): void {
    if (!ownsPointer(event)) return;
    finishPress(true);
  }

  // A finger that holds still does not scroll, so once the start bar is armed
  // the drag must not be stolen by the ruler's scroll.
  function onTouchMove(event: TouchEvent): void {
    if (press.extending) event.preventDefault();
  }

  // Android and iOS answer a long press with a context menu or the lookup popup.
  function onContextMenu(event: MouseEvent): void {
    if ((event.target as Element | null)?.closest?.(".bar-cell")) {
      event.preventDefault();
    }
  }

  const dispose = bindListeners((on) => {
    on(ruler, "pointerdown", onPointerDown);
    on(window, "pointermove", onPointerMove);
    on(window, "pointerup", onPointerUp);
    on(window, "pointercancel", onPointerCancel);
    on(ruler, "touchmove", onTouchMove, { passive: false });
    on(ruler, "contextmenu", onContextMenu);
  });

  return {
    state,
    dispose: () => {
      resetPress();
      dispose();
    },
  };
}
