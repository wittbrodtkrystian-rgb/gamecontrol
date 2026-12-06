// Klient lokalnego API agenta. Token pochodzi z <meta name="tm-token"> (wstrzykiwany przez agenta)
// albo z adresu #token=... (tryb deweloperski Vite) — wtedy jest przenoszony do sessionStorage i usuwany z adresu.

const TOKEN_KEY = "tm.token";

export function resolveToken(): string | null {
  const meta = document.querySelector<HTMLMetaElement>('meta[name="tm-token"]')?.content?.trim();
  if (meta) return meta;
  const m = location.hash.match(/token=([\w-]+)/);
  if (m) {
    sessionStorage.setItem(TOKEN_KEY, m[1]);
    history.replaceState(null, "", location.pathname + location.search);
    return m[1];
  }
  return sessionStorage.getItem(TOKEN_KEY);
}

let token: string | null = typeof document !== "undefined" ? resolveToken() : null;
export const getToken = () => token;
export const setTokenForTests = (t: string | null) => (token = t);

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

type Listener = (e: ApiError) => void;
const authListeners = new Set<Listener>();
export const onAuthError = (fn: Listener) => (authListeners.add(fn), () => authListeners.delete(fn));

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: { "X-ThermoMind-Token": token ?? "", ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : Array.isArray(j.detail) ? j.detail.map((d: { msg?: string }) => d.msg).join("; ") : msg;
    } catch {
      /* odpowiedź bez JSON */
    }
    const err = new ApiError(res.status, msg);
    if (res.status === 401) authListeners.forEach((l) => l(err));
    throw err;
  }
  const ct = res.headers.get("content-type") ?? "";
  return (ct.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T>(path: string, body: unknown) => request<T>("PUT", path, body),
};

/** Pobranie pliku wymagającego tokenu (eksport raportów) — przez fetch + Blob, bez tokenu w URL. */
export async function download(path: string, fallbackName: string): Promise<void> {
  const res = await fetch(path, { headers: { "X-ThermoMind-Token": token ?? "" } });
  if (!res.ok) throw new ApiError(res.status, `HTTP ${res.status}`);
  const cd = res.headers.get("content-disposition") ?? "";
  const name = cd.match(/filename="([^"]+)"/)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export function wsUrl(): string {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}/ws/telemetry?token=${encodeURIComponent(token ?? "")}`;
}
