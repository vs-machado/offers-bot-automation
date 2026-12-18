import { getApiErrorMessage } from "@/lib/api-error-message";

export type WhatsAppSourceMode = "debug" | "publish";
export type WhatsAppSourceSelection = { connection_id: number; group_id: string; group_name: string; mode: WhatsAppSourceMode; allowed_terms: string[]; blocked_terms: string[]; reports: WhatsAppSourceReport[] };
export type WhatsAppSourceReport = {
  id: string;
  observed_at: string;
  decision: "eligible" | "duplicate" | "duplicate_telegram" | "no_offer" | "source_terms" | "processing_failure";
  title: string | null;
  price: string | null;
};
export type WhatsAppSourceData = { available: boolean; sources: WhatsAppSourceSelection[] };

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api/backend/users/me/whatsapp/${path}`, { cache: "no-store", ...options });
  const data = response.status === 204 ? undefined : await response.json().catch(() => null);
  if (!response.ok) throw new Error(getApiErrorMessage(data, "Não foi possível consultar a origem WhatsApp."));
  return data as T;
}

export const getWhatsAppSource = (signal?: AbortSignal) => request<WhatsAppSourceData>("source", { signal });
export const listSourceConnections = (signal: AbortSignal) => request<{ id: number; name: string }[]>("connections", { signal });
export const listSourceGroups = (connection: string, signal: AbortSignal) => request<{ id: string; name: string }[]>(`groups?connection_id=${encodeURIComponent(connection)}`, { signal });
export const saveWhatsAppSource = (connection_id: number, group_id: string, mode: WhatsAppSourceMode, allowed_terms: string[], blocked_terms: string[]) => request<void>("source", {
  method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ connection_id, group_id, mode, allowed_terms, blocked_terms }),
});
export const removeWhatsAppSource = (group: string) => request<void>(`source/${encodeURIComponent(group)}`, { method: "DELETE" });
