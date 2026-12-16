"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { getStatusPreview, publishStatus } from "@/features/dashboard/api/status-publication-client";

const outcomes = {
  sent: "Publicado no Status.",
  failed: "Não foi possível publicar no Status.",
  uncertain: "Publicação não confirmada. Verifique o Status no WhatsApp; o envio não será repetido.",
  expired: "A oferta expirou antes do envio.",
};

export function StatusPostAction({ deliveryId, onPosted }: { deliveryId: string; onPosted: () => void }) {
  const [preview, setPreview] = useState<Awaited<ReturnType<typeof getStatusPreview>> | null>(null);
  const [busy, setBusy] = useState<"preview" | "publish" | null>(null);
  const [message, setMessage] = useState<{ text: string; isError: boolean } | null>(null);
  const [hasAttempted, setHasAttempted] = useState(false);

  async function generatePreview() {
    setBusy("preview");
    setMessage(null);
    try {
      setPreview(await getStatusPreview(deliveryId));
    } catch (error) {
      setMessage({ text: error instanceof Error ? error.message : "Não foi possível gerar a prévia.", isError: true });
    } finally {
      setBusy(null);
    }
  }

  async function confirmPublication() {
    if (!preview) return;
    setBusy("publish");
    setMessage(null);
    try {
      const result = await publishStatus(deliveryId, preview.fingerprint);
      setHasAttempted(true);
      setMessage({ text: [outcomes[result.status], result.reason].filter(Boolean).join(" "), isError: result.status !== "sent" });
    } catch (error) {
      setMessage({ text: error instanceof Error ? error.message : "Não foi possível confirmar o envio. Confira o histórico.", isError: true });
    } finally {
      setPreview(null);
      setBusy(null);
      onPosted();
    }
  }

  return (
    <section className="space-y-2 rounded-lg border bg-card p-3" aria-label="Status do WhatsApp">
      <p className="text-sm font-medium">Publicar no Status do WhatsApp</p>
      <p className="text-xs/relaxed text-muted-foreground">
        Envio único para a conta e a audiência salvas nas <Link href="/settings/destinations#whatsapp" className="underline">configurações de Status</Link>. A OpenAI cobra pela geração da prévia. Confira foto, preço e cupom antes de confirmar.
      </p>
      {preview ? (
        <>
          <Image unoptimized src={`data:image/jpeg;base64,${preview.image}`} alt="Prévia da oferta no Status" width={864} height={1536} className="h-auto w-40 rounded-md" />
          <p className="text-xs text-muted-foreground">Conta: {preview.account} · {preview.audience_count} {preview.audience_count === 1 ? "contato" : "contatos"}</p>
          <div className="flex flex-wrap gap-2">
            <Button type="button" disabled={busy !== null} onClick={confirmPublication}>{busy === "publish" ? "Publicando…" : "Confirmar publicação"}</Button>
            <Button type="button" variant="ghost" disabled={busy !== null} onClick={() => setPreview(null)}>Cancelar</Button>
          </div>
        </>
      ) : !hasAttempted && (
        <Button type="button" variant="outline" disabled={busy !== null} onClick={generatePreview}>{busy === "preview" ? "Gerando prévia…" : "Gerar prévia do Status"}</Button>
      )}
      {message && <p role={message.isError ? "alert" : "status"} className={message.isError ? "text-xs text-destructive" : "text-xs"}>{message.text}</p>}
    </section>
  );
}
