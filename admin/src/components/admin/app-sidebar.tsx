import { LinkBase, useMatch } from "ra-core";
import { MessageCircle } from "lucide-react";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
} from "@/components/ui/sidebar";
import { DemoTag, useMeta } from "@/components/common";
import { NAV, type NavItem } from "@/lib/nav";

/**
 * Flat sidebar (right border, no shadow), grouped as Monitor, Evidence and Setup.
 * Phones use the bottom bar in layout.tsx instead.
 */
export function AppSidebar() {
  const meta = useMeta();
  return (
    <Sidebar variant="sidebar" collapsible="icon" className="border-r border-sidebar-border">
      <SidebarHeader className="h-14 justify-center border-b border-sidebar-border px-3">
        <LinkBase
          to="/"
          className="flex items-center gap-2 rounded-[2px] px-1 text-foreground"
          aria-label="OSS-DLP overview"
        >
          <img src="/brand-icon.svg" alt="" className="size-6 shrink-0" />
          <span className="text-[15px] font-bold group-data-[collapsible=icon]:hidden">
            OSS-DLP
          </span>
          {meta.demo ? (
            <span className="ml-auto group-data-[collapsible=icon]:hidden">
              <DemoTag />
            </span>
          ) : null}
        </LinkBase>
      </SidebarHeader>
      <SidebarContent className="pt-2">
        {NAV.map((g) => (
          <SidebarGroup key={g.group} className="py-1">
            <SidebarGroupLabel className="h-7 text-xs font-medium text-muted-foreground">
              {g.group}
            </SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>
                {g.items.map((item) => (
                  <NavMenuItem key={item.to} item={item} />
                ))}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        ))}
      </SidebarContent>
      <SidebarFooter className="gap-1 border-t border-sidebar-border px-4 py-3 text-xs text-muted-foreground group-data-[collapsible=icon]:hidden">
        {meta.help_url ? (
          <a
            href={meta.help_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-2 rounded-[2px] py-1 text-[13px] font-medium text-text-secondary hover:text-foreground"
          >
            <MessageCircle className="size-4" strokeWidth={1.75} />
            Help on WhatsApp
          </a>
        ) : null}
        {meta.version ? <span>Version {meta.version}</span> : null}
      </SidebarFooter>
    </Sidebar>
  );
}

const NavMenuItem = ({ item }: { item: NavItem }) => {
  const match = useMatch({ path: item.to, end: item.end ?? false });
  const Icon = item.icon;
  return (
    <SidebarMenuItem>
      <SidebarMenuButton
        render={<LinkBase to={item.to} state={{ _scrollToTop: true }} />}
        isActive={!!match}
        tooltip={item.label}
        className="h-9"
      >
        <Icon strokeWidth={1.75} />
        <span>{item.label}</span>
      </SidebarMenuButton>
    </SidebarMenuItem>
  );
};
