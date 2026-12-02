import { useGetList } from "ra-core"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Named, PageHeader } from "@/components/common"

type Connector = {
  id: string
  name: string
  connected: boolean
  demo?: boolean
  bot_user_id?: string
  admin_user_id?: string
  bot_user_name?: string | null
  admin_user_name?: string | null
  team?: string
  team_id?: string
  errors: string[]
  granted_scopes: { bot: string[]; user: string[] }
  manifest_scopes: { bot: string[]; user: string[] }
  events: { bot: string[]; user: string[] }
  socket_mode: boolean
  capabilities: { detect: string; act: string; restore: string; where: string[]; not_covered: string[] }
}

const ACT_LABEL: Record<string, string> = {
  delete_repost: "Delete and repost a masked notice",
  in_place: "Redact in place",
  quarantine: "Quarantine",
  none: "Alert only",
}

const Row = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div className="grid grid-cols-[160px_1fr] gap-4 border-b py-2.5 text-sm last:border-0">
    <span className="text-muted-foreground">{label}</span>
    <div>{children}</div>
  </div>
)

const Scopes = ({ wanted, granted }: { wanted: string[]; granted: string[] }) => {
  const known = granted.length > 0
  return (
    <div className="flex flex-wrap gap-1.5">
      {wanted.map((s) => {
        const missing = known && !granted.includes(s)
        return (
          <Badge
            key={s}
            variant="outline"
            className={missing ? "border-red-300 bg-red-50 font-mono font-normal text-red-800" : "font-mono font-normal"}
            title={missing ? "In the manifest but not granted to the installed app. Reinstall the app." : undefined}
          >
            {s}
            {missing ? " (missing)" : ""}
          </Badge>
        )
      })}
    </div>
  )
}

const DemoBadge = () => (
  <Badge variant="outline" className="border-amber-300 bg-amber-50 text-amber-900">
    Demo
  </Badge>
)

const ConnectorCard = ({ c }: { c: Connector }) => (
  <Card>
    <CardHeader>
      <div className="flex items-center justify-between gap-4">
        <div>
          <CardTitle className="text-xl">{c.name}</CardTitle>
          <CardDescription>
            {c.team ? `Workspace ${c.team}` : "Workspace unknown"}
            {c.team_id ? ` (${c.team_id})` : ""}
          </CardDescription>
        </div>
        {c.demo ? (
          <DemoBadge />
        ) : c.connected ? (
          <Badge variant="outline" className="border-emerald-300 bg-emerald-50 text-emerald-800">
            Connected
          </Badge>
        ) : (
          <Badge variant="outline" className="border-red-300 bg-red-50 text-red-800">
            Not connected
          </Badge>
        )}
      </div>
    </CardHeader>
    <CardContent>
      {c.errors.length ? (
        <p className="mb-3 rounded-md border border-red-200 bg-red-50 p-2 text-sm text-red-800">{c.errors.join("; ")}</p>
      ) : null}
      <Row label="Action on a match">{ACT_LABEL[c.capabilities.act] ?? c.capabilities.act}</Row>
      <Row label="Listens via">{c.socket_mode ? "Socket Mode (no public URL)" : c.capabilities.detect}</Row>
      <Row label="Restore">Original goes back to its author only, by DM from the bot</Row>
      <Row label="Covers">
        <ul className="list-disc space-y-0.5 pl-4">{c.capabilities.where.map((w) => <li key={w}>{w}</li>)}</ul>
      </Row>
      <Row label="Not covered">
        <ul className="list-disc space-y-0.5 pl-4 text-muted-foreground">{c.capabilities.not_covered.map((w) => <li key={w}>{w}</li>)}</ul>
      </Row>
      <Row label="Bot user">{c.bot_user_id ? <Named id={c.bot_user_id} name={c.bot_user_name} /> : "unknown"}</Row>
      <Row label="Admin user">{c.admin_user_id ? <Named id={c.admin_user_id} name={c.admin_user_name} /> : "unknown"}</Row>
      <Row label="Bot scopes"><Scopes wanted={c.manifest_scopes.bot} granted={c.granted_scopes.bot} /></Row>
      <Row label="Admin user scopes"><Scopes wanted={c.manifest_scopes.user} granted={c.granted_scopes.user} /></Row>
      <Row label="Events">
        <div className="flex flex-wrap gap-1.5">
          {[...c.events.bot.map((e) => `${e} (bot)`), ...c.events.user.map((e) => `${e} (admin)`)].map((e) => (
            <Badge key={e} variant="secondary" className="font-mono font-normal">{e}</Badge>
          ))}
        </div>
      </Row>
    </CardContent>
  </Card>
)

type TelegramConnector = {
  id: "telegram"
  name: string
  connected: boolean
  demo?: boolean
  bot_username?: string | null
  errors: string[]
  chats_seen: { id: string; title?: string | null }[]
  capabilities: { act: string; where: string[]; not_covered: string[] }
}

const TelegramCard = ({ c }: { c: TelegramConnector }) => (
  <Card>
    <CardHeader>
      <div className="flex items-center justify-between gap-4">
        <div>
          <CardTitle className="text-xl">{c.name}</CardTitle>
          <CardDescription>{c.bot_username ? `@${c.bot_username}` : "Bot not running here"}</CardDescription>
        </div>
        {c.demo ? (
          <DemoBadge />
        ) : c.connected ? (
          <Badge variant="outline" className="border-emerald-300 bg-emerald-50 text-emerald-800">Connected</Badge>
        ) : (
          <Badge variant="outline" className="border-border text-muted-foreground">Not connected</Badge>
        )}
      </div>
    </CardHeader>
    <CardContent>
      {c.errors.length ? <p className="mb-3 text-sm text-muted-foreground">{c.errors.join("; ")}</p> : null}
      <Row label="Action on a match">Delete the message and post a masked notice in the same chat or topic</Row>
      <Row label="Listens via">Long polling (no public URL)</Row>
      <Row label="Restore">Not available yet (unlock works)</Row>
      <Row label="Covers">
        <ul className="list-disc space-y-0.5 pl-4">{c.capabilities.where.map((w) => <li key={w}>{w}</li>)}</ul>
      </Row>
      <Row label="Limits">
        <ul className="list-disc space-y-0.5 pl-4 text-muted-foreground">{c.capabilities.not_covered.map((w) => <li key={w}>{w}</li>)}</ul>
      </Row>
      <Row label="Chats seen">
        {c.chats_seen.length ? (
          <div className="flex flex-wrap gap-1.5">
            {c.chats_seen.map((ch) => (
              <Badge key={ch.id} variant="secondary" className="font-normal" title={ch.id}>{ch.title ?? ch.id}</Badge>
            ))}
          </div>
        ) : (
          <span className="text-muted-foreground">None yet</span>
        )}
      </Row>
    </CardContent>
  </Card>
)

export const ConnectorList = () => {
  const { data, isPending, error } = useGetList<Connector | TelegramConnector>("connectors")
  return (
    <div className="w-full max-w-4xl">
      <PageHeader
        title="Connectors"
        description="One guard per tool. Each declares what the tool's API really lets it do, so nothing is promised that the tool cannot deliver."
      />
      {isPending ? <p className="text-sm text-muted-foreground">Loading...</p> : null}
      {error ? <p className="text-sm text-red-700">Could not load connectors.</p> : null}
      <div className="grid gap-4">
        {data?.map((c) =>
          c.id === "telegram" ? (
            <TelegramCard key={c.id} c={c as TelegramConnector} />
          ) : (
            <ConnectorCard key={c.id} c={c as Connector} />
          ),
        )}
      </div>
      <p className="mt-6 text-sm text-muted-foreground">More connectors (Zendesk, Jira, a browser extension) are planned.</p>
    </div>
  )
}
