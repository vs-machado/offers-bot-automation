"use client";

import { Radio } from "@base-ui/react/radio";
import { RadioGroup } from "@base-ui/react/radio-group";
import { cn } from "@/lib/utils";

function RadioItem({ className, ...props }: Radio.Root.Props) {
  return (
    <Radio.Root
      data-slot="radio"
      className={cn("inline-flex size-4 shrink-0 items-center justify-center rounded-full border border-input bg-field focus-visible:outline-ring data-checked:border-primary-button data-disabled:opacity-50", className)}
      {...props}
    >
      <Radio.Indicator className="size-2 rounded-full bg-primary-button" />
    </Radio.Root>
  );
}

export { RadioGroup, RadioItem };
