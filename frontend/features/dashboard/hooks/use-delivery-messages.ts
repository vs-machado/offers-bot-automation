import { useEffect, useState } from "react";
import { fetchDeliveryMessages } from "../api/delivery-history-client";

type LoadResult = { key: string; messages: Record<string, string> } | { key: string; error: string };

export function useDeliveryMessages(ids: string[], open: boolean) {
  const key = ids.length ? JSON.stringify(ids) : "";
  const [result, setResult] = useState<LoadResult>();

  useEffect(() => {
    if (!open || !key) return;
    const controller = new AbortController();
    void fetchDeliveryMessages(JSON.parse(key), controller.signal).then(
      (messages) => { if (!controller.signal.aborted) setResult({ key, messages }); },
      (error: unknown) => { if (!controller.signal.aborted) setResult({ key, error: error instanceof Error ? error.message : "Mensagem indisponível." }); },
    );
    return () => controller.abort();
  }, [key, open]);

  return result?.key === key ? result : undefined;
}
