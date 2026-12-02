import { useState } from "react"
import { useNotify, useRecordContext } from "ra-core"
import { DataTable, List } from "@/components/admin"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Textarea } from "@/components/ui/textarea"
import { Label } from "@/components/ui/label"
import { EntityBadge, Mono, PageHeader, ToolBadge, Where, Who } from "@/components/common"
import { apiPost, errorMessage, formatTs } from "@/lib/api"

type Mode = "unlock" | "restore"

const ReasonDialog = ({
  mode,
  id,
  user,
  open,
  onOpenChange,
}: {
  mode: Mode
  id: string
  user?: string
  open: boolean
  onOpenChange: (open: boolean) => void
}) => {
  const notify = useNotify()
  const [reason, setReason] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [text, setText] = useState<string | null>(null)

  const close = (o: boolean) => {
    if (!o) {
      // The original is only ever held in this component's state; drop it on close.
      setText(null)
      setReason("")
      setError(null)
    }
    onOpenChange(o)
  }

  const submit = async () => {
    setBusy(true)
    setError(null)
    try {
      if (mode === "unlock") {
        const r = await apiPost<{ text: string }>(`/vault/${id}/unlock`, { reason })
        setText(r.text)
      } else {
        await apiPost(`/vault/${id}/restore`, { reason })
        notify("Sent privately to the author by DM.", { type: "success" })
        close(false)
      }
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{mode === "unlock" ? "Unlock original" : "Restore to author"}</DialogTitle>
          <DialogDescription>
            {mode === "unlock"
              ? "Shows the removed message once, here only. The unlock and your reason are written to the access log."
              : `Sends the original privately to its author${user ? ` (${user})` : ""} by DM from the bot. It is never reposted in the channel. Your reason is written to the access log.`}
          </DialogDescription>
        </DialogHeader>
        {text === null ? (
          <div className="grid gap-2">
            <Label htmlFor="reason">Reason</Label>
            <Textarea
              id="reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder={mode === "unlock" ? "e.g. incident 42, check what was shared" : "e.g. false positive, test key"}
              rows={3}
            />
            {error ? <p className="text-sm text-red-700">{error}</p> : null}
          </div>
        ) : (
          <div className="grid gap-2">
            <p className="text-xs text-muted-foreground">Original message (not stored in the browser):</p>
            <pre className="max-h-64 overflow-auto rounded-md border bg-muted p-3 font-mono text-xs whitespace-pre-wrap break-all">
              {text}
            </pre>
          </div>
        )}
        <DialogFooter>
          {text === null ? (
            <>
              <Button variant="outline" onClick={() => close(false)}>
                Cancel
              </Button>
              <Button onClick={submit} disabled={busy || reason.trim().length < 3}>
                {busy ? "Working..." : mode === "unlock" ? "Unlock" : "Send to author"}
              </Button>
            </>
          ) : (
            <Button onClick={() => close(false)}>Done, hide it</Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

const RowActions = () => {
  const record = useRecordContext<{ id: string; user?: string; user_name?: string; tool?: string }>()
  const [mode, setMode] = useState<Mode | null>(null)
  if (!record) return null
  return (
    <div className="flex justify-end gap-2">
      <Button variant="outline" size="sm" onClick={() => setMode("unlock")}>
        Unlock
      </Button>
      {record.tool === "slack" ? (
        <Button variant="outline" size="sm" onClick={() => setMode("restore")}>
          Restore
        </Button>
      ) : (
        <Button variant="outline" size="sm" disabled title="Restore is available for Slack only for now">
          Restore
        </Button>
      )}
      {mode ? (
        <ReasonDialog
          mode={mode}
          id={String(record.id)}
          user={record.user_name ?? record.user}
          open
          onOpenChange={(o) => !o && setMode(null)}
        />
      ) : null}
    </div>
  )
}

export const VaultList = () => (
  <div className="mx-auto w-full max-w-7xl">
    <PageHeader
      title="Vault"
      description="Removed originals, encrypted with AES-256-GCM. Only metadata is listed here. Unlocking or restoring needs a reason and is recorded in the Access log. Entries are purged automatically when they expire."
    />
    <List resource="vault" title={false} disableBreadcrumb actions={false} sort={{ field: "created_at", order: "DESC" }} perPage={25}>
      <DataTable rowClick={false} bulkActionButtons={false}>
        <DataTable.Col source="created_at" label="Removed" render={(r) => <span className="whitespace-nowrap text-muted-foreground">{formatTs(r.created_at)}</span>} />
        <DataTable.Col source="entity_types" label="Contained" disableSort render={(r) => (
          <div className="flex flex-wrap gap-1">{(r.entity_types as string[]).map((t) => <EntityBadge key={t} type={t} />)}</div>
        )} />
        <DataTable.Col source="tool" label="Tool" render={(r) => <ToolBadge tool={r.tool} />} />
        <DataTable.Col source="channel" label="Where" render={(r) => <Where r={r} />} />
        <DataTable.Col source="user" label="Author" render={(r) => <Who r={r} />} />
        <DataTable.Col source="expires_at" label="Expires" render={(r) => <span className="whitespace-nowrap text-muted-foreground">{formatTs(r.expires_at)}</span>} />
        <DataTable.Col source="id" label="Vault ID" disableSort render={(r) => <Mono>{String(r.id).slice(0, 8)}</Mono>} />
        <DataTable.Col label="" disableSort render={() => <RowActions />} />
      </DataTable>
    </List>
  </div>
)
