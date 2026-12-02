import { useEffect, useState } from "react"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Mono, PageHeader } from "@/components/common"
import { apiGet, errorMessage } from "@/lib/api"

type Config = {
  mode: string
  dms: string
  admin_channel: string | null
  vault_expiry_days: number
  restore: string
  channels: { channel: string; mode: string }[]
}

const MODE_TEXT: Record<string, string> = {
  auto: "High-confidence finds are removed, low-confidence finds alert the admin",
  alert: "Every find only alerts the admin, nothing is deleted",
  off: "Ignored",
}

const DMS_TEXT: Record<string, string> = {
  auto: "The admin's own messages are removed; messages from other people only alert",
  alert: "Every find only alerts the admin",
  off: "DMs are ignored",
}

const Row = ({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) => (
  <div className="grid grid-cols-[200px_1fr] gap-4 border-b py-3 text-sm last:border-0">
    <span className="text-muted-foreground">{label}</span>
    <div>
      {children}
      {hint ? <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p> : null}
    </div>
  </div>
)

export const Settings = () => {
  const [c, setC] = useState<Config | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    apiGet<Config>("/config").then(setC).catch((e) => setError(errorMessage(e)))
  }, [])
  return (
    <div className="w-full max-w-4xl">
      <PageHeader
        title="Settings"
        description={<>Read-only in this version. Edit <Mono>ossdlp.yaml</Mono> on the server and restart the Slack connector to change them.</>}
      />
      {error ? <p className="text-sm text-red-700">{error}</p> : null}
      {c ? (
        <div className="grid gap-4">
          <Card>
            <CardHeader>
              <CardTitle>Slack</CardTitle>
              <CardDescription>How the Slack connector reacts to a find</CardDescription>
            </CardHeader>
            <CardContent>
              <Row label="Default channel mode" hint={MODE_TEXT[c.mode]}><Badge variant="outline">{c.mode}</Badge></Row>
              <Row label="DMs" hint={DMS_TEXT[c.dms]}><Badge variant="outline">{c.dms}</Badge></Row>
              <Row label="Admin channel" hint="Where alerts and removal notices go">
                {c.admin_channel ? <Mono>{c.admin_channel}</Mono> : <span className="text-muted-foreground">Not set (alerts are only logged)</span>}
              </Row>
              <Row label="Vault expiry" hint="Removed originals are purged after this">{c.vault_expiry_days} days</Row>
              <Row label="Restore" hint="The original goes back to its author only, by DM">{c.restore}</Row>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Channel overrides</CardTitle>
              <CardDescription>Channels that do not use the default mode</CardDescription>
            </CardHeader>
            <CardContent>
              {c.channels.length === 0 ? (
                <p className="text-sm text-muted-foreground">None. Every channel the bot is in uses the default mode.</p>
              ) : (
                c.channels.map((ch) => (
                  <Row key={ch.channel} label={ch.channel} hint={MODE_TEXT[ch.mode]}><Badge variant="outline">{ch.mode}</Badge></Row>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      ) : null}
    </div>
  )
}
