export type ShopeeReport = {
  days: number;
  destinations: { chat_id: string; title: string; platform: string; orders: number; commission: string }[];
};

export async function fetchShopeeReport(): Promise<ShopeeReport> {
  const response = await fetch("/api/backend/users/me/shopee-attribution", { cache: "no-store" });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(typeof data?.detail === "string" ? data.detail : "Não foi possível consultar a Shopee.");
  }
  return response.json();
}
