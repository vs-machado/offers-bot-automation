import { useState } from "react";
import { Button } from "@/components/ui/button";
import { fetchDeliveryPreview, type DeliveryPreview } from "../api/delivery-history-client";
import { formatDeliveryDate } from "../lib/delivery-presentation";

const labels = { eligible: "Elegível agora", waiting: "Aguardaria na fila", blocked: "Não seria enviada" };

export function DeliveryPreviewAction({ id }: { id: string }) {
  const [preview, setPreview] = useState<DeliveryPreview>();
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");

  async function simulate() {
    setIsLoading(true);
    setError("");
    try {
      setPreview(await fetchDeliveryPreview(id));
    } catch (error) {
      setError(error instanceof Error ? error.message : "Simulação indisponível.");
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <div className="space-y-2 text-xs">
      <Button variant="outline" size="sm" onClick={simulate} disabled={isLoading}>
        {isLoading ? "Simulando…" : "Prévia e simulação"}
      </Button>
      {error && <p role="alert">{error}</p>}
      {preview && <div aria-live="polite" className="space-y-1 rounded-md border p-2">
        <strong>{labels[preview.status]} · simulação sem envio</strong>
        {preview.reason && <p>{preview.reason}</p>}
        {preview.next_at && <p>Próxima janela estimada: {formatDeliveryDate(preview.next_at)}</p>}
        {preview.text && <p className="whitespace-pre-wrap wrap-anywhere">{preview.text}</p>}
        {preview.has_image && <p className="text-muted-foreground">Imagem remota registrada neste envio.</p>}
      </div>}
    </div>
  );
}
