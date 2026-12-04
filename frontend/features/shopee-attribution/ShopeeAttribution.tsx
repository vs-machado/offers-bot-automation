"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { fetchShopeeReport, type ShopeeReport } from "./api/report-client";

const brl = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });

export function ShopeeAttribution() {
  const [report, setReport] = useState<ShopeeReport>();
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");

  async function load() {
    setIsLoading(true);
    setError("");
    try {
      setReport(await fetchShopeeReport());
    } catch (error) {
      setError(error instanceof Error ? error.message : "Relatório indisponível.");
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <details className="mb-3 shrink-0 rounded-md border bg-card p-3 text-sm">
      <summary className="cursor-pointer font-medium">Comissões Shopee por destino</summary>
      <div className="mt-3 space-y-2">
        <Button variant="outline" size="sm" disabled={isLoading} onClick={load}>
          {isLoading ? "Consultando Shopee…" : "Consultar últimos 7 dias"}
        </Button>
        {error && <p role="alert">{error}</p>}
        {report && (
          <div className="max-h-48 overflow-auto" aria-live="polite">
            {report.destinations.length ? (
              <table className="w-full text-left">
                <thead><tr><th>Destino</th><th>Pedidos concluídos</th><th>Comissão atribuída</th></tr></thead>
                <tbody>
                  {report.destinations.map((row) => (
                    <tr key={row.chat_id} className="border-t">
                      <td>{row.title} <small>({row.platform === "whatsapp" ? "WhatsApp" : "Telegram"})</small></td>
                      <td>{row.orders}</td>
                      <td>{brl.format(Number(row.commission))}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : <p>Nenhum destino cadastrado.</p>}
          </div>
        )}
      </div>
    </details>
  );
}
