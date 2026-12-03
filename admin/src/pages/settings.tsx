import { useQuery } from "@tanstack/react-query"
import { Info } from "lucide-react"
import { Skeleton } from "@/components/ui/skeleton"
import { InlineError, KV, Mono, Page, PageHeader } from "@/components/common"
import { apiGet } from "@/lib/api"

type Config = {
  mode: string
  dms: string
  admin_channel: string | null
  vault_expiry_days: number
  restore: string
  channels: { channel: string; mode: string }[]
}

const MODE_LABEL: Record<string, string> = {
  auto: "Remove high-confidence finds",
  alert: "Alert only",
  off: "Off",
}
const MODE_TEXT: Record<string, string> = {
  auto: "High-confidence finds are removed, low-confidence finds alert the admin.",
  alert: "Every find only alerts the admin, nothing is deleted.",
  off: "Ignored.",
}
const DMS_TEXT: Record<string, string> = {
  auto: "The admin's own messages are removed; messages from other people only alert.",
  alert: "Every find only alerts the admin.",
  off: "DMs are ignored.",
}
const RESTORE_LABEL: Record<string, string> = {
  notify_author: "Send back to the author by DM",
  none: "Off",
}

const Section = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <section className="mb-8">
    <h2 className="mb-1 text-base font-semibold text-foreground">{title}</h2>
    <div className="border-t border-border">{children}</div>
  </section>
)

export const Settings = () => {
  const { data: c, error, isPending, refetch } = useQuery({
    queryKey: ["config"],
    queryFn: () => apiGet<Config>("/config"),
    retry: false,
  })
  return (
    <Page>
      <PageHeader title="Settings" description="How the connectors react to a find, and how long originals are kept." />
      <div className="mb-6 flex gap-2 rounded-[2px] border border-border bg-canvas p-3 text-sm text-text-secondary">
        <Info className="mt-0.5 size-4 shrink-0" strokeWidth={1.75} />
        <p>
          Read-only. Edit <Mono>ossdlp.yaml</Mono> on the server and restart the connectors to change these.
        </p>
      </div>
      {error ? (
        <InlineError title="Could not load settings" error={error} onRetry={() => refetch()} />
      ) : isPending || !c ? (
        <div aria-busy="true" aria-label="Loading" className="space-y-3">
          {Array.from({ length: 6 }, (_, i) => (
            <Skeleton key={i} className="h-11 rounded-[2px]" />
          ))}
        </div>
      ) : (
        <div className="max-w-[960px] motion-safe:animate-in motion-safe:fade-in-0 motion-safe:duration-150">
          <Section title="Detection mode">
            <KV label="Default channel mode" hint={MODE_TEXT[c.mode]}>
              {MODE_LABEL[c.mode] ?? c.mode}
            </KV>
            <KV label="DMs" hint={DMS_TEXT[c.dms]}>
              {MODE_LABEL[c.dms] ?? c.dms}
            </KV>
            <KV label="Admin channel" hint="Where alerts and removal notices go.">
              {c.admin_channel ? <Mono>{c.admin_channel}</Mono> : <span className="text-text-secondary">Not set (alerts are only logged)</span>}
            </KV>
            <KV label="Channel overrides" hint="Channels that do not use the default mode.">
              {c.channels.length === 0 ? (
                <span className="text-text-secondary">None. Every channel uses the default mode.</span>
              ) : (
                <ul className="space-y-1">
                  {c.channels.map((ch) => (
                    <li key={ch.channel}>
                      <Mono>{ch.channel}</Mono> <span className="text-text-secondary">{MODE_LABEL[ch.mode] ?? ch.mode}</span>
                    </li>
                  ))}
                </ul>
              )}
            </KV>
          </Section>
          <Section title="Vault">
            <KV label="Vault expiry" hint="Removed originals are purged after this.">
              <span className="tabular-nums">{c.vault_expiry_days} days</span>
            </KV>
            <KV label="Restore" hint="The original goes back to its author only, never to the channel.">
              {RESTORE_LABEL[c.restore] ?? c.restore}
            </KV>
          </Section>
        </div>
      )}
    </Page>
  )
}
