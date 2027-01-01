import type {
  AdminSettings,
  AdminSettingsPatch,
  CatalogFacets,
  CatalogFilters,
  ChordVoicing,
  ChordsResponse,
  ErrorDetails,
  FeedPage,
  GeneratedTrack,
  GeneratorParams,
  LikeState,
  LoginPayload,
  Profile,
  RegisterPayload,
  Track,
  TrackPage,
  TrainerSettings,
  User,
} from "./types";

export const CSRF_HEADER = "X-Requested-With";
export const CSRF_VALUE = "fetch";

/** Normalized API failure: `code` is an i18n key suffix. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ErrorDetails;

  constructor(status: number, code: string, details: ErrorDetails = null) {
    super(code);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

function parseBody(text: string): unknown {
  if (!text) return null;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return null;
  }
}

interface ApiResponse<T> {
  data: T;
  status: number;
}

async function parseResponse<T>(response: Response): Promise<ApiResponse<T>> {
  // 204 and 205 must not carry a body (DELETE endpoints use both).
  if (response.status === 204 || response.status === 205) {
    return { data: undefined as T, status: response.status };
  }

  const payload = parseBody(await response.text());

  if (!response.ok) {
    const record = (payload ?? {}) as { code?: string; details?: ErrorDetails };
    throw new ApiError(
      response.status,
      record.code ?? "http_error",
      record.details ?? null,
    );
  }

  return { data: payload as T, status: response.status };
}

export async function send<T>(
  path: string,
  init: RequestInit = {},
): Promise<ApiResponse<T>> {
  const headers = new Headers(init.headers);
  headers.set(CSRF_HEADER, CSRF_VALUE);
  if (init.body !== undefined) headers.set("Content-Type", "application/json");

  let response: Response;
  try {
    response = await fetch(path, { ...init, headers, credentials: "include" });
  } catch {
    throw new ApiError(0, "network");
  }

  return parseResponse<T>(response);
}

/**
 * JSON-free request body (multipart upload). The browser sets the multipart
 * boundary itself, so only the CSRF marker header is added.
 */
export async function sendForm<T>(
  path: string,
  form: FormData,
  method: "POST" | "PUT" = "POST",
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      body: form,
      headers: { [CSRF_HEADER]: CSRF_VALUE },
      credentials: "include",
    });
  } catch {
    throw new ApiError(0, "network");
  }
  return (await parseResponse<T>(response)).data;
}

async function libraryPage(
  scope: "mine" | "liked",
  limit: number,
  offset: number,
): Promise<TrackPage> {
  const query = new URLSearchParams({
    scope,
    limit: String(limit),
    offset: String(offset),
  });
  return (await send<TrackPage>(`/api/tracks?${query.toString()}`)).data;
}

export const api = {
  async register(payload: RegisterPayload): Promise<User> {
    return (await send<User>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    })).data;
  },

  async login(payload: LoginPayload): Promise<User> {
    return (await send<User>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    })).data;
  },

  async logout(): Promise<void> {
    await send<void>("/api/auth/logout", { method: "POST" });
  },

  async me(): Promise<User> {
    return (await send<User>("/api/auth/me")).data;
  },

  async generate(
    params: GeneratorParams,
  ): Promise<{ track: GeneratedTrack; created: boolean }> {
    const { data, status } = await send<GeneratedTrack>("/api/tracks", {
      method: "POST",
      body: JSON.stringify(params),
    });
    return { track: data, created: status === 201 };
  },

  async getTrack(id: string): Promise<Track> {
    return (await send<Track>(`/api/tracks/${encodeURIComponent(id)}`)).data;
  },

  /** The caller's own tracks, newest first. */
  async mine(limit: number, offset: number): Promise<TrackPage> {
    return libraryPage("mine", limit, offset);
  },

  /** The tracks the caller liked, most recently liked first. */
  async liked(limit: number, offset: number): Promise<TrackPage> {
    return libraryPage("liked", limit, offset);
  },

  async catalog(filters: CatalogFilters, limit: number): Promise<TrackPage> {
    const query = new URLSearchParams({
      scope: "catalog",
      limit: String(limit),
    });
    if (filters.key) query.set("key", filters.key);
    if (filters.mode) query.set("mode", filters.mode);
    if (filters.bpmMin !== null) query.set("bpm_min", String(filters.bpmMin));
    if (filters.bpmMax !== null) query.set("bpm_max", String(filters.bpmMax));
    for (const strings of filters.strings) {
      query.append("strings", String(strings));
    }
    return (await send<TrackPage>(`/api/tracks?${query.toString()}`)).data;
  },

  async catalogFacets(): Promise<CatalogFacets> {
    return (await send<CatalogFacets>("/api/tracks/catalog/facets")).data;
  },

  /** Public profile header (guest-readable). */
  async profile(username: string): Promise<Profile> {
    return (
      await send<Profile>(`/api/users/${encodeURIComponent(username)}`)
    ).data;
  },

  /** Tracks of both kinds owned by the profile user, newest first. */
  async userTracks(
    username: string,
    limit: number,
    offset: number,
  ): Promise<TrackPage> {
    const query = new URLSearchParams({
      limit: String(limit),
      offset: String(offset),
    });
    return (
      await send<TrackPage>(
        `/api/users/${encodeURIComponent(username)}/tracks?${query.toString()}`,
      )
    ).data;
  },

  /** Creation and like events of the profile user, newest first. */
  async userFeed(
    username: string,
    limit: number,
    offset: number,
  ): Promise<FeedPage> {
    const query = new URLSearchParams({
      limit: String(limit),
      offset: String(offset),
    });
    return (
      await send<FeedPage>(
        `/api/users/${encodeURIComponent(username)}/feed?${query.toString()}`,
      )
    ).data;
  },

  /** Copy a public generated track into the caller's library (catalog card). */
  async take(
    id: string,
  ): Promise<{ track: GeneratedTrack; created: boolean }> {
    const { data, status } = await send<GeneratedTrack>(
      `/api/tracks/${encodeURIComponent(id)}/take`,
      { method: "POST" },
    );
    return { track: data, created: status === 201 };
  },

  /**
   * Move the caller's preview into the library. The same row becomes a library
   * track, so the card on screen keeps its id; saving twice is harmless.
   */
  async save(id: string): Promise<GeneratedTrack> {
    return (await send<GeneratedTrack>(
      `/api/tracks/${encodeURIComponent(id)}/save`,
      { method: "POST" },
    )).data;
  },

  async rename(id: string, title: string): Promise<Track> {
    return (await send<Track>(`/api/tracks/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    })).data;
  },

  async remove(id: string): Promise<void> {
    await send<void>(`/api/tracks/${encodeURIComponent(id)}`, { method: "DELETE" });
  },

  async like(id: string): Promise<LikeState> {
    return (await send<LikeState>(
      `/api/tracks/${encodeURIComponent(id)}/like`,
      { method: "POST" },
    )).data;
  },

  async unlike(id: string): Promise<void> {
    // 205 carries no body; the caller updates its counter optimistically.
    await send<void>(`/api/tracks/${encodeURIComponent(id)}/like`, {
      method: "DELETE",
    });
  },

  midiUrl(id: string): string {
    return `/api/tracks/${encodeURIComponent(id)}/midi`;
  },

  midiDownloadUrl(id: string): string {
    return `/api/tracks/${encodeURIComponent(id)}/midi/download`;
  },

  musicxmlUrl(id: string): string {
    return `/api/tracks/${encodeURIComponent(id)}/musicxml`;
  },

  gpUrl(id: string): string {
    return `/api/tracks/${encodeURIComponent(id)}/gp`;
  },

  /**
   * Guitar voicings for the given chord symbols (`GET /api/chords`). Unknown
   * symbols are absent from the answer; the whole dictionary never is fetched.
   */
  async chords(symbols: string[]): Promise<Record<string, ChordVoicing[]>> {
    if (!symbols.length) return {};
    const query = new URLSearchParams({ symbols: symbols.join(",") });
    const { data } = await send<ChordsResponse>(
      `/api/chords?${query.toString()}`,
    );
    return data && typeof data.chords === "object" && data.chords !== null
      ? data.chords
      : {};
  },

  /**
   * Admin panel settings. The token is the panel's random root segment; a wrong
   * one answers like any unknown `/api/...` path, so it is never built from a
   * literal.
   */
  async trainerSettings(): Promise<TrainerSettings> {
    return (await send<TrainerSettings>("/api/trainer/settings")).data;
  },

  async adminSettings(adminPath: string): Promise<AdminSettings> {
    return (await send<AdminSettings>(`/api${adminPath}/settings`)).data;
  },

  async saveAdminSettings(
    adminPath: string,
    patch: AdminSettingsPatch,
  ): Promise<AdminSettings> {
    return (await send<AdminSettings>(`/api${adminPath}/settings`, {
      method: "PUT",
      body: JSON.stringify(patch),
    })).data;
  },
};
