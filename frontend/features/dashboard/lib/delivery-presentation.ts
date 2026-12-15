import type { Delivery, DeliveryStatus } from "@/features/dashboard/types";

export const deliveryStatusLabels: Record<DeliveryStatus, string> = {
  queued: "Na fila",
  retrying: "Nova tentativa",
  sending: "Enviando",
  sent: "Enviada",
  failed: "Falhou",
  expired: "Expirada",
  cancelled: "Cancelada",
  uncertain: "Sem confirmação",
};

const platformLabels: Record<string, string> = {
  amazon: "Amazon",
  shopee: "Shopee",
  mercado_livre: "Mercado Livre",
  aliexpress: "AliExpress",
  kabum: "KaBuM",
  magalu: "Magalu",
  awin: "Awin",
  telegram: "Telegram",
  whatsapp: "WhatsApp",
};

export function getPlatformLabel(platform: string | null) {
  return platform ? (platformLabels[platform] ?? platform) : "Não informada";
}

const deliveryDates = {
  compact: new Intl.DateTimeFormat("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" }),
  full: new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short", timeZone: "America/Sao_Paulo" }),
};

export function formatDeliveryDate(value: string, compact = false) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Data indisponível";
  return deliveryDates[compact ? "compact" : "full"].format(date);
}

export function getDestinationPlatform(chatId: string): "whatsapp" | "telegram" {
  return chatId.endsWith("@newsletter") || chatId.endsWith("@g.us") || chatId === "status@broadcast" ? "whatsapp" : "telegram";
}

export function getDeliveryStage(delivery: Delivery) {
  if (delivery.stage === "affiliate") return "Conversão do link";
  if (delivery.stage === "processing") return "Preparação da promoção";
  return `Publicação no ${getPlatformLabel(getDestinationPlatform(delivery.chat_id))}`;
}
