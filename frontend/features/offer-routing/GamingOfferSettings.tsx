"use client";

import { createContext, useContext, useId, useState, type ReactNode, type RefObject } from "react";
import { Button } from "@/components/ui/button";
import { HelpPopover } from "@/components/ui/help-popover";
import { SelectField } from "@/components/ui/select";
import { useGamingPolicy } from "./hooks/use-gaming-policy";

const platforms = { telegram: "Telegram", whatsapp: "WhatsApp" };
const options = [
  { value: "100", label: "Manter todas" },
  ...[75, 50, 25, 10].map((value) => ({ value: String(value), label: `Manter cerca de ${value}%` })),
  { value: "0", label: "Não enviar ofertas gamer" },
];
const PolicyContext = createContext<ReturnType<typeof useGamingPolicy> | null>(null);

export function GamingPolicyProvider({ children }: { children: ReactNode }) {
  const settings = useGamingPolicy();
  return <PolicyContext.Provider value={settings}>{children}</PolicyContext.Provider>;
}

export function GamingOfferSettings() {
  return (
    <details id="gaming-filter" className="rounded-xl border bg-card p-4 sm:p-5">
      <summary className="cursor-pointer text-sm font-semibold">Regras de envio · Ofertas gamer</summary>
      <div className="mt-4 space-y-3 border-t pt-4">
        <p className="text-sm text-muted-foreground">Defina quanto das ofertas de jogos, consoles e produtos gamer cada plataforma recebe. Para uma exceção, edite o destino.</p>
        <GamingRule scope="platform:telegram" platform="telegram" />
        <GamingRule scope="platform:whatsapp" platform="whatsapp" />
      </div>
    </details>
  );
}

export function GamingDestinationRule({ chatId, platform, disabled, helpContainer }: { chatId: string; platform: keyof typeof platforms; disabled?: boolean; helpContainer?: RefObject<HTMLElement | null> }) {
  return <GamingRule scope={`destination:${chatId}`} chatId={chatId} platform={platform} disabled={disabled} helpContainer={helpContainer} />;
}

function GamingRule({ scope, platform, chatId, disabled, helpContainer }: { scope: string; platform: keyof typeof platforms; chatId?: string; disabled?: boolean; helpContainer?: RefObject<HTMLElement | null> }) {
  const settings = useContext(PolicyContext);
  if (!settings) return null;
  if (settings.isLoading) return <p role="status" className="text-xs text-muted-foreground">Carregando regra de ofertas gamer…</p>;
  if (settings.loadError) return <div className="flex flex-wrap items-center gap-2 text-xs"><p role="alert">{settings.loadError}</p><Button variant="outline" size="sm" onClick={settings.retry}>Tentar novamente</Button></div>;
  const platformValue = String(settings.policy.platforms[platform] ?? 100);
  const value = chatId ? String(settings.policy.destinations[chatId] ?? "inherit") : platformValue;
  const choices = chatId ? [{ value: "inherit", label: `Usar padrão do ${platforms[platform]} (${platformValue}%)` }, ...options] : options;
  return (
    <GamingRuleEditor key={value} value={value} options={choices} label={chatId ? "Ofertas gamer neste destino" : `Padrão do ${platforms[platform]}`} disabled={disabled || settings.savingScope !== null} saving={settings.savingScope === scope} feedback={settings.feedback?.scope === scope ? settings.feedback : null} onSave={(draft) => {
      if (!chatId) return settings.save(scope, { ...settings.policy, platforms: { ...settings.policy.platforms, [platform]: Number(draft) } });
      const destinations = { ...settings.policy.destinations };
      if (draft === "inherit") delete destinations[chatId];
      else destinations[chatId] = Number(draft);
      return settings.save(scope, { ...settings.policy, destinations }, chatId);
    }} helpContainer={helpContainer} />
  );
}

function GamingRuleEditor({ value, options, label, onSave, disabled, saving, feedback, helpContainer }: {
  value: string;
  options: { value: string; label: string }[];
  label: string;
  onSave: (value: string) => Promise<void>;
  disabled: boolean;
  saving: boolean;
  feedback: { text: string; error?: boolean } | null;
  helpContainer?: RefObject<HTMLElement | null>;
}) {
  const id = useId();
  const [draft, setDraft] = useState(value);
  return (
    <div className="space-y-2 rounded-xl border p-3">
      <div className="flex items-center gap-1">
        <label htmlFor={id} className="text-sm font-medium">{label}</label>
        <HelpPopover label="Como funciona a redução de ofertas gamer?" container={helpContainer}>O percentual é aproximado, não uma cota diária. A seleção é fixa por produto: repetir uma oferta descartada não dá uma nova chance. As outras ofertas seguem as categorias do destino.</HelpPopover>
      </div>
      <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_auto]">
        <SelectField id={id} value={draft} options={options} disabled={disabled} onValueChange={setDraft} />
        <Button type="button" variant="outline" disabled={disabled || draft === value} onClick={() => void onSave(draft)}>{saving ? "Salvando…" : "Salvar regra gamer"}</Button>
      </div>
      {feedback ? <p role={feedback.error ? "alert" : "status"} className={feedback.error ? "text-xs text-destructive" : "text-xs text-primary"}>{feedback.text}</p> : null}
    </div>
  );
}
