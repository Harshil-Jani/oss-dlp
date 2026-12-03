import { useEffect, useState, type ReactNode } from "react"
import { LinkBase, useListContext, useNotify, useRefresh, type RaRecord } from "ra-core"
import { Archive, Info, SearchX } from "lucide-react"
import { DataTable, List } from "@/components/admin"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Drawer, DrawerContent, DrawerFooter, DrawerHeader, DrawerTitle } from "@/components/ui/drawer"
import { Textarea } from "@/components/ui/textarea"
import { Label } from "@/components/ui/label"
import { EmptyState, EntityTag, KV, Mono, Page, PageHeader, ToolBadge, Where, Who } from "@/components/common"
import { ClearFilters, DetailSheet, MobileRow, hasActiveFilters } from "@/components/lists"
import { useIsMobile } from "@/hooks/use-mobile"
import { Clip } from "@/pages/findings"
import { REASON_MIN, apiPost, errorMessage, formatTs } from "@/lib/api"
import { cn } from "@/lib/utils"

type Mode = "unlock" | "restore"
const QUICK = ["Incident investigation", "Checking a false positive", "Author asked for it"]
const HIDE_AFTER = 60

/** Modal on desktop, bottom sheet on phones; same content. */
const Shell = ({
  open,
  onClose,
  title,
  children,
  footer,
}: {
  open: boolean
  onClose: () => void
  title: string
  children: ReactNode
  footer: ReactNode
}) => {
  const mobile = useIsMobile()
  if (mobile) {
    return (
      <Drawer open={open} onOpenChange={(o) => !o && onClose()}>
        <DrawerContent className="rounded-none">
          <DrawerHeader className="px-4 text-left">
            <DrawerTitle className="text-base font-semibold">{title}</DrawerTitle>
          </DrawerHeader>
          <div className="max-h-[60vh] overflow-y-auto px-4">{children}</div>
          <DrawerFooter className="px-4 [&_button]:h-11 [&_button]:w-full">{footer}</DrawerFooter>
        </DrawerContent>
      </Drawer>
    )
  }
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="gap-5 rounded-[2px] border border-border shadow-none ring-0 sm:max-w-[520px]">
        <DialogHeader>
          <DialogTitle className="text-base font-semibold">{title}</DialogTitle>
        </DialogHeader>
        {children}
        <DialogFooter className="gap-2">{footer}</DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

const EntrySummary = ({ r }: { r: RaRecord }) => (
  <div className="space-y-1.5 rounded-[2px] border border-border p-3 text-sm">
    <div className="flex flex-wrap gap-1.5">
      {(r.entity_types as string[] | undefined)?.map((t) => <EntityTag key={t} type={t} />)}
    </div>
    <div className="flex flex-wrap items-center gap-x-2 text-text-secondary">
      <ToolBadge tool={r.tool} iconOnly />
      <Where r={r} />
      <span aria-hidden>·</span>
      <span>
        by <Who r={r} />
      </span>
    </div>
    <div className="text-text-secondary">Removed {formatTs(r.created_at, { relativeDay: false })}</div>
    <div className="text-xs text-muted-foreground">
      Vault ID <Mono className="text-xs">{String(r.id)}</Mono>
    </div>
  </div>
)

const ReasonDialog = ({ mode, record, onClose }: { mode: Mode; record: RaRecord; onClose: () => void }) => {
  const notify = useNotify()
  const refresh = useRefresh()
  const [reason, setReason] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [text, setText] = useState<string | null>(null)
  const [accessId, setAccessId] = useState<number | null>(null)
  const [left, setLeft] = useState(HIDE_AFTER)

  const close = () => {
    // The original is only ever held in this component's state; drop it on close.
    setText(null)
    setReason("")
    onClose()
  }

  useEffect(() => {
    if (text === null) return
    const t = setInterval(() => setLeft((s) => s - 1), 1000)
    return () => clearInterval(t)
  }, [text])
  useEffect(() => {
    if (text !== null && left <= 0) close()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [left, text])

  const n = reason.trim().length
  const ok = n >= REASON_MIN
  const submit = async () => {
    if (!ok) {
      setError(`Give a reason of at least ${REASON_MIN} characters.`)
      return
    }
    setBusy(true)
    setError(null)
    try {
      if (mode === "unlock") {
        const r = await apiPost<{ text: string; access_id?: number | null }>(`/vault/${record.id}/unlock`, {
          reason: reason.trim(),
        })
        setAccessId(r.access_id ?? null)
        setLeft(HIDE_AFTER)
        setText(r.text)
      } else {
        const r = await apiPost<{ access_id?: number | null }>(`/vault/${record.id}/restore`, { reason: reason.trim() })
        notify(
          r.access_id
            ? `Sent privately to the author by DM. Recorded as access event #${r.access_id}.`
            : "Sent privately to the author by DM.",
          { type: "success" },
        )
        refresh()
        close()
      }
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  if (text !== null) {
    return (
      <Shell
        open
        onClose={close}
        title="Original message"
        footer={
          <Button onClick={close} className="h-9 px-3">
            Hide now
          </Button>
        }
      >
        <pre className="max-h-64 overflow-auto rounded-[2px] border border-border bg-canvas p-3 font-mono text-[13px] break-all whitespace-pre-wrap text-foreground">
          {text}
        </pre>
        <p className="text-xs text-muted-foreground" aria-live="polite">
          Hides in {left} s.{" "}
          {accessId ? (
            <>
              Recorded as{" "}
              <LinkBase
                to={`/access?filter=${encodeURIComponent(JSON.stringify({ id: accessId }))}`}
                className="font-medium text-foreground underline underline-offset-2"
                onClick={close}
              >
                access event #{accessId}
              </LinkBase>
              .
            </>
          ) : (
            "Recorded in the Access log."
          )}
        </p>
      </Shell>
    )
  }

  return (
    <Shell
      open
      onClose={close}
      title={mode === "unlock" ? "Unlock this original?" : "Send this original back to its author?"}
      footer={
        <>
          <Button variant="outline" onClick={close} className="h-9 px-3">
            Cancel
          </Button>
          <Button onClick={submit} disabled={busy || !ok} className="h-9 px-3">
            {busy ? "Working" : mode === "unlock" ? "Unlock and record" : "Send to author and record"}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <EntrySummary r={record} />
        <div className="flex gap-2 rounded-[2px] border border-info-line bg-info-soft p-3 text-sm text-info">
          <Info className="mt-0.5 size-4 shrink-0" strokeWidth={1.75} />
          <p>
            {mode === "unlock"
              ? "This is recorded in the Access log as Dashboard admin, with your reason and the time. Auditors can see it. The original is shown once, here only."
              : "The bot sends the original privately to its author by DM. It is never reposted in the channel. This is recorded in the Access log with your reason."}
          </p>
        </div>
        <div className="grid gap-2">
          <Label htmlFor="reason" className="text-[13px] font-medium">
            Reason
          </Label>
          <div className="flex flex-wrap gap-1.5">
            {QUICK.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => {
                  setReason(q)
                  setError(null)
                }}
                className="h-7 rounded-[2px] border border-border px-2 text-xs text-foreground hover:bg-canvas max-md:min-h-11"
              >
                {q}
              </button>
            ))}
          </div>
          <Textarea
            id="reason"
            value={reason}
            aria-invalid={!!error}
            aria-describedby="reason-help"
            onChange={(e) => {
              setReason(e.target.value)
              setError(null)
            }}
            placeholder="e.g. INC-42, checking what was shared"
            rows={3}
            className="rounded-[2px]"
          />
          <div id="reason-help" className="flex justify-between gap-4 text-xs font-medium text-muted-foreground">
            <span>At least {REASON_MIN} characters. Name the ticket or incident if there is one.</span>
            <span className={cn("tabular-nums", ok && "text-ok")}>
              {Math.min(n, REASON_MIN)}/{REASON_MIN}
            </span>
          </div>
          {error ? <p className="text-[13px] text-bad">{error}</p> : null}
        </div>
      </div>
    </Shell>
  )
}

const RowActions = ({ record, onAct }: { record: RaRecord; onAct: (m: Mode) => void }) => (
  <div className="flex items-center justify-end gap-2" onClick={(e) => e.stopPropagation()}>
    <Button variant="outline" size="sm" className="h-8 px-3" onClick={() => onAct("unlock")}>
      Unlock
    </Button>
    {record.tool === "slack" ? (
      <Button variant="ghost" size="sm" className="h-8 px-3" onClick={() => onAct("restore")}>
        Restore
      </Button>
    ) : (
      <span className="min-w-[150px] text-xs whitespace-nowrap text-muted-foreground">Restore: Slack only</span>
    )}
  </div>
)

const VaultEmpty = () => {
  const { filterValues } = useListContext()
  return (
    <div className="rounded-[2px] border border-border">
      {hasActiveFilters(filterValues) ? (
        <EmptyState icon={SearchX} title="No vault entries match these filters" action={<ClearFilters />} />
      ) : (
        <EmptyState
          icon={Archive}
          title="Vault is empty"
          body="Removed originals are kept encrypted here for 7 days, then purged."
        />
      )}
    </div>
  )
}

export const VaultList = () => {
  const [act, setAct] = useState<{ mode: Mode; record: RaRecord } | null>(null)
  const [row, setRow] = useState<RaRecord | null>(null)
  return (
    <Page>
      <PageHeader
        title="Vault"
        description="Removed originals, encrypted. Only metadata is listed. Unlocking needs a reason and is recorded."
        how={
          <p>
            Originals are encrypted with AES-256-GCM. Unlock shows one once, in a dialog, after you give a reason.
            Restore sends it back to its author by DM from the bot (Slack only for now). Both are written to the Access
            log. Entries are purged automatically when they expire.
          </p>
        }
      />
      <List
        resource="vault"
        title={false}
        disableBreadcrumb
        actions={false}
        sort={{ field: "created_at", order: "DESC" }}
        perPage={25}
        queryOptions={{ onError: () => undefined }}
      >
        <DataTable
          bulkActionButtons={false}
          errorTitle="Could not load the vault"
          empty={<VaultEmpty />}
          rowClick={(_id, _res, record) => {
            setRow(record)
            return false
          }}
          mobileRow={(r, open) => (
            <MobileRow
              onOpen={open}
              top={(r.entity_types as string[]).map((t) => <EntityTag key={t} type={t} />)}
              right={formatTs(r.created_at)}
              meta={
                <>
                  <ToolBadge tool={r.tool} iconOnly />
                  <Where r={r} />
                  <span aria-hidden>·</span>
                  <Who r={r} />
                </>
              }
            />
          )}
        >
          <DataTable.Col
            source="created_at"
            label="Removed"
            render={(r) => <span className="whitespace-nowrap tabular-nums text-text-secondary">{formatTs(r.created_at)}</span>}
          />
          <DataTable.Col
            source="entity_types"
            label="Contained"
            disableSort
            render={(r) => (
              <div className="flex flex-wrap gap-1">
                {(r.entity_types as string[]).map((t) => (
                  <EntityTag key={t} type={t} />
                ))}
              </div>
            )}
          />
          <DataTable.Col source="tool" label="Tool" disableSort render={(r) => <ToolBadge tool={r.tool} />} />
          <DataTable.Col source="channel" label="Where" render={(r) => <Clip w={130}><Where r={r} /></Clip>} />
          <DataTable.Col source="user" label="Author" render={(r) => <Clip w={130}><Who r={r} /></Clip>} />
          <DataTable.Col
            source="expires_at"
            label="Expires"
            render={(r) => <span className="whitespace-nowrap tabular-nums text-text-secondary">{formatTs(r.expires_at)}</span>}
          />
          <DataTable.Col source="id" label="Vault ID" disableSort className="hidden 2xl:table-cell" render={(r) => <Mono>{String(r.id).slice(0, 8)}</Mono>} />
          <DataTable.Col
            label=""
            disableSort
            render={(r) => <RowActions record={r} onAct={(mode) => setAct({ mode, record: r })} />}
          />
        </DataTable>
      </List>
      <DetailSheet
        open={!!row}
        onClose={() => setRow(null)}
        title="Vault entry"
        subtitle={row ? `Removed ${formatTs(row.created_at)}` : undefined}
      >
        {row ? (
          <div>
            <KV label="Contained">
              <div className="flex flex-wrap gap-1">
                {(row.entity_types as string[]).map((t) => (
                  <EntityTag key={t} type={t} />
                ))}
              </div>
            </KV>
            <KV label="Tool">
              <ToolBadge tool={row.tool} />
            </KV>
            <KV label="Where">
              <Where r={row} />
            </KV>
            <KV label="Author">
              <Who r={row} />
            </KV>
            <KV label="Removed">{formatTs(row.created_at, { relativeDay: false })}</KV>
            <KV label="Expires">{formatTs(row.expires_at, { relativeDay: false })}</KV>
            <KV label="Vault ID">
              <Mono className="break-all">{String(row.id)}</Mono>
            </KV>
            <div className="flex flex-col gap-2 pt-4 sm:flex-row">
              <Button
                variant="outline"
                className="h-11 sm:h-9 sm:px-3"
                onClick={() => {
                  setAct({ mode: "unlock", record: row })
                  setRow(null)
                }}
              >
                Unlock
              </Button>
              {row.tool === "slack" ? (
                <Button
                  variant="ghost"
                  className="h-11 sm:h-9 sm:px-3"
                  onClick={() => {
                    setAct({ mode: "restore", record: row })
                    setRow(null)
                  }}
                >
                  Restore to author
                </Button>
              ) : (
                <span className="self-center text-xs text-muted-foreground">Restore: Slack only</span>
              )}
            </div>
          </div>
        ) : null}
      </DetailSheet>
      {act ? <ReasonDialog mode={act.mode} record={act.record} onClose={() => setAct(null)} /> : null}
    </Page>
  )
}
