import type { DeliveryHistoryData, DeliveryStatus } from "@/features/dashboard/types";

export type DeliveryPreview = {
  text: string | null;
  has_image: boolean;
  status: "eligible" | "waiting" | "blocked";
  reason: string | null;
  next_at: string | null;
};

export async function fetchDeliveryPreview(id: string): Promise<DeliveryPreview> {
  const response = await fetch(`/api/backend/users/me/deliveries/${encodeURIComponent(id)}/preview`, { cache: "no-store" });
  if (!response.ok) throw new Error("Não foi possível simular esta publicação.");
  return response.json();
}

export async function getDeliveryHistory(page: number, status: DeliveryStatus | "", signal: AbortSignal, platform = "", search = ""): Promise<DeliveryHistoryData> {
  const query = new URLSearchParams({ page: String(page), limit: "20", group_by_offer: "true" });
  if (status) query.set("status", status);
  if (platform) query.set("platform", platform);
  if (search) query.set("search", search);
  const response = await fetch(`/api/backend/users/me/deliveries?${query}`, { cache: "no-store", signal });
  if (!response.ok) {
    throw new Error(response.status === 401 ? "Sua sessão expirou. Entre novamente para consultar o histórico." : "Não foi possível carregar o histórico. Tente atualizar novamente.");
  }
  return response.json() as Promise<DeliveryHistoryData>;
}

export async function repostDelivery(deliveryId: string, chatId: string): Promise<{ id: string }> {
  const response = await fetch(
    `/api/backend/users/me/deliveries/${encodeURIComponent(deliveryId)}/repost`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chat_id: chatId }),
    },
  );
  if (response.status === 401) {
    throw new Error("Sua sessão expirou. Entre novamente para publicar a oferta.");
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(
      (data as { detail?: string } | null)?.detail ||
        "Não foi possível publicar a oferta agora. Tente novamente.",
    );
  }
  return response.json();
}
