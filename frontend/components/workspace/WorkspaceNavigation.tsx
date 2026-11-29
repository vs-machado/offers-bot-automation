"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { adminNavigation, workspaceNavigation } from "@/lib/workspace-navigation";
import { cn } from "@/lib/utils";

export function WorkspaceNavigation({
  onNavigate,
  admin = false,
  compact = false,
}: {
  onNavigate?: () => void;
  admin?: boolean;
  compact?: boolean;
}) {
  const pathname = usePathname();
  return (
    <nav aria-label={admin ? "Administração" : "Seções do painel"} className="space-y-1">
      {(admin ? adminNavigation : workspaceNavigation).map(({ icon: Icon, ...item }) => {
        const active = pathname === item.href;
        const className = cn(
          "flex min-h-11 items-center gap-2.5 rounded-lg px-3 text-[13px] font-medium transition-colors duration-150 focus-visible:outline-ring motion-reduce:transition-none lg:min-h-9",
          compact && "justify-center px-0",
          active
            ? "bg-success-soft font-semibold text-primary-text"
            : "text-secondary-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
        );
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            title={compact ? item.label : undefined}
            className={className}
          >
            <Icon aria-hidden="true" className="size-4" />
            <span className={compact ? "sr-only" : undefined}>{item.label}</span>
          </Link>
        );
      })}
    </nav>
  );
}
