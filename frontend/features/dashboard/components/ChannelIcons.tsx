import { Tooltip } from "@base-ui/react/tooltip";
import { Ban } from "lucide-react";
import { PlatformLogo } from "@/components/PlatformLogo";
import { statusIcons } from "@/features/dashboard/components/StatusBadge";
import { deliveryStatusLabels, formatDeliveryDate, getDestinationPlatform, getPlatformLabel } from "@/features/dashboard/lib/delivery-presentation";
import { deliveryTones } from "@/features/dashboard/lib/publication-presentation";
import type { Delivery } from "@/features/dashboard/types";

function describeChannel(delivery: Delivery) {
  const platform = getDestinationPlatform(delivery.chat_id);
  const title = delivery.destination_title || delivery.chat_id;
  const summary = `${title} · ${getPlatformLabel(platform)} · ${deliveryStatusLabels[delivery.status]}`;
  return { platform, summary };
}

export function ChannelIcons({ deliveries }: { deliveries: Delivery[] }) {
  const limit = 3;
  // Keep failures visible even when most channels fit only in the overflow indicator.
  const sorted = deliveries.length <= limit ? deliveries : [...deliveries].sort((a, b) => {
    const priority = (delivery: Delivery) => delivery.status === "failed" || delivery.status === "uncertain" ? 0 : delivery.status === "sent" ? 2 : 1;
    return priority(a) - priority(b);
  });
  const visible = sorted.length > limit ? sorted.slice(0, limit - 1) : sorted;
  const remaining = sorted.slice(visible.length);

  return (
    <Tooltip.Provider delay={350}>
      <span role="group" aria-label="Envios por canal" className="flex items-center gap-1.5 sm:gap-2">
        {visible.map((delivery) => {
          const { platform, summary } = describeChannel(delivery);
          const tone = deliveryTones[delivery.status];
          const Marker = delivery.status === "cancelled" ? Ban : statusIcons[tone];
          return (
            <Tooltip.Root key={delivery.chat_id}>
              <Tooltip.Trigger render={<span tabIndex={0} aria-label={summary} role="img" className="relative inline-flex rounded-sm" />}>
                <PlatformLogo platform={platform} muted={delivery.status !== "sent"} className="size-4" />
                {delivery.status !== "sent" && <Marker aria-hidden="true" className={`tone-${tone} absolute -right-1 -bottom-0.5 size-3 rounded-full bg-card p-0.5 text-(--tone)`} strokeWidth={3} />}
              </Tooltip.Trigger>
              <Tooltip.Portal>
                <Tooltip.Positioner sideOffset={6} className="z-75">
                  <Tooltip.Popup className="max-w-[min(17rem,calc(100vw-2rem))] wrap-anywhere rounded-md border bg-popover px-2.5 py-2 text-xs text-popover-foreground shadow-sm">
                    <p className="font-medium">{summary}</p>
                    <p className="mt-1 text-muted-foreground tabular-nums">{delivery.attempts} {delivery.attempts === 1 ? "tentativa" : "tentativas"} · {formatDeliveryDate(delivery.updated_at)}</p>
                    {delivery.reason_message && <p className="mt-1 line-clamp-3 text-muted-foreground">{delivery.reason_message}</p>}
                  </Tooltip.Popup>
                </Tooltip.Positioner>
              </Tooltip.Portal>
            </Tooltip.Root>
          );
        })}
        {remaining.length > 0 && (
          <Tooltip.Root>
            <Tooltip.Trigger render={<span tabIndex={0} role="img" aria-label={`${remaining.length} destinos adicionais. Abra os detalhes para consultar todos.`} className="rounded-sm text-[11px] font-medium text-secondary-foreground tabular-nums" />}>+{remaining.length}</Tooltip.Trigger>
            <Tooltip.Portal>
              <Tooltip.Positioner sideOffset={6} className="z-75">
                <Tooltip.Popup className="max-w-[min(17rem,calc(100vw-2rem))] space-y-1 wrap-anywhere rounded-md border bg-popover px-2.5 py-2 text-xs text-popover-foreground shadow-sm">
                  {remaining.slice(0, 4).map((delivery) => <p key={delivery.chat_id}>{describeChannel(delivery).summary}</p>)}
                  {remaining.length > 4 && <p className="text-muted-foreground">Abra os detalhes para ver todos os destinos.</p>}
                </Tooltip.Popup>
              </Tooltip.Positioner>
            </Tooltip.Portal>
          </Tooltip.Root>
        )}
      </span>
    </Tooltip.Provider>
  );
}
