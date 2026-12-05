"use client";

import { useMemo, useRef, useState } from "react";
import { CheckCheck, ChevronDown, ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, CircleAlert, Clock3, Hourglass, Inbox, RefreshCw, Search, SlidersHorizontal, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card } from "@/components/ui/card";
import { SelectField } from "@/components/ui/select";
import { PublicationDetails } from "@/features/dashboard/components/PublicationDetails";
import { PublicationRow } from "@/features/dashboard/components/PublicationRow";
import { HISTORY_REFRESH_SECONDS, useDeliveryHistory } from "@/features/dashboard/hooks/use-delivery-history";
import { deliveryStatusLabels } from "@/features/dashboard/lib/delivery-presentation";
import { groupPublications } from "@/features/dashboard/lib/group-publications";
import type { DeliveryHistoryData, DeliveryStatus, Publication } from "@/features/dashboard/types";
import type { DestinationSummary } from "@/shared/contracts/user-config";
import styles from "./publication-table.module.css";

const number = new Intl.NumberFormat("pt-BR");
const refreshedTime = new Intl.DateTimeFormat("pt-BR", { timeStyle: "medium", timeZone: "America/Sao_Paulo" });
const pageSize = 20;
const stores = [
  { value: "", label: "Todas as lojas" }, { value: "amazon", label: "Amazon" },
  { value: "shopee", label: "Shopee" }, { value: "mercado_livre", label: "Mercado Livre" },
  { value: "aliexpress", label: "AliExpress" }, { value: "kabum", label: "KaBuM" },
  { value: "magalu", label: "Magalu" },
];
const statuses = [{ value: "", label: "Todos os resultados" }, ...Object.entries(deliveryStatusLabels).map(([value, label]) => ({ value, label }))];

export function PublicationHistory({ initialData, destinations }: {
  initialData: DeliveryHistoryData | null;
  destinations: DestinationSummary[];
}) {
  const history = useDeliveryHistory(initialData);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [selected, setSelected] = useState<Publication | null>(null);
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const historyHeader = useRef<HTMLElement>(null);
  const { data, page, status, platform, search, searchInput, isLoading, isRefreshing, loadHistory } = history;
  const publications = useMemo(() => groupPublications(data?.items ?? []), [data?.items]);
  const activeFilters = Number(Boolean(status)) + Number(Boolean(platform));
  const isFiltered = Boolean(activeFilters || search);
  const counts = data?.counts;
  const waiting = (counts?.queued ?? 0) + (counts?.retrying ?? 0) + (counts?.sending ?? 0);
  const metrics = [
    { label: "Enviadas", value: counts?.sent ?? 0, icon: CheckCheck, tone: "tone-success" },
    { label: "Aguardando", value: waiting, icon: Clock3, tone: "tone-info" },
    { label: "Falhas / incertas", value: (counts?.failed ?? 0) + (counts?.uncertain ?? 0), icon: CircleAlert, tone: "tone-error" },
    { label: "Expiradas", value: counts?.expired ?? 0, icon: Hourglass, tone: "tone-neutral" },
  ];
  const total = data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / pageSize));
  const firstRecord = total > 0 ? (page - 1) * pageSize + 1 : 0;
  const lastRecord = Math.min(page * pageSize, total);
  const goToPage = async (next: number) => {
    if (next === page || !(await loadHistory(next, status))) return;
    if (list.current && getComputedStyle(list.current).overflowY === "auto") {
      list.current.scrollTop = 0;
    } else {
      historyHeader.current?.scrollIntoView({ block: "start" });
    }
  };
  const refresh = () => void loadHistory(page, status);
  const openPublication = (publication: Publication, button: HTMLButtonElement | null) => {
    trigger.current = button;
    setSelected(publication);
    setOpen(true);
  };
  // Refresh in place, retaining the last visible snapshot if polling moves the offer off this page.
  const latestSelection = publications.find(({ id }) => id === selected?.id);
  if (open && latestSelection && latestSelection !== selected) {
    setSelected(latestSelection);
  }

  return (
    <section className="flex min-h-0 min-w-0 flex-1 flex-col gap-3" aria-labelledby="publication-history-title">
      <details className="group shrink-0 rounded-lg border bg-card lg:hidden">
        <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-2 px-3 text-xs font-medium [&::-webkit-details-marker]:hidden">
          <span>Resumo dos envios</span>
          <span className="flex items-center gap-1.5 text-muted-foreground tabular-nums">
            {counts && <span>{number.format(waiting)} aguardando</span>}
            <ChevronDown aria-hidden="true" className="size-4 group-open:rotate-180" />
          </span>
        </summary>
        <dl className="grid grid-cols-2 gap-2 border-t px-3 py-2.5 text-xs tabular-nums">
          {metrics.map(({ label, value, tone }) => (
            <div key={label} className={`${tone} flex items-center justify-between gap-1`}>
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="font-semibold text-(--tone)">{counts ? number.format(value) : "—"}</dd>
            </div>
          ))}
        </dl>
      </details>
      <dl aria-label="Totais por envio" className="hidden shrink-0 grid-cols-4 gap-3 lg:grid">
        {metrics.map(({ label, value, icon: Icon, tone }) => (
          <div key={label} className="relative min-w-0 rounded-xl border bg-card px-3 py-2.5 sm:px-4 sm:py-3">
            <dt className="pr-6 text-xs font-medium text-secondary-foreground">{label}</dt>
            <span className={`${tone} absolute top-2.5 right-2.5 inline-grid size-6 place-items-center rounded-md bg-(--tone-soft) text-(--tone) sm:top-3 sm:right-3 sm:size-7`} aria-hidden="true"><Icon className="size-3.5" /></span>
            <dd className="mt-1 text-[26px]/8 font-semibold tracking-tight tabular-nums sm:text-[28px]">{counts ? number.format(value) : "—"}</dd>
          </div>
        ))}
      </dl>

      <Card className="flex gap-0 border py-0 ring-0 max-lg:overflow-visible lg:min-h-64 lg:flex-1">
        <header ref={historyHeader} className="shrink-0 space-y-2.5 border-b p-3 sm:px-4">
          <div className="sr-only flex-wrap items-center justify-between gap-x-3 gap-y-1 lg:not-sr-only lg:flex">
            <h2 id="publication-history-title" className="text-[15px] font-semibold">Publicações</h2>
            <span title={`Atualização automática a cada ${HISTORY_REFRESH_SECONDS} segundos. Horários de Brasília.`} className="hidden items-center gap-1.5 text-[11px] text-muted-foreground tabular-nums lg:inline-flex">
              <RefreshCw aria-hidden="true" className={`size-3 ${isLoading || isRefreshing ? "animate-spin motion-reduce:animate-none" : ""}`} />
              Auto · {HISTORY_REFRESH_SECONDS} s{history.lastUpdated && <span className="hidden sm:inline"> · {refreshedTime.format(history.lastUpdated)}</span>}
            </span>
          </div>
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <form role="search" aria-label="Pesquisar produtos" className="relative min-w-0 flex-1" onSubmit={(event) => {
              event.preventDefault();
              if (!isLoading) void loadHistory(1, status, platform, searchInput);
            }}>
              <label htmlFor="publication-search" className="sr-only">Buscar produto</label>
              <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input id="publication-search" type="search" name="search" maxLength={200} placeholder="Buscar produto…" aria-describedby="publication-search-hint" value={searchInput} onChange={(event) => history.setSearchInput(event.target.value)} className={`pl-9 sm:h-9 sm:text-[13px] [&::-webkit-search-cancel-button]:appearance-none ${search || searchInput ? "pr-11 sm:pr-9" : "pr-2"}`} />
              <span id="publication-search-hint" className="sr-only">Pressione Enter para pesquisar em todo o histórico.</span>
              {(search || searchInput) && <Button type="button" variant="ghost" aria-label="Limpar pesquisa" title="Limpar pesquisa" className="absolute top-0 right-0 size-11 sm:size-9" disabled={isLoading} onClick={() => void loadHistory(1, status, platform, "")}><X aria-hidden="true" /></Button>}
            </form>
            <Button variant="outline" className="h-11 px-2.5 md:hidden" aria-controls="publication-filters" aria-expanded={filtersOpen} aria-label={activeFilters ? `Filtros (${activeFilters} ativos)` : "Filtros"} title="Filtros" onClick={() => setFiltersOpen(!filtersOpen)}>
              <SlidersHorizontal aria-hidden="true" />{activeFilters > 0 && <span className="text-xs font-semibold text-primary-text">{activeFilters}</span>}
            </Button>
            <div id="publication-filters" className={`${filtersOpen ? "grid" : "hidden"} order-last w-full min-w-0 grid-cols-2 gap-2 md:order-0 md:flex md:w-auto`}>
              <SelectField id="delivery-platform" aria-label="Filtrar por loja" className="md:h-9 md:w-36" value={platform} disabled={isLoading} options={stores} onValueChange={(value) => void loadHistory(1, status, value)} />
              <SelectField id="delivery-status" aria-label="Filtrar por resultado" className="md:h-9 md:w-46" value={status} disabled={isLoading} options={statuses} onValueChange={(value) => void loadHistory(1, value as DeliveryStatus | "")} />
            </div>
            <Button variant="outline" className="h-11 px-2.5 sm:h-9" disabled={isLoading} aria-label="Atualizar publicações" title="Atualizar publicações" onClick={refresh}>
              <RefreshCw aria-hidden="true" className={isLoading ? "animate-spin motion-reduce:animate-none" : undefined} /><span className="hidden lg:inline">Atualizar</span>
            </Button>
          </div>
          {status && <p className="text-[11px] text-muted-foreground">Ofertas com esse resultado em pelo menos um envio, inclusive no histórico do canal.</p>}
        </header>

        {history.error && <div role="alert" className="tone-error m-3 flex shrink-0 items-start gap-2 rounded-lg border border-(--tone-border) bg-(--tone-soft) p-2.5 text-xs text-(--tone)"><CircleAlert aria-hidden="true" className="size-4 shrink-0" /><p className="min-w-0 wrap-anywhere">{history.error}</p></div>}

        <div ref={list} aria-busy={isLoading} tabIndex={0} role="region" aria-label="Lista de publicações" className="min-h-0 flex-1 focus-visible:-outline-offset-2 lg:overflow-y-auto lg:overscroll-contain">
          {publications.length ? (
            <table aria-label="Histórico de publicações" role="table" className={styles.table}>
              <thead role="rowgroup">
                <tr role="row" className={`${styles.row} border-b text-xs text-muted-foreground`}>
                  {["Oferta", "Loja", "Envios", "Status", "Último registro", "Detalhes"].map((label, index) => <th key={label} role="columnheader" scope="col" className="font-medium"><span className={index === 5 ? "sr-only" : undefined}>{label}</span></th>)}
                </tr>
              </thead>
              <tbody role="rowgroup">
                {publications.map((publication) => <PublicationRow key={publication.id} publication={publication} selected={publication.id === selected?.id} onOpen={openPublication} />)}
              </tbody>
            </table>
          ) : (
            <div className="flex min-h-44 flex-col items-center justify-center px-4 py-6 text-center">
              {isLoading ? <RefreshCw aria-hidden="true" className="mb-2 size-5 animate-spin text-muted-foreground motion-reduce:animate-none" /> : <Inbox aria-hidden="true" className="mb-2 size-5 text-muted-foreground" />}
              <h3 className="text-sm font-medium">{isLoading ? "Carregando publicações…" : !data ? "Histórico indisponível" : isFiltered ? "Nenhuma publicação com esses filtros" : "Nenhuma publicação registrada"}</h3>
              <p className="mt-1 max-w-sm text-xs/relaxed text-secondary-foreground">{!data ? "Use Atualizar para tentar carregar seus envios novamente." : isFiltered ? "Altere a busca, a loja ou o resultado." : "As ofertas processadas e seus envios aparecem aqui."}</p>
              {isFiltered && <Button variant="outline" className="mt-3" disabled={isLoading} onClick={() => void loadHistory(1, "", "", "")}>Ver todas as publicações</Button>}
            </div>
          )}
        </div>

        {data && (
          <footer className="flex shrink-0 flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t px-3 py-1.5 sm:px-4">
            <p role="status" className="text-xs text-muted-foreground tabular-nums">{number.format(firstRecord)}–{number.format(lastRecord)} de {number.format(total)} ofertas</p>
            <nav aria-label="Paginação das publicações" className="flex min-w-0 items-center gap-1">
            <Button variant="ghost" className="hidden size-8 lg:inline-flex" aria-label="Primeira página" title="Primeira página" disabled={isLoading || page === 1} onClick={() => goToPage(1)}><ChevronsLeft aria-hidden="true" /></Button>
            <Button variant="ghost" className="size-11 lg:size-8" aria-label="Página anterior" title="Página anterior" disabled={isLoading || page === 1} onClick={() => goToPage(page - 1)}><ChevronLeft aria-hidden="true" /></Button>
            <span className="text-xs whitespace-nowrap text-muted-foreground tabular-nums lg:hidden">Página {number.format(page)} de {number.format(pageCount)}</span>
            <form className="hidden items-center gap-1.5 text-xs text-muted-foreground tabular-nums lg:flex" onSubmit={(event) => {
                event.preventDefault();
                const value = Number(new FormData(event.currentTarget).get("page"));
                if (!isLoading && Number.isInteger(value) && value >= 1 && value <= pageCount) goToPage(value);
              }}>
                <label htmlFor="publication-page" className="sr-only">Número da página</label>
                 <Input key={page} id="publication-page" name="page" type="number" min={1} max={pageCount} required defaultValue={page} className="h-9 w-11 px-1 text-center sm:h-8 sm:text-xs [&::-webkit-inner-spin-button]:appearance-none" />
                <span className="whitespace-nowrap">/ {number.format(pageCount)}</span>
              </form>
            <Button variant="ghost" className="size-11 lg:size-8" aria-label="Próxima página" title="Próxima página" disabled={isLoading || page >= pageCount} onClick={() => goToPage(page + 1)}><ChevronRight aria-hidden="true" /></Button>
            <Button variant="ghost" className="hidden size-8 lg:inline-flex" aria-label="Última página" title="Última página" disabled={isLoading || page >= pageCount} onClick={() => goToPage(pageCount)}><ChevronsRight aria-hidden="true" /></Button>
            </nav>
          </footer>
        )}
      </Card>
      <p className="shrink-0 text-[11px] text-muted-foreground">Totais por envio · Lista agrupada por oferta · Horário de Brasília</p>
      <PublicationDetails publication={selected} open={open} onOpenChange={setOpen} onClosed={() => setSelected(null)} trigger={trigger} fallbackFocus={list} destinations={destinations} onPosted={refresh} />
    </section>
  );
}
