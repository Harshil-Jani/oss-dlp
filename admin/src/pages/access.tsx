import { useState } from "react"
import { useListContext, type RaRecord } from "ra-core"
import { KeyRound, SearchX } from "lucide-react"
import { DataTable, DateInput, List, SearchInput, SelectInput, TextInput } from "@/components/admin"
import {
  ChainBanner,
  ChainTag,
  EmptyState,
  KV,
  Mono,
  Page,
  PageHeader,
  StatusTag,
  accessStatus,
} from "@/components/common"
import { ClearFilters, DetailSheet, ExportCsv, ListToolbar, MobileRow, hasActiveFilters } from "@/components/lists"
import { useChain } from "@/pages/findings"
import { formatTs } from "@/lib/api"

const EVENTS = ["admin_login", "admin_lockout", "vault_unlock", "restore", "vault_purge"]

const filters = [
  <SearchInput key="q" source="q" alwaysOn placeholder="Search actor, reason" />,
  <SelectInput
    key="action"
    source="action"
    label="Event"
    choices={EVENTS.map((id) => ({ id, name: accessStatus(id, "ok").label }))}
  />,
  <TextInput key="actor" source="actor" label="Actor" />,
  <DateInput key="date_gte" source="date_gte" label="From" />,
  <DateInput key="date_lte" source="date_lte" label="To" />,
]

const Actor = ({ actor }: { actor?: string | null }) =>
  actor === "dashboard-admin" ? (
    <span>Dashboard admin</span>
  ) : actor === "system" ? (
    <span>System</span>
  ) : (
    <span className="font-mono text-[13px]">{actor}</span>
  )

const Event = ({ r }: { r: RaRecord }) => {
  const s = accessStatus(r.action, r.result)
  return <StatusTag tone={s.tone} label={s.label} />
}

const vaultShort = (t?: string | null) => (t ? String(t).replace("vault:", "").slice(0, 8) : "")

const AccessEmpty = () => {
  const { filterValues } = useListContext()
  return (
    <div className="rounded-[2px] border border-border">
      {hasActiveFilters(filterValues) ? (
        <EmptyState icon={SearchX} title="No access events match these filters" action={<ClearFilters />} />
      ) : (
        <EmptyState
          icon={KeyRound}
          title="No access events"
          body="Unlocks, restores, failed logins and purges will be listed here."
        />
      )}
    </div>
  )
}

export const AccessList = () => {
  const [row, setRow] = useState<RaRecord | null>(null)
  const { data: chain } = useChain("/access/verify")
  return (
    <Page>
      {chain && !chain.ok ? <ChainBanner what="Access log chain" firstBad={chain.first_bad_id} /> : null}
      <PageHeader
        title="Access log"
        description="Who touched removed originals, and who failed to get in. Hash-chained, kept apart from detections."
        actions={
          chain ? <ChainTag label="Access chain" ok={chain.ok} rows={chain.rows} firstBad={chain.first_bad_id} /> : null
        }
        how={
          <p>
            Failed logins, lockouts, vault unlocks and restores (with the reason given), and automatic purges are
            written here. Successful logins are not recorded. The log has its own hash chain, so a change to any row is
            detected.
          </p>
        }
      />
      <List
        resource="access"
        title={false}
        disableBreadcrumb
        filters={filters}
        actions={<ListToolbar />}
        sort={{ field: "id", order: "DESC" }}
        perPage={25}
        queryOptions={{ onError: () => undefined }}
      >
        <ExportCsv base="/api/access/export.csv" />
        <DataTable
          bulkActionButtons={false}
          errorTitle="Could not load the access log"
          empty={<AccessEmpty />}
          rowClick={(_id, _res, record) => {
            setRow(record)
            return false
          }}
          mobileRow={(r, open) => (
            <MobileRow
              onOpen={open}
              top={<Event r={r} />}
              right={formatTs(r.ts)}
              meta={
                <>
                  <Actor actor={r.actor} />
                  {r.reason ? <span className="w-full text-foreground">{r.reason}</span> : null}
                </>
              }
            />
          )}
        >
          <DataTable.Col
            source="id"
            label="#"
            headerClassName="text-right"
            cellClassName="text-right"
            render={(r) => <span className="text-xs tabular-nums text-muted-foreground">{r.id}</span>}
          />
          <DataTable.Col
            source="ts"
            label="Time"
            render={(r) => <span className="whitespace-nowrap tabular-nums text-text-secondary">{formatTs(r.ts)}</span>}
          />
          <DataTable.Col source="action" label="Event" render={(r) => <Event r={r} />} />
          <DataTable.Col source="actor" label="Actor" render={(r) => <Actor actor={r.actor} />} />
          <DataTable.Col source="target" label="Vault entry" disableSort render={(r) => (r.target ? <Mono>{vaultShort(r.target)}</Mono> : null)} />
          <DataTable.Col
            source="reason"
            label="Reason"
            disableSort
            render={(r) => (
              <span className="block max-w-[240px] truncate" title={r.reason ?? ""}>
                {r.reason}
              </span>
            )}
          />
          <DataTable.Col
            source="detail"
            label="Detail"
            disableSort
            render={(r) => (
              <span className="block max-w-[200px] truncate text-text-secondary" title={r.detail ?? ""}>
                {r.detail}
              </span>
            )}
          />
        </DataTable>
      </List>
      <DetailSheet
        open={!!row}
        onClose={() => setRow(null)}
        title={row ? `Access event #${row.id}` : "Access event"}
        subtitle={row ? formatTs(row.ts) : undefined}
      >
        {row ? (
          <div>
            <KV label="Event">
              <Event r={row} />
            </KV>
            <KV label="Time">
              <span className="tabular-nums">{formatTs(row.ts, { relativeDay: false })}</span>
            </KV>
            <KV label="Actor">
              <Actor actor={row.actor} />
            </KV>
            {row.target ? (
              <KV label="Vault entry">
                <Mono className="break-all">{String(row.target).replace("vault:", "")}</Mono>
              </KV>
            ) : null}
            {row.reason ? <KV label="Reason">{row.reason}</KV> : null}
            {row.detail ? (
              <KV label="Detail">
                <span className="break-words whitespace-pre-wrap">{row.detail}</span>
              </KV>
            ) : null}
            <KV label="Result">{row.result === "ok" ? "Done" : String(row.result ?? "").replaceAll("_", " ")}</KV>
          </div>
        ) : null}
      </DetailSheet>
    </Page>
  )
}
