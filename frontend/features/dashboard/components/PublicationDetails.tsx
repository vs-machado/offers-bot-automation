import { Dialog } from "@base-ui/react/dialog";
import { Check, Copy, Ticket, X } from "lucide-react";
import Link from "next/link";
import { useRef, useState, type RefObject } from "react";
import { Button } from "@/components/ui/button";
import { HelpPopover } from "@/components/ui/help-popover";
import { AffiliateLinkActions } from "@/features/dashboard/components/AffiliateLinkActions";
import { DeliveryRow } from "@/features/dashboard/components/DeliveryRow";
import { ManualPostAction } from "@/features/dashboard/components/ManualPostAction";
import { StatusBadge } from "@/features/dashboard/components/StatusBadge";
import { StatusPostAction } from "@/features/dashboard/components/StatusPostAction";
import { useDeliveryMessages } from "@/features/dashboard/hooks/use-delivery-messages";
import { formatDeliveryDate, getPlatformLabel } from "@/features/dashboard/lib/delivery-presentation";
import { describePublication } from "@/features/dashboard/lib/publication-presentation";
import type { Publication } from "@/features/dashboard/types";
import type { DestinationSummary } from "@/shared/contracts/user-config";

function Coupon({ code }: { code: string }) {
  const [copyStatus, setCopyStatus] = useState<"idle" | "copied" | "error">("idle");
  return (
    <section aria-label="Cupom">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2 rounded-lg border bg-card p-2 pl-3">
        <div className="flex min-w-0 items-center gap-2 text-primary-text">
          <Ticket aria-hidden="true" className="size-4 shrink-0" />
          <code className="min-w-0 wrap-anywhere font-mono text-sm font-medium">{code}</code>
        </div>
        <Button type="button" variant="ghost" className="min-h-9" onClick={async () => {
          try {
            await navigator.clipboard.writeText(code);
            setCopyStatus("copied");
          } catch {
            setCopyStatus("error");
          }
        }}>
          {copyStatus === "copied" ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
          {copyStatus === "copied" ? "Copiado" : "Copiar cupom"}
        </Button>
      </div>
      <p role="status" className={copyStatus === "error" ? "mt-1 text-xs text-destructive" : "sr-only"}>
        {copyStatus === "copied" ? "Cupom copiado." : copyStatus === "error" ? "Não foi possível copiar. Selecione o código para copiar manualmente." : ""}
      </p>
    </section>
  );
}

export function PublicationDetails({ publication, open, onOpenChange, onClosed, trigger, fallbackFocus, destinations, onPosted }: {
  publication: Publication | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onClosed: () => void;
  trigger: RefObject<HTMLButtonElement | null>;
  fallbackFocus: RefObject<HTMLDivElement | null>;
  destinations: DestinationSummary[];
  onPosted: () => void;
}) {
  const closeButton = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const detail = publication && describePublication(publication);
  const statusSource = publication?.deliveries.find((delivery) =>
    !delivery.manual && delivery.chat_id !== "status@broadcast" && delivery.title && delivery.price && delivery.affiliate_url,
  );
  const messageIds = detail?.channels.filter(({ current }) => current.has_message).map(({ current }) => current.id) ?? [];
  const messages = useDeliveryMessages(messageIds, open);

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange} onOpenChangeComplete={(isOpen) => { if (!isOpen) onClosed(); }}>
      <Dialog.Portal>
        <Dialog.Backdrop className="panel-backdrop" />
        <Dialog.Popup
          ref={panel}
          initialFocus={closeButton}
          finalFocus={() => trigger.current?.isConnected ? trigger.current : fallbackFocus.current}
          className="slide-panel slide-panel-right w-115 border-l bg-popover text-popover-foreground outline-none max-sm:w-full"
        >
          <header className="flex h-workspace-header shrink-0 items-center justify-between gap-3 border-b px-4 sm:px-5">
            <Dialog.Title className="text-[13px] font-semibold">Detalhes da publicação</Dialog.Title>
            <Dialog.Close render={<Button ref={closeButton} variant="ghost" size="icon" className="text-muted-foreground max-sm:size-11" aria-label="Fechar detalhes" title="Fechar detalhes" />}><X aria-hidden="true" /></Dialog.Close>
          </header>
          {detail && publication && (
            <>
              <div className="min-h-0 min-w-0 flex-1 space-y-4 overflow-y-auto overscroll-contain p-4 sm:px-5">
                <section className="space-y-2">
                  <Dialog.Description className="wrap-anywhere text-lg/6 font-semibold tracking-tight">{detail.title}</Dialog.Description>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-secondary-foreground tabular-nums">
                    <span>{getPlatformLabel(detail.latest.platform)}</span>
                    <time dateTime={detail.latest.created_at}>{formatDeliveryDate(detail.latest.created_at)}</time>
                    <StatusBadge {...detail.result} />
                  </div>
                  <p className={detail.price ? "wrap-anywhere text-base font-semibold tabular-nums" : "text-xs text-muted-foreground"}>{detail.price || "Preço não registrado"}</p>
                  {detail.queueTime && (
                    <div className="flex items-center gap-2 text-xs text-muted-foreground tabular-nums">
                      <span>Tempo até a fila: <strong className="font-medium text-foreground">{detail.queueTime}</strong></span>
                      <HelpPopover label="O que significa tempo até a fila?" container={panel}>
                        <p>Tempo entre o recebimento da oferta no Telegram e sua entrada na fila do primeiro destino. Não inclui a espera na fila nem o envio.</p>
                        <p>Se esse tempo estiver alto com frequência, recomendamos testar modelos mais rápidos no menu <Link href="/settings/models" className="font-medium text-primary underline underline-offset-2">Modelos de IA</Link>.</p>
                      </HelpPopover>
                    </div>
                  )}
                </section>
                {detail.coupon && <Coupon key={detail.coupon} code={detail.coupon} />}
                <section aria-labelledby="publication-channel-title">
                  <h3 id="publication-channel-title" className="mb-2 text-sm font-semibold">Envios por canal <span className="ml-1 text-xs font-normal text-muted-foreground tabular-nums">{detail.channels.length}</span></h3>
                  <ul className="divide-y rounded-lg border bg-card">
                    {detail.channels.map(({ current, previous }) => <DeliveryRow key={current.chat_id} delivery={current} previous={previous} message={messages && "messages" in messages ? messages.messages[current.id] : undefined} />)}
                  </ul>
                  {messageIds.length > 0 && !messages && <p role="status" className="mt-2 text-xs text-muted-foreground">Carregando mensagens salvas…</p>}
                  {messages && "error" in messages && <p role="alert" className="mt-2 text-xs text-destructive">{messages.error}</p>}
                </section>
                <ManualPostAction
                  deliveryId={detail.linkedDelivery?.id ?? detail.latest.id}
                  destinations={destinations}
                  handledChatIds={detail.handledChatIds}
                  deliveries={publication.deliveries}
                  onPosted={onPosted}
                />
                {statusSource && <StatusPostAction key={statusSource.id} deliveryId={statusSource.id} onPosted={onPosted} />}
              </div>
              <footer className="shrink-0 border-t px-4 py-3 sm:px-5">
                <AffiliateLinkActions key={detail.linkedDelivery?.affiliate_url} url={detail.linkedDelivery?.affiliate_url ?? null} />
              </footer>
            </>
          )}
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
