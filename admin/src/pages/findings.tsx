import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { LinkBase, useListContext, type RaRecord } from "ra-core"
import { SearchX, ShieldAlert } from "lucide-react"
import { DataTable, DateInput, List, SearchInput, SelectInput, TextInput } from "@/components/admin"
import {
  ChainBanner,
  ChainTag,
  CopyButton,
  EmptyState,
  EntityTag,
  FindingStatus,
  KV,
  Mono,
  Page,
  PageHeader,
  ToolBadge,
  Where,
  Who,
} from "@/components/common"
import {
  ClearFilters,
  DetailSheet,
  ExportCsv,
  LinkButton,
  ListToolbar,
  MobileRow,
  ToolSwitch,
  TypeChips,
  hasActiveFilters,
} from "@/components/lists"
import { apiGet, formatTs } from "@/lib/api"

const rareFilters = [
  <SearchInput key="q" source="q" alwaysOn placeholder="Search values, people, channels" />,
  <TextInput key="channel" source="channel" label="Channel ID" />,
  <TextInput key="user" source="user" label="User ID" />,
  <DateInput key="date_gte" source="date_gte" label="From" />,
  <DateInput key="date_lte" source="date_lte" label="To" />,
]

const auditFilters = [
  ...rareFilters,
  <SelectInput
    key="result"
    source="result"
    label="Result"
    choices={[
      { id: "ok", name: "Done" },
      { id: "delete_failed", name: "Failed: delete refused" },
      { id: "failed", name: "Failed: alert not sent" },
    ]}
  />,
]

/** Long names are cut with an ellipsis; the full value is in the row's side panel. */
export const Clip = ({ children, w = 150 }: { children: React.ReactNode; w?: number }) => (
  <span className="block truncate" style={{ maxWidth: w }}>
    {children}
  </span>
)

const Time = ({ ts }: { ts?: string | null }) => (
  <span className="whitespace-nowrap tabular-nums text-text-secondary">{formatTs(ts)}</span>
)

const vaultIdOf = (detail?: string | null) => {
  const m = typeof detail === "string" ? detail.match(/vault:([A-Za-z0-9_-]+)/) : null
  return m ? m[1] : null
}

/** Every field of a detection row, including the full detail and fingerprint. */
export const FindingDetail = ({ r }: { r: RaRecord }) => {
  const vid = vaultIdOf(r.detail)
  return (
    <div>
      <KV label="Status">
        <FindingStatus action={r.action} result={r.result} />
      </KV>
      <KV label="Time">
        <span className="tabular-nums">{formatTs(r.ts, { relativeDay: false })}</span>
      </KV>
      <KV label="Type">
        <EntityTag type={r.entity_type} />
      </KV>
      <KV label="Value" hint="Masked. The raw value is never stored.">
        <Mono className="break-all">{r.masked_snippet}</Mono>
      </KV>
      <KV label="Tool">
        <ToolBadge tool={r.tool} />
      </KV>
      <KV label="Where">
        <Where r={r} />
      </KV>
      <KV label="Who">
        <Who r={r} />
      </KV>
      {r.workspace ? (
        <KV label="Workspace">
          <span>{r.workspace_name ?? r.workspace}</span>
        </KV>
      ) : null}
      <KV label="Audit row">
        <span className="tabular-nums">#{r.id}</span>
      </KV>
      {r.detail ? (
        <KV label="Detail">
          <span className="break-words whitespace-pre-wrap">{r.detail}</span>
        </KV>
      ) : null}
      {r.fingerprint ? (
        <KV label="Fingerprint" hint="Keyed hash of the raw value. Same value, same fingerprint.">
          <div className="flex items-start gap-2">
            <Mono className="min-w-0 flex-1 text-xs break-all">{r.fingerprint}</Mono>
            <CopyButton value={String(r.fingerprint)} />
          </div>
        </KV>
      ) : null}
      {vid ? (
        <div className="pt-4">
          <LinkBase
            to={`/vault?filter=${encodeURIComponent(JSON.stringify({ id: vid }))}`}
            className="inline-flex min-h-8 items-center text-sm font-medium text-foreground underline underline-offset-2 hover:no-underline max-md:min-h-11"
          >
            View vault entry
          </LinkBase>
        </div>
      ) : null}
    </div>
  )
}

const FindingsEmpty = ({ noun = "findings" }: { noun?: string }) => {
  const { filterValues } = useListContext()
  if (hasActiveFilters(filterValues)) {
    return (
      <div className="rounded-[2px] border border-border">
        <EmptyState
          icon={SearchX}
          title={`No ${noun} match these filters`}
          body="Try another type or tool, or clear the filters to see everything."
          action={<ClearFilters />}
        />
      </div>
    )
  }
  return (
    <div className="rounded-[2px] border border-border">
      <EmptyState
        icon={ShieldAlert}
        title="No leaks caught yet"
        body="When someone posts a key, token, PAN or Aadhaar in a covered Slack channel or Telegram group, it shows up here within seconds."
        action={<LinkButton to="/connectors">Check connectors</LinkButton>}
      />
    </div>
  )
}

const findingMobileRow = (r: RaRecord, open: () => void) => (
  <MobileRow
    onOpen={open}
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
)

export const FindingList = () => {
  const [row, setRow] = useState<RaRecord | null>(null)
  return (
    <Page>
      <PageHeader
        title="Findings"
        description="Every key, token or ID number caught in Slack or Telegram. Values are masked; raw values are never stored."
        how={
          <p>
            A finding is removed when it is high confidence in a channel set to remove (or in the admin's own DM), and
            sent to the admin as an alert otherwise. If the tool refuses the delete or the alert, the row says Failed.
            Click a row to see every field, including the fingerprint and the vault entry.
          </p>
        }
      />
      <List
        resource="findings"
        title={false}
        disableBreadcrumb
        filters={rareFilters}
        actions={
          <ListToolbar>
            <ToolSwitch resource="findings" />
          </ListToolbar>
        }
        sort={{ field: "id", order: "DESC" }}
        perPage={25}
        queryOptions={{ onError: () => undefined }}
      >
        <ExportCsv base="/api/audit/export.csv" />
        <TypeChips resource="findings" />
        <DataTable
          bulkActionButtons={false}
          errorTitle="Could not load findings"
          empty={<FindingsEmpty />}
          rowClick={(_id, _res, record) => {
            setRow(record)
            return false
          }}
          mobileRow={findingMobileRow}
        >
          <DataTable.Col source="ts" label="Time" render={(r) => <Time ts={r.ts} />} />
          <DataTable.Col source="entity_type" label="Type" render={(r) => <EntityTag type={r.entity_type} />} />
          <DataTable.Col source="masked_snippet" label="Value" disableSort render={(r) => <Mono className="block max-w-[220px] truncate" >{r.masked_snippet}</Mono>} />
          <DataTable.Col source="action" label="Status" render={(r) => <FindingStatus action={r.action} result={r.result} />} />
          <DataTable.Col source="tool" label="Tool" disableSort render={(r) => <ToolBadge tool={r.tool} />} />
          <DataTable.Col source="channel" label="Where" render={(r) => <Clip><Where r={r} /></Clip>} />
          <DataTable.Col source="user" label="Who" render={(r) => <Clip><Who r={r} /></Clip>} />
        </DataTable>
      </List>
      <DetailSheet open={!!row} onClose={() => setRow(null)} title="Finding" subtitle={row ? formatTs(row.ts) : undefined}>
        {row ? <FindingDetail r={row} /> : null}
      </DetailSheet>
    </Page>
  )
}

type Chain = { ok: boolean; rows: number; first_bad_id: number | null }

export const useChain = (path: string) =>
  useQuery({ queryKey: ["chain", path], queryFn: () => apiGet<Chain>(path), retry: false })

const AuditChain = () => {
  const { data } = useChain("/audit/verify")
  return data ? <ChainTag ok={data.ok} rows={data.rows} firstBad={data.first_bad_id} /> : null
}

const auditMobileRow = (r: RaRecord, open: () => void) => (
  <MobileRow
    onOpen={open}
    top={
      <>
        <span className="text-xs tabular-nums text-muted-foreground">#{r.id}</span>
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
)

export const AuditList = () => {
  const [row, setRow] = useState<RaRecord | null>(null)
  const { data: chain } = useChain("/audit/verify")
  return (
    <Page>
      {chain && !chain.ok ? <ChainBanner firstBad={chain.first_bad_id} /> : null}
      <PageHeader
        title="Audit log"
        description="Every removal and alert, including failed actions. Append-only and hash-chained."
        actions={<AuditChain />}
        how={
          <p>
            Each row's hash covers the row before it, so changing or deleting any row breaks the chain from that point
            and the status above turns red. Who unlocked or restored an original is in the Access log, which has its own
            chain.
          </p>
        }
      />
      <List
        resource="audit"
        title={false}
        disableBreadcrumb
        filters={auditFilters}
        actions={
          <ListToolbar>
            <ToolSwitch resource="audit" />
          </ListToolbar>
        }
        sort={{ field: "id", order: "DESC" }}
        perPage={25}
        queryOptions={{ onError: () => undefined }}
      >
        <ExportCsv base="/api/audit/export.csv" />
        <TypeChips resource="audit" />
        <DataTable
          bulkActionButtons={false}
          errorTitle="Could not load the audit log"
          empty={<FindingsEmpty noun="audit rows" />}
          rowClick={(_id, _res, record) => {
            setRow(record)
            return false
          }}
          mobileRow={auditMobileRow}
        >
          <DataTable.Col
            source="id"
            label="#"
            headerClassName="text-right"
            cellClassName="text-right"
            render={(r) => <span className="text-xs tabular-nums text-muted-foreground">{r.id}</span>}
          />
          <DataTable.Col source="ts" label="Time" render={(r) => <Time ts={r.ts} />} />
          <DataTable.Col source="action" label="Status" render={(r) => <FindingStatus action={r.action} result={r.result} />} />
          <DataTable.Col source="entity_type" label="Type" render={(r) => <EntityTag type={r.entity_type} />} />
          <DataTable.Col source="masked_snippet" label="Value" disableSort render={(r) => (r.masked_snippet ? <Mono className="block max-w-[200px] truncate">{r.masked_snippet}</Mono> : null)} />
          <DataTable.Col source="tool" label="Tool" disableSort render={(r) => <ToolBadge tool={r.tool} iconOnly />} />
          <DataTable.Col source="channel" label="Where" render={(r) => <Clip><Where r={r} /></Clip>} />
          <DataTable.Col source="user" label="Who" render={(r) => <Clip><Who r={r} /></Clip>} />
          <DataTable.Col
            source="detail"
            label="Detail"
            disableSort
            className="hidden 2xl:table-cell"
            render={(r) => (
              <span className="block max-w-[240px] truncate text-text-secondary" title={r.detail ?? ""}>
                {r.detail}
              </span>
            )}
          />
        </DataTable>
      </List>
      <DetailSheet
        open={!!row}
        onClose={() => setRow(null)}
        title={row ? `Audit row #${row.id}` : "Audit row"}
        subtitle={row ? formatTs(row.ts) : undefined}
      >
        {row ? <FindingDetail r={row} /> : null}
      </DetailSheet>
    </Page>
  )
}

