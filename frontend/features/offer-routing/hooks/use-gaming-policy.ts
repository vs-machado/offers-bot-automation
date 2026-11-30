"use client";

import { useEffect, useRef, useState } from "react";
import { getGamingPolicy, saveGamingPolicy } from "../api/gaming-policy-client";
import type { GamingPolicy } from "../types";

export function useGamingPolicy() {
  const [policy, setPolicy] = useState<GamingPolicy>({ platforms: {}, destinations: {} });
  const [isLoading, setIsLoading] = useState(true);
  const [savingScope, setSavingScope] = useState<string | null>(null);
  const [loadError, setLoadError] = useState("");
  const [feedback, setFeedback] = useState<{ scope: string; text: string; error?: boolean } | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const lock = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    getGamingPolicy(controller.signal).then((loaded) => {
      if (controller.signal.aborted) return;
      setPolicy(loaded);
      setLoadError("");
    }).catch((cause: unknown) => {
      if (!controller.signal.aborted) setLoadError(cause instanceof Error ? cause.message : "Não foi possível carregar o filtro gamer.");
    }).finally(() => {
      if (!controller.signal.aborted) setIsLoading(false);
    });
    return () => controller.abort();
  }, [loadAttempt]);

  async function save(scope: string, next: GamingPolicy, chatId?: string) {
    if (lock.current) return;
    lock.current = true;
    setSavingScope(scope);
    setFeedback(null);
    try {
      setPolicy(await saveGamingPolicy(next, chatId));
      setFeedback({ scope, text: "Regra salva. Vale também para ofertas aguardando envio." });
    } catch (cause: unknown) {
      setFeedback({ scope, text: cause instanceof Error ? cause.message : "Não foi possível salvar o filtro gamer.", error: true });
    } finally {
      lock.current = false;
      setSavingScope(null);
    }
  }

  function retry() {
    setIsLoading(true);
    setLoadAttempt((value) => value + 1);
  }

  return { policy, isLoading, savingScope, loadError, feedback, save, retry };
}
