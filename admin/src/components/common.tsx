import { useEffect, useState, type ReactNode } from "react"
import { createPortal } from "react-dom"
import { useQuery } from "@tanstack/react-query"
import { ChevronRight, CircleAlert, Copy, FlaskConical, Info, Plug } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip"
import { entityLabel, formatTs, httpStatus, toolLabel } from "@/lib/api"
import { cn } from "@/lib/utils"
import slackSvg from "@/assets/tools/slack.svg?raw"
import telegramSvg from "@/assets/tools/telegram.svg?raw"

// Layout ---------------------------------------------------------------------

/** Every page: full width up to 1600 px, left aligned next to the sidebar. */
export const Page = ({ children, className }: { children: ReactNode; className?: string }) => (
  <div
    className={cn(
      "w-full max-w-[1600px] px-4 py-5 md:px-6 md:py-6 lg:px-8 lg:py-8",
      "motion-safe:animate-in motion-safe:fade-in-0 motion-safe:slide-in-from-bottom-1 motion-safe:duration-200 motion-safe:ease-out",
      className,
    )}
  >
    {children}
  </div>
)

/** Puts a page's primary action in the app header, top right. Context is kept. */
export const HeaderActions = ({ children }: { children: ReactNode }) => {
  const [el, setEl] = useState<HTMLElement | null>(null)
  useEffect(() => setEl(document.getElementById("header-actions")), [])
  return el ? createPortal(children, el) : null
}

export const PageHeader = ({
  title,
  description,
  actions,
  how,
}: {
  title: string
  description?: ReactNode
  actions?: ReactNode
  how?: ReactNode
}) => (
  <div className="mb-6">
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight text-foreground">{title}</h1>
        {description ? (
          <p className="mt-1 max-w-[72ch] text-sm text-text-secondary max-md:line-clamp-2">{description}</p>
        ) : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
    {how ? <HowItWorks>{how}</HowItWorks> : null}
  </div>
)

/** Long explanations live here, closed by default. */
export const HowItWorks = ({ children }: { children: ReactNode }) => {
  const [open, setOpen] = useState(false)
  return (
    <div className="mt-2">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="-ml-1 inline-flex min-h-8 items-center gap-1 rounded-[2px] px-1 text-[13px] font-medium text-muted-foreground hover:text-foreground max-md:min-h-11"
      >
        <ChevronRight
          className={cn("size-3.5 transition-transform duration-200", open && "rotate-90")}
          strokeWidth={1.75}
        />
        How this works
      </button>
      {open ? (
        <div className="mt-1 max-w-[72ch] text-sm text-text-secondary motion-safe:animate-in motion-safe:fade-in-0 motion-safe:duration-200">
          {children}
        </div>
      ) : null}
    </div>
  )
}

export const SectionTitle = ({
  title,
  caption,
  right,
}: {
  title: string
  caption?: ReactNode
  right?: ReactNode
}) => (
  <div className="mb-3 flex items-start justify-between gap-3">
    <div>
      <h2 className="text-base font-semibold text-foreground">{title}</h2>
      {caption ? <p className="text-xs font-medium text-muted-foreground">{caption}</p> : null}
    </div>
    {right}
  </div>
)

export const Panel = ({ children, className }: { children: ReactNode; className?: string }) => (
  <section className={cn("rounded-[2px] border border-border bg-card p-5", className)}>{children}</section>
)

// Tags ---------------------------------------------------------------------

export type Tone = "ok" | "warn" | "bad" | "info" | "neutral"

const TONE: Record<Tone, string> = {
  ok: "border-ok-line bg-ok-soft text-ok",
  warn: "border-warn-line bg-warn-soft text-warn",
  bad: "border-bad-line bg-bad-soft text-bad",
  info: "border-info-line bg-info-soft text-info",
  neutral: "border-border bg-canvas text-text-secondary",
}

/** The one status tag: rectangular, a square dot, and a label that says it in words. */
export const StatusTag = ({
  tone,
  label,
  dot = true,
  className,
}: {
  tone: Tone
  label: ReactNode
  dot?: boolean
  className?: string
}) => (
  <span
    className={cn(
      "inline-flex h-5 shrink-0 items-center gap-1.5 rounded-[2px] border px-1.5 text-xs font-medium whitespace-nowrap",
      TONE[tone],
      className,
    )}
  >
    {dot ? <span aria-hidden className="size-1.5 shrink-0 bg-current" /> : null}
    {label}
  </span>
)

/** Removed / Alert sent / Failed: one column instead of Action + Result. */
export function findingStatus(action?: string | null, result?: string | null): { tone: Tone; label: string } {
  if (result && result !== "ok") {
    return {
      tone: "bad",
      label: action === "remove" ? "Failed: delete refused" : "Failed: alert not sent",
    }
  }
  if (action === "remove") return { tone: "ok", label: "Removed" }
  if (action === "alert") return { tone: "warn", label: "Alert sent" }
  return { tone: "neutral", label: action ?? "" }
}

export const FindingStatus = ({ action, result }: { action?: string | null; result?: string | null }) => {
  const s = findingStatus(action, result)
  return <StatusTag tone={s.tone} label={s.label} />
}

export function accessStatus(action?: string | null, result?: string | null): { tone: Tone; label: string } {
  switch (action) {
    case "admin_login":
      return { tone: "bad", label: "Failed login" }
    case "admin_lockout":
      return { tone: "bad", label: "Lockout" }
    case "vault_unlock":
      return result && result !== "ok"
        ? { tone: "bad", label: "Vault unlock refused" }
        : { tone: "info", label: "Vault unlock" }
    case "restore":
      return result && result !== "ok"
        ? { tone: "bad", label: "Restore failed" }
        : { tone: "info", label: "Restored to author" }
    case "vault_purge":
      return { tone: "neutral", label: "Purged" }
    default:
      return { tone: "neutral", label: action ?? "" }
  }
}

/** Type tags stay neutral so status is the only colour in a row. */
export const EntityTag = ({ type }: { type?: string | null }) =>
  type ? (
    <span className="inline-flex h-5 shrink-0 items-center rounded-[2px] border border-border bg-canvas px-1.5 text-xs font-medium whitespace-nowrap text-foreground">
      {entityLabel(type)}
    </span>
  ) : null

export const Mono = ({ children, className }: { children: ReactNode; className?: string }) => (
  <code className={cn("font-mono text-[13px] text-foreground", className)}>{children}</code>
)

export const DemoTag = () => <StatusTag tone="info" label="Demo data" />

// Chain status -------------------------------------------------------------

export const ChainTag = ({
  ok,
  rows,
  firstBad,
  label = "Audit chain",
  checkedAt,
}: {
  ok: boolean
  rows: number
  firstBad?: number | null
  label?: string
  checkedAt?: string | null
}) => {
  const tip = ok
    ? `Every row's hash matches the one before it.${checkedAt ? ` Checked ${formatTs(checkedAt, { relativeDay: false })}.` : ""}`
    : `Rows from ${firstBad} onwards may have been changed.`
  return (
    <TipWrap tip={tip}>
      <StatusTag
        tone={ok ? "ok" : "bad"}
        label={ok ? `${label} verified, ${rows} rows` : `${label} broken at row ${firstBad}`}
        className="h-7 px-2 text-[13px]"
      />
    </TipWrap>
  )
}

export const ChainBanner = ({ firstBad, what = "Audit chain" }: { firstBad?: number | null; what?: string }) => (
  <div
    role="alert"
    className="mb-6 flex items-start gap-2 rounded-[2px] border border-bad-line bg-bad-soft p-4 text-sm text-bad"
  >
    <CircleAlert className="mt-0.5 size-4 shrink-0" strokeWidth={1.75} />
    <p>
      <span className="font-semibold">
        {what} broken at row {firstBad}.
      </span>{" "}
      <span className="text-text-secondary">
        Rows from {firstBad} onwards may have been changed. Export the log and contact support.
      </span>
    </p>
  </div>
)

// Tooltips -----------------------------------------------------------------

export const TipWrap = ({ tip, children }: { tip: ReactNode; children: ReactNode }) => (
  <TooltipProvider delay={200}>
    <Tooltip>
      <TooltipTrigger render={<span className="inline-flex cursor-default" tabIndex={0} />}>{children}</TooltipTrigger>
      <TooltipContent className="rounded-[2px]">{tip}</TooltipContent>
    </Tooltip>
  </TooltipProvider>
)

export const InfoTip = ({ tip, label }: { tip: string; label: string }) => (
  <TooltipProvider delay={200}>
    <Tooltip>
      <TooltipTrigger
        render={
          <button
            type="button"
            aria-label={`About ${label}`}
            className="relative inline-flex size-4 items-center justify-center rounded-[2px] text-muted-foreground after:absolute after:-inset-3.5 hover:text-foreground max-md:hidden"
          />
        }
      >
        <Info className="size-3" strokeWidth={1.75} />
      </TooltipTrigger>
      <TooltipContent className="rounded-[2px]">{tip}</TooltipContent>
    </Tooltip>
  </TooltipProvider>
)

// Names --------------------------------------------------------------------

/** A name with its id in a tooltip; the id itself when the name is unknown. */
export const Named = ({ id, name }: { id?: string | null; name?: string | null }) => {
  if (!id) return null
  if (id === "dashboard-admin") return <span>Dashboard admin</span>
  return name ? (
    <span title={id} className="cursor-default">
      {name}
    </span>
  ) : (
    <span title="Name not available, showing the tool's user id" className="font-mono text-[13px]">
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

// Tool icons ---------------------------------------------------------------

const pathOf = (svg: string) => svg.match(/ d="([^"]+)"/)?.[1] ?? ""
const TOOL_PATHS: Record<string, string> = { slack: pathOf(slackSvg), telegram: pathOf(telegramSvg) }

/** Monochrome mark (Simple Icons, CC0); lucide Plug for tools we have no mark for. */
export const ToolIcon = ({ tool, size = 16, className }: { tool?: string | null; size?: number; className?: string }) => {
  const d = tool ? TOOL_PATHS[tool] : undefined
  if (!d) return <Plug aria-hidden width={size} height={size} strokeWidth={1.75} className={cn("shrink-0 text-text-secondary", className)} />
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="currentColor"
      className={cn("shrink-0 text-text-secondary", className)}
    >
      <path d={d} />
    </svg>
  )
}

export const ToolBadge = ({ tool, iconOnly = false }: { tool?: string | null; iconOnly?: boolean }) => {
  if (!tool) return null
  if (iconOnly) {
    return (
      <TipWrap tip={toolLabel(tool)}>
        <span role="img" aria-label={toolLabel(tool)} className="inline-flex">
          <ToolIcon tool={tool} />
        </span>
      </TipWrap>
    )
  }
  return (
    <span className="inline-flex items-center gap-2 text-sm text-foreground">
      <ToolIcon tool={tool} />
      {toolLabel(tool)}
    </span>
  )
}

// Async states -------------------------------------------------------------

export const InlineError = ({
  title,
  error,
  onRetry,
  className,
}: {
  title: string
  error?: unknown
  onRetry?: () => void
  className?: string
}) => {
  const status = httpStatus(error)
  return (
    <div
      role="alert"
      className={cn(
        "flex flex-col gap-3 rounded-[2px] border border-bad-line bg-bad-soft p-4 sm:flex-row sm:items-start sm:justify-between",
        className,
      )}
    >
      <div className="flex gap-2">
        <CircleAlert className="mt-0.5 size-4 shrink-0 text-bad" strokeWidth={1.75} />
        <div>
          <p className="text-sm font-semibold text-bad">{title}</p>
          <p className="mt-0.5 max-w-[72ch] text-sm text-text-secondary">
            {status
              ? `The server returned an error (${status}). Your data is safe. Retry, or check the server log for ossdlp serve.`
              : "The server could not be reached. Your data is safe. Check that ossdlp serve is running, then retry."}
          </p>
        </div>
      </div>
      {onRetry ? (
        <Button variant="outline" size="sm" onClick={onRetry} className="shrink-0 bg-background max-md:min-h-11">
          Retry
        </Button>
      ) : null}
    </div>
  )
}

export const EmptyState = ({
  icon: Icon,
  title,
  body,
  action,
}: {
  icon: React.ComponentType<{ className?: string; strokeWidth?: number }>
  title: string
  body?: ReactNode
  action?: ReactNode
}) => (
  <div className="flex flex-col items-center px-4 py-12 text-center">
    <Icon className="size-5 text-muted-foreground" strokeWidth={1.75} />
    <p className="mt-3 text-sm font-semibold text-foreground">{title}</p>
    {body ? <p className="mt-1 max-w-[48ch] text-sm text-text-secondary">{body}</p> : null}
    {action ? <div className="mt-4">{action}</div> : null}
  </div>
)

export const SkeletonRows = ({ rows = 8, height = 44 }: { rows?: number; height?: number }) => (
  <div aria-busy="true" aria-label="Loading">
    {Array.from({ length: rows }, (_, i) => (
      <div key={i} className="flex items-center gap-4 border-b border-border px-4" style={{ height }}>
        <Skeleton className="h-3 w-28 rounded-[2px]" />
        <Skeleton className="h-3 w-20 rounded-[2px]" />
        <Skeleton className="h-3 flex-1 rounded-[2px]" />
        <Skeleton className="h-3 w-24 rounded-[2px]" />
      </div>
    ))}
  </div>
)

// Key-value ----------------------------------------------------------------

export const KV = ({ label, children, hint }: { label: string; children: ReactNode; hint?: ReactNode }) => (
  <div className="grid gap-1 border-b border-border py-3 last:border-0 sm:grid-cols-[200px_1fr] sm:gap-4">
    <span className="text-[13px] font-medium text-muted-foreground">{label}</span>
    <div className="min-w-0 text-sm text-foreground">
      {children}
      {hint ? <p className="mt-0.5 text-xs font-medium text-muted-foreground">{hint}</p> : null}
    </div>
  </div>
)

export const CopyButton = ({ value, label = "Copy" }: { value: string; label?: string }) => {
  const [done, setDone] = useState(false)
  return (
    <Button
      variant="outline"
      size="sm"
      className="h-7 gap-1 px-2 text-xs max-md:min-h-11"
      onClick={() => {
        void navigator.clipboard?.writeText(value).then(() => {
          setDone(true)
          setTimeout(() => setDone(false), 1500)
        })
      }}
    >
      <Copy className="size-3" strokeWidth={1.75} />
      {done ? "Copied" : label}
    </Button>
  )
}

// Server facts (demo flag, version, help link) ------------------------------

export type Meta = { demo: boolean; version: string; help_url?: string | null }

/** /api/health needs no login, so the login page can show the demo strip too. */
export function useMeta(): Meta {
  const health = useQuery({
    queryKey: ["ossdlp-health"],
    queryFn: async () => {
      const r = await fetch("/api/health", { credentials: "same-origin" })
      return (await r.json()) as { demo?: boolean; version?: string }
    },
    staleTime: Infinity,
    retry: false,
  })
  const me = useQuery({
    queryKey: ["ossdlp-me"],
    queryFn: async () => {
      const r = await fetch("/api/auth/me", { credentials: "same-origin" })
      if (!r.ok) return {} as { help_url?: string | null }
      return (await r.json()) as { help_url?: string | null }
    },
    staleTime: 5 * 60_000,
    retry: false,
  })
  return {
    demo: Boolean(health.data?.demo),
    version: health.data?.version ?? "",
    help_url: me.data?.help_url ?? null,
  }
}

const SETUP_DOC = "https://github.com/Harshil-Jani/oss-dlp/blob/main/docs/connectors/slack.md"

/** Full-width strip on every page (and the login card) while `ossdlp demo` runs. */
export const DemoBanner = () => {
  const { demo } = useMeta()
  if (!demo) return null
  return (
    <div className="flex min-h-8 shrink-0 items-center gap-2 border-b border-info-line bg-info-soft px-4 py-1 text-[13px] font-medium text-info md:px-6">
      <FlaskConical className="size-3.5 shrink-0" strokeWidth={1.75} />
      <span className="min-w-0 flex-1">
        <span className="md:hidden">Demo data. Fake, resets on stop.</span>
        <span className="hidden md:inline">Demo data. Everything here is fake and resets when you stop ossdlp demo.</span>
      </span>
      <a
        href={SETUP_DOC}
        target="_blank"
        rel="noreferrer"
        className="shrink-0 underline underline-offset-2 hover:no-underline max-md:hidden"
      >
        Connect your Slack
      </a>
    </div>
  )
}
