import { ChevronRight, Ticket } from "lucide-react";
import { ChannelIcons } from "@/features/dashboard/components/ChannelIcons";
import { StatusBadge } from "@/features/dashboard/components/StatusBadge";
import { StoreMark } from "@/features/dashboard/components/StoreMark";
import { formatDeliveryDate } from "@/features/dashboard/lib/delivery-presentation";
import { describePublication } from "@/features/dashboard/lib/publication-presentation";
import type { Publication } from "@/features/dashboard/types";
import styles from "./publication-table.module.css";

export function PublicationRow({ publication, selected, onOpen }: {
  publication: Publication;
  selected: boolean;
  onOpen: (publication: Publication, trigger: HTMLButtonElement | null) => void;
}) {
  const { latest, title, price, priceAmount, paymentTerms, coupon, queueTime, channels, result } = describePublication(publication);
  return (
    <tr
      role="row"
      data-selected={selected || undefined}
      className={`${styles.row} cursor-pointer border-b transition-colors duration-150 last:border-b-0 hover:bg-hover focus-within:bg-hover data-selected:bg-success-soft motion-reduce:transition-none`}
      onClick={(event) => onOpen(publication, event.currentTarget.querySelector("button"))}
    >
      <td role="cell" className={styles.offer}>
        <span className={styles.product}>
          <span className="flex shrink-0 sm:hidden"><StoreMark store={latest.platform} iconOnly /></span>
          <button
            type="button"
            aria-haspopup="dialog"
            aria-expanded={selected}
            title={title}
            className="min-w-0 truncate rounded-sm text-left text-[13px]/4 font-medium text-foreground"
            onClick={(event) => {
              event.stopPropagation();
              onOpen(publication, event.currentTarget);
            }}
          >{title}</button>
        </span>
        <span className={styles.metadata}>
          <span className={`min-w-0 truncate text-xs font-semibold text-foreground ${priceAmount ? "max-w-[70%] shrink-0" : ""}`} title={price || undefined}>{priceAmount || price || <span className="font-normal text-muted-foreground">Preço não registrado</span>}</span>
          {paymentTerms && <span className="hidden min-w-0 truncate text-[11px] text-secondary-foreground sm:inline" title={paymentTerms}>{paymentTerms}</span>}
          {coupon && <span className="inline-flex min-w-0 max-w-36 items-center gap-1 font-mono text-[11px]/4 font-medium text-primary-text" title={`Cupom: ${coupon}`}>
            <Ticket aria-hidden="true" className="hidden size-3 shrink-0 min-[390px]:inline" />
            <span className="sr-only">Cupom: </span><span className="truncate">{coupon}</span>
          </span>}
          {queueTime && <span className="hidden shrink-0 text-[11px] whitespace-nowrap text-muted-foreground lg:inline" title="Do recebimento no Telegram até a entrada no primeiro destino da fila">{queueTime} até a fila</span>}
        </span>
      </td>
      <td role="cell" className={styles.store}><StoreMark store={latest.platform} /></td>
      <td role="cell" className={styles.channels}><ChannelIcons deliveries={channels.map(({ current }) => current)} /></td>
      <td role="cell" className={styles.status}><StatusBadge {...result} compact /></td>
      <td role="cell" className={styles.date}>
        <time dateTime={latest.created_at} title={formatDeliveryDate(latest.created_at)} className="text-xs whitespace-nowrap text-muted-foreground tabular-nums">{formatDeliveryDate(latest.created_at, true)}</time>
      </td>
      <td role="cell" className={styles.arrow}><ChevronRight aria-hidden="true" className="size-4 text-muted-foreground" /></td>
    </tr>
  );
}
