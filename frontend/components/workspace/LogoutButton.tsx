"use client";

import { LogOut } from "lucide-react";
import { authClient } from "@/lib/auth-client";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";

type LogoutButtonProps = {
  compact?: boolean;
};

export function LogoutButton({ compact = false }: LogoutButtonProps) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [isBusy, setIsBusy] = useState(false);
  async function logout() {
    setIsBusy(true);
    setError("");
    try {
      const result = await authClient.signOut();
      if (result.error) throw new Error();
      router.replace("/?mode=signin");
      router.refresh();
    } catch {
      setError("Não foi possível sair. Tente novamente.");
    } finally {
      setIsBusy(false);
    }
  }
  return (
    <Button
      aria-label={compact ? "Sair" : undefined}
      className={
        compact
          ? "size-9 p-0 text-secondary-foreground hover:text-destructive"
          : "h-11 w-full justify-start gap-3 text-secondary-foreground hover:text-destructive lg:h-9"
      }
      onClick={() => void logout()}
      disabled={isBusy}
      title={error || "Sair da conta"}
      type="button"
      variant="ghost"
    >
      <LogOut className="size-4" strokeWidth={1.8} />
      {compact ? null : <span>Sair</span>}
    </Button>
  );
}
