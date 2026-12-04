import { Button } from "@/components/ui/button";
import { useShopeeDebugFeed } from "../hooks/use-shopee-debug-feed";
import type { ShopeeDebugDecision } from "../types";

const decisions: Record<ShopeeDebugDecision, string> = {
  eligible: "Passou no filtro da fonte",
  invalid_product: "Produto sem identificação ou título válido",
  invalid_price: "Preço ausente ou inválido",
  price_range: "Preço varia entre versões do produto",
  invalid_discount: "Desconto ausente ou inválido",
  below_discount: "Desconto abaixo do mínimo",
  duplicate: "Produto e preço repetidos",
  poll_limit: "Limite de 3 ofertas por coleta",
};

const date = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });
const money = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });

function priceLabel(min: string | null, max: string | null) {
  if (min === null || !Number.isFinite(Number(min))) return "Preço indisponível";
  const price = money.format(Number(min));
  return max !== null && Number.isFinite(Number(max)) && Number(max) !== Number(min)
    ? `${price} a ${money.format(Number(max))}`
    : price;
}

export function ShopeeDebugFeed({ isCollecting, hasCredentials }: { isCollecting: boolean; hasCredentials: boolean }) {
  const { runs, error, refresh } = useShopeeDebugFeed(isCollecting);

  return (
    <section className="space-y-3" aria-labelledby="shopee-debug-title">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id="shopee-debug-title" className="font-medium">Histórico de coletas</h3>
        <Button type="button" variant="outline" size="sm" onClick={refresh}>Atualizar feed</Button>
      </div>
      <p className="text-sm text-muted-foreground">
        Últimas 12 coletas e decisões dos filtros da fonte, antes das regras de publicação de cada destino.
      </p>
      {!isCollecting && <p className="text-sm text-muted-foreground">
        {hasCredentials ? "Para registrar novas coletas, habilite a fonte e salve o modo debug na aba Configuração." : "Cadastre as credenciais da Shopee em Afiliados para registrar novas coletas."}
      </p>}
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {runs === null && !error && <p role="status" className="text-sm text-muted-foreground">Carregando o feed…</p>}
      {runs?.length === 0 && <p className="text-sm text-muted-foreground">Nenhuma coleta de diagnóstico registrada ainda.</p>}
      {runs?.map((run, index) => {
        const eligible = run.items.filter((item) => item.decision === "eligible").length;
        return (
          <details key={run.observed_at} open={index === 0} className="rounded-lg border p-3 text-sm">
            <summary className="cursor-pointer font-medium">
              <time dateTime={run.observed_at} suppressHydrationWarning>{date.format(new Date(run.observed_at))}</time>
              {` · ${run.keyword} · ${run.provider_error ? "Falha na coleta" : `${run.items.length} coletadas, ${eligible} elegíveis`}`}
            </summary>
            <p className="mt-2 text-muted-foreground">
              {`Desconto mínimo: ${run.minimum_discount}% · Destinos ativos para Outras ofertas: ${run.matching_destinations}`}
            </p>
            {run.provider_error ? (
              <p className="mt-2">Não foi possível consultar a Shopee. Se persistir, confira suas credenciais em Afiliados.</p>
            ) : run.items.length === 0 ? (
              <p className="mt-2">A Shopee não retornou ofertas para esse termo.</p>
            ) : (
              <ol className="mt-2 divide-y">
                {run.items.map((item, position) => (
                  <li key={position} className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1 py-2">
                    <div className="min-w-0 wrap-break-word">
                      {item.url ? <a href={item.url} target="_blank" rel="noreferrer" className="underline">{item.title ?? "Produto sem título"}</a> : (item.title ?? "Produto sem título")}
                      <p className="text-muted-foreground">{priceLabel(item.price_min, item.price_max)}{item.discount !== null && ` · ${item.discount}% de desconto`}</p>
                    </div>
                    <span className={item.decision === "eligible" ? "font-medium" : "text-muted-foreground"}>
                      {decisions[item.decision]}
                    </span>
                  </li>
                ))}
              </ol>
            )}
          </details>
        );
      })}
    </section>
  );
}
