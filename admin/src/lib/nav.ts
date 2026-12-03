import { Archive, FileClock, House, KeyRound, Plug, Settings, ShieldAlert } from "lucide-react"
import type { LucideIcon } from "lucide-react"

export type NavItem = { to: string; label: string; icon: LucideIcon; end?: boolean }

/** Sidebar groups. Routes are unchanged from v1 (they are bookmarked). */
export const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "Monitor",
    items: [
      { to: "/", label: "Overview", icon: House, end: true },
      { to: "/findings", label: "Findings", icon: ShieldAlert },
    ],
  },
  {
    group: "Evidence",
    items: [
      { to: "/audit", label: "Audit log", icon: FileClock },
      { to: "/vault", label: "Vault", icon: Archive },
      { to: "/access", label: "Access log", icon: KeyRound },
    ],
  },
  {
    group: "Setup",
    items: [
      { to: "/connectors", label: "Connectors", icon: Plug },
      { to: "/settings", label: "Settings", icon: Settings },
    ],
  },
]

export const ALL_NAV = NAV.flatMap((g) => g.items)
/** Bottom bar on phones: the top four, the rest under More. */
export const MOBILE_PRIMARY = ["/", "/findings", "/audit", "/vault"]
