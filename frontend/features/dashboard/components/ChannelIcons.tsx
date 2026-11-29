import { Tooltip } from "@base-ui/react/tooltip";
import { PlatformLogo } from "@/components/PlatformLogo";
import { deliveryStatusLabels, getDestinationPlatform, getPlatformLabel } from "@/features/dashboard/lib/delivery-presentation";
import type { Delivery } from "@/features/dashboard/types";

const channelOrder = ["telegram", "whatsapp"] as const;

export function ChannelIcons({ deliveries }: { deliveries: Delivery[] }) {
  return (
    <Tooltip.Provider delay={300}>
      <span role="group" aria-label="Envios por plataforma" className="inline-grid grid-cols-2 items-center gap-2">
        {channelOrder.map((platform) => {
          const records = deliveries.filter(({ chat_id }) => getDestinationPlatform(chat_id) === platform);
          const hasSent = records.some(({ status }) => status === "sent");
          const label = getPlatformLabel(platform);
          const accessibleLabel = !records.length ? `${label}: sem destino nesta oferta` : `${label}: ${hasSent ? "envio confirmado" : "sem envio confirmado"}`;

          return (
            <Tooltip.Root key={platform}>
              <Tooltip.Trigger render={<span tabIndex={0} role="img" aria-label={accessibleLabel} className="inline-flex rounded-sm" />}>
                <PlatformLogo platform={platform} muted={!hasSent} className="size-4" />
              </Tooltip.Trigger>
              <Tooltip.Portal>
                <Tooltip.Positioner sideOffset={6} className="z-75">
                  <Tooltip.Popup className="max-w-[min(17rem,calc(100vw-2rem))] space-y-1 wrap-anywhere rounded-md border bg-popover px-2.5 py-2 text-xs text-popover-foreground shadow-sm">
                    <p className="font-medium">{label}</p>
                    {!records.length && <p className="text-muted-foreground">Sem destino nesta oferta.</p>}
                    {records.slice(0, 4).map((record) => <p key={record.id}>{record.destination_title || record.chat_id} · {deliveryStatusLabels[record.status]}</p>)}
                    {records.length > 4 && <p className="text-muted-foreground">Mais {records.length - 4} destinos nos detalhes.</p>}
                  </Tooltip.Popup>
                </Tooltip.Positioner>
              </Tooltip.Portal>
            </Tooltip.Root>
          );
        })}
      </span>
    </Tooltip.Provider>
  );
}
