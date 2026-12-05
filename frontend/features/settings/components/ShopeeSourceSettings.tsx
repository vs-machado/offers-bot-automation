import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { RadioGroup, RadioItem } from "@/components/ui/radio-group";
import { saveConfig } from "../api/settings-client";
import type { ConfigSummary } from "@/shared/contracts/user-config";
import { ShopeeDebugFeed } from "./ShopeeDebugFeed";

const collectionModes = [
  { value: "off", label: "Desativado", description: "Não busca ofertas na Shopee." },
  { value: "debug", label: "Coletar sem publicar (debug)", description: "Busca ofertas e registra o resultado dos filtros. Funciona sem destinos." },
  { value: "publish", label: "Coletar e publicar", description: "Busca ofertas e envia aos destinos que aceitam Outras ofertas." },
] as const;

type CollectionMode = (typeof collectionModes)[number]["value"];
type SavedSearch = { keyword: string; minimum_discount: number };
const maxSearches = 5;

function getCollectionMode(config?: ConfigSummary): CollectionMode {
  if (config?.config_data?.enabled !== true) return "off";
  return config.config_data.debug_mode === true ? "debug" : "publish";
}

function getSavedSearches(config?: ConfigSummary): SavedSearch[] {
  const data = config?.config_data;
  if (Array.isArray(data?.searches)) return data.searches;
  const keyword = typeof data?.keyword === "string" ? data.keyword.trim() : "";
  return keyword.length >= 3 ? [{ keyword, minimum_discount: Number(data?.minimum_discount ?? 20) }] : [];
}

export function ShopeeSourceSettings({ config, hasCredentials, isVisible }: { config?: ConfigSummary; hasCredentials: boolean; isVisible: boolean }) {
  const [saved, setSaved] = useState(config);
  const [mode, setMode] = useState<CollectionMode>(() => getCollectionMode(config));
  const [keyword, setKeyword] = useState("");
  const [discount, setDiscount] = useState("20");
  const [editing, setEditing] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [isDiagnosticsOpen, setIsDiagnosticsOpen] = useState(false);
  const savedMode = getCollectionMode(saved);
  const isDebugActive = savedMode === "debug";
  const searches = getSavedSearches(saved);
  const atLimit = searches.length >= maxSearches;
  const mustKeepSearch = savedMode !== "off" && searches.length === 1;

  function resetSearchForm() {
    setKeyword("");
    setDiscount("20");
    setEditing(null);
  }

  async function save(nextMode: CollectionMode, nextSearches: SavedSearch[], success: string) {
    setIsSaving(true);
    setMessage("");
    setError("");
    try {
      setSaved(await saveConfig("shopee_source", {
        enabled: nextMode !== "off", debug_mode: nextMode === "debug", searches: nextSearches,
      }, saved?.id));
      setMessage(success);
      return true;
    } catch (error) {
      setError(error instanceof Error ? error.message : "Não foi possível salvar a alteração.");
      return false;
    } finally {
      setIsSaving(false);
    }
  }

  async function saveSearch() {
    const term = keyword.trim();
    if (term.length < 3) {
      setError("Digite pelo menos três caracteres para o termo de busca.");
      return;
    }
    if (searches.some((search) => search.keyword !== editing && search.keyword.toLowerCase() === term.toLowerCase())) {
      setError("Já existe uma busca com esse termo.");
      return;
    }
    const search = { keyword: term, minimum_discount: Number(discount) };
    const next = editing === null ? [...searches, search] : searches.map((item) => item.keyword === editing ? search : item);
    if (await save(savedMode, next, editing === null ? "Busca adicionada." : "Busca atualizada.")) resetSearchForm();
  }

  async function removeSearch(term: string) {
    if (await save(savedMode, searches.filter((search) => search.keyword !== term), "Busca removida.")) {
      if (editing === term) resetSearchForm();
    }
  }

  return (
    <Card className="gap-0 py-0">
      <CardHeader className="border-b p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>Ofertas da Shopee</CardTitle>
          {isDebugActive && <span className="rounded-full bg-muted px-2 py-1 text-xs font-medium text-foreground">Debug ativo · sem envios</span>}
        </div>
      </CardHeader>
      <CardContent className="space-y-5 p-5 sm:p-6">
        <section className="space-y-3" aria-labelledby="shopee-mode-title">
          <h3 id="shopee-mode-title" className="font-medium">Modo de coleta</h3>
          <RadioGroup aria-labelledby="shopee-mode-title" value={mode} disabled={isSaving} className="space-y-2" onValueChange={(value) => {
            const next = collectionModes.find((item) => item.value === value);
            if (next) setMode(next.value);
          }}>
            {collectionModes.map(({ value, label, description }) => (
              <div key={value} className="flex items-start gap-2 text-sm">
                <RadioItem id={`shopee-mode-${value}`} aria-describedby={`shopee-mode-${value}-hint`} className="mt-0.5" value={value} disabled={!hasCredentials && value !== "off" && value !== savedMode} />
                <div>
                  <label htmlFor={`shopee-mode-${value}`} className="font-medium">{label}</label>
                  <p id={`shopee-mode-${value}-hint`} className="text-muted-foreground">{description}</p>
                </div>
              </div>
            ))}
          </RadioGroup>
          {!hasCredentials && <p className="text-sm text-muted-foreground">Cadastre as credenciais da Shopee em Afiliados.</p>}
          {mode !== "off" && searches.length === 0 && <p className="text-sm text-muted-foreground">Adicione uma busca abaixo para ativar a coleta.</p>}
          <Button type="button" disabled={isSaving || mode === savedMode || (mode !== "off" && (!hasCredentials || !searches.length))} onClick={() => void save(mode, searches, "Modo de coleta atualizado.")}>Salvar modo de coleta</Button>
        </section>
        <section className="space-y-3 border-t pt-4" aria-labelledby="shopee-searches-title">
          <h3 id="shopee-searches-title" className="font-medium">Buscas salvas <span className="text-sm font-normal text-muted-foreground">({searches.length}/{maxSearches})</span></h3>
          <p className="text-sm text-muted-foreground">A Shopee consulta um termo por vez, alternando entre as buscas a cada cinco minutos.</p>
          {searches.length ? (
            <ul className="divide-y rounded-lg border px-3">
              {searches.map((search) => (
                <li key={search.keyword} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                  <div className="min-w-0 wrap-break-word">
                    <p className="font-medium">{search.keyword}</p>
                    <p className="text-muted-foreground">Desconto mínimo: {search.minimum_discount}%</p>
                  </div>
                  <div className="flex gap-1">
                    <Button type="button" size="sm" variant="ghost" disabled={isSaving} aria-label={`Editar busca ${search.keyword}`} onClick={() => { setEditing(search.keyword); setKeyword(search.keyword); setDiscount(String(search.minimum_discount)); }}>Editar</Button>
                    <Button type="button" size="sm" variant="ghost" disabled={isSaving || mustKeepSearch} aria-label={`Remover busca ${search.keyword}`} onClick={() => void removeSearch(search.keyword)}>Remover</Button>
                  </div>
                </li>
              ))}
            </ul>
          ) : <p className="text-sm text-muted-foreground">Nenhuma busca salva.</p>}
          {mustKeepSearch && <p className="text-xs text-muted-foreground">Para remover a última busca, desative a coleta primeiro.</p>}
          {(!atLimit || editing !== null) && (
            <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); void saveSearch(); }}>
              <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(9rem,auto)]">
                <label className="space-y-1 text-sm">Termo de busca
                  <Input value={keyword} placeholder="Ex.: air fryer" maxLength={80} minLength={3} required disabled={isSaving} onChange={(event) => setKeyword(event.target.value)} />
                </label>
                <label className="space-y-1 text-sm">Desconto mínimo (%)
                  <Input type="number" value={discount} min={1} max={90} required disabled={isSaving} onChange={(event) => setDiscount(event.target.value)} />
                </label>
              </div>
              <div className="flex gap-2">
                <Button type="submit" variant="outline" disabled={isSaving}>{editing === null ? "Adicionar busca" : "Salvar edição"}</Button>
                {editing !== null && <Button type="button" variant="ghost" disabled={isSaving} onClick={resetSearchForm}>Cancelar</Button>}
              </div>
            </form>
          )}
        </section>
        {message && <p role="status" className="text-sm">{message}</p>}
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <details className="border-t pt-4" onToggle={(event) => setIsDiagnosticsOpen(event.currentTarget.open)}>
          <summary className="cursor-pointer text-sm font-medium">Ver diagnóstico da coleta</summary>
          {isVisible && isDiagnosticsOpen && (
            <div className="pt-4">
              <ShopeeDebugFeed isCollecting={hasCredentials && isDebugActive} hasCredentials={hasCredentials} />
            </div>
          )}
        </details>
      </CardContent>
    </Card>
  );
}
