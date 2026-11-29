"use client";

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import * as api from "@/features/settings/api/settings-client";
import type { DestinationInput, SettingsData } from "@/features/settings/types";
import type { ConfigSummary, DestinationSummary } from "@/shared/contracts/user-config";
import type { ProviderType } from "@/lib/affiliate-providers";
import { getRequestErrorMessage } from "@/lib/api-error-message";

function readSourceDrafts(entries: unknown): Record<string, string> {
  if (!Array.isArray(entries)) return {};
  return Object.fromEntries(entries.flatMap((entry) => {
    if (typeof entry?.source !== "string" || !Array.isArray(entry.terms)) return [];
    return [[entry.source, entry.terms.filter((term: unknown) => typeof term === "string").join("\n")]];
  }));
}

export function useSettings(initialData: SettingsData) {
  const router = useRouter();
  const [configs, setConfigs] = useState(initialData.configs);
  const [destinations, setDestinations] = useState(initialData.destinations);
  const sourceConfig = initialData.configs.find((config) => config.config_type === "source_chats")?.config_data;
  const savedSources = sourceConfig?.source_chats;
  const [selectedSources, setSelectedSources] = useState<string[]>(Array.isArray(savedSources) ? savedSources.filter((url): url is string => typeof url === "string" && initialData.sources.some((source) => source.url === url)) : []);
  const [sourceBlacklists, setSourceBlacklists] = useState(() => readSourceDrafts(sourceConfig?.source_blacklists));
  const [sourceAllowlists, setSourceAllowlists] = useState(() => readSourceDrafts(sourceConfig?.source_allowlists));
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const busyLock = useRef(false);

  async function run(key: string, successMessage: string, operation: () => Promise<void>) {
    if (busyLock.current) return false;
    busyLock.current = true;
    setBusy(key);
    setError("");
    setMessage("");
    try {
      await operation();
      setMessage(successMessage);
      router.refresh();
      return true;
    } catch (cause) {
      setError(getRequestErrorMessage(cause, "Não foi possível salvar a alteração."));
      return false;
    } finally {
      busyLock.current = false;
      setBusy("");
    }
  }

  function replaceConfig(saved: ConfigSummary) {
    setConfigs((current) => [...current.filter((config) => config.id !== saved.id), saved]);
  }

  function saveProvider(type: ProviderType, data: Record<string, string>) {
    return run(type, "Configuração salva. As próximas ofertas usarão essa configuração.", async () => {
      const matches = configs.filter((config) => config.config_type === type);
      // Older setups may contain more than one record for the same store.
      if (!matches.length) replaceConfig(await api.saveConfig(type, data));
      for (const existing of matches) {
        // Amazon uses only the tag; do not resend legacy session fields.
        replaceConfig(await api.saveConfig(type, type === "amazon" ? data : { ...existing.config_data, ...data }, existing.id));
      }
    });
  }

  function disconnectProvider(type: ProviderType) {
    return run(type, "Integração removida. As ofertas dessa loja deixarão de ser publicadas.", async () => {
      const matches = configs.filter((config) => config.config_type === type);
      for (const config of matches) {
        await api.deleteConfig(config.id);
        setConfigs((current) => current.filter((item) => item.id !== config.id));
      }
    });
  }

  function changeSourceBlacklist(source: string, draft: string) {
    setSourceBlacklists((current) => ({ ...current, [source]: draft }));
  }

  function changeSourceAllowlist(source: string, draft: string) {
    setSourceAllowlists((current) => ({ ...current, [source]: draft }));
  }

  function saveSources() {
    return run("sources", "Grupos de origem atualizados.", async () => {
      const sourceTermsPayload = (drafts: Record<string, string>) => initialData.sources.flatMap(({ url }) => {
        const terms = (drafts[url] ?? "").split("\n").map((term) => term.trim()).filter(Boolean);
        return terms.length ? [{ source: url, terms }] : [];
      });
      const data = {
        source_chats: selectedSources,
        source_blacklists: sourceTermsPayload(sourceBlacklists),
        source_allowlists: sourceTermsPayload(sourceAllowlists),
      };
      const matches = configs.filter((config) => config.config_type === "source_chats");
      if (!matches.length) replaceConfig(await api.saveConfig("source_chats", data));
      for (const existing of matches) {
        replaceConfig(await api.saveConfig("source_chats", data, existing.id));
      }
    });
  }

  function saveDestination(data: DestinationInput, id?: number) {
    return run("destinations", "Destino salvo. Conexão e acesso verificados quando habilitado.", async () => {
      if (destinations.some((destination) => destination.chat_id === data.chat_id && destination.id !== id)) {
        throw new Error("Esse grupo ou canal já está cadastrado nos seus destinos.");
      }
      const saved = await api.saveDestination(data, id);
      setDestinations((current) => [...current.filter((destination) => destination.id !== saved.id), saved]);
    });
  }

  function toggleDestination(destination: DestinationSummary) {
    return saveDestination({ chat_id: destination.chat_id, title: destination.title ?? null, chat_type: destination.chat_type ?? "group", enabled: !destination.enabled, platform: destination.platform ?? "telegram", categories: destination.categories ?? null }, destination.id);
  }

  function removeDestination(id: number) {
    return run("destinations", "Destino removido. Novas ofertas não serão enviadas para ele.", async () => {
      await api.deleteDestination(id);
      setDestinations((current) => current.filter((destination) => destination.id !== id));
    });
  }

  function handleWhatsAppDisconnect() {
    setDestinations((current) => current.map((destination) => destination.platform === "whatsapp" ? { ...destination, enabled: false } : destination));
    setError("");
    setMessage("WhatsApp desconectado. Reconecte a conta e habilite os destinos para retomar a publicação.");
    router.refresh();
  }

  return { configs, destinations, selectedSources, setSelectedSources, sourceBlacklists, changeSourceBlacklist, sourceAllowlists, changeSourceAllowlist, busy, error, message, saveProvider, disconnectProvider, saveSources, saveDestination, toggleDestination, removeDestination, handleWhatsAppDisconnect };
}

export type SettingsState = ReturnType<typeof useSettings>;
