"use client";

import { useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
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
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold tracking-tight">Comissões</h1>
      <Card>
        <CardHeader>
          <CardTitle>Shopee por destino</CardTitle>
          <CardDescription>
            Consulte pedidos concluídos vinculados aos links que o bot identificou por grupo ou canal nos últimos sete dias.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="outline" disabled={isLoading} onClick={load}>
              {isLoading ? "Consultando Shopee…" : "Consultar últimos 7 dias"}
            </Button>
            <Link href="/settings/affiliates?provider=shopee" className="text-primary-text underline-offset-4 hover:underline">Configurar Shopee</Link>
          </div>
          {error && <p role="alert" className="text-destructive">{error}</p>}
          {report && (
            <div className="overflow-x-auto" aria-live="polite">
              {report.destinations.length ? (
                <table className="w-full text-left">
                  <thead className="text-muted-foreground">
                    <tr><th scope="col" className="p-2">Destino</th><th scope="col" className="p-2">Pedidos concluídos</th><th scope="col" className="p-2">Comissão atribuída</th></tr>
                  </thead>
                  <tbody>
                    {report.destinations.map((row) => (
                      <tr key={row.chat_id} className="border-t">
                        <td className="p-2">{row.title} <small>({row.platform === "whatsapp" ? "WhatsApp" : "Telegram"})</small></td>
                        <td className="p-2 tabular-nums">{row.orders}</td>
                        <td className="p-2 whitespace-nowrap tabular-nums">{brl.format(Number(row.commission))}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <p>Nenhum destino cadastrado.</p>}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
