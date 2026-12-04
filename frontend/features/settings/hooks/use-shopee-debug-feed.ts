import { useEffect, useState } from "react";
import { getShopeeDebugRuns } from "../api/shopee-debug-client";
import type { ShopeeDebugRun } from "../types";

export function useShopeeDebugFeed(isCollecting: boolean) {
  const [runs, setRuns] = useState<ShopeeDebugRun[] | null>(null);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const data = await getShopeeDebugRuns(controller.signal);
        if (!controller.signal.aborted) {
          setRuns(data);
          setError("");
        }
      } catch (cause) {
        if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "Não foi possível atualizar o feed.");
      } finally {
        if (!controller.signal.aborted && isCollecting) timer = setTimeout(load, 30_000);
      }
    }
    void load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [isCollecting, refreshKey]);

  return { runs, error, refresh: () => setRefreshKey((key) => key + 1) };
}
