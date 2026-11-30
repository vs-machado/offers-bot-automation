import { getApiErrorMessage } from "@/lib/api-error-message";
import type { GamingPolicy } from "../types";
import type { DestinationSummary } from "@/shared/contracts/user-config";

async function request<T>(path: string, signal?: AbortSignal, body?: GamingPolicy): Promise<T> {
  const response = await fetch(`/api/backend/users/me/${path}`, {
    method: body ? "PUT" : "GET",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
    signal,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(getApiErrorMessage(data, "Não foi possível carregar ou salvar o filtro gamer."));
  return data as T;
}

export function getGamingPolicy(signal: AbortSignal) {
  return request<GamingPolicy>("gaming-policy", signal);
}

export async function saveGamingPolicy(policy: GamingPolicy, chatId?: string) {
  if (!Object.keys(policy.destinations).length && !chatId) return request<GamingPolicy>("gaming-policy", undefined, policy);
  const owned = new Set((await request<DestinationSummary[]>("destinations")).map((destination) => destination.chat_id));
  if (chatId && !owned.has(chatId)) throw new Error("Este destino não está mais cadastrado.");
  const destinations = Object.fromEntries(Object.entries(policy.destinations).filter(([id]) => owned.has(id)));
  return request<GamingPolicy>("gaming-policy", undefined, { ...policy, destinations });
}
