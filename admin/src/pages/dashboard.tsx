import { useState, type ReactNode } from "react"
import { useQuery } from "@tanstack/react-query"
import { LinkBase, useGetList, type RaRecord } from "ra-core"
import { ShieldAlert } from "lucide-react"
import { Skeleton } from "@/components/ui/skeleton"
import {
  ChainBanner,
  ChainTag,
  EmptyState,
  EntityTag,
  FindingStatus,
  InfoTip,
  InlineError,
  Mono,
  Page,
  Panel,
  SectionTitle,
  StatusTag,
  ToolBadge,
  ToolIcon,
  Where,
  Who,
} from "@/components/common"
import { DetailSheet, LinkButton, MobileRow } from "@/components/lists"
import { FindingDetail } from "@/pages/findings"
import { ID_TYPES, SECRET_TYPES, apiGet, entityLabel, formatDay, formatTs, relTime, toolLabel } from "@/lib/api"
import { cn } from "@/lib/utils"
import { useIsMobile } from "@/hooks/use-mobile"

type Counts = { findings: number; removed: number; alerted: number; failed: number }
type Day = { day: string; removed: number; alerted: number; failed?: number; slack?: number; telegram?: number; other?: number }
type ToolCount = { tool: string; count: number; removed: number; alerted: number; failed: number }
type Stats = {
  days?: number
  totals: Counts & { vault_entries: number }
  previous?: Counts
  by_tool?: ToolCount[]
  by_entity_type: { entity_type: string; count: number }[]
  by_day: Day[]
  latest: RaRecord[]
  chain: { ok: boolean; rows: number; first_bad_id: number | null; checked_at?: string }
}
type Connector = { id: string; name: string; connected: boolean; errors: string[]; last_event_at?: string | null }

const RANGES = [7, 14, 30, 90]
const MINUS = "−"

const stagger = (i: number) =>
  cn(
    "motion-safe:animate-in motion-safe:fade-in-0 motion-safe:slide-in-from-bottom-1 motion-safe:duration-200 motion-safe:ease-out motion-safe:fill-mode-backwards",
    ["", "motion-safe:[animation-delay:40ms]", "motion-safe:[animation-delay:80ms]", "motion-safe:[animation-delay:120ms]"][
      Math.min(i, 3)
    ],
  )

// KPI strip ------------------------------------------------------------------

const Delta = ({
  cur,
  prev,
  days,
  good,
  noEarlier = false,
}: {
  cur: number
  prev?: number
  days: number
  good?: "up" | "down"
  /** True when the previous period has no findings at all (nothing to compare with). */
  noEarlier?: boolean
}) => {
  if (prev === undefined || (prev === 0 && noEarlier))
    return <span className="text-xs font-medium text-muted-foreground">No earlier data</span>
  const d = cur - prev
  const tone =
    d === 0 || !good ? "text-muted-foreground" : (good === "up") === d > 0 ? "text-ok" : "text-bad"
  const text = d === 0 ? `No change vs prev ${days}d` : `${d > 0 ? "+" : MINUS}${Math.abs(d)} vs prev ${days}d`
  return <span className={cn("text-xs font-medium tabular-nums", tone)}>{text}</span>
}

const Split = ({ tools, k }: { tools: ToolCount[]; k: keyof Counts | "count" }) => (
  <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-text-secondary">
    {(["slack", "telegram"] as const).map((t) => {
      const row = tools.find((x) => x.tool === t)
      const n = row ? (k === "findings" ? row.count : (row[k as keyof ToolCount] as number)) : 0
      return (
        <span key={t} className="inline-flex items-center gap-1 tabular-nums">
          <ToolIcon tool={t} size={12} />
          {toolLabel(t)} {n}
        </span>
      )
    })}
  </div>
)

const Kpi = ({
  label,
  tip,
  value,
  delta,
  split,
  bad,
  to,
  className,
}: {
  label: string
  tip: string
  value: number
  delta?: ReactNode
  split?: ReactNode
  bad?: boolean
  to?: string
  className?: string
}) => (
  <div className={cn("bg-card p-4 md:p-5", className)}>
    <div className="flex items-center gap-1">
      <span className="text-[13px] font-medium text-muted-foreground">{label}</span>
      <InfoTip label={label} tip={tip} />
    </div>
    {to ? (
      <LinkBase
        to={to}
        className={cn(
          "mt-1 inline-flex min-w-11 text-3xl font-semibold tabular-nums underline-offset-4 hover:underline max-md:min-h-11 max-md:items-center",
          bad ? "text-bad" : "text-foreground",
        )}
      >
        {value}
      </LinkBase>
    ) : (
      <div className={cn("mt-1 text-3xl font-semibold tabular-nums", bad ? "text-bad" : "text-foreground")}>{value}</div>
    )}
    <div className="mt-1 min-h-4">{delta}</div>
    {split}
  </div>
)

// Chart ----------------------------------------------------------------------

const niceMax = (m: number) => {
  if (m <= 4) return 4
  const p = 10 ** Math.floor(Math.log10(m))
  for (const f of [1, 2, 2.5, 5, 10]) if (f * p >= m) return f * p
  return 10 * p
}

const dayTotal = (d: Day) => (d.slack ?? 0) + (d.telegram ?? 0) + (d.other ?? 0) || d.removed + d.alerted

const Chart = ({ data, days }: { data: Day[]; days: number }) => {
  const [hover, setHover] = useState<number | null>(null)
  const mobile = useIsMobile()
  const totals = data.map(dayTotal)
  const sum = totals.reduce((a, b) => a + b, 0)
  const max = niceMax(Math.max(0, ...totals))
  const busiest = totals.indexOf(Math.max(...totals))
  const every = (days <= 7 ? 1 : days <= 14 ? 2 : days <= 30 ? 7 : 14) * (mobile && days > 7 ? 2 : 1)
  const summary =
    sum === 0
      ? `No findings in the last ${days} days`
      : `${sum} finding${sum === 1 ? "" : "s"} in ${days} days, busiest day ${formatDay(data[busiest].day)} (${totals[busiest]})`
  const tip = (d: Day) => {
    const parts = [`Slack ${d.slack ?? 0}`, `Telegram ${d.telegram ?? 0}`]
    if (d.other) parts.push(`other ${d.other}`)
    return `${formatDay(d.day)}: ${parts.join(", ")} (${d.removed} removed, ${d.alerted} alert${d.alerted === 1 ? "" : "s"})`
  }
  return (
    <div>
      <p className="mb-3 text-sm font-medium text-foreground">{summary}</p>
      <div
        className="relative flex h-40 gap-2 md:h-[200px]"
        role={mobile ? "img" : undefined}
        aria-label={mobile ? summary : undefined}
      >
        <div className="relative flex-1">
          {[1, 0.5, 0].map((f) => (
            <div key={f} className="absolute inset-x-0 border-t border-border" style={{ bottom: `${f * 100}%` }} />
          ))}
          <div className="absolute inset-0 flex items-end">
            {data.map((d, i) => {
              const t = totals[i]
              const h = (n: number) => `${(n / max) * 100}%`
              return (
                <button
                  key={d.day}
                  type="button"
                  aria-label={mobile ? undefined : tip(d)}
                  onMouseEnter={() => setHover(i)}
                  onMouseLeave={() => setHover(null)}
                  onFocus={() => setHover(i)}
                  onBlur={() => setHover(null)}
                  tabIndex={mobile ? -1 : undefined}
                  aria-hidden={mobile ? true : undefined}
                  className="group relative flex h-full min-w-0 flex-1 flex-col items-center justify-end rounded-[2px] focus-visible:outline-offset-0 max-md:pointer-events-none"
                >
                  {t > 0 ? (
                    <span className="mb-0.5 text-xs font-medium tabular-nums text-foreground max-md:hidden">{t}</span>
                  ) : null}
                  {t > 0 ? (
                    <span className="flex w-full max-w-6 flex-col-reverse px-px" style={{ height: h(t) }}>
                      <span className="w-full bg-chart-1" style={{ height: `${((d.slack ?? 0) / t) * 100}%` }} />
                      <span className="w-full bg-chart-2" style={{ height: `${((d.telegram ?? 0) / t) * 100}%` }} />
                      <span className="w-full bg-chart-4" style={{ height: `${((d.other ?? 0) / t) * 100}%` }} />
                    </span>
                  ) : (
                    <span className="h-0.5 w-full max-w-6 bg-border px-px" />
                  )}
                  {hover === i ? (
                    <span
                      role="tooltip"
                      className={cn(
                        "pointer-events-none absolute bottom-full z-20 mb-1 w-max max-w-[220px] rounded-[2px] bg-foreground px-2 py-1 text-left text-xs text-background",
                        i < data.length / 3 ? "left-0" : i > (data.length * 2) / 3 ? "right-0" : "left-1/2 -translate-x-1/2",
                      )}
                    >
                      {tip(d)}
                    </span>
                  ) : null}
                </button>
              )
            })}
          </div>
        </div>
        <div className="relative w-6 text-right text-xs tabular-nums text-muted-foreground">
          {[max, max / 2, 0].map((v, i) => (
            <span key={i} className="absolute right-0 translate-y-1/2" style={{ bottom: `${[1, 0.5, 0][i] * 100}%` }}>
              {Number.isInteger(v) ? v : v.toFixed(1)}
            </span>
          ))}
        </div>
      </div>
      <div className="mt-2 flex gap-2 pr-8">
        <div className="flex flex-1">
          {data.map((d, i) => (
            <span key={d.day} className="min-w-0 flex-1 text-center text-xs whitespace-nowrap text-muted-foreground">
              {(data.length - 1 - i) % every === 0 ? formatDay(d.day) : ""}
            </span>
          ))}
        </div>
      </div>
      <div className="mt-3 flex gap-4 text-xs font-medium text-muted-foreground">
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2 bg-chart-1" /> Slack
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2 bg-chart-2" /> Telegram
        </span>
      </div>
    </div>
  )
}

// Lists ----------------------------------------------------------------------

const ConnectorsMini = ({ connectors, tools }: { connectors?: Connector[]; tools: ToolCount[] }) => (
  <div>
    {!connectors ? (
      <div className="space-y-2">
        <Skeleton className="h-11 rounded-[2px]" />
        <Skeleton className="h-11 rounded-[2px]" />
      </div>
    ) : (
      <ul>
        {connectors.map((c) => {
          const ok = c.connected && c.errors.length === 0
          return (
            <li key={c.id} className="flex min-h-11 items-center gap-3 border-b border-border py-1.5 last:border-0">
              <ToolIcon tool={c.id} />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium text-foreground">{c.name}</span>
                  <StatusTag tone={ok ? "ok" : "bad"} label={ok ? "Connected" : "Not connected"} />
                </div>
                <p className="text-xs text-muted-foreground">
                  {c.last_event_at ? `Last finding ${relTime(c.last_event_at)}` : "No findings yet"}
                </p>
              </div>
              <span className="text-sm font-medium tabular-nums text-foreground">
                {tools.find((t) => t.tool === c.id)?.count ?? 0}
              </span>
            </li>
          )
        })}
      </ul>
    )}
    <LinkBase to="/connectors" className="mt-3 inline-flex min-h-8 items-center text-sm font-medium text-foreground underline underline-offset-2 hover:no-underline max-md:min-h-11">
      Manage connectors
    </LinkBase>
  </div>
)

const ByType = ({ data }: { data: Stats["by_entity_type"] }) => {
  const total = data.reduce((a, b) => a + b.count, 0)
  if (!total) return <p className="text-sm text-text-secondary">Nothing caught in this period</p>
  const group = (types: string[]) => data.filter((d) => types.includes(d.entity_type) && d.count > 0)
  const other = data.filter((d) => !SECRET_TYPES.includes(d.entity_type) && !ID_TYPES.includes(d.entity_type) && d.count > 0)
  const groups = [
    { label: "Secrets", rows: group(SECRET_TYPES) },
    { label: "Indian IDs and cards", rows: group(ID_TYPES) },
    { label: "Other", rows: other },
  ].filter((g) => g.rows.length)
  return (
    <div className="space-y-4">
      {groups.map((g) => (
        <div key={g.label}>
          <p className="mb-1 text-xs font-medium text-muted-foreground">{g.label}</p>
          <ul>
            {g.rows.map((d) => (
              <li key={d.entity_type}>
                <LinkBase
                  to={`/findings?filter=${encodeURIComponent(JSON.stringify({ entity_type: d.entity_type }))}`}
                  className="block rounded-[2px] py-1.5 hover:bg-canvas max-md:min-h-11"
                >
                  <div className="flex items-baseline gap-2">
                    <span className="flex-1 text-sm text-foreground">{entityLabel(d.entity_type)}</span>
                    <span className="text-sm font-medium tabular-nums text-foreground">{d.count}</span>
                    <span className="w-9 text-right text-xs tabular-nums text-muted-foreground">
                      {Math.round((d.count / total) * 100)}%
                    </span>
                  </div>
                  <div className="mt-1 h-1 bg-muted">
                    <div className="h-1 bg-foreground" style={{ width: `${(d.count / total) * 100}%` }} />
                  </div>
                </LinkBase>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  )
}

const Recent = ({ rows, onOpen }: { rows: RaRecord[]; onOpen: (r: RaRecord) => void }) => {
  if (!rows.length) {
    return (
      <EmptyState
        icon={ShieldAlert}
        title="No leaks caught yet"
        body="When someone posts a key, token, PAN or Aadhaar in a covered Slack channel or Telegram group, it shows up here within seconds."
        action={<LinkButton to="/connectors">Check connectors</LinkButton>}
      />
    )
  }
  return (
    <>
      <ul className="-mx-5 border-t border-border md:hidden">
        {rows.map((r) => (
          <li key={r.id} className="border-b border-border last:border-0">
            <MobileRow
              onOpen={() => onOpen(r)}
              top={
                <>
                  <EntityTag type={r.entity_type} />
                  <FindingStatus action={r.action} result={r.result} />
                </>
              }
              right={formatTs(r.ts)}
              value={r.masked_snippet}
              meta={
                <>
                  <ToolBadge tool={r.tool} iconOnly />
                  <Where r={r} />
                  <span aria-hidden>·</span>
                  <Who r={r} />
                </>
              }
            />
          </li>
        ))}
      </ul>
      <div className="-mx-5 hidden overflow-x-auto md:block">
        <table className="w-full text-sm">
          <thead>
            <tr>
              {["Time", "Type", "Value", "Status", "Tool"].map((h) => (
                <th key={h} className="h-10 border-y border-border bg-canvas px-3 text-left text-xs font-medium whitespace-nowrap text-muted-foreground first:pl-5 last:pr-5">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr
                key={r.id}
                tabIndex={0}
                onClick={() => onOpen(r)}
                onKeyDown={(e) => e.key === "Enter" && onOpen(r)}
                className="cursor-pointer border-b border-border last:border-0 hover:bg-canvas focus-ring-inset"
              >
                <td className="h-11 px-3 pl-5 whitespace-nowrap tabular-nums text-text-secondary">{formatTs(r.ts)}</td>
                <td className="px-3"><EntityTag type={r.entity_type} /></td>
                <td className="px-3"><Mono className="block max-w-[240px] truncate">{r.masked_snippet}</Mono></td>
                <td className="px-3"><FindingStatus action={r.action} result={r.result} /></td>
                <td className="px-3 pr-5"><ToolBadge tool={r.tool} iconOnly /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

// Page -----------------------------------------------------------------------

const RangeControl = ({ days, setDays }: { days: number; setDays: (d: number) => void }) => (
  <div role="group" aria-label="Period" className="flex">
    {RANGES.map((r, i) => (
      <button
        key={r}
        type="button"
        aria-pressed={days === r}
        onClick={() => setDays(r)}
        className={cn(
          "h-8 min-w-11 border px-3 text-[13px] font-medium tabular-nums max-md:h-11",
          i === 0 ? "rounded-l-[2px]" : "-ml-px",
          i === RANGES.length - 1 && "rounded-r-[2px]",
          days === r
            ? "relative z-10 border-foreground bg-foreground text-white"
            : "border-border bg-background text-foreground hover:bg-canvas",
        )}
      >
        {r}d
      </button>
    ))}
  </div>
)

const DashboardSkeleton = () => (
  <div aria-busy="true" aria-label="Loading" className="grid grid-cols-12 gap-4">
    <div className="col-span-12 grid grid-cols-2 gap-px border border-border bg-border md:grid-cols-3 xl:grid-cols-5">
      {Array.from({ length: 5 }, (_, i) => (
        <div key={i} className={cn("h-24 bg-card p-5", i === 0 && "max-md:col-span-2")}>
          <Skeleton className="h-3 w-20 rounded-[2px]" />
          <Skeleton className="mt-3 h-7 w-12 rounded-[2px]" />
        </div>
      ))}
    </div>
    <Skeleton className="col-span-12 h-[280px] rounded-[2px] xl:col-span-8" />
    <div className="col-span-12 space-y-0 rounded-[2px] border border-border xl:col-span-4">
      {Array.from({ length: 6 }, (_, i) => (
        <div key={i} className="flex h-11 items-center border-b border-border px-4 last:border-0">
          <Skeleton className="h-3 w-full rounded-[2px]" />
        </div>
      ))}
    </div>
    <div className="col-span-12 rounded-[2px] border border-border xl:col-span-8">
      {Array.from({ length: 6 }, (_, i) => (
        <div key={i} className="flex h-11 items-center border-b border-border px-4 last:border-0">
          <Skeleton className="h-3 w-full rounded-[2px]" />
        </div>
      ))}
    </div>
  </div>
)

export const Dashboard = () => {
  const [days, setDays] = useState(14)
  const [row, setRow] = useState<RaRecord | null>(null)
  const { data: config } = useQuery({
    queryKey: ["config"],
    queryFn: () => apiGet<{ vault_expiry_days?: number }>("/config"),
    retry: false,
  })
  const expiryDays = config?.vault_expiry_days
  const { data: stats, error, refetch, isPending } = useQuery({
    queryKey: ["stats", days],
    queryFn: () => apiGet<Stats>(`/stats?days=${days}`),
    placeholderData: (prev) => prev,
    retry: false,
  })
  const {
    data: connectors,
    error: connectorsError,
    refetch: refetchConnectors,
  } = useGetList<Connector>("connectors", undefined, { onError: () => undefined, retry: false })

  const header = (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight text-foreground">Overview</h1>
        <p className="mt-1 max-w-[72ch] text-sm text-text-secondary max-md:line-clamp-2">
          What OSS-DLP caught in Slack and Telegram, and whether the audit trail is intact.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <RangeControl days={days} setDays={setDays} />
        {stats ? (
          <ChainTag ok={stats.chain.ok} rows={stats.chain.rows} firstBad={stats.chain.first_bad_id} checkedAt={stats.chain.checked_at} />
        ) : null}
      </div>
    </div>
  )

  if (error && !stats) {
    return (
      <Page>
        {header}
        <InlineError title="Could not load the overview" error={error} onRetry={() => refetch()} />
      </Page>
    )
  }
  if (isPending || !stats) {
    return (
      <Page>
        {header}
        <DashboardSkeleton />
      </Page>
    )
  }

  const t = stats.totals
  const findings = t.findings ?? t.removed + t.alerted + t.failed
  const prev = stats.previous
  const tools = stats.by_tool ?? []
  const noEarlier = (prev?.findings ?? 0) === 0
  return (
    <Page>
      {!stats.chain.ok ? <ChainBanner firstBad={stats.chain.first_bad_id} /> : null}
      {header}
      <div className="grid grid-cols-12 gap-4 md:gap-6">
        <div
          className={cn(
            "col-span-12 grid grid-cols-2 gap-px overflow-hidden rounded-[2px] border border-border bg-border md:grid-cols-3 xl:grid-cols-5",
            stagger(0),
          )}
        >
          <Kpi
            className="max-md:col-span-2"
            label="Findings"
            tip={`Every key, token or ID caught in the last ${days} days: removed, alerts and failed actions.`}
            value={findings}
            delta={<Delta cur={findings} prev={prev?.findings} days={days} noEarlier={noEarlier} />}
            split={<Split tools={tools} k="findings" />}
          />
          <Kpi
            label="Removed"
            tip="Messages deleted and replaced by a masked notice."
            value={t.removed}
            delta={<Delta cur={t.removed} prev={prev?.removed} days={days} noEarlier={noEarlier} good="up" />}
            split={<Split tools={tools} k="removed" />}
          />
          <Kpi
            label="Alerts"
            tip="Low confidence or alert-only finds, sent to the admin. Nothing was deleted."
            value={t.alerted}
            delta={<Delta cur={t.alerted} prev={prev?.alerted} days={days} noEarlier={noEarlier} />}
            split={<Split tools={tools} k="alerted" />}
          />
          <Kpi
            label="Failed actions"
            tip="Deletes or alerts that Slack or Telegram refused. Click to see them in the audit log."
            value={t.failed}
            bad={t.failed > 0}
            to={`/audit?filter=${encodeURIComponent(JSON.stringify({ result: "delete_failed" }))}`}
            delta={<Delta cur={t.failed} prev={prev?.failed} days={days} noEarlier={noEarlier} good="down" />}
            split={<Split tools={tools} k="failed" />}
          />
          <Kpi
            label="In the vault"
            tip="Encrypted originals of removed messages, purged after they expire. Current count."
            value={t.vault_entries}
            delta={
              <span className="text-xs font-medium text-muted-foreground">
                {expiryDays ? `Encrypted, purged after ${expiryDays} days` : "Encrypted, purged when they expire"}
              </span>
            }
          />
        </div>

        <Panel className={cn("col-span-12 xl:col-span-8", stagger(1))}>
          <SectionTitle title="Findings per day" caption={`Last ${days} days, IST`} />
          <Chart data={stats.by_day} days={days} />
        </Panel>
        <Panel className={cn("col-span-12 xl:col-span-4", stagger(1))}>
          <SectionTitle title="Connectors" caption={`Findings in the last ${days} days`} />
          {connectorsError ? (
            <InlineError title="Could not load connectors" error={connectorsError} onRetry={() => refetchConnectors()} />
          ) : (
            <ConnectorsMini connectors={connectors} tools={tools} />
          )}
        </Panel>

        <Panel className={cn("col-span-12 xl:col-span-4", stagger(2))}>
          <SectionTitle title="What leaked" caption={`Last ${days} days`} />
          <ByType data={stats.by_entity_type} />
        </Panel>
        <Panel className={cn("col-span-12 xl:col-span-8", stagger(3))}>
          <SectionTitle
            title="Recent findings"
            right={
              <LinkBase to="/findings" className="inline-flex min-h-8 items-center text-sm font-medium text-foreground underline underline-offset-2 hover:no-underline max-md:min-h-11">
                View all findings
              </LinkBase>
            }
          />
          <Recent rows={stats.latest} onOpen={setRow} />
        </Panel>
      </div>
      <DetailSheet open={!!row} onClose={() => setRow(null)} title="Finding" subtitle={row ? formatTs(row.ts) : undefined}>
        {row ? <FindingDetail r={row} /> : null}
      </DetailSheet>
    </Page>
  )
}


