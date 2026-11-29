import Image from "next/image";
import { Store } from "lucide-react";
import { getPlatformLabel } from "@/features/dashboard/lib/delivery-presentation";

const knownStores = new Set(["amazon", "shopee", "mercado_livre", "aliexpress", "kabum", "magalu", "awin"]);

export function StoreMark({ store, iconOnly = false }: { store: string | null; iconOnly?: boolean }) {
  const label = getPlatformLabel(store);
  return (
    <span className="inline-flex min-w-0 max-w-full items-center gap-1.5 text-xs text-secondary-foreground" title={label}>
      {store && knownStores.has(store) ? (
        <Image src={`/stores/${store}.png`} width={16} height={16} alt="" className="size-4 shrink-0 rounded-[3px] bg-(--store-logo-surface) object-contain" unoptimized />
      ) : <Store aria-hidden="true" className="size-4 shrink-0" />}
      <span className={iconOnly ? "sr-only" : "truncate"}>{label}</span>
    </span>
  );
}
