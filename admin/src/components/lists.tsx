// Pieces shared by the Findings, Audit log, Vault and Access log lists.
import type { ReactNode } from "react"
import { useQuery } from "@tanstack/react-query"
import { LinkBase, useListContext } from "ra-core"
import { Download, MoreHorizontal } from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { HeaderActions, ToolIcon } from "@/components/common"
import { FilterButton } from "@/components/admin"
import { ID_TYPES, SECRET_TYPES, apiGet, entityLabel } from "@/lib/api"
import { cn } from "@/lib/utils"

export const hasActiveFilters = (f: Record<string, unknown> | undefined) =>
  Object.entries(f ?? {}).some(([, v]) => v !== undefined && v !== null && v !== "")

/** Export CSV: the page's one primary action, top right in the header ("..." on phones). */
export const ExportCsv = ({ base }: { base: string }) => {
  const { filterValues } = useListContext()
  const href = `${base}?filter=${encodeURIComponent(JSON.stringify(filterValues ?? {}))}`
  return (
    <HeaderActions>
      <Button size="sm" className="hidden h-9 gap-1.5 px-3 md:inline-flex" render={<a href={href} download />}>
        <Download className="size-4" strokeWidth={1.75} />
        Export CSV
      </Button>
      <DropdownMenu>
        <DropdownMenuTrigger
          render={<Button variant="ghost" aria-label="More actions" className="size-11 p-0 md:hidden" />}
        >
          <MoreHorizontal className="size-5" strokeWidth={1.75} />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-48">
          <DropdownMenuItem className="min-h-11" render={<a href={href} download />}>
            <Download className="size-4" strokeWidth={1.75} />
            Export CSV
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </HeaderActions>
  )
}

/** Add filter stays secondary, on the right of the search row. */
export const ListToolbar = ({ children }: { children?: ReactNode }) => (
  <div className="flex flex-wrap items-center gap-2">
    {children}
    <FilterButton size="sm" variant="outline" className="[&_button]:h-9 [&_button]:max-md:min-h-11" />
  </div>
)

type Facets = { entity_type: Record<string, number>; tool: Record<string, number> }

const Chip = ({
  selected,
  onClick,
  label,
  count,
  icon,
}: {
  selected: boolean
  onClick: () => void
  label: ReactNode
  count?: number
  icon?: ReactNode
}) => (
  <button
    type="button"
    aria-pressed={selected}
    onClick={onClick}
    className={cn(
      "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-[2px] border px-3 text-[13px] whitespace-nowrap max-md:min-h-11",
      selected
        ? "border-foreground bg-foreground text-white"
        : "border-border bg-background text-foreground hover:bg-canvas",
    )}
  >
    {icon}
    {label}
    {count !== undefined ? (
      <span className={cn("ml-0.5 tabular-nums", selected ? "text-white/70" : "text-muted-foreground")}>{count}</span>
    ) : null}
  </button>
)

const useFacets = (resource: "findings" | "audit") => {
  const { filterValues, setFilters, displayedFilters, error: listError } = useListContext()
  const fv = (filterValues ?? {}) as Record<string, unknown>
  const q = useQuery({
    retry: false,
    queryKey: ["facets", resource, fv],
    queryFn: () => apiGet<Facets>(`/${resource}/facets?filter=${encodeURIComponent(JSON.stringify(fv))}`),
    placeholderData: (prev) => prev,
  })
  const set = (key: string, value: string | undefined) => {
    const next = { ...fv }
    if (value === undefined) delete next[key]
    else next[key] = value
    setFilters(next, displayedFilters)
  }
  return { fv, set, data: q.data, error: q.error ?? listError }
}

/** All tools / Slack / Telegram, on the search row next to Add filter. */
export const ToolSwitch = ({ resource }: { resource: "findings" | "audit" }) => {
  const { fv, set, data, error } = useFacets(resource)
  if (error) return null
  const selTool = typeof fv.tool === "string" ? fv.tool : undefined
  const tools = data?.tool ?? {}
  return (
    <div role="group" aria-label="Filter by tool" className="flex shrink-0">
        {[
          { id: undefined, label: "All tools" },
          { id: "slack", label: "Slack" },
          { id: "telegram", label: "Telegram" },
        ].map((t, i) => {
          const selected = selTool === t.id
          return (
            <button
              key={t.label}
              type="button"
              aria-pressed={selected}
              onClick={() => set("tool", t.id)}
              className={cn(
                "inline-flex h-8 items-center gap-1.5 border px-3 text-[13px] max-md:min-h-11",
                i === 0 ? "rounded-l-[2px]" : "-ml-px",
                i === 2 && "rounded-r-[2px]",
                selected
                  ? "relative z-10 border-foreground bg-foreground text-white"
                  : "border-border bg-background text-foreground hover:bg-canvas",
              )}
            >
              {t.id ? <ToolIcon tool={t.id} size={14} className={selected ? "text-white" : undefined} /> : null}
              {t.label}
              {t.id && tools[t.id] !== undefined ? (
                <span className={cn("tabular-nums", selected ? "text-white/70" : "text-muted-foreground")}>{tools[t.id]}</span>
              ) : null}
            </button>
          )
        })}
      </div>
  )
}

/** Type chips with counts (from /facets, honouring every other filter) and the tool switch. */
export const TypeChips = ({ resource }: { resource: "findings" | "audit" }) => {
  const { fv, set, data, error } = useFacets(resource)
  const types = data?.entity_type ?? {}
  const all = Object.values(types).reduce((a, b) => a + b, 0)
  const sorted = (group: string[]) =>
    Object.entries(types)
      .filter(([t, n]) => group.includes(t) && n > 0)
      .sort((a, b) => b[1] - a[1])
  const secrets = sorted(SECRET_TYPES)
  const ids = sorted(ID_TYPES)
  const other = Object.entries(types).filter(([t, n]) => n > 0 && !SECRET_TYPES.includes(t) && !ID_TYPES.includes(t))
  const selType = typeof fv.entity_type === "string" ? fv.entity_type : undefined
  if (error) return null
  if (!data) {
    return (
      <div aria-hidden className="mb-3 flex gap-2">
        {[56, 120, 96, 88].map((w, i) => (
          <span key={i} className="h-8 animate-pulse rounded-[2px] bg-muted" style={{ width: w }} />
        ))}
      </div>
    )
  }
  return (
    <div className="mb-3">
      <div className="scroll-fade-right -mx-4 overflow-x-auto px-4 md:mx-0 md:px-0">
        <div role="group" aria-label="Filter by type" className="flex w-max items-center gap-2 pr-4 md:w-auto md:flex-wrap md:pr-0">
          <Chip selected={!selType} onClick={() => set("entity_type", undefined)} label="All" count={all} />
          {secrets.map(([t, n]) => (
            <Chip key={t} selected={selType === t} onClick={() => set("entity_type", t)} label={entityLabel(t)} count={n} />
          ))}
          {secrets.length && (ids.length || other.length) ? <span aria-hidden className="mx-1 h-5 w-px shrink-0 bg-border" /> : null}
          {[...ids, ...other].map(([t, n]) => (
            <Chip key={t} selected={selType === t} onClick={() => set("entity_type", t)} label={entityLabel(t)} count={n} />
          ))}
          {selType && !types[selType] ? (
            <Chip selected onClick={() => set("entity_type", undefined)} label={entityLabel(selType)} count={0} />
          ) : null}
        </div>
      </div>
    </div>
  )
}

export const ClearFilters = () => {
  const { setFilters } = useListContext()
  return (
    <Button variant="outline" size="sm" className="h-9 px-3 max-md:min-h-11" onClick={() => setFilters({}, {})}>
      Clear filters
    </Button>
  )
}

export const LinkButton = ({ to, children }: { to: string; children: ReactNode }) => (
  <Button variant="outline" size="sm" className="h-9 px-3 max-md:min-h-11" render={<LinkBase to={to} />}>
    {children}
  </Button>
)

/** Right side panel with every field of a row. */
export const DetailSheet = ({
  open,
  onClose,
  title,
  subtitle,
  children,
}: {
  open: boolean
  onClose: () => void
  title: string
  subtitle?: ReactNode
  children: ReactNode
}) => (
  <Sheet open={open} onOpenChange={(o) => !o && onClose()}>
    <SheetContent
      side="right"
      className="w-full gap-0 rounded-none shadow-none sm:max-w-[480px] data-[side=right]:sm:max-w-[480px]"
    >
      <SheetHeader className="border-b border-border px-5 py-4 pr-14">
        <SheetTitle className="text-base font-semibold">{title}</SheetTitle>
        {subtitle ? <SheetDescription className="text-text-secondary">{subtitle}</SheetDescription> : null}
      </SheetHeader>
      <div className="flex-1 overflow-y-auto px-5 pb-6">{children}</div>
    </SheetContent>
  </Sheet>
)

/** A stacked row on phones: top line, value line, meta line. */
export const MobileRow = ({
  onOpen,
  top,
  right,
  value,
  meta,
}: {
  onOpen?: () => void
  top: ReactNode
  right?: ReactNode
  value?: ReactNode
  meta?: ReactNode
}) => (
  <button type="button" onClick={onOpen} className="block w-full px-4 py-3 text-left hover:bg-canvas">
    <div className="flex items-center justify-between gap-2">
      <div className="flex min-w-0 flex-wrap items-center gap-1.5">{top}</div>
      {right ? <span className="shrink-0 text-xs tabular-nums text-muted-foreground">{right}</span> : null}
    </div>
    {value ? <div className="mt-1.5 font-mono text-[13px] break-all text-foreground">{value}</div> : null}
    {meta ? <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-text-secondary">{meta}</div> : null}
  </button>
)
