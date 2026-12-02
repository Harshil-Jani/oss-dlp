import type { ReactNode } from "react"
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

export const ChainStatus = ({ ok, rows, firstBad }: { ok: boolean; rows: number; firstBad?: number | null }) =>
  ok ? (
    <span className="inline-flex items-center gap-2 text-sm">
      <span className="size-2 rounded-full bg-emerald-600" />
      Audit chain verified ({rows} rows)
    </span>
  ) : (
    <span className="inline-flex items-center gap-2 text-sm font-medium text-red-700">
      <span className="size-2 rounded-full bg-red-600" />
      Audit chain broken at row {firstBad}
    </span>
  )
