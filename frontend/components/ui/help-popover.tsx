"use client";

import { Popover } from "@base-ui/react/popover";
import { CircleHelp } from "lucide-react";
import type { ReactNode, RefObject } from "react";
import { Button } from "@/components/ui/button";

export function HelpPopover({ label, children, container }: {
  label: string;
  children: ReactNode;
  container?: RefObject<HTMLElement | null>;
}) {
  return (
    <Popover.Root>
      <Popover.Trigger
        openOnHover
        delay={200}
        closeDelay={180}
        render={<Button type="button" variant="ghost" size="icon-xs" aria-label={label} className="shrink-0 text-muted-foreground" />}
      >
        <CircleHelp aria-hidden="true" />
      </Popover.Trigger>
      <Popover.Portal container={container}>
        <Popover.Positioner align="start" sideOffset={6} className="z-70">
          <Popover.Popup aria-label={label} className="max-w-[min(18rem,var(--available-width))] space-y-2 rounded-lg border bg-popover px-3 py-2 text-xs/relaxed text-popover-foreground shadow-sm">
            {children}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
