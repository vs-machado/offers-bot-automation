import { PlatformLogo } from "@/components/PlatformLogo";
import { StatusBadge } from "@/features/dashboard/components/StatusBadge";
import { deliveryStatusLabels, formatDeliveryDate, getDeliveryStage, getDestinationPlatform, getPlatformLabel } from "@/features/dashboard/lib/delivery-presentation";
import { deliveryTones } from "@/features/dashboard/lib/publication-presentation";
import type { Delivery } from "@/features/dashboard/types";

export function DeliveryRow({ delivery, previous, message }: { delivery: Delivery; previous: Delivery[]; message?: string }) {
  const platform = getDestinationPlatform(delivery.chat_id);
  const tone = deliveryTones[delivery.status];

  return (
    <li className="min-w-0 space-y-2 p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex min-w-0 flex-1 items-start gap-2">
          <PlatformLogo platform={platform} className="mt-0.5 size-4" muted={delivery.status !== "sent"} />
          <div className="min-w-0">
            <h4 className="wrap-anywhere text-[13px] font-medium">{delivery.destination_title || delivery.chat_id}</h4>
            <p className="text-xs text-muted-foreground">{getPlatformLabel(platform)}</p>
          </div>
        </div>
        <StatusBadge label={deliveryStatusLabels[delivery.status]} status={delivery.status} tone={tone} />
      </div>
      <dl className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-secondary-foreground tabular-nums">
        <div className="flex gap-1"><dt className="text-muted-foreground">Tentativas:</dt><dd>{delivery.attempts}</dd></div>
        <div className="flex gap-1"><dt className="text-muted-foreground">Atualizado:</dt><dd><time dateTime={delivery.updated_at}>{formatDeliveryDate(delivery.updated_at)}</time></dd></div>
        {delivery.stage !== "posting" && <div className="flex gap-1"><dt className="text-muted-foreground">Etapa:</dt><dd>{getDeliveryStage(delivery)}</dd></div>}
      </dl>
      {delivery.reason_message && (
        <p className={`tone-${tone} wrap-anywhere rounded-md border border-(--tone-border) bg-(--tone-soft) px-2 py-1.5 text-xs/relaxed text-(--tone)`}>
          {delivery.reason_message}
        </p>
      )}
      {message && (
        <div className="space-y-1 rounded-md border p-2 text-xs">
          <p className="font-medium">Mensagem preparada</p>
          <p className="wrap-anywhere whitespace-pre-wrap">{message}</p>
        </div>
      )}
      {previous.length > 0 && (
        <div className="border-t pt-2">
          <p className="text-xs font-medium">Registros anteriores</p>
          <ol className="mt-1 space-y-1 border-l pl-2 text-xs text-secondary-foreground tabular-nums">
            {previous.map((record) => (
              <li key={record.id} className="wrap-anywhere">
                <span className={`tone-${deliveryTones[record.status]} font-medium text-(--tone)`}>{deliveryStatusLabels[record.status]}</span> · <time dateTime={record.updated_at}>{formatDeliveryDate(record.updated_at)}</time>
                {record.reason_message ? ` — ${record.reason_message}` : null}
              </li>
            ))}
          </ol>
        </div>
      )}
    </li>
  );
}
