import { useState, type ReactNode } from "react"
import { useGetList } from "ra-core"
import { ChevronRight, CircleAlert } from "lucide-react"
import { Skeleton } from "@/components/ui/skeleton"
import {
  InlineError,
  Named,
  Page,
  PageHeader,
  StatusTag,
  TipWrap,
  ToolIcon,
} from "@/components/common"
import { formatTs, relTime } from "@/lib/api"
import { cn } from "@/lib/utils"

type Caps = { detect?: string; act: string; restore?: string; where: string[]; not_covered: string[] }
type Connector = {
  id: string
  name: string
  connected: boolean
  demo?: boolean
  errors: string[]
  capabilities: Caps
  last_event_at?: string | null
  findings_count?: number
  mode?: string | null
  // Slack
  bot_user_id?: string
  admin_user_id?: string
  bot_user_name?: string | null
  admin_user_name?: string | null
  team?: string
  team_id?: string
  granted_scopes?: { bot: string[]; user: string[] }
  manifest_scopes?: { bot: string[]; user: string[] }
  events?: { bot: string[]; user: string[] }
  socket_mode?: boolean
  // Telegram
  bot_username?: string | null
  chats_seen?: { id: string; title?: string | null }[]
}

const missingScopes = (c: Connector) => {
  const out: string[] = []
  for (const k of ["bot", "user"] as const) {
    const granted = c.granted_scopes?.[k] ?? []
    if (!granted.length) continue
    for (const s of c.manifest_scopes?.[k] ?? []) if (!granted.includes(s)) out.push(s)
  }
  return out
}

const actionText = (c: Connector) => {
  if (c.mode === "alert") return "Alert only: posts to the admin channel, nothing is deleted."
  if (c.mode === "off") return "Ignored: messages are not scanned."
  const remove =
    c.id === "telegram"
      ? "Delete the message and post a masked notice in the same chat or topic"
      : "Delete and repost a masked notice"
  return c.mode === "auto" ? `${remove} (high-confidence finds; others alert the admin)` : remove
}

const MODE_TEXT: Record<string, string> = {
  auto: "Removes high-confidence finds",
  alert: "Alert only",
  off: "Off",
}
/** From ossdlp.yaml via the API; empty when the server could not read it. */
const modeText = (c: Connector) => (c.mode ? MODE_TEXT[c.mode] ?? c.mode : "")

const KVLine = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="grid grid-cols-[140px_1fr] gap-3 py-1.5 text-sm">
    <span className="text-[13px] font-medium text-muted-foreground">{label}</span>
    <div className="min-w-0 text-foreground">{children}</div>
  </div>
)

const ScopeTags = ({ wanted, granted }: { wanted: string[]; granted: string[] }) => (
  <div className="flex flex-wrap gap-1.5">
    {wanted.map((s) => {
      const missing = granted.length > 0 && !granted.includes(s)
      return (
        <span
          key={s}
          className={cn(
            "inline-flex h-5 items-center rounded-[2px] border px-1.5 font-mono text-xs",
            missing ? "border-bad-line bg-bad-soft text-bad" : "border-border bg-canvas text-foreground",
          )}
          title={missing ? "In the manifest but not granted to the installed app. Reinstall the app." : undefined}
        >
          {s}
          {missing ? " (missing)" : ""}
        </span>
      )
    })}
  </div>
)

const Permissions = ({ c }: { c: Connector }) => {
  const [open, setOpen] = useState(missingScopes(c).length > 0)
  if (!c.manifest_scopes) return null
  return (
    <div className="col-span-full mt-3 border-t border-border pt-3">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="inline-flex min-h-8 items-center gap-1 rounded-[2px] text-[13px] font-medium text-text-secondary hover:text-foreground max-md:min-h-11"
      >
        <ChevronRight className={cn("size-3.5 transition-transform duration-200", open && "rotate-90")} strokeWidth={1.75} />
        Permissions
      </button>
      {open ? (
        <div className="mt-2 space-y-3 motion-safe:animate-in motion-safe:fade-in-0 motion-safe:duration-200">
          <div>
            <p className="mb-1 text-xs font-medium text-muted-foreground">Bot scopes</p>
            <ScopeTags wanted={c.manifest_scopes.bot} granted={c.granted_scopes?.bot ?? []} />
          </div>
          <div>
            <p className="mb-1 text-xs font-medium text-muted-foreground">Admin user scopes</p>
            <ScopeTags wanted={c.manifest_scopes.user} granted={c.granted_scopes?.user ?? []} />
          </div>
          {c.events ? (
            <div>
              <p className="mb-1 text-xs font-medium text-muted-foreground">Events</p>
              <div className="flex flex-wrap gap-1.5">
                {[...c.events.bot.map((e) => `${e} (bot)`), ...c.events.user.map((e) => `${e} (admin)`)].map((e) => (
                  <span key={e} className="inline-flex h-5 items-center rounded-[2px] border border-border bg-canvas px-1.5 font-mono text-xs">
                    {e}
                  </span>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

const ConnectorRow = ({ c }: { c: Connector }) => {
  const missing = missingScopes(c)
  const [open, setOpen] = useState(c.errors.length > 0 || missing.length > 0)
  const connected = c.connected && c.errors.length === 0
  const who = c.id === "telegram" ? (c.bot_username ? `@${c.bot_username}` : "Bot not running here") : c.team ?? "Workspace unknown"
  const panelId = `connector-${c.id}`
  return (
    <li className="border-b border-border last:border-0">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
        className="grid min-h-14 w-full grid-cols-[20px_1fr_auto_16px] items-center gap-x-3 gap-y-1 px-4 py-2 text-left hover:bg-canvas lg:grid-cols-[24px_160px_140px_1fr_200px_160px_16px] lg:gap-4"
      >
        <ToolIcon tool={c.id} size={20} />
        <span className="text-sm font-semibold text-foreground">{c.name}</span>
        <span className="lg:order-none">
          <StatusTag tone={connected ? "ok" : "bad"} label={connected ? "Connected" : "Not connected"} />
        </span>
        <ChevronRight
          className={cn("size-4 text-muted-foreground transition-transform duration-200 lg:order-last", open && "rotate-90")}
          strokeWidth={1.75}
        />
        <span className="col-start-2 col-end-4 truncate text-sm text-text-secondary lg:col-auto">{who}</span>
        <span className="col-start-2 col-end-4 text-sm text-foreground lg:col-auto">{modeText(c)}</span>
        <span className="col-start-2 col-end-4 text-xs font-medium text-muted-foreground lg:col-auto">
          {c.last_event_at ? (
            <TipWrap tip={formatTs(c.last_event_at, { relativeDay: false })}>
              <span>Last finding {relTime(c.last_event_at)}</span>
            </TipWrap>
          ) : (
            "No findings yet"
          )}
        </span>
      </button>
      {open ? (
        <div
          id={panelId}
          className="px-4 pt-1 pb-4 motion-safe:animate-in motion-safe:fade-in-0 motion-safe:duration-200 lg:pl-[64px]"
        >
          {c.errors.length ? (
            <div role="alert" className="mb-3 flex gap-2 rounded-[2px] border border-bad-line bg-bad-soft p-4">
              <CircleAlert className="mt-0.5 size-4 shrink-0 text-bad" strokeWidth={1.75} />
              <div>
                <p className="text-sm font-semibold text-bad">{c.name} is not connected</p>
                <ul className="mt-1 space-y-0.5 font-mono text-xs text-text-secondary">
                  {c.errors.map((e) => (
                    <li key={e}>{e}</li>
                  ))}
                </ul>
                <p className="mt-1 text-sm text-text-secondary">
                  Fix the token on the server and restart the connector. See the connector doc for each error.
                </p>
              </div>
            </div>
          ) : null}
          <div className="grid gap-x-8 md:grid-cols-2">
            <div>
              <KVLine label="Action on a match">{actionText(c)}</KVLine>
              <KVLine label="Listens via">
                {c.id === "slack"
                  ? c.socket_mode
                    ? "Socket Mode (no public URL)"
                    : c.capabilities.detect
                  : "Long polling (no public URL)"}
              </KVLine>
              <KVLine label="Restore">
                {c.capabilities.restore === "notify_author"
                  ? "Send back to the author by DM"
                  : "Not available yet (unlock works)"}
              </KVLine>
              {c.id === "slack" ? (
                <>
                  <KVLine label="Bot user">
                    {c.bot_user_id ? <Named id={c.bot_user_id} name={c.bot_user_name} /> : "Unknown"}
                  </KVLine>
                  <KVLine label="Admin user">
                    {c.admin_user_id ? <Named id={c.admin_user_id} name={c.admin_user_name} /> : "Unknown"}
                  </KVLine>
                </>
              ) : null}
              {c.chats_seen ? (
                <KVLine label="Chats seen">
                  {c.chats_seen.length ? (
                    <span>{c.chats_seen.map((ch) => ch.title ?? ch.id).join(", ")}</span>
                  ) : (
                    <span className="text-text-secondary">None yet</span>
                  )}
                </KVLine>
              ) : null}
              <KVLine label="Findings">
                <span className="tabular-nums">{c.findings_count ?? 0}</span>
              </KVLine>
            </div>
            <div className="mt-2 md:mt-0">
              <p className="py-1.5 text-[13px] font-medium text-muted-foreground">Covers</p>
              <ul className="space-y-1 text-sm text-foreground">
                {c.capabilities.where.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
              <p className="mt-3 py-1.5 text-[13px] font-medium text-muted-foreground">
                {c.id === "telegram" ? "Limits" : "Not covered"}
              </p>
              <ul className="space-y-1 text-sm text-text-secondary">
                {c.capabilities.not_covered.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </div>
            <Permissions c={c} />
          </div>
        </div>
      ) : null}
    </li>
  )
}

export const ConnectorList = () => {
  const { data, isPending, error, refetch } = useGetList<Connector>("connectors", undefined, {
    onError: () => undefined,
    retry: false,
  })
  const n = data?.length ?? 0
  const up = data?.filter((c) => c.connected && c.errors.length === 0).length ?? 0
  return (
    <Page>
      <PageHeader
        title="Connectors"
        description="One guard per tool. Each says what the tool's API really lets it do."
      />
      {error ? (
        <InlineError title="Could not load connectors" error={error} onRetry={() => refetch()} />
      ) : isPending ? (
        <div aria-busy="true" aria-label="Loading" className="rounded-[2px] border border-border">
          {[0, 1].map((i) => (
            <div key={i} className="flex h-14 items-center gap-4 border-b border-border px-4 last:border-0">
              <Skeleton className="size-5 rounded-[2px]" />
              <Skeleton className="h-3 w-24 rounded-[2px]" />
              <Skeleton className="h-3 w-20 rounded-[2px]" />
              <Skeleton className="h-3 flex-1 rounded-[2px]" />
            </div>
          ))}
        </div>
      ) : (
        <div className="motion-safe:animate-in motion-safe:fade-in-0 motion-safe:duration-150">
          <p className="mb-3 text-sm text-text-secondary">
            {up} of {n} connectors connected.
          </p>
          <ul className="rounded-[2px] border border-border">
            {data?.map((c) => (
              <ConnectorRow key={c.id} c={c} />
            ))}
          </ul>
        </div>
      )}
      <p className="mt-6 text-[13px] text-muted-foreground">More connectors planned: Zendesk, Jira, browser extension.</p>
    </Page>
  )
}
