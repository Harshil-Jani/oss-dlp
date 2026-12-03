// Small fetch helpers for the OSS-DLP admin API. Same-origin only: the session is an
// httpOnly cookie, and writes carry the CSRF token from the readable ossdlp_csrf cookie.
import { fetchUtils, HttpError } from "ra-core"
import type { AuthProvider, DataProvider } from "ra-core"
import simpleRestProvider from "ra-data-simple-rest"

export const API = "/api"

export function csrfToken(): string {
  const m = document.cookie.match(/(?:^|;\s*)ossdlp_csrf=([^;]+)/)
  return m ? decodeURIComponent(m[1]) : ""
}

const httpClient = (url: string, options: fetchUtils.Options = {}) => {
  const headers = new Headers(options.headers ?? { Accept: "application/json" })
  if (options.method && options.method !== "GET") {
    headers.set("X-CSRF-Token", csrfToken())
  }
  return fetchUtils.fetchJson(url, { ...options, headers, credentials: "same-origin" })
}

export const dataProvider: DataProvider = simpleRestProvider(API, httpClient)

export async function apiGet<T>(path: string): Promise<T> {
  const { json } = await httpClient(`${API}${path}`)
  return json as T
}

export async function apiPost<T>(path: string, body: unknown): Promise<T> {
  const { json } = await httpClient(`${API}${path}`, {
    method: "POST",
    body: JSON.stringify(body),
  })
  return json as T
}

export const REASON_MIN = 10

/** Message for a failed write (shown under a form field). Never used for page loads. */
export function errorMessage(e: unknown): string {
  if (e instanceof HttpError) {
    const detail = (e.body as { detail?: unknown } | undefined)?.detail
    if (typeof detail === "string") return detail.charAt(0).toUpperCase() + detail.slice(1) + "."
    if (Array.isArray(detail)) return `Give a reason of at least ${REASON_MIN} characters.`
    return `The server returned an error (${e.status}).`
  }
  return e instanceof Error ? e.message : String(e)
}

export function httpStatus(e: unknown): number | undefined {
  if (e instanceof HttpError) return e.status
  const s = (e as { status?: unknown } | null)?.status
  return typeof s === "number" ? s : undefined
}

export const authProvider: AuthProvider = {
  async login({ password }: { password: string }) {
    const res = await fetch(`${API}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ password }),
    })
    if (res.status === 429) throw new Error("Too many failed attempts. Try again in 15 minutes.")
    if (!res.ok) throw new Error("Wrong password.")
  },
  async logout() {
    await fetch(`${API}/auth/logout`, {
      method: "POST",
      headers: { "X-CSRF-Token": csrfToken() },
      credentials: "same-origin",
    }).catch(() => undefined)
  },
  async checkAuth() {
    const res = await fetch(`${API}/auth/me`, { credentials: "same-origin" })
    if (!res.ok) throw new Error("not logged in")
  },
  async checkError(error: { status?: number }) {
    if (error?.status === 401) throw new Error("session expired")
  },
  async getIdentity() {
    return { id: "admin", fullName: "Admin" }
  },
}

export const ENTITY_LABELS: Record<string, string> = {
  aws_access_key_id: "AWS access key",
  aws_secret_access_key: "AWS secret key",
  github_token: "GitHub token",
  stripe_key: "Stripe key",
  slack_token: "Slack token",
  private_key: "Private key",
  db_connection_url: "Database password",
  jwt: "JWT",
  aadhaar: "Aadhaar",
  pan: "PAN",
  card_number: "Card number",
}

export const entityLabel = (t?: string | null) => (t ? ENTITY_LABELS[t] ?? t : "")

export const TZ = "Asia/Kolkata"

const istDate = (d: Date) => d.toLocaleDateString("en-CA", { timeZone: TZ })
const istTime = (d: Date) =>
  d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: TZ })

/** "03 Dec 2026, 03:36 IST", or "Today, 03:36 IST". Every time on screen is IST. */
export function formatTs(ts?: string | null, { relativeDay = true } = {}): string {
  if (!ts) return ""
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return ts
  if (relativeDay && istDate(d) === istDate(new Date())) return `Today, ${istTime(d)} IST`
  const day = d.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    timeZone: TZ,
  })
  return `${day}, ${istTime(d)} IST`
}

/** "2026-12-02" (an IST calendar day from the API) -> "2 Dec". */
export function formatDay(day: string): string {
  const [y, m, dd] = day.split("-").map(Number)
  const d = new Date(Date.UTC(y, m - 1, dd))
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short", timeZone: "UTC" })
}

/** "12 min ago", "3 h ago", "2 days ago". */
export function relTime(ts?: string | null): string {
  if (!ts) return ""
  const d = new Date(ts)
  const s = Math.max(0, (Date.now() - d.getTime()) / 1000)
  if (s < 60) return "just now"
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  const days = Math.floor(s / 86400)
  return days === 1 ? "1 day ago" : `${days} days ago`
}

export const toolLabel = (t?: string | null) =>
  t === "slack" ? "Slack" : t === "telegram" ? "Telegram" : t ? t.charAt(0).toUpperCase() + t.slice(1) : ""

/** Groups for the type chips and the "What leaked" list. */
export const SECRET_TYPES = [
  "aws_access_key_id",
  "aws_secret_access_key",
  "github_token",
  "stripe_key",
  "slack_token",
  "private_key",
  "db_connection_url",
  "jwt",
]
export const ID_TYPES = ["aadhaar", "pan", "card_number"]
