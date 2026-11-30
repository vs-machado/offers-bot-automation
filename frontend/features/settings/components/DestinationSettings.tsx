"use client";

import { Dialog } from "@base-ui/react/dialog";
import { Pencil, Plus, X } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { PlatformLogo } from "@/components/PlatformLogo";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { HelpPopover } from "@/components/ui/help-popover";
import { Input } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { GamingDestinationRule } from "@/features/offer-routing/GamingOfferSettings";
import { OfferCategorySelector, OfferCategorySummary } from "@/features/offer-routing/OfferCategorySelector";
import type { SettingsState } from "@/features/settings/hooks/use-settings";
import type { DestinationSummary, OfferCategory } from "@/shared/contracts/user-config";

type Editor = "platform" | "create" | DestinationSummary;

export function DestinationSettings({ settings }: { settings: SettingsState }) {
  const [editor, setEditor] = useState<Editor | null>(null);
  const [removingId, setRemovingId] = useState<number | null>(null);
  const addButton = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);
  const destinations = settings.destinations.filter((destination) => destination.platform !== "whatsapp");
  const disabled = Boolean(settings.busy);

  function open(next: Editor, trigger: HTMLElement | null) {
    returnFocus.current = trigger;
    setEditor(next);
  }

  return (
    <Dialog.Root open={editor !== null} onOpenChange={(isOpen) => { if (!isOpen && !disabled) setEditor(null); }}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <nav aria-label="Seções de destinos" className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
          <a className="text-primary underline underline-offset-4" href="#destinations">Telegram</a>
          <a className="text-primary underline underline-offset-4" href="#whatsapp">WhatsApp</a>
        </nav>
        <Button ref={addButton} disabled={disabled} onClick={(event) => open("platform", event.currentTarget)}>
          <Plus aria-hidden="true" />Adicionar destino
        </Button>
      </div>
      <Card id="destinations" className="scroll-mt-6 gap-0 py-0">
        <CardHeader className="border-b p-5 sm:p-6">
          <CardTitle className="flex items-center gap-2"><PlatformLogo platform="telegram" />Telegram</CardTitle>
          <p className="text-sm text-muted-foreground">{destinations.length} cadastrados · {destinations.filter(({ enabled }) => enabled).length} com publicação ativada</p>
        </CardHeader>
        <CardContent className="p-5 sm:p-6">
          {destinations.length ? (
            <ul className="divide-y rounded-xl border px-4" aria-label="Destinos do Telegram">
              {destinations.map((destination) => (
                <li key={destination.id} className="space-y-3 py-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                        <h3 className="wrap-anywhere font-medium">{destination.title || destination.chat_id}</h3>
                        <span className={`rounded-full px-2 py-0.5 text-xs ${destination.enabled ? "bg-success-soft text-primary-text" : "bg-muted text-muted-foreground"}`}>{destination.enabled ? "Envio ativado" : "Envio pausado"}</span>
                      </div>
                      <p className="text-xs text-muted-foreground">{destination.chat_type === "channel" ? "Canal" : "Grupo"}</p>
                      <OfferCategorySummary value={destination.categories ?? null} />
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <Button variant="outline" size="sm" disabled={disabled} onClick={(event) => open(destination, event.currentTarget)}><Pencil aria-hidden="true" />Editar</Button>
                      <Button variant="ghost" size="sm" disabled={disabled} onClick={() => void settings.toggleDestination(destination)}>{destination.enabled ? "Pausar envio" : "Ativar envio"}</Button>
                      <Button variant="ghost" size="sm" disabled={disabled} onClick={() => setRemovingId(destination.id)}>Remover destino</Button>
                    </div>
                  </div>
                  {removingId === destination.id ? (
                    <div className="space-y-3 rounded-lg bg-muted p-3 text-sm">
                      <p>Remover <strong>{destination.title || destination.chat_id}</strong>? O bot deixará de publicar nesse destino.</p>
                      <div className="flex flex-wrap gap-2">
                        <Button variant="destructive-outline" disabled={disabled} onClick={async () => { if (await settings.removeDestination(destination.id)) setRemovingId(null); }}>Confirmar remoção</Button>
                        <Button variant="outline" disabled={disabled} onClick={() => setRemovingId(null)}>Cancelar</Button>
                      </div>
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <div className="space-y-3 rounded-xl border border-dashed p-5">
              <p className="text-sm text-muted-foreground">Nenhum grupo ou canal do Telegram cadastrado.</p>
              <Button variant="outline" disabled={disabled} onClick={(event) => open("create", event.currentTarget)}>Adicionar no Telegram</Button>
            </div>
          )}
        </CardContent>
      </Card>
      <Dialog.Portal>
        <Dialog.Backdrop className="panel-backdrop" />
        <Dialog.Popup finalFocus={() => returnFocus.current?.isConnected ? returnFocus.current : addButton.current} className="fixed top-1/2 left-1/2 z-61 max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-lg -translate-1/2 space-y-4 overflow-y-auto rounded-xl border bg-popover p-4 text-popover-foreground outline-none sm:p-5">
          <header className="flex items-center justify-between gap-3">
            <Dialog.Title className="text-base font-semibold">{editor === "platform" ? "Adicionar destino" : editor === "create" ? "Adicionar destino no Telegram" : "Editar destino do Telegram"}</Dialog.Title>
            <Dialog.Close render={<Button type="button" variant="ghost" size="icon" disabled={disabled} aria-label="Fechar" />}><X aria-hidden="true" /></Dialog.Close>
          </header>
          {editor === "platform" ? (
            <>
              <Dialog.Description className="text-sm text-muted-foreground">Onde você quer publicar ofertas?</Dialog.Description>
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" onClick={() => setEditor("create")}><PlatformLogo platform="telegram" />Telegram</Button>
                <Button variant="outline" onClick={() => {
                  const target = document.getElementById("whatsapp");
                  returnFocus.current = target;
                  setEditor(null);
                  target?.scrollIntoView({ block: "start" });
                }}><PlatformLogo platform="whatsapp" />WhatsApp</Button>
              </div>
            </>
          ) : editor ? (
            <DestinationForm key={typeof editor === "object" ? editor.id : editor} destination={typeof editor === "object" ? editor : undefined} settings={settings} onSaved={() => setEditor(null)} />
          ) : null}
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function DestinationForm({ destination, settings, onSaved }: { destination?: DestinationSummary; settings: SettingsState; onSaved: () => void }) {
  const [chatId, setChatId] = useState(destination?.chat_id ?? "");
  const [title, setTitle] = useState(destination?.title ?? "");
  const [chatType, setChatType] = useState(destination?.chat_type ?? "group");
  const [enabled, setEnabled] = useState(destination?.enabled ?? true);
  const [categories, setCategories] = useState<OfferCategory[] | null>(destination?.categories ?? null);
  const [failed, setFailed] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const disabled = Boolean(settings.busy);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFailed(false);
    if (await settings.saveDestination({ chat_id: chatId.trim(), title: title.trim() || null, chat_type: chatType, enabled, categories, platform: "telegram" }, destination?.id)) onSaved();
    else setFailed(true);
  }

  return (
    <div ref={panel} className="space-y-4">
      <Dialog.Description className="text-sm/6 text-muted-foreground">Adicione @tgtestoffersbot como administrador, com permissão para enviar mensagens e fotos. O acesso é verificado ao ativar o envio.</Dialog.Description>
      <form onSubmit={submit} className="space-y-4">
        <fieldset disabled={disabled} className="space-y-4">
          <div className="space-y-1">
            <div className="flex items-center gap-1 text-sm font-medium">
              <label htmlFor="destination-chat-id">ID do grupo ou canal</label>
              <HelpPopover label="O que é o ID do Telegram?" container={panel}>Identificador numérico do grupo ou canal, diferente do nome ou @usuário. Mantenha o sinal de menos se o ID começar com ele.</HelpPopover>
            </div>
            <Input id="destination-chat-id" required pattern="-?[0-9]+" maxLength={100} placeholder="Exemplo: -1001234567890" value={chatId} onChange={(event) => setChatId(event.target.value)} />
          </div>
          <label className="block space-y-2 text-sm font-medium">
            <span>Nome personalizado <span className="font-normal text-muted-foreground">(opcional)</span></span>
            <Input maxLength={255} value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Usar nome do Telegram" />
          </label>
          <div className="space-y-2">
            <label htmlFor="destination-type" className="text-sm font-medium">Tipo de destino</label>
            <SelectField id="destination-type" value={chatType} disabled={disabled} onValueChange={setChatType} options={[{ value: "group", label: "Grupo" }, { value: "channel", label: "Canal" }]} />
          </div>
          <label className="flex min-h-9 items-center gap-3 text-sm">
            <Checkbox disabled={disabled} checked={enabled} onCheckedChange={setEnabled} />Ativar envio de ofertas
          </label>
          <OfferCategorySelector value={categories} onChange={setCategories} disabled={disabled} helpContainer={panel} />
        </fieldset>
        {failed && settings.error ? <p role="alert" className="text-sm text-destructive">{settings.error}</p> : null}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={disabled}>{disabled ? "Salvando…" : "Salvar destino"}</Button>
          <Dialog.Close render={<Button type="button" variant="outline" disabled={disabled} />}>Cancelar</Dialog.Close>
        </div>
      </form>
      {destination && destination.chat_id === chatId ? <GamingDestinationRule chatId={destination.chat_id} platform="telegram" disabled={disabled} helpContainer={panel} /> : null}
    </div>
  );
}
