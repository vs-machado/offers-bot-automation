"use client";

import { useState, type ReactNode } from "react";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { usePathname } from "next/navigation";
import Image from "next/image";
import Link from "next/link";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { ThemeToggle } from "@/components/theme-toggle";
import { LogoutButton } from "@/components/workspace/LogoutButton";
import { MobileSidebar } from "@/components/workspace/MobileSidebar";
import { WorkspaceNavigation } from "@/components/workspace/WorkspaceNavigation";
import { cn } from "@/lib/utils";
import { adminNavigation, workspaceNavigation } from "@/lib/workspace-navigation";

type WorkspaceShellProps = {
  userName: string;
  userEmail: string;
  isAdmin: boolean;
  children: ReactNode;
};

export function WorkspaceShell({
  userName,
  userEmail,
  isAdmin,
  children,
}: WorkspaceShellProps) {
  const userInitial = userName.trim().charAt(0).toUpperCase() || "U";
  const pathname = usePathname();
  const [isCompact, setIsCompact] = useState(false);
  const isDashboard = pathname === "/dashboard";
  const pageTitle = isDashboard
    ? "Visão geral"
    : [...workspaceNavigation, ...adminNavigation].find((item) => item.href === pathname)?.label ??
        "Configurações";

  return (
    <div className="relative flex h-dvh min-w-0 bg-background text-foreground">
      <a
        href="#dashboard-content"
        className="sr-only z-50 rounded-lg bg-primary-button px-4 py-3 text-primary-foreground focus:not-sr-only focus:fixed focus:top-4 focus:left-4"
      >
        Pular para o conteúdo
      </a>
      <aside id="desktop-navigation" className={cn("hidden shrink-0 flex-col overflow-x-clip border-r border-sidebar-border bg-sidebar text-sidebar-foreground transition-[width] duration-(--panel-duration) ease-(--panel-easing) motion-reduce:transition-none lg:flex", isCompact ? "w-16" : "w-56")}>
        <Link
          href="/dashboard"
          className={cn("flex h-workspace-header shrink-0 items-center gap-2.5 border-b border-sidebar-border px-4 text-sm font-semibold tracking-tight focus-visible:-outline-offset-2", isCompact && "justify-center px-0")}
        >
          <Image src="/vsm_ofertas.jpeg" alt="VSM Ofertas" width={32} height={32} className="size-8 rounded-lg" />
          <span className={isCompact ? "sr-only" : undefined}>Offers Bot</span>
        </Link>
        <div className="flex-1 overflow-y-auto p-2.5">
          <p className={cn("px-3 pt-3 pb-2 text-[11px] font-medium text-muted-foreground", isCompact && "sr-only")}>
            Navegação
          </p>
          <WorkspaceNavigation compact={isCompact} />
          {isAdmin ? (
            <div className="mt-4 border-t pt-3">
              <p className={cn("px-3 pb-2 text-[11px] font-medium text-muted-foreground", isCompact && "sr-only")}>Administração</p>
              <WorkspaceNavigation admin compact={isCompact} />
            </div>
          ) : null}
        </div>
        <div className={cn("border-t border-sidebar-border p-3", isCompact && "flex flex-col items-center")}>
          <div className="mb-2 flex min-w-0 items-center gap-2.5" title={isCompact ? userEmail : undefined}>
            <Avatar className="size-8">
              <AvatarFallback className="bg-success-soft font-medium text-primary-text">
                {userInitial}
              </AvatarFallback>
            </Avatar>
            <div className={cn("min-w-0 flex-1", isCompact && "sr-only")}>
              <p className="truncate text-[13px] font-medium">{userName}</p>
              <p className="truncate text-xs text-muted-foreground">
                {userEmail}
              </p>
            </div>
          </div>
          <LogoutButton compact={isCompact} />
        </div>
      </aside>
      <div className="flex h-full min-w-0 flex-1 flex-col">
        <header className="z-20 flex h-workspace-header shrink-0 items-center justify-between gap-2 border-b bg-sidebar px-4 sm:px-6 2xl:px-8">
          <div className="flex min-w-0 items-center gap-2">
            <Button variant="ghost" size="icon-sm" className="hidden text-muted-foreground lg:inline-flex" aria-controls="desktop-navigation" aria-expanded={!isCompact} aria-label={isCompact ? "Expandir navegação" : "Recolher navegação"} title={isCompact ? "Expandir navegação" : "Recolher navegação"} onClick={() => setIsCompact(!isCompact)}>
              {isCompact ? <PanelLeftOpen aria-hidden="true" /> : <PanelLeftClose aria-hidden="true" />}
            </Button>
            <div className="lg:hidden">
              <MobileSidebar
                userName={userName}
                userEmail={userEmail}
                userInitial={userInitial}
                isAdmin={isAdmin}
              />
            </div>
            <nav aria-label="Localização" className="truncate text-[13px] font-medium">
              <span className={isDashboard ? "hidden lg:inline" : undefined}>
                Painel <span aria-hidden="true" className="mx-2 text-muted-foreground">/</span>
              </span>{" "}
              <span aria-current="page" className={isDashboard ? "lg:hidden" : "text-muted-foreground"}>{isDashboard ? "Publicações" : pageTitle}</span>
              {isDashboard && <span aria-current="page" className="hidden text-muted-foreground lg:inline">{pageTitle}</span>}
            </nav>
          </div>
          <div className="flex shrink-0 items-center gap-2 max-sm:[&_button]:min-h-11 max-sm:[&_button]:min-w-11">
            <ThemeToggle />
          </div>
        </header>
        <main
          id="dashboard-content"
          key={pathname}
          className={cn(
            "min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain outline-none",
            isDashboard
              ? "lg:flex"
              : "scrollbar-gutter-stable",
          )}
          tabIndex={-1}
        >
          <div
            className={cn(
              "mx-auto min-w-0 w-full max-w-360 p-4 sm:px-6 2xl:px-8",
              isDashboard
                ? "flex flex-1 flex-col lg:min-h-0"
                : "space-y-5 max-sm:[&_input:not([type=checkbox],[type=radio])]:text-base max-sm:[&_button]:min-h-11 max-sm:[&_input:not([type=checkbox],[type=radio])]:min-h-11",
            )}
          >
            {children}
          </div>
        </main>
      </div>
    </div>
  );
}
