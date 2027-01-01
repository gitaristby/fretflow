// Loading of the Spessasynth worklet and a SoundFont bank. The catalog player,
// the import preview and the practice screen all load audio through here, so
// the caching and error handling rules stay in one place.
//
// `spessasynth_lib` stays a dependency of the app: this module does not import
// it. The caller passes the class and the processor URL its bundler emitted
// (`?url`).

/** Thrown when the browser cannot run an AudioWorklet; the caller translates. */
export class WorkletUnavailableError extends Error {
  constructor() {
    super("AudioWorklet is not available");
    this.name = "WorkletUnavailableError";
  }
}

export interface SynthLike {
  connect(destination: AudioNode): void;
  isReady: Promise<unknown>;
  setSystemParameter(name: string, value: number): void;
  soundBankManager: {
    addSoundBank(buffer: ArrayBuffer, id: string): Promise<void>;
  };
  destroy(): void;
}

/** Downloaded banks, one in-flight request per URL. */
const BANK_CACHE = new Map<string, Promise<ArrayBuffer>>();

/**
 * Adds the worklet processor module to the context. `workletUrl` comes from the
 * bundler, so the asset is resolved by exactly one rule everywhere.
 */
async function loadWorklet(ctx: AudioContext, workletUrl: string): Promise<void> {
  if (!ctx?.audioWorklet || typeof ctx.audioWorklet.addModule !== "function") {
    throw new WorkletUnavailableError();
  }
  if (!workletUrl) throw new WorkletUnavailableError();
  await ctx.audioWorklet.addModule(workletUrl);
}

/**
 * Creates the synth on `ctx`, connected to `destination`. On a failed start the
 * worklet is destroyed, so a retry does not leak a half-initialized synth.
 */
export async function createSynth<TSynth extends SynthLike>(
  ctx: AudioContext,
  Synth: new (ctx: AudioContext) => TSynth,
  {
    workletUrl,
    destination,
    gain = 0.9,
  }: { workletUrl: string; destination?: AudioNode; gain?: number },
): Promise<TSynth> {
  await loadWorklet(ctx, workletUrl);

  const synth = new Synth(ctx);
  try {
    synth.connect(destination as AudioNode);
    await synth.isReady;
    synth.setSystemParameter("gain", gain);
    return synth;
  } catch (error) {
    try {
      synth.destroy();
    } catch {
      // The worklet may already be gone.
    }
    throw error;
  }
}

/**
 * Downloads a bank once per URL. A rejected request is dropped from the cache,
 * so the next attempt tries the network again.
 */
function loadBankBuffer(url: string): Promise<ArrayBuffer> {
  if (!BANK_CACHE.has(url)) {
    const request = (async () => {
      const response = await fetch(url, {
        cache: "force-cache",
        credentials: "same-origin",
      });
      if (!response.ok) {
        throw new Error(`SoundFont request failed: ${response.status}`);
      }
      return response.arrayBuffer();
    })();
    BANK_CACHE.set(url, request);
    request.catch(() => BANK_CACHE.delete(url));
  }
  return BANK_CACHE.get(url)!;
}

/**
 * Loads a bank into the synth. The cached buffer is copied because the
 * `soundBankManager` may detach the one it is given.
 */
export async function loadBank(
  synth: Pick<SynthLike, "soundBankManager">,
  url: string,
  { id }: { id?: string } = {},
): Promise<void> {
  const buffer = await loadBankBuffer(url);
  await synth.soundBankManager.addSoundBank(buffer.slice(0), id ?? url);
}
