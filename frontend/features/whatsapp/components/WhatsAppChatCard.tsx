"use client";

import { useState } from "react";
import { UsersRound, Megaphone, LockKeyhole, TriangleAlert, Plus, Pencil, Tags, Pause, Play, RefreshCw, Trash2, ArrowRightLeft, Save, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { SelectField } from "@/components/ui/select";
import { GamingDestinationRule } from "@/features/offer-routing/GamingOfferSettings";
import { OfferCategorySelector, OfferCategorySummary } from "@/features/offer-routing/OfferCategorySelector";
import type { ManagedWhatsAppChat, WhatsAppConnectionSummary } from "@/features/whatsapp/types";
import type { OfferCategory } from "@/shared/contracts/user-config";

export function WhatsAppChatCard({ chat, disabled, connected, onEdit, onNext, onRefresh, onRouting, onRemove, otherConnections, onMove }: {
  chat: ManagedWhatsAppChat;
  disabled: boolean;
  connected: boolean;
  onEdit: () => void;
  onNext: () => void;
  onRefresh: () => void;
  onRouting: (categories: OfferCategory[] | null, enabled: boolean) => Promise<void>;
  onRemove: () => Promise<void>;
  otherConnections: WhatsAppConnectionSummary[];
  onMove: (id: number) => Promise<void>;
}) {
  const [showRouting, setShowRouting] = useState(false);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [categories, setCategories] = useState(chat.categories);
  const [targetId, setTargetId] = useState("");
  const isGroup = chat.chat_type === "group";
  const Icon = isGroup ? UsersRound : Megaphone;
  const percentage = chat.member_count !== null && chat.capacity ? Math.min(100, chat.member_count / chat.capacity * 100) : null;
  const registered = chat.destination_id !== null;

  return <article className={`flex min-w-0 flex-col gap-4 rounded-2xl border bg-card p-5 ${chat.is_full ? "border-amber-500/70" : ""}`}>
    <div className="flex items-start gap-3">
      <div className="rounded-xl bg-muted p-3"><Icon className="size-5" aria-hidden="true" /></div>
      <div className="min-w-0 flex-1">
        <h3 className="wrap-anywhere font-semibold">{chat.name}</h3>
        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span>{isGroup ? "Grupo" : "Canal"}</span>
          <span className={`rounded-full px-2 py-0.5 ${chat.enabled ? "bg-success-soft text-primary-text" : "bg-muted"}`}>{!registered ? "Não cadastrado" : chat.enabled ? "Envio ativado" : "Envio pausado"}</span>
        </div>
        {registered ? <div className="mt-1"><OfferCategorySummary value={chat.categories} /></div> : null}
      </div>
    </div>
    <div className="space-y-2">
      <p className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span>{chat.member_count === null ? "Quantidade indisponível" : `${chat.member_count.toLocaleString("pt-BR")}${chat.capacity ? ` / ${chat.capacity.toLocaleString("pt-BR")}` : ""} ${isGroup ? "membros" : "seguidores"}`}</span>
        {chat.is_full ? <span className="flex items-center gap-1 font-semibold text-amber-700 dark:text-amber-400"><TriangleAlert className="size-4" aria-hidden="true" />Lotado</span> : null}
      </p>
      {percentage !== null ? <div role="progressbar" aria-label={`Lotação de ${chat.name}`} aria-valuenow={chat.member_count ?? 0} aria-valuemin={0} aria-valuemax={Math.max(chat.capacity ?? 0, chat.member_count ?? 0)} className="h-2 overflow-hidden rounded-full bg-muted"><div className={`h-full rounded-full ${chat.is_full ? "bg-amber-500" : "bg-emerald-500"}`} style={{ width: `${percentage}%` }} /></div> : null}
      {isGroup && chat.capacity && !chat.capacity_reported ? <p className="text-xs text-muted-foreground">Referência: limite padrão de {chat.capacity.toLocaleString("pt-BR")} membros; WAHA não informou limite específico.</p> : null}
      {isGroup && chat.admins_only ? <p className="flex items-center gap-1 text-xs text-muted-foreground"><LockKeyhole className="size-3" aria-hidden="true" />Mensagens somente de administradores</p> : null}
    </div>
    <div className="mt-auto flex flex-wrap gap-2">
      <Button variant={registered ? "outline" : "default"} disabled={disabled || !connected} onClick={() => void onRouting(chat.categories, !chat.enabled)}>{chat.enabled ? <Pause aria-hidden="true" /> : <Play aria-hidden="true" />}{!registered ? "Adicionar e ativar envio" : chat.enabled ? "Pausar envio" : "Ativar envio"}</Button>
      <Button variant="outline" disabled={disabled || (!registered && !connected)} onClick={() => { setCategories(chat.categories); setShowRouting(!showRouting); }} aria-expanded={showRouting}><Tags aria-hidden="true" />{registered ? "Editar regras de ofertas" : "Configurar antes de ativar"}</Button>
      {isGroup ? <>
        <Button variant={chat.is_full ? "default" : "outline"} disabled={disabled || !connected || !chat.can_manage} onClick={onNext}><Plus aria-hidden="true" />Criar próximo grupo</Button>
        <Button variant="outline" disabled={disabled || !connected || !chat.can_manage} onClick={onEdit}><Pencil aria-hidden="true" />Editar grupo</Button>
      </> : null}
      <Button variant="ghost" disabled={disabled || !connected} onClick={onRefresh}><RefreshCw aria-hidden="true" />Atualizar {isGroup ? "membros" : "seguidores"}</Button>
      {chat.destination_id != null ? <Button variant="destructive-outline" disabled={disabled} onClick={() => setConfirmRemove(true)}><Trash2 aria-hidden="true" />Remover destino</Button> : null}
    </div>
    {registered && otherConnections.length ? <details className="border-t pt-3">
      <summary className="cursor-pointer text-sm font-medium">Trocar conta de envio</summary>
      <div className="mt-3 space-y-2">
        <label className="block text-sm" htmlFor={`whatsapp-transfer-${chat.id}`}>Nova conta de envio</label>
        <SelectField id={`whatsapp-transfer-${chat.id}`} disabled={disabled} value={targetId} onValueChange={setTargetId} options={[{ value: "", label: "Selecione uma conta" }, ...otherConnections.map((connection) => ({ value: String(connection.id), label: connection.name }))]} />
        <p className="text-xs/relaxed text-muted-foreground">Isso não transfere a propriedade do grupo ou canal nem adiciona o novo número. Adicione a conta ao destino e confirme suas permissões antes de ativar o envio.</p>
        <p className="text-xs/relaxed text-muted-foreground">A troca pausa os envios, cancela as publicações pendentes da conta anterior e preserva categorias e histórico. Depois, selecione a nova conta e clique em Ativar envio.</p>
        <Button variant="outline" disabled={disabled || !targetId} onClick={() => void onMove(Number(targetId))}><ArrowRightLeft aria-hidden="true" />Trocar conta e pausar envio</Button>
      </div>
    </details> : null}
    {confirmRemove ? <div className="space-y-3 rounded-lg bg-muted p-3 text-sm">
      <p>Remover este destino? Ofertas deixarão de ser enviadas. O grupo ou canal não será excluído do WhatsApp.</p>
      <div className="flex flex-wrap gap-2"><Button variant="destructive-outline" disabled={disabled} onClick={() => void onRemove().then(() => setConfirmRemove(false))}><Trash2 aria-hidden="true" />Confirmar remoção</Button><Button variant="outline" disabled={disabled} onClick={() => setConfirmRemove(false)}><X aria-hidden="true" />Cancelar</Button></div>
    </div> : null}
    {showRouting ? <div className="space-y-3 border-t pt-4">
      {!connected ? <p className="text-sm text-muted-foreground">Conecte a conta para editar as categorias de ofertas.</p> : null}
      <OfferCategorySelector value={categories} onChange={setCategories} disabled={disabled || !connected} />
      <Button disabled={disabled || !connected || (registered && JSON.stringify(categories) === JSON.stringify(chat.categories))} onClick={() => void onRouting(categories, registered && chat.enabled)}><Save aria-hidden="true" />{registered ? "Salvar categorias" : "Cadastrar sem ativar envio"}</Button>
      {registered ? <GamingDestinationRule chatId={chat.id} platform="whatsapp" disabled={disabled} /> : null}
    </div> : null}
  </article>;
}
