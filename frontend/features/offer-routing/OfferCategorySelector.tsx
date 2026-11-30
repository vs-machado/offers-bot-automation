"use client";

import { useId, type RefObject } from "react";
import type { OfferCategory } from "@/shared/contracts/user-config";
import { Checkbox } from "@/components/ui/checkbox";
import { HelpPopover } from "@/components/ui/help-popover";

const categories: { value: OfferCategory; label: string }[] = [
  { value: "tech", label: "Tecnologia" },
  { value: "home", label: "Casa" },
  { value: "clothes", label: "Roupas e acessórios" },
  { value: "other", label: "Outros produtos" },
  { value: "coupon", label: "Cupons" },
];

export function OfferCategorySummary({ value }: { value: OfferCategory[] | null }) {
  const labels = value === null ? ["Todas as ofertas"] :
    categories.filter(({ value: category }) => value.includes(category)).map(({ label }) => label);
  return (
    <p className="text-xs/relaxed text-muted-foreground">
      {labels.length ? labels.join(" · ") : "Nenhuma categoria · não recebe ofertas"}
    </p>
  );
}

export function OfferCategorySelector({
  value,
  onChange,
  disabled = false,
  helpContainer,
}: {
  value: OfferCategory[] | null;
  onChange: (value: OfferCategory[] | null) => void;
  disabled?: boolean;
  helpContainer?: RefObject<HTMLElement | null>;
}) {
  const modeLabel = useId();
  return (
    <fieldset disabled={disabled} className="space-y-3 rounded-xl border p-4">
      <legend id={modeLabel} className="px-1 text-sm font-semibold">Ofertas neste destino</legend>
      <div className="flex flex-wrap gap-x-4 gap-y-2">
        {([["all", "Todas as ofertas"], ["selected", "Selecionar categorias"]] as const).map(([mode, label]) => (
          <label key={mode} className="flex min-h-8 items-center gap-2 text-sm font-medium">
            <input type="radio" name={modeLabel} value={mode} checked={mode === (value === null ? "all" : "selected")} onChange={() => onChange(mode === "all" ? null : categories.map((category) => category.value))} className="size-4 shrink-0 accent-primary focus-visible:outline-ring" />
            {label}
          </label>
        ))}
      </div>
      {value !== null ? <div className="grid gap-2 sm:grid-cols-2">
        {categories.map((category) => (
          <label key={category.value} className="flex min-h-8 items-center gap-2 text-sm">
            <Checkbox
              disabled={disabled}
              checked={value.includes(category.value)}
              onCheckedChange={(checked) => onChange(checked
                ? [...value, category.value]
                : value.filter((item) => item !== category.value))}
            />
            {category.label}
          </label>
        ))}
      </div> : null}
      <div className="flex items-center gap-1 text-xs text-muted-foreground">
        Mudanças valem também para ofertas aguardando envio.
        <HelpPopover label="Como funcionam as categorias de ofertas?" container={helpContainer}>
          Cupons sem produto ficam em Cupons. Produtos sem categoria ficam em Outros produtos. A seleção vale só para este destino.
        </HelpPopover>
      </div>
      {value?.length === 0 ? (
        <p className="text-sm font-medium">Nenhuma categoria selecionada: este destino não receberá ofertas.</p>
      ) : null}
    </fieldset>
  );
}
