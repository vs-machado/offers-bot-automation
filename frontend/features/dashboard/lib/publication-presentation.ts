import { deliveryStatusLabels } from "@/features/dashboard/lib/delivery-presentation";
import type { DeliveryStatus, Publication } from "@/features/dashboard/types";

export type StatusTone = "success" | "info" | "warning" | "error" | "neutral";

const pendingStatuses = new Set<DeliveryStatus>(["queued", "retrying", "sending"]);
const handledStatuses = new Set<DeliveryStatus>([...pendingStatuses, "sent", "uncertain"]);
export const deliveryTones: Record<DeliveryStatus, StatusTone> = {
  sent: "success", queued: "info", retrying: "info", sending: "info",
  failed: "error", uncertain: "warning", expired: "neutral", cancelled: "neutral",
};

const currency = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });

function formatPrice(price?: string | null) {
  // Normalize only unambiguous BRL amounts; retain advertised conditions verbatim.
  return price?.trim().replace(/R\$[\t ]*(\d{1,3}(?:\.\d{3})+|\d+)(,\d{2})?(?![\d.,%])/gu,
    (_, integer: string, decimals: string | undefined) => currency.format(Number(integer.replaceAll(".", "") + (decimals?.replace(",", ".") ?? ""))));
}

export function describePublication({ deliveries }: Publication) {
  const latest = deliveries[0];
  const queueTimes = deliveries.flatMap(({ enqueue_ms }) => enqueue_ms == null ? [] : [enqueue_ms]);
  const enqueueMs = queueTimes.length ? Math.min(...queueTimes) : null;
  const queueTime = enqueueMs === null ? null : enqueueMs < 1000 ? `${enqueueMs} ms` : `${(enqueueMs / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} s`;
  const title = deliveries.find((delivery) => delivery.title)?.title || "Promoção sem título registrado";
  const price = formatPrice(deliveries.find((delivery) => delivery.price)?.price);
  const priceParts = price?.match(/^(R\$\s[\d.]+,\d{2})(\s+[\s\S]+)?$/u);
  const coupon = deliveries.find((delivery) => delivery.coupon?.trim())?.coupon?.trim();
  const linkedDelivery = deliveries.find((delivery) => delivery.affiliate_url);

  // Newest first, except that a confirmed send remains confirmed for its destination.
  const byDestination = new Map<string, Publication["deliveries"]>();
  for (const delivery of deliveries) {
    const records = byDestination.get(delivery.chat_id);
    if (records) records.push(delivery);
    else byDestination.set(delivery.chat_id, [delivery]);
  }
  const channels = [...byDestination.values()].map((records) => {
    const current = records.find((record) => record.status === "sent") ?? records[0];
    return { current, previous: records.filter((record) => record.id !== current.id) };
  });
  const currentDeliveries = channels.map(({ current }) => current);
  const sent = currentDeliveries.filter(({ status }) => status === "sent").length;
  const pending = currentDeliveries.some(({ status }) => pendingStatuses.has(status));
  const handledChatIds = new Set(deliveries.filter(({ status }) => handledStatuses.has(status)).map(({ chat_id }) => chat_id));

  const status = currentDeliveries[0].status;
  const isMixed = new Set(currentDeliveries.map((delivery) => delivery.status)).size > 1;
  const result: { label: string; tone: StatusTone; status?: DeliveryStatus } = sent === channels.length
    ? { label: "Publicada", tone: "success", status: "sent" }
    : !isMixed ? { label: deliveryStatusLabels[status], tone: deliveryTones[status], status }
      : sent > 0 ? { label: "Parcial", tone: "warning" }
        : pending ? { label: "Em andamento", tone: "info" }
          : { label: "Não publicada", tone: "warning" };

  return { latest, title, price, priceAmount: priceParts?.[1], paymentTerms: priceParts?.[2]?.trim(), coupon, queueTime, linkedDelivery, channels, handledChatIds, result };
}
