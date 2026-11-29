"use client";

import { Dialog } from "@base-ui/react/dialog";
import { Menu, X } from "lucide-react";
import Image from "next/image";
import { useEffect, useRef, useState } from "react";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { LogoutButton } from "@/components/workspace/LogoutButton";
import { WorkspaceNavigation } from "@/components/workspace/WorkspaceNavigation";

type MobileSidebarProps = {
  userEmail: string;
  userInitial: string;
  userName: string;
  isAdmin: boolean;
};

export function MobileSidebar({
  userEmail,
  userInitial,
  userName,
  isAdmin,
}: MobileSidebarProps) {
  const [isOpen, setIsOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const desktop = window.matchMedia("(min-width: 64rem)");
    const onResize = (event: MediaQueryListEvent) => { if (event.matches) setIsOpen(false); };
    desktop.addEventListener("change", onResize);
    return () => desktop.removeEventListener("change", onResize);
  }, []);

  return (
    <Dialog.Root open={isOpen} onOpenChange={setIsOpen}>
      <Dialog.Trigger
        render={
          <Button
            ref={trigger}
            variant="ghost"
            className="size-11 motion-reduce:transition-none"
            aria-label="Abrir menu"
          />
        }
      >
        <Menu aria-hidden="true" className="size-5" />
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Backdrop className="panel-backdrop" />
        <Dialog.Popup
          finalFocus={() => trigger.current?.getClientRects().length ? trigger.current : document.getElementById("dashboard-content")}
          className="slide-panel slide-panel-left w-68 max-w-[calc(100vw-2rem)] border-r border-sidebar-border bg-sidebar text-sidebar-foreground outline-none"
        >
          <div className="flex h-workspace-header shrink-0 items-center justify-between gap-3 border-b border-sidebar-border px-4">
            <Dialog.Title className="flex items-center gap-3 font-semibold tracking-tight">
              <Image src="/vsm_ofertas.jpeg" alt="VSM Ofertas" width={32} height={32} className="size-8 rounded-lg" />
              Offers Bot
            </Dialog.Title>
            <Dialog.Close
              render={
                <Button
                  variant="ghost"
                  className="size-11 motion-reduce:transition-none"
                  aria-label="Fechar menu"
                />
              }
            >
              <X aria-hidden="true" className="size-5" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="sr-only">
            Navegue entre o painel, destinos, afiliados e configurações.
          </Dialog.Description>
          <div className="flex-1 space-y-1 overflow-y-auto p-3">
            <WorkspaceNavigation onNavigate={() => setIsOpen(false)} />
            {isAdmin ? (
              <div className="mt-4"><WorkspaceNavigation admin onNavigate={() => setIsOpen(false)} /></div>
            ) : null}
          </div>
          <div className="border-t border-sidebar-border p-4">
            <div className="mb-3 flex items-center gap-3">
              <Avatar className="size-9">
                <AvatarFallback className="bg-muted font-medium">
                  {userInitial}
                </AvatarFallback>
              </Avatar>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{userName}</p>
                <p className="truncate text-xs text-muted-foreground">
                  {userEmail}
                </p>
              </div>
            </div>
            <LogoutButton />
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
