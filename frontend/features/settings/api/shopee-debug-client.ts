import { getApiErrorMessage } from "@/lib/api-error-message";
import type { ShopeeDebugRun } from "../types";

export async function getShopeeDebugRuns(signal: AbortSignal): Promise<ShopeeDebugRun[]> {
  const response = await fetch("/api/backend/users/me/shopee-source/debug", { cache: "no-store", signal });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(getApiErrorMessage(data, "Não foi possível carregar o feed da Shopee."));
  if (!Array.isArray(data)) throw new Error("Resposta inválida ao carregar o feed da Shopee.");
  return data;
}
