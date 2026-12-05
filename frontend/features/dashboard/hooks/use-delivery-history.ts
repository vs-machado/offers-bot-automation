"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { getDeliveryHistory } from "@/features/dashboard/api/delivery-history-client";
import type { DeliveryHistoryData, DeliveryStatus } from "@/features/dashboard/types";

export const HISTORY_REFRESH_SECONDS = 30;

export function useDeliveryHistory(initialData: DeliveryHistoryData | null) {
  const [data, setData] = useState(initialData);
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState<DeliveryStatus | "">("");
  const [platform, setPlatform] = useState("");
  const [search, setSearch] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [error, setError] = useState(initialData ? "" : "Não foi possível carregar o histórico. Clique em Atualizar para tentar novamente.");
  const activeRequest = useRef<AbortController | null>(null);

  const loadHistory = useCallback(async (nextPage: number, nextStatus: DeliveryStatus | "", nextPlatform = platform, nextSearch?: string, background = false) => {
    if (background && activeRequest.current) return;
    activeRequest.current?.abort();
    const controller = new AbortController();
    activeRequest.current = controller;
    setIsLoading(!background);
    setIsRefreshing(background);
    try {
      const normalizedSearch = (nextSearch ?? search).trim().replace(/\s+/g, " ");
      const result = await getDeliveryHistory(nextPage, nextStatus, controller.signal, nextPlatform, normalizedSearch);
      if (controller.signal.aborted) return;
      setData(result);
      setLastUpdated(new Date());
      setPage(nextPage);
      setStatus(nextStatus);
      setPlatform(nextPlatform);
      setSearch(normalizedSearch);
      if (nextSearch !== undefined) setSearchInput(normalizedSearch);
      setError("");
      return true;
    } catch (cause) {
      if (!controller.signal.aborted) {
        setError(cause instanceof TypeError ? "Não foi possível conectar ao servidor. Confira sua conexão." : cause instanceof Error ? cause.message : "Não foi possível atualizar o histórico.");
      }
    } finally {
      if (activeRequest.current === controller) {
        activeRequest.current = null;
        setIsLoading(false);
        setIsRefreshing(false);
      }
    }
  }, [platform, search]);

  useEffect(() => {
    const interval = setInterval(() => {
      if (!document.hidden) void loadHistory(page, status, undefined, undefined, true);
    }, HISTORY_REFRESH_SECONDS * 1000);
    return () => clearInterval(interval);
  }, [loadHistory, page, status]);

  useEffect(() => () => {
    activeRequest.current?.abort();
    activeRequest.current = null;
  }, []);

  return { data, page, status, platform, search, searchInput, setSearchInput, isLoading, isRefreshing, lastUpdated, error, loadHistory };
}
