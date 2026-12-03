import type { ErrorInfo } from "react";
import { Suspense, useState } from "react";
import { cn } from "@/lib/utils";
import type { CoreLayoutProps } from "ra-core";
import { LinkBase, useLogout, useMatch } from "ra-core";
import { useLocation } from "react-router-dom";
import { ErrorBoundary } from "react-error-boundary";
import { LogOut, MessageCircle, MoreHorizontal } from "lucide-react";
import { SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { UserMenu } from "@/components/admin/user-menu";
import { Notification } from "@/components/admin/notification";
import { AppSidebar } from "@/components/admin/app-sidebar";
import { Error } from "@/components/admin/error";
import { Loading } from "@/components/admin/loading";
import { DemoBanner, useMeta } from "@/components/common";
import { ALL_NAV, MOBILE_PRIMARY, type NavItem } from "@/lib/nav";

/**
 * Sidebar on desktop, a 56 px sticky header, the demo strip above it, and a bottom bar
 * on phones. The document scrolls, so the header and table headers stick to the viewport.
 */
export const Layout = (props: CoreLayoutProps) => {
  const [errorInfo, setErrorInfo] = useState<ErrorInfo | undefined>(undefined);
  const handleError = (_: unknown, info: ErrorInfo) => {
    setErrorInfo(info);
  };
  const { pathname } = useLocation();
  const current =
    ALL_NAV.find((n) => (n.end ? pathname === n.to : pathname.startsWith(n.to))) ??
    ALL_NAV[0];
  return (
    <SidebarProvider>
      <AppSidebar />
      <main
        className={cn(
          "ml-auto w-full max-w-full min-w-0",
          "peer-data-[state=collapsed]:w-[calc(100%-var(--sidebar-width-icon))]",
          "peer-data-[state=expanded]:w-[calc(100%-var(--sidebar-width))]",
          "max-md:!w-full",
          "sm:transition-[width] sm:duration-200 sm:ease-linear",
          "flex min-h-svh flex-col",
        )}
      >
        <DemoBanner />
        <div className="flex flex-1 flex-col">
          <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center gap-3 border-b border-border bg-background px-4 md:px-6">
            <SidebarTrigger className="hidden md:inline-flex" />
            <img src="/brand-icon.svg" alt="" className="size-6 md:hidden" />
            <span className="text-base font-semibold text-foreground md:text-sm md:font-medium md:text-text-secondary">
              {current.label}
            </span>
            <div className="flex-1" />
            <div id="header-actions" className="flex items-center gap-2" />
            <div className="hidden md:block">
              <UserMenu />
            </div>
          </header>
          <ErrorBoundary
            onError={handleError}
            fallbackRender={({ error, resetErrorBoundary }) => (
              <Error
                error={error}
                errorInfo={errorInfo}
                resetErrorBoundary={resetErrorBoundary}
              />
            )}
          >
            <Suspense fallback={<Loading />}>
              <div className="flex flex-1 flex-col pb-[calc(56px+env(safe-area-inset-bottom))] md:pb-0">
                {props.children}
              </div>
            </Suspense>
          </ErrorBoundary>
        </div>
      </main>
      <BottomNav />
      <Notification />
    </SidebarProvider>
  );
};

const BottomItem = ({ item }: { item: NavItem }) => {
  const match = useMatch({ path: item.to, end: item.end ?? false });
  const Icon = item.icon;
  return (
    <LinkBase
      to={item.to}
      aria-current={match ? "page" : undefined}
      className={cn(
        "flex min-h-11 min-w-11 flex-1 flex-col items-center justify-center gap-0.5 rounded-[2px] text-[11px] font-medium",
        match ? "text-foreground" : "text-muted-foreground",
      )}
    >
      <Icon className="size-5" strokeWidth={1.75} />
      {item.label}
    </LinkBase>
  );
};

/** Phones: Overview, Findings, Audit log, Vault, More. */
const BottomNav = () => {
  const [open, setOpen] = useState(false);
  const logout = useLogout();
  const meta = useMeta();
  const { pathname } = useLocation();
  const primary = ALL_NAV.filter((n) => MOBILE_PRIMARY.includes(n.to));
  const rest = ALL_NAV.filter((n) => !MOBILE_PRIMARY.includes(n.to));
  const moreActive = rest.some((n) => pathname.startsWith(n.to));
  return (
    <>
      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-30 flex h-[calc(56px+env(safe-area-inset-bottom))] items-start border-t border-border bg-background px-1 pb-[env(safe-area-inset-bottom)] md:hidden"
      >
        <div className="flex h-14 w-full items-stretch">
          {primary.map((item) => (
            <BottomItem key={item.to} item={item} />
          ))}
          <button
            type="button"
            onClick={() => setOpen(true)}
            className={cn(
              "flex min-h-11 min-w-11 flex-1 flex-col items-center justify-center gap-0.5 rounded-[2px] text-[11px] font-medium",
              moreActive ? "text-foreground" : "text-muted-foreground",
            )}
          >
            <MoreHorizontal className="size-5" strokeWidth={1.75} />
            More
          </button>
        </div>
      </nav>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent side="bottom" className="rounded-none pb-[env(safe-area-inset-bottom)]">
          <SheetTitle className="px-4 pt-4 text-base font-semibold">More</SheetTitle>
          <div className="flex flex-col px-2 pb-4">
            {rest.map((item) => {
              const Icon = item.icon;
              return (
                <LinkBase
                  key={item.to}
                  to={item.to}
                  onClick={() => setOpen(false)}
                  className="flex min-h-11 items-center gap-3 rounded-[2px] px-2 text-sm text-foreground hover:bg-canvas"
                >
                  <Icon className="size-5 text-text-secondary" strokeWidth={1.75} />
                  {item.label}
                </LinkBase>
              );
            })}
            {meta.help_url ? (
              <a
                href={meta.help_url}
                target="_blank"
                rel="noreferrer"
                className="flex min-h-11 items-center gap-3 rounded-[2px] px-2 text-sm text-foreground hover:bg-canvas"
              >
                <MessageCircle className="size-5 text-text-secondary" strokeWidth={1.75} />
                Help on WhatsApp
              </a>
            ) : null}
            {meta.demo ? null : (
              <button
                type="button"
                onClick={() => logout()}
                className="flex min-h-11 items-center gap-3 rounded-[2px] px-2 text-left text-sm text-foreground hover:bg-canvas"
              >
                <LogOut className="size-5 text-text-secondary" strokeWidth={1.75} />
                Log out
              </button>
            )}
            {meta.version ? (
              <p className="px-2 pt-2 text-xs text-muted-foreground">Version {meta.version}</p>
            ) : null}
          </div>
        </SheetContent>
      </Sheet>
    </>
  );
};
