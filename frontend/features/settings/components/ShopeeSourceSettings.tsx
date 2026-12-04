import { Tabs } from "@base-ui/react/tabs";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { saveConfig } from "../api/settings-client";
import type { ConfigSummary } from "@/shared/contracts/user-config";
import { ShopeeDebugFeed } from "./ShopeeDebugFeed";

const tabClassName = "min-h-10 rounded-md px-3 text-sm font-medium text-muted-foreground hover:bg-hover hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring data-active:bg-muted data-active:text-foreground";

export function ShopeeSourceSettings({ config, hasCredentials }: { config?: ConfigSummary; hasCredentials: boolean }) {
  const [saved, setSaved] = useState(config);
  const [isEnabled, setIsEnabled] = useState(config?.config_data?.enabled === true);
  const [isDebug, setIsDebug] = useState(config?.config_data?.debug_mode === true);
  const [keyword, setKeyword] = useState(String(config?.config_data?.keyword ?? ""));
  const [discount, setDiscount] = useState(String(config?.config_data?.minimum_discount ?? 20));
  const [isSaving, setIsSaving] = useState(false);
  const [message, setMessage] = useState("");
  const isDebugActive = saved?.config_data?.enabled === true && saved.config_data.debug_mode === true;

  async function save() {
    setIsSaving(true);
    setMessage("");
    try {
      setSaved(await saveConfig("shopee_source", {
        enabled: isEnabled, debug_mode: isDebug, keyword: keyword.trim(), minimum_discount: Number(discount),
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
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>Fonte oficial da Shopee</CardTitle>
          {isDebugActive && <span className="rounded-full bg-muted px-2 py-1 text-xs font-medium text-foreground">Debug ativo · sem envios</span>}
        </div>
      </CardHeader>
      <CardContent className="p-5 sm:p-6">
        <Tabs.Root defaultValue="configuration" className="space-y-4">
          <Tabs.List aria-label="Fonte oficial da Shopee" className="flex flex-wrap gap-1 border-b pb-2">
            <Tabs.Tab value="configuration" className={tabClassName}>Configuração</Tabs.Tab>
            <Tabs.Tab value="diagnostics" className={tabClassName}>Diagnóstico</Tabs.Tab>
          </Tabs.List>
          <Tabs.Panel value="configuration" className="space-y-4">
            <p className="text-sm text-muted-foreground">Coleta a cada cinco minutos. A publicação automática usa destinos que aceitam a categoria Outras ofertas.</p>
            <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); void save(); }}>
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={isEnabled} disabled={isSaving || (!hasCredentials && !isEnabled)} onChange={(event) => setIsEnabled(event.target.checked)} />
                Ativar coleta oficial
              </label>
              <div>
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={isDebug} disabled={isSaving} onChange={(event) => setIsDebug(event.target.checked)} />
                  Modo debug — coletar sem publicar
                </label>
                <p className="mt-1 text-sm text-muted-foreground">Pode ser usado sem destinos. A mudança vale após salvar.</p>
              </div>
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
          </Tabs.Panel>
          <Tabs.Panel value="diagnostics">
            <ShopeeDebugFeed isCollecting={hasCredentials && isDebugActive} hasCredentials={hasCredentials} />
          </Tabs.Panel>
        </Tabs.Root>
      </CardContent>
    </Card>
  );
}
