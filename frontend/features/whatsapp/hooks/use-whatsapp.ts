"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import * as api from "@/features/whatsapp/api/whatsapp-client";
import type { WhatsAppChat, WhatsAppStatus } from "@/features/whatsapp/types";
import { getRequestErrorMessage } from "@/lib/api-error-message";

export function useWhatsApp({ connectionOnly = false, connectionId }: { connectionOnly?: boolean; connectionId?: number } = {}) {
  const [connection, setConnection] = useState<WhatsAppStatus>({ status: "LOADING", name: null });
  const [qr, setQr] = useState("");
  const [groups, setGroups] = useState<WhatsAppChat[]>([]);
  const [channels, setChannels] = useState<WhatsAppChat[]>([]);
  const [channelsError, setChannelsError] = useState("");
  const [groupsError, setGroupsError] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [repairPrepared, setRepairPrepared] = useState(false);
  const actionPending = useRef(false);
  const statusPoll = useRef<Promise<void> | null>(null);
  const connectionScope = useRef<object | null>(null);
  const lastStatus = useRef("");

  const fetchChats = useCallback(async () => {
    const [groupResult, channelResult] = await Promise.allSettled([api.getWhatsAppGroups(connectionId), api.getWhatsAppChannels(connectionId)]);
    if (groupResult.status === "fulfilled") {
      setGroups(groupResult.value);
      setGroupsError("");
    } else {
      setGroups([]);
      setGroupsError(getRequestErrorMessage(groupResult.reason, "Não foi possível listar grupos. Tente atualizar destinos."));
    }
    if (channelResult.status === "fulfilled") {
      setChannels(channelResult.value);
      setChannelsError("");
    } else {
      setChannels([]);
      setChannelsError("Canais indisponíveis nesta conexão. Tente atualizar destinos ou selecione grupos, se disponíveis.");
    }
  }, [connectionId]);

  const applyStatus = useCallback(async (status: WhatsAppStatus) => {
    const previous = lastStatus.current;
    lastStatus.current = status.status;
    if (previous !== status.status) setActionError("");
    setConnection(status);
    if (status.status !== "STOPPED" || status.session_exists === false) setRepairPrepared(false);
    if (status.status !== "SCAN_QR_CODE") setQr("");
    if (!connectionOnly && status.status === "WORKING" && previous !== "WORKING") {
      await fetchChats();
    } else if (status.status !== "WORKING") {
      setGroups([]);
      setChannels([]);
      setGroupsError("");
      setChannelsError("");
    }
    if (status.status === "SCAN_QR_CODE") {
      try {
        setQr((await api.getWhatsAppQr(connectionId)).qr);
      } catch (cause) {
        setQr("");
        throw cause;
      }
    }
  }, [connectionId, connectionOnly, fetchChats]);

  const refresh = useCallback(async () => {
    if (actionPending.current || statusPoll.current) return;
    const poll = (async () => {
      try {
        await applyStatus(await api.getWhatsAppStatus(connectionId));
        setError("");
      } catch (cause) {
        setError(getRequestErrorMessage(cause, "Não foi possível consultar o WhatsApp."));
      }
    })();
    statusPoll.current = poll;
    try {
      await poll;
    } finally {
      statusPoll.current = null;
    }
  }, [applyStatus, connectionId]);

  useEffect(() => {
    connectionScope.current = {};
    const initial = setTimeout(() => void refresh(), 0);
    const timer = setInterval(() => void refresh(), 5000);
    return () => {
      connectionScope.current = null;
      clearTimeout(initial);
      clearInterval(timer);
    };
  }, [refresh]);

  async function run(operation: () => Promise<void>) {
    if (actionPending.current) return false;
    actionPending.current = true;
    const scope = connectionScope.current;
    setBusy(true);
    try {
      // Give the user action priority over subsequent polls without racing an in-flight read.
      await statusPoll.current;
      if (!scope || scope !== connectionScope.current) return false;
      setError("");
      setActionError("");
      await operation();
      return true;
    } catch (cause) {
      setActionError(getRequestErrorMessage(cause, "Não foi possível atualizar o WhatsApp."));
      return false;
    } finally {
      actionPending.current = false;
      setBusy(false);
    }
  }

  async function applyPairingStatus(status: WhatsAppStatus) {
    try {
      await applyStatus(status);
    } catch (cause) {
      setError(getRequestErrorMessage(cause, "Não foi possível obter o QR do WhatsApp."));
    }
  }

  function start() {
    return run(async () => applyPairingStatus(await api.startWhatsApp(connectionId)));
  }

  function prepareRepair() {
    return run(async () => {
      await applyStatus(await api.rePairWhatsApp("prepare", connectionId));
      setRepairPrepared(true);
    });
  }

  function resetPairing() {
    return run(async () => {
      setRepairPrepared(false);
      await applyPairingStatus(await api.rePairWhatsApp("reset", connectionId));
    });
  }

  function disconnect() {
    return run(async () => {
      await api.disconnectWhatsApp(connectionId);
      await applyStatus({ status: "STOPPED", name: null });
    });
  }

  function loadGroups() {
    return run(fetchChats);
  }

  return { connection, qr, groups, channels, groupsError, channelsError, busy, error: error || actionError, start, disconnect, loadGroups, refresh, repairPrepared, prepareRepair, resetPairing, cancelRepair: () => setRepairPrepared(false) };
}
