/**
 * Thin fetch wrapper around the Django API.
 *
 * - Adds the Bearer access token.
 * - On 401, performs ONE refresh shared by all in-flight requests (single-flight),
 *   then retries the original request once. If refresh fails, tokens are cleared and an
 *   "auth:logout" event is dispatched so the app can redirect to /login.
 * - Normalises the backend error envelope into ApiError.
 */

// Base URL of the Django API, e.g. http://localhost:8000 (trailing slash removed).
// NEXT_PUBLIC_ variables are inlined into the browser bundle at build time.
export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(
  /\/$/,
  "",
);

// localStorage keys for the JWT pair ("sp" = StockPilot).
const ACCESS_KEY = "sp.access";
const REFRESH_KEY = "sp.refresh";

export interface Tokens {
  access: string;
  refresh: string;
}

// Small wrapper around localStorage. The `typeof window` checks keep it safe if code
// ever runs on the server, where localStorage does not exist.
export const tokenStore = {
  get access() {
    return typeof window === "undefined" ? null : localStorage.getItem(ACCESS_KEY);
  },
  get refresh() {
    return typeof window === "undefined" ? null : localStorage.getItem(REFRESH_KEY);
  },
  set(tokens: Partial<Tokens>) {
    if (tokens.access) localStorage.setItem(ACCESS_KEY, tokens.access);
    if (tokens.refresh) localStorage.setItem(REFRESH_KEY, tokens.refresh);
  },
  clear() {
    localStorage.removeItem(ACCESS_KEY);
    localStorage.removeItem(REFRESH_KEY);
  },
};

// Every failed request throws this. Fields mirror the backend error envelope:
// { error: { code, message, details } } plus the HTTP status.
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, string[] | string> | null = null,
  ) {
    super(message);
  }

  /** First error for a given form field, if any. */
  field(name: string): string | undefined {
    const v = this.details?.[name];
    return Array.isArray(v) ? v[0] : v;
  }
}

// Query-string values; arrays become repeated keys (?type=A&type=B).
type Query = Record<string, string | number | boolean | undefined | null | string[]>;

interface RequestOptions {
  method?: string;
  body?: unknown;
  query?: Query;
  // false for public endpoints (login, signup, accept-invite): no token, no refresh.
  auth?: boolean;
}

// { search: "cable", page: 2, empty: "" } -> "?search=cable&page=2" (empty values skipped).
export function buildQuery(query?: Query): string {
  if (!query) return "";
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) v.forEach((item) => params.append(k, item));
    else params.append(k, String(v));
  }
  const s = params.toString();
  return s ? `?${s}` : "";
}

// The refresh currently in progress, shared by every request that got a 401.
// Refresh tokens rotate (each one works once), so two parallel refreshes would race.
let refreshPromise: Promise<boolean> | null = null;

// Returns true if new tokens were stored, false if the session cannot be renewed.
async function refreshTokens(): Promise<boolean> {
  const refresh = tokenStore.refresh;
  if (!refresh) return false;
  // Only the first caller starts the refresh; later callers await the same promise.
  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const res = await fetch(`${API_URL}/api/v1/auth/refresh/`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh }),
        });
        if (!res.ok) return false;
        tokenStore.set((await res.json()) as Tokens);
        return true;
      } catch {
        return false;
      } finally {
        // Let the next 401 trigger a fresh refresh.
        setTimeout(() => {
          refreshPromise = null;
        }, 0);
      }
    })();
  }
  return refreshPromise;
}

// Session is over: clear tokens and tell the app (AuthProvider listens for this event).
function forceLogout() {
  tokenStore.clear();
  if (typeof window !== "undefined") window.dispatchEvent(new Event("auth:logout"));
}

// Turn an error response into an ApiError, falling back to a generic message when the
// body is not our JSON envelope (e.g. a proxy error page).
async function parseError(res: Response): Promise<ApiError> {
  try {
    const data = await res.json();
    const e = data?.error;
    if (e) return new ApiError(res.status, e.code, e.message, e.details ?? null);
  } catch {
    /* non-JSON error body */
  }
  return new ApiError(res.status, "http_error", `Request failed (${res.status})`);
}

// The single function every API call goes through.
export async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, query, auth = true } = opts;
  const url = `${API_URL}/api/v1${path}${buildQuery(query)}`;

  // Wrapped in a function so the request can be repeated after a token refresh
  // (it re-reads the token each time).
  const doFetch = () => {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    const token = tokenStore.access;
    if (auth && token) headers.Authorization = `Bearer ${token}`;
    return fetch(url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  };

  let res: Response;
  try {
    // fetch() only throws when the server cannot be reached at all (not on 4xx/5xx).
    res = await doFetch();
  } catch {
    throw new ApiError(0, "network_error", "Cannot reach the server. Is the API running?");
  }

  // Access token expired (15 min): refresh once and retry. Still 401 -> log out.
  if (res.status === 401 && auth) {
    if (await refreshTokens()) {
      res = await doFetch();
    }
    if (res.status === 401) {
      forceLogout();
      throw await parseError(res);
    }
  }

  if (!res.ok) throw await parseError(res);
  // 204 No Content (e.g. DELETE) has no body to parse.
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

// Shorthand used by the pages: api.get("/products/", { search }), api.post(...), ...
export const api = {
  get: <T>(path: string, query?: Query) => request<T>(path, { query }),
  post: <T>(path: string, body?: unknown) => request<T>(path, { method: "POST", body }),
  patch: <T>(path: string, body?: unknown) => request<T>(path, { method: "PATCH", body }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: "PUT", body }),
  del: (path: string) => request<void>(path, { method: "DELETE" }),
  public: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "POST", body, auth: false }),
};

// Readable message for any thrown value, for alerts and error states.
export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message;
  return "Something went wrong.";
}
