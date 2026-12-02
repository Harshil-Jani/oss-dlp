import { useEffect, useState, type ReactNode } from "react"
import { Badge } from "@/components/ui/badge"
import { entityLabel } from "@/lib/api"
import { cn } from "@/lib/utils"

export const PageHeader = ({
  title,
  description,
  actions,
}: {
  title: string
  description?: ReactNode
  actions?: ReactNode
}) => (
  <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
    <div>
      <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
      {description ? (
        <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{description}</p>
      ) : null}
    </div>
    {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
  </div>
)

const ACTION_STYLE: Record<string, string> = {
  remove: "bg-emerald-50 text-emerald-800 border-emerald-200",
  alert: "bg-amber-50 text-amber-800 border-amber-200",
  vault_unlock: "bg-sky-50 text-sky-800 border-sky-200",
  restore: "bg-sky-50 text-sky-800 border-sky-200",
}

const ACTION_LABEL: Record<string, string> = {
  remove: "Removed",
  alert: "Alert",
  vault_unlock: "Vault unlock",
  vault_purge: "Vault purge",
  restore: "Restore",
  admin_login: "Admin login",
}

export const ActionBadge = ({ action }: { action?: string | null }) =>
  action ? (
    <Badge variant="outline" className={cn("font-normal", ACTION_STYLE[action])}>
      {ACTION_LABEL[action] ?? action}
    </Badge>
  ) : null

export const ResultBadge = ({ result }: { result?: string | null }) => {
  if (!result) return null
  const ok = result === "ok"
  return (
    <span className={cn("text-xs", ok ? "text-muted-foreground" : "font-medium text-red-700")}>
      {ok ? "ok" : result.replaceAll("_", " ")}
    </span>
  )
}

export const EntityBadge = ({ type }: { type?: string | null }) =>
  type ? (
    <Badge variant="secondary" className="font-normal">
      {entityLabel(type)}
    </Badge>
  ) : null

export const Mono = ({ children, className }: { children: ReactNode; className?: string }) => (
  <code className={cn("rounded bg-muted px-1.5 py-0.5 font-mono text-xs", className)}>
    {children}
  </code>
)

export const ChainStatus = ({
  ok,
  rows,
  firstBad,
  label = "Audit chain",
}: {
  ok: boolean
  rows: number
  firstBad?: number | null
  label?: string
}) =>
  ok ? (
    <span
      className="inline-flex items-center gap-2 text-sm"
      title={`Every row's hash matches the row before it (${rows} rows checked).`}
    >
      <span className="size-2 rounded-full bg-emerald-600" />
      {label} verified
    </span>
  ) : (
    <span className="inline-flex items-center gap-2 text-sm font-medium text-red-700">
      <span className="size-2 rounded-full bg-red-600" />
      {label} broken at row {firstBad}
    </span>
  )

/** A name with its Slack id in a tooltip; the id itself when the name is unknown. */
export const Named = ({ id, name }: { id?: string | null; name?: string | null }) => {
  if (!id) return null
  if (id === "dashboard-admin") return <span>Dashboard admin</span>
  return name ? (
    <span title={id} className="cursor-default">
      {name}
    </span>
  ) : (
    <span title="Name not available, showing the Slack id" className="font-mono text-xs">
      {id}
    </span>
  )
}

type NamedRow = {
  user?: string | null
  user_name?: string | null
  channel?: string | null
  channel_name?: string | null
}
const str = (v: unknown) => (typeof v === "string" ? v : null)
export const Who = ({ r }: { r: NamedRow | Record<string, unknown> }) => (
  <Named id={str(r.user)} name={str(r.user_name)} />
)
export const Where = ({ r }: { r: NamedRow | Record<string, unknown> }) => (
  <Named id={str(r.channel)} name={str(r.channel_name)} />
)

export const ToolBadge = ({ tool }: { tool?: string | null }) =>
  tool ? <span className="text-xs text-muted-foreground">{tool === "telegram" ? "Telegram" : tool === "slack" ? "Slack" : tool}</span> : null

/** Shown on every page when the server runs `ossdlp demo`. */
export const DemoBanner = () => {
  const [demo, setDemo] = useState(false)
  useEffect(() => {
    fetch("/api/health", { credentials: "same-origin" })
      .then((r) => r.json())
      .then((j: { demo?: boolean }) => setDemo(Boolean(j.demo)))
      .catch(() => setDemo(false))
  }, [])
  if (!demo) return null
  return (
    <div className="mx-4 mb-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
      <strong>Demo data.</strong> Everything here is fake: invented people, channels and keys. Nothing is
      connected to Slack or Telegram.
    </div>
  )
}
