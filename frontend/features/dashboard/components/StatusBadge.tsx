import { AlertTriangle, Ban, CheckCheck, CircleX, Clock3, Hourglass } from "lucide-react";
import type { DeliveryStatus } from "@/features/dashboard/types";
import type { StatusTone } from "@/features/dashboard/lib/publication-presentation";
import { cn } from "@/lib/utils";

export const statusIcons = { success: CheckCheck, info: Clock3, warning: AlertTriangle, error: CircleX, neutral: Hourglass };

export function StatusBadge({ label, tone, status, compact = false }: {
  label: string;
  tone: StatusTone;
  status?: DeliveryStatus;
  compact?: boolean;
}) {
  const Icon = status === "cancelled" ? Ban : statusIcons[tone];
  return (
    <span title={label} className={cn(`tone-${tone}`, "inline-flex min-w-0 items-center gap-1 rounded-sm border border-(--tone-border) bg-(--tone-soft) px-1.5 py-0.5 text-[11px]/4 font-medium whitespace-nowrap text-(--tone)")}>
      <Icon className="size-3 shrink-0" aria-hidden="true" />
      <span className={compact ? "max-sm:sr-only" : undefined}>{label}</span>
    </span>
  );
}
