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

export function errorMessage(e: unknown): string {
  if (e instanceof HttpError) {
    const detail = (e.body as { detail?: unknown } | undefined)?.detail
    if (typeof detail === "string") return detail
    if (Array.isArray(detail)) return "Please give a reason (at least 3 characters)."
    return e.message
  }
  return e instanceof Error ? e.message : String(e)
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

export function formatTs(ts?: string | null): string {
  if (!ts) return ""
  const d = new Date(ts)
  if (Number.isNaN(d.getTime())) return ts
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  })
}
