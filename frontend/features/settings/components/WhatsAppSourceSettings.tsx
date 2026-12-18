import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { SelectField } from "@/components/ui/select";
import { RadioGroup, RadioItem } from "@/components/ui/radio-group";
import { useWhatsAppSource } from "../hooks/use-whatsapp-source";
import type { WhatsAppSourceReport } from "../api/whatsapp-source-client";

const labels: Record<WhatsAppSourceReport["decision"], string> = {
  eligible: "Passou nos filtros da origem",
  duplicate: "Oferta repetida neste grupo",
  duplicate_telegram: "Oferta também encontrada no Telegram",
  no_offer: "Nenhuma oferta de loja compatível",
  source_terms: "Título não passou pelo filtro de palavras",
  processing_failure: "Falha ao processar a mensagem",
};
const dateFormat = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });

export function WhatsAppSourceSettings() {
  const source = useWhatsAppSource();
  return (
    <Card className="gap-0 py-0">
      <CardHeader className="border-b p-5 sm:p-6">
        <CardTitle>Grupos do WhatsApp</CardTitle>
        <p className="text-sm text-muted-foreground">Escolha grupos autorizados e configure os filtros e o modo de coleta de cada um.</p>
      </CardHeader>
      <CardContent className="space-y-4 p-5 sm:p-6">
        {!source.data && !source.error && <p role="status" className="text-sm">Carregando origem…</p>}
        {source.data && !source.data.available && <p className="text-sm">A coleta ainda não foi configurada pelo administrador.</p>}
        {source.error && <p role="alert" className="text-sm text-destructive">{source.error}</p>}
        {source.data?.available && (
          <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); void source.save(); }}>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1 text-sm">
                <label htmlFor="wa-source-connection">Conexão</label>
                <SelectField id="wa-source-connection" value={source.connection} options={[{ value: "", label: "Selecione a conexão" }, ...source.connections.map(({ id, name }) => ({ value: String(id), label: name }))]} onValueChange={source.changeConnection} disabled={source.busy} />
              </div>
              <div className="space-y-1 text-sm">
                <label htmlFor="wa-source-group">Grupo autorizado</label>
                <SelectField id="wa-source-group" value={source.group} options={[{ value: "", label: "Selecione o grupo" }, ...source.groups.map(({ id, name }) => ({ value: id, label: name }))]} onValueChange={source.changeGroup} disabled={source.busy || !source.groups.length} />
              </div>
            </div>
            {source.groupError && <p role="alert" className="text-sm text-destructive">{source.groupError}</p>}
            {source.group && (
              <div className="space-y-3">
                <RadioGroup aria-label="Modo da origem WhatsApp" value={source.mode} onValueChange={(value) => { if (value === "debug" || value === "publish") source.setMode(value); }} className="flex flex-wrap gap-3" disabled={source.busy}>
                  <label className="flex items-center gap-2 text-sm"><RadioItem value="debug" /> Coletar sem publicar (debug)</label>
                  <label className="flex items-center gap-2 text-sm"><RadioItem value="publish" /> Coletar e publicar</label>
                </RadioGroup>
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="space-y-1 text-sm">Palavras permitidas <textarea className="form-control block w-full p-2" placeholder="Uma por linha; vazio aceita todos os títulos" value={source.allowed} onChange={(event) => source.setAllowed(event.target.value)} /></label>
                  <label className="space-y-1 text-sm">Palavras bloqueadas <textarea className="form-control block w-full p-2" placeholder="Uma por linha; bloqueios têm prioridade" value={source.blocked} onChange={(event) => source.setBlocked(event.target.value)} /></label>
                </div>
              </div>
            )}
            <div className="flex flex-wrap items-center gap-2">
              <Button type="submit" disabled={source.busy || !source.groups.some(({ id }) => id === source.group)}>Salvar origem</Button>
              <Link href="/settings/destinations" className="px-2 text-sm text-primary-text hover:underline">Gerenciar conexões</Link>
            </div>
          </form>
        )}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-4">
          <h3 className="font-medium">Origens salvas</h3>
          <Button type="button" variant="outline" size="sm" disabled={source.busy} onClick={source.refresh}>Atualizar</Button>
        </div>
        {source.data?.sources.map((saved) => (
          <details key={saved.group_id} className="rounded-lg border p-3">
            <summary className="cursor-pointer text-sm font-medium">{saved.group_name} · {saved.mode === "publish" ? "Publicação ativa" : "Diagnóstico"}</summary>
            <div className="flex flex-wrap gap-2 py-2">
              <Button type="button" variant="outline" size="sm" disabled={source.busy} onClick={() => source.edit(saved)}>Editar</Button>
              <Button type="button" variant="ghost" size="sm" disabled={source.busy} onClick={() => void source.save(saved.group_id)}>Remover origem</Button>
            </div>
            {saved.reports.length ? (
          <ul className="divide-y text-sm">
            {saved.reports.map((item) => (
              <li key={item.id} className="flex flex-wrap items-start justify-between gap-2 py-2">
                <div className="min-w-0 wrap-break-word">
                  <p className="font-medium">{item.title || labels[item.decision]}</p>
                  {item.title && <p className="text-muted-foreground">{[item.price, labels[item.decision]].filter(Boolean).join(" · ")}</p>}
                </div>
                <time className="text-xs text-muted-foreground" dateTime={item.observed_at}>{dateFormat.format(new Date(item.observed_at))}</time>
              </li>
            ))}
          </ul>
            ) : <p className="text-sm text-muted-foreground">Aguardando mensagens novas do grupo.</p>}
          </details>
        ))}
      </CardContent>
    </Card>
  );
}
