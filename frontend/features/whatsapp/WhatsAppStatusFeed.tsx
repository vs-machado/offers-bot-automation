"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { saveStatusArt, getWhatsAppStatusFeed, saveWhatsAppStatusFeed } from "./api/whatsapp-client";
import type { WhatsAppConnectionSummary, WhatsAppStatusFeedData, WhatsAppStatusFeedSettings } from "./types";

const categories = [
  ["tech", "Tecnologia"], ["home", "Casa"], ["clothes", "Roupas e acessórios"], ["other", "Outros produtos"],
] as const;

const outcomes: Record<string, string> = {
  sent: "Publicado", failed: "Envio recusado", retrying: "Aguardando nova tentativa", expired: "Oferta expirada",
  uncertain: "Publicação não confirmada; não será reenviada", sending: "Envio iniciado", cancelled: "Envio cancelado",
};

export function WhatsAppStatusFeed({ connections }: { connections: WhatsAppConnectionSummary[] }) {
  const [data, setData] = useState<WhatsAppStatusFeedData | null>(null);
  const [draft, setDraft] = useState<WhatsAppStatusFeedSettings | null>(null);
  const [audience, setAudience] = useState("");
  const [message, setMessage] = useState<{ error: boolean; text: string } | null>(null);
  const [isBusy, setIsBusy] = useState(false);

  useEffect(() => {
    let active = true;
    void getWhatsAppStatusFeed().then((value) => {
      if (!active) return;
      setData(value);
      setDraft(value.settings);
      setAudience(value.settings.contacts.join("\n"));
    }).catch(() => {
      if (active) setMessage({ error: true, text: "Não foi possível carregar o Status automático." });
    });
    return () => { active = false; };
  }, []);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft) return;
    setIsBusy(true);
    setMessage(null);
    try {
      const contacts = audience.split(/[\n,;]+/).map((entry) => entry.trim().replace(/^\+/, "")).filter(Boolean);
      const saved = await saveWhatsAppStatusFeed({ ...draft, contacts });
      setDraft(saved);
      setMessage({ error: false, text: saved.enabled ? "Status automático ativado." : "Configurações salvas. Status automático desativado." });
      void getWhatsAppStatusFeed().then(setData).catch(() => undefined);
    } catch (error) {
      setMessage({ error: true, text: error instanceof Error ? error.message : "Não foi possível salvar." });
    } finally {
      setIsBusy(false);
    }
  }

  return <section className="space-y-3 rounded-xl border p-4" aria-labelledby="whatsapp-status-feed">
    <h3 id="whatsapp-status-feed" className="font-semibold">Status do WhatsApp</h3>
    <p className="text-sm text-muted-foreground">Salve a conta e a audiência para publicar pelo painel. Ative a automação se também quiser publicar ofertas recentes automaticamente. Ambos respeitam o horário e os limites da conta.</p>
    {data?.pause ? <p className="text-sm">Pausa automática até {new Date(data.pause.until).toLocaleString("pt-BR")}. {data.pause.reason}</p> : null}
    {data?.last_result ? <p className="text-sm">Última publicação: {outcomes[data.last_result.status] ?? data.last_result.status}. {data.last_result.reason}</p> : null}
    {message ? <p role={message.error ? "alert" : "status"} className={message.error ? "text-sm text-destructive" : "text-sm"}>{message.text}</p> : null}
    {data && <form key={JSON.stringify(data.art)} className="space-y-2 rounded-lg border p-3 text-sm" onSubmit={async event=>{
      event.preventDefault();
      const form=event.currentTarget;
      const values=new FormData(form);
      setIsBusy(true);
      try {
        const art=await saveStatusArt(String(values.get("key")||""),values.has("accept"),values.has("auto"));
        form.reset();
        setData({...data,art});
        setMessage({error:false,text:art.configured?"Preferências de imagem salvas.":"Geração desativada e chave removida."});
      } catch(error){setMessage({error:true,text:error instanceof Error?error.message:"Erro ao salvar."});}
      finally {setIsBusy(false);}
    }}>
      <strong>Arte por GPT · {data.art?.configured?"Chave salva":"Desativada"}</strong>
      <p>A foto, descrição, preço e cupom vão para a OpenAI. Até 10 gerações por dia, incluindo prévias. A IA pode errar valores. Desmarque a autorização e salve para remover a chave.</p>
      <Input aria-label="Chave da API OpenAI" name="key" type="password" autoComplete="off" placeholder={data.art?.configured?"Deixe vazio para manter a chave":"Chave da API OpenAI"} />
      <label className="block"><input type="checkbox" name="accept" defaultChecked={data.art?.configured}/> Autorizo a cobrança das imagens na minha conta OpenAI</label>
      <label className="block"><input type="checkbox" name="auto" defaultChecked={data.art?.automatic}/> Permitir também geração automática paga sem revisão</label>
      <Button type="submit" disabled={isBusy}>Salvar preferências de imagem</Button>
    </form>}
    {draft ? <form onSubmit={(event) => void save(event)}>
      <fieldset disabled={isBusy} className="space-y-4">
        <label className="flex gap-2 text-sm"><input type="checkbox" checked={draft.enabled} onChange={(event) => setDraft({ ...draft, enabled: event.target.checked })} /> Ativar publicações automáticas</label>
        <label className="block space-y-1 text-sm">Conta que publica
          <select className="block rounded-md border bg-background p-2" required={draft.enabled} value={draft.connection_id ?? ""} onChange={(event) => setDraft({ ...draft, connection_id: event.target.value ? Number(event.target.value) : null })}>
            <option value="">Selecione uma conta</option>
            {connections.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
          </select>
        </label>
        <label className="block space-y-1 text-sm">Máximo de publicações por dia (2–10)
          <Input className="w-24" type="number" required min={2} max={10} step={1} value={draft.daily_limit || ""} onChange={(event) => setDraft({ ...draft, daily_limit: Number(event.target.value) })} />
        </label>
        <fieldset className="space-y-1 text-sm">
          <legend>Categorias de produto</legend>
          {categories.map(([key, label]) => {
            const selected = draft.categories ?? categories.map(([category]) => category);
            return <label key={key} className="mr-4 inline-flex gap-2"><input type="checkbox" checked={selected.includes(key)} onChange={(event) => {
              const next = event.target.checked ? [...selected, key] : selected.filter((category) => category !== key);
              setDraft({ ...draft, categories: next.length === categories.length ? null : next });
            }} />{label}</label>;
          })}
        </fieldset>
        <label className="flex gap-2 text-sm"><input type="checkbox" checked={draft.coupon_only} onChange={(event) => setDraft({ ...draft, coupon_only: event.target.checked })} /> Só produtos com cupom</label>
        <label className="block space-y-1 text-sm">Audiência (contatos que aceitaram receber ofertas)
          <textarea className="block w-full rounded-md border bg-background p-2" rows={3} maxLength={900} required={draft.enabled} value={audience} onChange={(event) => setAudience(event.target.value)} aria-describedby="whatsapp-status-audience-help" />
        </label>
        <p id="whatsapp-status-audience-help" className="text-xs text-muted-foreground">Até 50 números com código do país e DDD, um por linha (ex.: 5511999999999). Use apenas números que deram consentimento. A opção não usa todos os seus contatos.</p>
        <Button type="submit">{isBusy ? "Salvando…" : "Salvar configurações de Status"}</Button>
      </fieldset>
    </form> : null}
  </section>;
}
