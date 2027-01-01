// Screen Wake Lock: keeps the display on while a pass is playing. The API is
// optional — it needs a
// secure context and a visible document — so every failure is silent and
// playback never depends on it. The page calls `acquireWakeLock()` on play and
// `releaseWakeLock()` on pause, the end of the song and teardown (task 03).

/** Minimal shape of the API; the DOM lib may not declare it on older targets. */
interface WakeLockSentinelLike {
  released?: boolean;
  release?: () => Promise<void>;
  addEventListener?: (type: "release", listener: () => void) => void;
}

interface WakeLockApi {
  request(type: "screen"): Promise<WakeLockSentinelLike>;
}

function wakeLockApi(): WakeLockApi | null {
  const api = (globalThis.navigator as Navigator & { wakeLock?: WakeLockApi })
    ?.wakeLock;
  return api && typeof api.request === "function" ? api : null;
}

let sentinel: WakeLockSentinelLike | null = null;
let pending: Promise<boolean> | null = null;
let wanted = false;
let watching = false;

export function isWakeLockSupported(): boolean {
  return wakeLockApi() !== null;
}

/** True while the browser holds a lock for this page. */
export function isWakeLockHeld(): boolean {
  return sentinel !== null;
}

function dropLock(lock: WakeLockSentinelLike): void {
  try {
    void Promise.resolve(lock.release?.()).catch(() => {});
  } catch {
    // Already released by the browser.
  }
}

/**
 * The browser drops the lock whenever the page is hidden, so it has to be taken
 * again on the way back. The page pauses playback on hide, so this only covers
 * a page that returns while the transport is still playing.
 */
function watchVisibility(): void {
  if (watching || !globalThis.document?.addEventListener) return;

  watching = true;
  document.addEventListener("visibilitychange", () => {
    if (document.hidden || sentinel || pending || !wanted) return;
    void acquireWakeLock();
  });
}

/** Ask the browser to keep the screen on; resolves to true when it agreed. */
export function acquireWakeLock(): Promise<boolean> {
  wanted = true;

  const api = wakeLockApi();
  if (!api) return Promise.resolve(false);
  if (sentinel) return Promise.resolve(true);
  if (pending) return pending;

  watchVisibility();

  // The in-flight promise is cleared inside the callbacks: a pause that lands
  // between "resolved" and "cleared" must not swallow the next request.
  const task = api.request("screen").then(
    (lock) => {
      pending = null;

      // A pause may have happened while the request was in flight.
      if (!wanted) {
        dropLock(lock);
        return false;
      }

      sentinel = lock;
      lock.addEventListener?.("release", () => {
        if (sentinel === lock) sentinel = null;
      });

      return true;
    },
    () => {
      pending = null;
      return false; // denied or hidden document
    },
  );

  pending = task;
  return task;
}

/** Let the screen sleep again (pause, end of the song, leaving the page). */
export function releaseWakeLock(): void {
  wanted = false;

  const lock = sentinel;
  sentinel = null;
  if (lock) dropLock(lock);
}
