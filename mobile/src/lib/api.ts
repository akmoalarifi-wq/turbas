import * as SecureStore from "expo-secure-store";
import { Platform } from "react-native";
import { demoApi, demoImage, DemoError, setDemoToken } from "./demo";

// Demo build (EXPO_PUBLIC_DEMO=1): no server, sample data in memory, for trying the app in a browser.
export const DEMO = process.env.EXPO_PUBLIC_DEMO === "1";

// Set EXPO_PUBLIC_API_URL per build (e.g. https://api.terbas.sa). Must be https outside local dev.
export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
const TOKEN_KEY = "terbas_session";
const ROLE_KEY = "terbas_role";

export type Role = "customer" | "partner";
let token: string | null = null;
let onSignedOut: (() => void) | null = null;

// SecureStore doesn't exist on web; the demo keeps the session in memory only.
const mem: Record<string, string> = {};
const store = Platform.OS === "web"
  ? { getItemAsync: async (k: string) => mem[k] ?? null, setItemAsync: async (k: string, v: string) => { mem[k] = v; },
      deleteItemAsync: async (k: string) => { delete mem[k]; } }
  : SecureStore;

export async function loadSession(): Promise<{ token: string | null; role: Role }> {
  token = await store.getItemAsync(TOKEN_KEY);
  if (DEMO) setDemoToken(token);
  const role = ((await store.getItemAsync(ROLE_KEY)) as Role) || "customer";
  return { token, role };
}
export async function saveSession(t: string | null, role: Role = "customer") {
  token = t;
  if (DEMO) setDemoToken(t);
  if (t) {
    await store.setItemAsync(TOKEN_KEY, t);
    await store.setItemAsync(ROLE_KEY, role);
  } else {
    await store.deleteItemAsync(TOKEN_KEY);
    await store.deleteItemAsync(ROLE_KEY);
  }
}
export function setSignedOutHandler(fn: () => void) {
  onSignedOut = fn;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

type Query = Record<string, string | number | boolean | undefined | null>;

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown; query?: Query } = {}): Promise<T> {
  if (DEMO) {
    try {
      const q = Object.fromEntries(Object.entries(opts.query ?? {}).filter(([, v]) => v !== undefined && v !== null && v !== ""));
      return (await demoApi(opts.method ?? (opts.body ? "POST" : "GET"), path, q, opts.body as Record<string, any>)) as T;
    } catch (e) {
      if (e instanceof DemoError) throw new ApiError(e.status, e.message);
      throw e;
    }
  }
  const qs = opts.query
    ? "?" + Object.entries(opts.query).filter(([, v]) => v !== undefined && v !== null && v !== "")
        .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join("&")
    : "";
  const res = await fetch(`${API_URL}/api/v1${path}${qs}`, {
    method: opts.method ?? (opts.body ? "POST" : "GET"),
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && token) {
    await saveSession(null);
    onSignedOut?.();
  }
  if (!res.ok) {
    const detail = typeof data?.detail === "string" ? data.detail : "صار خطأ، حاول مرة ثانية";
    throw new ApiError(res.status, detail);
  }
  return data as T;
}

// the server's times are UTC (with or without a Z); people read them in their own time
const local = (iso: string) => new Date((/(Z|[+-]\d\d:?\d\d)$/.test(iso) ? iso : iso + "Z").replace(/(\.\d{3})\d+/, "$1"));
const two = (n: number) => String(n).padStart(2, "0");
export const localTime = (iso: string) => { const d = local(iso); return `${two(d.getHours())}:${two(d.getMinutes())}`; };
export const localDate = (iso: string) => { const d = local(iso); return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`; };

export const sar = (n: number) => `${Number(n).toLocaleString("ar-SA")} ريال`;
export const FUELS: Record<string, string> = { petrol: "بنزين", diesel: "ديزل", hybrid: "هايبرد", electric: "كهرباء" };
export const STATUS: Record<string, string> = {
  pending_confirm: "بانتظار التأكيد", confirmed: "مؤكد", in_progress: "قيد التنفيذ", delivered: "تم التسليم",
  cancelled: "ملغي", refunded: "مسترجع",
};

export async function uploadImage(path: string, uri: string, mime = "image/jpeg", fields: Record<string, string> = {}) {
  if (DEMO) return demoImage(path, uri, fields);
  const form = new FormData();
  form.append("file", { uri, name: "photo.jpg", type: mime } as unknown as Blob);
  for (const [k, v] of Object.entries(fields)) form.append(k, v);
  const res = await fetch(`${API_URL}/api/v1${path}`, {
    method: "POST", headers: token ? { Authorization: `Bearer ${token}` } : {}, body: form,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, typeof data?.detail === "string" ? data.detail : "ما انرفعت الصورة");
  return data as { image_url: string };
}
export const mediaUrl = (u: string | null | undefined) => (u ? (/^(https?|blob|data):/.test(u) ? u : API_URL + u) : null);
