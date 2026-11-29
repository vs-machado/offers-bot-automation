"use client";

import { Moon, Sun } from "lucide-react";
import { Tooltip } from "@base-ui/react/tooltip";
import { useTheme } from "next-themes";

import { Button } from "@/components/ui/button";

export function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();

  const isDark = resolvedTheme !== "light";
  const label = isDark ? "Ativar tema claro" : "Ativar tema escuro";

  return (
    <Tooltip.Root>
      <Tooltip.Trigger render={<Button
        aria-label={label}
        className="text-muted-foreground max-sm:size-11"
        onClick={() => setTheme(isDark ? "light" : "dark")}
        suppressHydrationWarning
        size="icon"
        type="button"
        variant="ghost"
      />}>
        <Sun aria-hidden="true" className="hidden size-4 dark:block" />
        <Moon aria-hidden="true" className="size-4 dark:hidden" />
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Positioner side="bottom" sideOffset={6} className="z-75">
          <Tooltip.Popup className="rounded-md border bg-popover px-2 py-1 text-xs text-popover-foreground shadow-sm">{label}</Tooltip.Popup>
        </Tooltip.Positioner>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}
