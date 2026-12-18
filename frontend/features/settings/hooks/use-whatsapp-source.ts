import { useEffect, useState } from "react";
import { getWhatsAppSource, listSourceConnections, listSourceGroups, removeWhatsAppSource, saveWhatsAppSource, type WhatsAppSourceData, type WhatsAppSourceMode, type WhatsAppSourceSelection } from "../api/whatsapp-source-client";
import { getRequestErrorMessage } from "@/lib/api-error-message";

const errorText = "Não foi possível atualizar a origem WhatsApp.";

export function useWhatsAppSource() {
  const [data, setData] = useState<WhatsAppSourceData>();
  const [connections, setConnections] = useState<{ id: number; name: string }[]>([]);
  const [connection, setConnection] = useState("");
  const [group, setGroup] = useState("");
  const [mode, setMode] = useState<WhatsAppSourceMode>("debug");
  const [allowed, setAllowed] = useState("");
  const [blocked, setBlocked] = useState("");
  const [groupResult, setGroupResult] = useState<{ connection: string; groups: { id: string; name: string }[]; error?: string }>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const isCollecting = Boolean(data?.sources.length && data.available);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const source = await getWhatsAppSource(controller.signal);
        if (controller.signal.aborted) return;
        setData(source);
        if (!source.available) return;
        const rows = await listSourceConnections(controller.signal);
        if (controller.signal.aborted) return;
        setConnections(rows);
        setConnection((value) => value || String(rows[0]?.id ?? ""));
      } catch (cause) {
        if (!controller.signal.aborted) setError(getRequestErrorMessage(cause, errorText));
      }
    })();
    return () => controller.abort();
  }, [revision]);

  useEffect(() => {
    if (!connection) return;
    const controller = new AbortController();
    void listSourceGroups(connection, controller.signal).then(
      (groups) => { if (!controller.signal.aborted) setGroupResult({ connection, groups }); },
      (cause: unknown) => { if (!controller.signal.aborted) setGroupResult({ connection, groups: [], error: getRequestErrorMessage(cause, errorText) }); },
    );
    return () => controller.abort();
  }, [connection, revision]);

  useEffect(() => {
    if (!isCollecting || busy) return;
    const controller = new AbortController();
    const timer = setInterval(() => {
      if (!document.hidden) void getWhatsAppSource(controller.signal).then(
        (result) => { if (!controller.signal.aborted) setData(result); },
        () => undefined,
      );
    }, 30_000);
    return () => { clearInterval(timer); controller.abort(); };
  }, [isCollecting, busy]);

  function changeGroup(id: string, saved = data?.sources.find((item) => item.group_id === id)) {
    setGroup(id);
    setMode(saved?.mode ?? "debug");
    setAllowed(saved?.allowed_terms.join("\n") ?? "");
    setBlocked(saved?.blocked_terms.join("\n") ?? "");
  }

  function edit(saved: WhatsAppSourceSelection) {
    setConnection(String(saved.connection_id));
    changeGroup(saved.group_id, saved);
  }

  async function save(removeGroup?: string) {
    setBusy(true);
    setError("");
    try {
      if (removeGroup) await removeWhatsAppSource(removeGroup);
      else await saveWhatsAppSource(Number(connection), group, mode, allowed.split("\n").map((term) => term.trim()).filter(Boolean), blocked.split("\n").map((term) => term.trim()).filter(Boolean));
      setData(await getWhatsAppSource());
      if (removeGroup === group) changeGroup("");
    } catch (cause) {
      setError(getRequestErrorMessage(cause, errorText));
    } finally {
      setBusy(false);
    }
  }

  return { data, connections, connection, group, mode, setMode, allowed, setAllowed, blocked, setBlocked, changeGroup, edit, changeConnection: (id: string) => { setConnection(id); changeGroup(""); }, groups: groupResult?.connection === connection ? groupResult.groups : [], groupError: groupResult?.connection === connection ? groupResult.error : undefined, error, busy, save, refresh: () => { setError(""); setRevision((n) => n + 1); } };
}
