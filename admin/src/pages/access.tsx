import { useEffect, useState } from "react"
import { DataTable, DateInput, List, SearchInput, SelectInput, TextInput } from "@/components/admin"
import { Badge } from "@/components/ui/badge"
import { ChainStatus, Mono, PageHeader, ResultBadge } from "@/components/common"
import { apiGet, formatTs } from "@/lib/api"
import { Toolbar } from "@/pages/findings"
import { cn } from "@/lib/utils"

const ACTIONS: Record<string, { label: string; style: string }> = {
  admin_login: { label: "Failed login", style: "bg-red-50 text-red-800 border-red-200" },
  admin_lockout: { label: "Lockout", style: "bg-red-50 text-red-800 border-red-200" },
  vault_unlock: { label: "Vault unlock", style: "bg-sky-50 text-sky-800 border-sky-200" },
  restore: { label: "Restore", style: "bg-sky-50 text-sky-800 border-sky-200" },
  vault_purge: { label: "Vault purge", style: "" },
}

const filters = [
  <SearchInput key="q" source="q" alwaysOn placeholder="Search actor, reason" />,
  <SelectInput
    key="action"
    source="action"
    label="Event"
    choices={Object.entries(ACTIONS).map(([id, v]) => ({ id, name: v.label }))}
  />,
  <TextInput key="actor" source="actor" label="Actor" />,
  <DateInput key="date_gte" source="date_gte" label="From" />,
  <DateInput key="date_lte" source="date_lte" label="To" />,
]

const Actor = ({ actor }: { actor?: string | null }) =>
  actor === "dashboard-admin" ? <span>Dashboard admin</span> : actor === "system" ? <span className="text-muted-foreground">System</span> : <span className="font-mono text-xs">{actor}</span>

const AccessChain = () => {
  const [s, setS] = useState<{ ok: boolean; rows: number; first_bad_id: number | null } | null>(null)
  useEffect(() => {
    apiGet<{ ok: boolean; rows: number; first_bad_id: number | null }>("/access/verify").then(setS).catch(() => setS(null))
  }, [])
  return s ? <ChainStatus label="Access log chain" ok={s.ok} rows={s.rows} firstBad={s.first_bad_id} /> : null
}

export const AccessList = () => (
  <div className="mx-auto w-full max-w-7xl">
    <PageHeader
      title="Access log"
      description="Who touched removed originals, and who failed to get in: failed logins, lockouts, vault unlocks and restores (with the reason given), and automatic purges. Successful logins are not recorded. Kept apart from detections, with its own hash chain."
      actions={<AccessChain />}
    />
    <List resource="access" title={false} disableBreadcrumb filters={filters} actions={<Toolbar exportBase="/api/access/export.csv" />} sort={{ field: "id", order: "DESC" }} perPage={25}>
      <DataTable rowClick={false} bulkActionButtons={false}>
        <DataTable.Col source="ts" label="When" render={(r) => <span className="whitespace-nowrap text-muted-foreground">{formatTs(r.ts)}</span>} />
        <DataTable.Col source="action" label="Event" render={(r) => (
          <Badge variant="outline" className={cn("font-normal", ACTIONS[r.action]?.style)}>{ACTIONS[r.action]?.label ?? r.action}</Badge>
        )} />
        <DataTable.Col source="result" label="Result" render={(r) => <ResultBadge result={r.result} />} />
        <DataTable.Col source="actor" label="Actor" render={(r) => <Actor actor={r.actor} />} />
        <DataTable.Col source="target" label="Vault entry" disableSort render={(r) => (r.target ? <Mono>{String(r.target).replace("vault:", "").slice(0, 8)}</Mono> : null)} />
        <DataTable.Col source="reason" label="Reason" disableSort render={(r) => <span className="block max-w-xs truncate" title={r.reason ?? ""}>{r.reason}</span>} />
        <DataTable.Col source="detail" label="Detail" disableSort render={(r) => <span className="block max-w-[220px] truncate text-xs text-muted-foreground" title={r.detail ?? ""}>{r.detail}</span>} />
      </DataTable>
    </List>
  </div>
)
