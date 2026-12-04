import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { saveConfig } from "../api/settings-client";
import type { ConfigSummary } from "@/shared/contracts/user-config";

export function ShopeeSourceSettings({ config, hasCredentials }: { config?: ConfigSummary; hasCredentials: boolean }) {
  const [saved, setSaved] = useState(config);
  const [isEnabled, setIsEnabled] = useState(config?.config_data?.enabled === true);
  const [keyword, setKeyword] = useState(String(config?.config_data?.keyword ?? ""));
  const [discount, setDiscount] = useState(String(config?.config_data?.minimum_discount ?? 20));
  const [isSaving, setIsSaving] = useState(false);
  const [message, setMessage] = useState("");

  async function save() {
    setIsSaving(true);
    setMessage("");
    try {
      setSaved(await saveConfig("shopee_source", {
        enabled: isEnabled, keyword: keyword.trim(), minimum_discount: Number(discount),
      }, saved?.id));
      setMessage("Fonte Shopee salva.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Não foi possível salvar a fonte.");
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <Card className="gap-0 py-0">
      <CardHeader className="border-b p-5 sm:p-6">
        <CardTitle>Fonte oficial da Shopee</CardTitle>
        <p className="text-sm text-muted-foreground">Busca ofertas na API de afiliados a cada cinco minutos. Envia apenas a destinos que aceitam a categoria Outras ofertas.</p>
      </CardHeader>
      <CardContent className="p-5 sm:p-6">
        <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); void save(); }}>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={isEnabled} disabled={isSaving || (!hasCredentials && !isEnabled)} onChange={(event) => setIsEnabled(event.target.checked)} />
            Ativar coleta oficial
          </label>
          {!hasCredentials && <p className="text-sm text-muted-foreground">Cadastre as credenciais da Shopee em Afiliados.</p>}
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1 text-sm">Termo de busca
              <Input value={keyword} placeholder="Ex.: air fryer" maxLength={80} minLength={isEnabled ? 3 : undefined} required={isEnabled} onChange={(event) => setKeyword(event.target.value)} />
            </label>
            <label className="space-y-1 text-sm">Desconto mínimo (%)
              <Input type="number" value={discount} min={1} max={90} required onChange={(event) => setDiscount(event.target.value)} />
            </label>
          </div>
          <Button type="submit" disabled={isSaving || (isEnabled && !hasCredentials)}>{isSaving ? "Salvando…" : "Salvar fonte Shopee"}</Button>
          {message && <p role="status" className="text-sm">{message}</p>}
        </form>
      </CardContent>
    </Card>
  );
}
