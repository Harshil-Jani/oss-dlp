import { useEffect, useState } from "react"
import { LinkBase } from "ra-core"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { ActionBadge, ChainStatus, EntityBadge, Mono, PageHeader, Where, Who } from "@/components/common"
import { apiGet, entityLabel, errorMessage, formatTs } from "@/lib/api"

type Stats = {
  totals: { removed: number; alerted: number; failed: number; vault_entries: number }
  by_entity_type: { entity_type: string; count: number }[]
  by_day: { day: string; removed: number; alerted: number }[]
  latest: {
    id: number
    ts: string
    channel: string
    channel_name?: string | null
    user: string
    user_name?: string | null
    entity_type: string
    action: string
    result: string
    masked_snippet: string
  }[]
  chain: { ok: boolean; rows: number; first_bad_id: number | null }
}

const Stat = ({ label, value, hint }: { label: string; value: number | string; hint?: string }) => (
  <Card>
    <CardHeader>
      <CardDescription>{label}</CardDescription>
      <CardTitle className="text-3xl font-bold tabular-nums">{value}</CardTitle>
      {hint ? <p className="text-xs text-muted-foreground">{hint}</p> : null}
    </CardHeader>
  </Card>
)

const ByDay = ({ data }: { data: Stats["by_day"] }) => {
  const max = Math.max(1, ...data.map((d) => d.removed + d.alerted))
  return (
    <div>
      <div className="flex h-40 items-end gap-1.5">
        {data.map((d) => {
          const total = d.removed + d.alerted
          return (
            <div
              key={d.day}
              className="group relative flex h-full flex-1 flex-col justify-end"
              title={`${d.day}: ${d.removed} removed, ${d.alerted} alerts`}
            >
              <div
                className="w-full rounded-t-sm bg-amber-400"
                style={{ height: `${(d.alerted / max) * 100}%` }}
              />
              <div
                className="w-full bg-slate-800"
                style={{ height: `${(d.removed / max) * 100}%`, borderRadius: d.alerted ? 0 : "2px 2px 0 0" }}
              />
              {total === 0 ? <div className="h-px w-full bg-border" /> : null}
            </div>
          )
        })}
      </div>
      <div className="mt-2 flex justify-between text-xs text-muted-foreground">
        <span>{data[0]?.day.slice(5)}</span>
        <span>{data[data.length - 1]?.day.slice(5)}</span>
      </div>
      <div className="mt-3 flex gap-4 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-slate-800" /> Removed
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-amber-400" /> Alerts
        </span>
      </div>
    </div>
  )
}

const ByEntity = ({ data }: { data: Stats["by_entity_type"] }) => {
  const max = Math.max(1, ...data.map((d) => d.count))
  if (!data.length) return <p className="text-sm text-muted-foreground">Nothing found yet.</p>
  return (
    <ul className="space-y-3">
      {data.map((d) => (
        <li key={d.entity_type} className="text-sm">
          <div className="mb-1 flex justify-between">
            <span>{entityLabel(d.entity_type)}</span>
            <span className="tabular-nums text-muted-foreground">{d.count}</span>
          </div>
          <div className="h-2 rounded-full bg-muted">
            <div className="h-2 rounded-full bg-slate-800" style={{ width: `${(d.count / max) * 100}%` }} />
          </div>
        </li>
      ))}
    </ul>
  )
}

export const Dashboard = () => {
  const [stats, setStats] = useState<Stats | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    apiGet<Stats>("/stats").then(setStats).catch((e) => setError(errorMessage(e)))
  }, [])

  if (error) return <p className="text-sm text-red-700">{error}</p>
  if (!stats) return <p className="text-sm text-muted-foreground">Loading...</p>
  const { totals } = stats
  return (
    <div className="mx-auto w-full max-w-6xl">
      <PageHeader
        title="Overview"
        description="What OSS-DLP found in your work tools, what it removed, and whether the audit trail is intact."
        actions={<ChainStatus ok={stats.chain.ok} rows={stats.chain.rows} firstBad={stats.chain.first_bad_id} />}
      />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Removed" value={totals.removed} hint="Messages deleted and replaced by a masked notice" />
        <Stat label="Alerts" value={totals.alerted} hint="Low confidence or alert-only, sent to the admin" />
        <Stat label="In the vault" value={totals.vault_entries} hint="Encrypted originals, purged after expiry" />
        <Stat label="Failed actions" value={totals.failed} hint="Deletes or alerts the tool refused" />
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Last 14 days</CardTitle>
            <CardDescription>Findings per day (UTC)</CardDescription>
          </CardHeader>
          <CardContent>
            <ByDay data={stats.by_day} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>By type</CardTitle>
            <CardDescription>All time</CardDescription>
          </CardHeader>
          <CardContent>
            <ByEntity data={stats.by_entity_type} />
          </CardContent>
        </Card>
      </div>
      <Card className="mt-4">
        <CardHeader>
          <CardTitle>Latest findings</CardTitle>
          <CardDescription>
            Only masked values are stored. <LinkBase to="/findings" className="underline">See all</LinkBase>
          </CardDescription>
        </CardHeader>
        <CardContent>
          {stats.latest.length === 0 ? (
            <p className="text-sm text-muted-foreground">Nothing found yet.</p>
          ) : (
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-muted-foreground">
                <tr className="border-b">
                  <th className="py-2 font-medium">When</th>
                  <th className="py-2 font-medium">Type</th>
                  <th className="py-2 font-medium">Value</th>
                  <th className="py-2 font-medium">Action</th>
                  <th className="py-2 font-medium">Where</th>
                  <th className="py-2 font-medium">Who</th>
                </tr>
              </thead>
              <tbody>
                {stats.latest.map((r) => (
                  <tr key={r.id} className="border-b last:border-0">
                    <td className="py-2.5 whitespace-nowrap text-muted-foreground">{formatTs(r.ts)}</td>
                    <td className="py-2.5"><EntityBadge type={r.entity_type} /></td>
                    <td className="py-2.5"><Mono>{r.masked_snippet}</Mono></td>
                    <td className="py-2.5"><ActionBadge action={r.action} /></td>
                    <td className="py-2.5"><Where r={r} /></td>
                    <td className="py-2.5"><Who r={r} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
