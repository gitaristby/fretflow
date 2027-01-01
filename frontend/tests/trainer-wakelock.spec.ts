// Screen Wake Lock (`frontend/src/trainer/wakeLock.ts`): a best-effort lock that
// never fails playback. The API is replaced with a fake `navigator.wakeLock`;
// no browser lock is requested.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  acquireWakeLock,
  isWakeLockHeld,
  isWakeLockSupported,
  releaseWakeLock,
} from "@/trainer/wakeLock";

interface FakeLock {
  release: ReturnType<typeof vi.fn>;
  addEventListener?: (type: "release", listener: () => void) => void;
}

function fakeLock(): FakeLock {
  return { release: vi.fn(async () => {}) };
}

function stubApi(request: (type: "screen") => Promise<FakeLock>): {
  request: ReturnType<typeof vi.fn>;
} {
  const requestMock = vi.fn(request);
  Object.defineProperty(globalThis.navigator, "wakeLock", {
    value: { request: requestMock },
    configurable: true,
  });
  return { request: requestMock };
}

beforeEach(() => {
  releaseWakeLock();
});

afterEach(() => {
  releaseWakeLock();
  Reflect.deleteProperty(globalThis.navigator, "wakeLock");
  vi.restoreAllMocks();
});

describe("wake lock", () => {
  it("is silent without the API", async () => {
    expect(isWakeLockSupported()).toBe(false);
    await expect(acquireWakeLock()).resolves.toBe(false);
    expect(isWakeLockHeld()).toBe(false);
  });

  it("holds one lock and reuses it", async () => {
    const lock = fakeLock();
    const api = stubApi(async () => lock);

    await expect(acquireWakeLock()).resolves.toBe(true);
    await expect(acquireWakeLock()).resolves.toBe(true);

    expect(api.request).toHaveBeenCalledTimes(1);
    expect(api.request).toHaveBeenCalledWith("screen");
    expect(isWakeLockHeld()).toBe(true);
  });

  it("releases on pause", async () => {
    const lock = fakeLock();
    stubApi(async () => lock);
    await acquireWakeLock();

    releaseWakeLock();

    expect(lock.release).toHaveBeenCalled();
    expect(isWakeLockHeld()).toBe(false);
  });

  it("drops a lock that arrives after the pause", async () => {
    const lock = fakeLock();
    let resolve: (value: FakeLock) => void = () => {};
    const api = stubApi(
      () =>
        new Promise<FakeLock>((next) => {
          resolve = next;
        }),
    );

    const pending = acquireWakeLock();
    releaseWakeLock();
    resolve(lock);

    await expect(pending).resolves.toBe(false);
    expect(api.request).toHaveBeenCalledTimes(1);
    expect(lock.release).toHaveBeenCalled();
    expect(isWakeLockHeld()).toBe(false);
  });

  it("treats a refused request as no lock", async () => {
    stubApi(async () => {
      throw new Error("NotAllowedError");
    });

    await expect(acquireWakeLock()).resolves.toBe(false);
    expect(isWakeLockHeld()).toBe(false);
  });
});
