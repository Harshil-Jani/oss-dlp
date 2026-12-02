import { useEffect, useState } from "react"
import { useListContext } from "ra-core"
import { DataTable, DateInput, FilterButton, List, SearchInput, SelectInput, TextInput } from "@/components/admin"
import { Button } from "@/components/ui/button"
import { ActionBadge, ChainStatus, EntityBadge, Mono, PageHeader, ResultBadge } from "@/components/common"
import { ENTITY_LABELS, apiGet, formatTs } from "@/lib/api"

const entityChoices = Object.entries(ENTITY_LABELS).map(([id, name]) => ({ id, name }))

const commonFilters = [
  <SearchInput key="q" source="q" alwaysOn placeholder="Search" />,
  <SelectInput key="entity_type" source="entity_type" label="Type" choices={entityChoices} />,
  <TextInput key="channel" source="channel" label="Channel ID" />,
  <TextInput key="user" source="user" label="User ID" />,
  <DateInput key="date_gte" source="date_gte" label="From" />,
  <DateInput key="date_lte" source="date_lte" label="To" />,
]

const findingFilters = [
  ...commonFilters,
  <SelectInput
    key="action"
    source="action"
    label="Action"
    choices={[
      { id: "remove", name: "Removed" },
      { id: "alert", name: "Alert" },
    ]}
  />,
]

const auditFilters = [
  ...commonFilters,
  <SelectInput
    key="action"
    source="action"
    label="Action"
    choices={[
      { id: "remove", name: "Removed" },
      { id: "alert", name: "Alert" },
      { id: "vault_unlock", name: "Vault unlock" },
      { id: "restore", name: "Restore" },
      { id: "vault_purge", name: "Vault purge" },
      { id: "admin_login", name: "Admin login" },
    ]}
  />,
]

const ExportCsv = ({ findingsOnly }: { findingsOnly: boolean }) => {
  const { filterValues } = useListContext()
  const filter: Record<string, unknown> = { ...filterValues }
  if (findingsOnly && !filter.action) filter.action = ["remove", "alert"]
  const href = `/api/audit/export.csv?filter=${encodeURIComponent(JSON.stringify(filter))}`
  return (
    <Button variant="outline" size="sm" render={<a href={href} download />}>
      Export CSV
    </Button>
  )
}

const Toolbar = ({ findingsOnly }: { findingsOnly: boolean }) => (
  <div className="flex items-center gap-2">
    <FilterButton />
    <ExportCsv findingsOnly={findingsOnly} />
  </div>
)

export const FindingList = () => (
  <div className="mx-auto w-full max-w-7xl">
    <PageHeader
      title="Findings"
      description="Every secret or ID number found in Slack: removed (high confidence in an auto channel or the admin's own DM) or sent to the admin as an alert. Values are masked; raw values are never stored."
    />
    <List
      resource="findings"
      title={false}
      disableBreadcrumb
      filters={findingFilters}
      actions={<Toolbar findingsOnly />}
      sort={{ field: "id", order: "DESC" }}
      perPage={25}
    >
      <DataTable rowClick={false} bulkActionButtons={false}>
        <DataTable.Col source="ts" label="When" render={(r) => <span className="whitespace-nowrap text-muted-foreground">{formatTs(r.ts)}</span>} />
        <DataTable.Col source="entity_type" label="Type" render={(r) => <EntityBadge type={r.entity_type} />} />
        <DataTable.Col source="masked_snippet" label="Value" disableSort render={(r) => <Mono>{r.masked_snippet}</Mono>} />
        <DataTable.Col source="action" label="Action" render={(r) => <ActionBadge action={r.action} />} />
        <DataTable.Col source="result" label="Result" render={(r) => <ResultBadge result={r.result} />} />
        <DataTable.Col source="channel" label="Where" render={(r) => <span className="font-mono text-xs">{r.channel}</span>} />
        <DataTable.Col source="user" label="Who" render={(r) => <span className="font-mono text-xs">{r.user}</span>} />
      </DataTable>
    </List>
  </div>
)

const AuditChain = () => {
  const [s, setS] = useState<{ ok: boolean; rows: number; first_bad_id: number | null } | null>(null)
  useEffect(() => {
    apiGet<{ ok: boolean; rows: number; first_bad_id: number | null }>("/audit/verify").then(setS).catch(() => setS(null))
  }, [])
  return s ? <ChainStatus ok={s.ok} rows={s.rows} firstBad={s.first_bad_id} /> : null
}

export const AuditList = () => (
  <div className="mx-auto w-full max-w-7xl">
    <PageHeader
      title="Audit log"
      description="Append-only and hash-chained: each row stores the hash of the one before, so any change is detected. Includes removals, alerts, vault unlocks, restores, purges and admin logins."
      actions={<AuditChain />}
    />
    <List
      resource="audit"
      title={false}
      disableBreadcrumb
      filters={auditFilters}
      actions={<Toolbar findingsOnly={false} />}
      sort={{ field: "id", order: "DESC" }}
      perPage={25}
    >
      <DataTable rowClick={false} bulkActionButtons={false}>
        <DataTable.Col source="id" label="#" render={(r) => <span className="tabular-nums text-muted-foreground">{r.id}</span>} />
        <DataTable.Col source="ts" label="When" render={(r) => <span className="whitespace-nowrap text-muted-foreground">{formatTs(r.ts)}</span>} />
        <DataTable.Col source="action" label="Action" render={(r) => <ActionBadge action={r.action} />} />
        <DataTable.Col source="result" label="Result" render={(r) => <ResultBadge result={r.result} />} />
        <DataTable.Col source="entity_type" label="Type" render={(r) => <EntityBadge type={r.entity_type} />} />
        <DataTable.Col source="masked_snippet" label="Value" disableSort render={(r) => (r.masked_snippet ? <Mono>{r.masked_snippet}</Mono> : null)} />
        <DataTable.Col source="channel" label="Where" render={(r) => <span className="font-mono text-xs">{r.channel}</span>} />
        <DataTable.Col source="user" label="Who" render={(r) => <span className="font-mono text-xs">{r.user}</span>} />
        <DataTable.Col source="detail" label="Detail" disableSort render={(r) => <span className="block max-w-[180px] truncate text-xs text-muted-foreground" title={r.detail ?? ""}>{r.detail}</span>} />
        <DataTable.Col source="fingerprint" label="Fingerprint" disableSort render={(r) => (r.fingerprint ? <span className="font-mono text-xs text-muted-foreground" title={r.fingerprint}>{String(r.fingerprint).slice(0, 8)}</span> : null)} />
      </DataTable>
    </List>
  </div>
)
