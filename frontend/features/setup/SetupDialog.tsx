"use client";

import { ArrowLeft, ArrowRight, Check, Copy, KeyRound, Loader2, Send, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { SelectField } from "@/components/ui/select";
import { getRequestErrorMessage } from "@/lib/api-error-message";
import { saveDestination, saveUserConfig } from "@/features/setup/api/setup-client";
import { SourceGroups } from "@/features/source-groups/SourceGroups";
import {
  getExistingConfig,
  getProviderData,
  affiliateProviders as providers,
  type ProviderType,
} from "@/lib/affiliate-providers";
import type { ConfigSummary, DestinationSummary, DestinationInput } from "@/shared/contracts/user-config";
import { DestinationRouting } from "@/features/offer-routing/DestinationRouting";
import { WhatsAppConnection } from "@/features/whatsapp/WhatsAppConnection";
import { WhatsAppDeliveryControls } from "@/features/whatsapp/WhatsAppDeliveryControls";
import { CredentialValidation } from "@/features/credential-validation/CredentialValidation";

const platformBotUsername = "tgtestoffersbot";

type SetupDialogProps = {
  hasEnabledDestination: boolean;
  destinations: DestinationSummary[];
  configs: ConfigSummary[];
};

const setupSteps = [
  `Adicione @${platformBotUsername} ao grupo ou canal onde quer publicar as ofertas.`,
  "Torne o bot administrador e permita que ele envie mensagens e fotos.",
  "Cole abaixo o ID do grupo ou canal e salve a configuração.",
];

const chatIdSteps = [
  "Adicione @RawDataBot ao grupo, envie uma mensagem e copie o valor de chat.id.",
  "Se for um canal, encaminhe uma publicação para @RawDataBot e copie forward_from_chat.id.",
  "Os IDs de grupos e canais geralmente começam com -100. Mantenha o sinal de menos.",
  "Depois de copiar o ID, você pode remover @RawDataBot do grupo.",
];


export function SetupDialog({ hasEnabledDestination, destinations, configs }: SetupDialogProps) {
  const router = useRouter();
  const enabledDestination = destinations.find((destination) => destination.enabled);
  const telegramDestination = destinations.find((destination) => destination.enabled && destination.platform !== "whatsapp");
  const [open, setOpen] = useState(false);
  const [screen, setScreen] = useState<"destination" | "providers" | "sources">(
    hasEnabledDestination ? "providers" : "destination"
  );
  const [chatId, setChatId] = useState(telegramDestination?.chat_id ?? "");
  const [destinationPlatform, setDestinationPlatform] = useState<"telegram" | "whatsapp">(enabledDestination?.platform ?? "telegram");
  const [telegramChatType, setTelegramChatType] = useState(telegramDestination?.chat_type ?? "group");
  const [selectedProvider, setSelectedProvider] = useState<ProviderType>("amazon");
  const [providerData, setProviderData] = useState<Record<string, string>>(
    getProviderData(providers[0], configs)
  );
  const [status, setStatus] = useState<"idle" | "saving" | "success" | "error">("idle");
  const [message, setMessage] = useState("");
  const [isCompleting, setIsCompleting] = useState(false);
  const [savedDestination, setSavedDestination] = useState<DestinationSummary | undefined>(enabledDestination);
  const [savedDestinations, setSavedDestinations] = useState(destinations);
  const [savedConfigs, setSavedConfigs] = useState<ConfigSummary[]>(configs);
  const [connectedProviderTypes, setConnectedProviderTypes] = useState<ProviderType[]>(
    configs
      .map((config) => config.config_type)
      .filter((configType): configType is ProviderType =>
        providers.some((provider) => provider.type === configType)
      )
  );
  const [selectedSourceChats, setSelectedSourceChats] = useState<string[]>(() => {
    const saved = configs.find((config) => config.config_type === "source_chats")?.config_data?.source_chats;
    return Array.isArray(saved) ? saved.filter((chat): chat is string => typeof chat === "string") : [];
  });
  const [hasLoadedSourceGroups, setHasLoadedSourceGroups] = useState(false);
  const [hasEnteredSourceGroups, setHasEnteredSourceGroups] = useState(false);

  const hasStartedSetup = hasEnabledDestination || connectedProviderTypes.length > 0;
  const provider = providers.find((item) => item.type === selectedProvider) ?? providers[0];
  const canFinish = connectedProviderTypes.length > 0;
  const canGoToProviders = Boolean(savedDestination?.enabled);
  const canSaveSources = hasLoadedSourceGroups && selectedSourceChats.length > 0;
  const headerLabel =
    screen === "destination"
      ? "Telegram e WhatsApp"
      : screen === "providers"
        ? "Programas de afiliados"
        : "Grupos de origem";
  const headerTitle =
    screen === "destination"
      ? "Escolha onde publicar as ofertas"
      : screen === "providers"
        ? "Configure seus programas de afiliados"
        : "Escolha de quais grupos copiar ofertas";
  const headerDescription =
    screen === "destination"
      ? "Escolha Telegram ou WhatsApp e conecte um grupo ou canal para receber ofertas."
      : screen === "providers"
        ? "Configure pelo menos um programa de afiliados para que o bot use seus links nas ofertas."
        : "Veja as mensagens recentes e escolha de quais grupos o bot deve copiar as ofertas.";

  function openDialog() {
    setScreen(hasEnabledDestination ? "providers" : "destination");
    setHasEnteredSourceGroups(false);
    setHasLoadedSourceGroups(false);
    setStatus("idle");
    setMessage("");
    setOpen(true);
  }

  function closeDialog() {
    setOpen(false);
    setIsCompleting(false);
    setStatus("idle");
    setMessage("");
  }

  useEffect(() => {
    if (!isCompleting) {
      return;
    }

    const completionTimeout = window.setTimeout(() => {
      setOpen(false);
      setIsCompleting(false);
      setStatus("idle");
      setMessage("");
      router.refresh();
    }, 1800);

    return () => window.clearTimeout(completionTimeout);
  }, [isCompleting, router]);

  function selectProvider(providerType: ProviderType) {
    const nextProvider = providers.find((item) => item.type === providerType) ?? providers[0];
    setSelectedProvider(providerType);
    setProviderData(getProviderData(nextProvider, savedConfigs));
    setStatus("idle");
    setMessage("");
  }

  function goBackToDestination() {
    setScreen(screen === "sources" ? "providers" : "destination");
    setStatus("idle");
    setMessage("");
  }

  function goToProviders() {
    if (!canGoToProviders) {
      setStatus("error");
      setMessage("Salve o grupo ou canal de publicação antes de configurar seus afiliados.");
      return;
    }

    setScreen("providers");
    setStatus("idle");
    setMessage("");
  }

  function goToSources() {
    if (!canFinish) {
      setStatus("error");
      setMessage("Configure pelo menos um programa de afiliados antes de escolher os grupos de origem.");
      return;
    }

    setHasEnteredSourceGroups(true);
    setScreen("sources");
    setStatus("idle");
    setMessage("");
  }

  async function saveSourceGroups() {
    if (!canSaveSources) {
      setStatus("error");
      setMessage("Selecione pelo menos um grupo de origem.");
      return;
    }

    setStatus("saving");
    setMessage("");

    const existingConfig = savedConfigs.find((config) => config.config_type === "source_chats");

    try {
      const savedConfig = await saveUserConfig({
        configData: { source_chats: selectedSourceChats },
        configType: "source_chats",
        errorMessage: "Não foi possível salvar os grupos de origem. Tente novamente.",
        id: existingConfig?.id,
      });
      setSavedConfigs((current) => [
        ...current.filter((config) => config.config_type !== "source_chats"),
        savedConfig,
      ]);
      setStatus("success");
      setMessage("Tudo pronto! O bot vai copiar as ofertas dos grupos escolhidos.");
      setIsCompleting(true);
    } catch (error) {
      setStatus("error");
      setMessage(getRequestErrorMessage(error, "Não foi possível salvar os grupos de origem. Tente novamente."));
    }
  }

  async function handleDestinationSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const trimmedChatId = chatId.trim();
    if (!trimmedChatId) {
      setStatus("error");
      setMessage("Informe o ID do grupo ou canal onde as ofertas serão publicadas.");
      return;
    }

    setStatus("saving");
    setMessage("");

    try {
      const saved = await saveDestination({
        chatId: trimmedChatId,
        id: savedDestinations.find((destination) => destination.platform !== "whatsapp" && destination.chat_id === trimmedChatId)?.id,
        chatType: telegramChatType,
        categories: savedDestinations.find((destination) => destination.platform !== "whatsapp" && destination.chat_id === trimmedChatId)?.categories ?? null,
      });

      setSavedDestination(saved);
      setSavedDestinations((current) => [...current.filter((destination) => destination.id !== saved.id), saved]);
      setStatus("success");
      setMessage("Grupo ou canal salvo! Agora configure seus programas de afiliados.");
      setChatId(saved.chat_id);
      router.refresh();
    } catch (error) {
      setStatus("error");
      setMessage(
        getRequestErrorMessage(error, "Não foi possível verificar o acesso do bot. Confira o ID e as permissões no grupo ou canal.")
      );
    }
  }

  async function saveWhatsAppDestination(input: DestinationInput) {
    setStatus("saving");
    setMessage("");
    try {
      const saved = await saveDestination({ chatId: input.chat_id, chatType: input.chat_type, title: input.title, platform: "whatsapp", categories: input.categories });
      setSavedDestination(saved);
      setSavedDestinations((current) => [...current.filter((destination) => destination.id !== saved.id), saved]);
      setStatus("success");
      setMessage("Destino WhatsApp salvo! Agora configure seus programas de afiliados.");
      router.refresh();
      return true;
    } catch (error) {
      setStatus("error");
      setMessage(getRequestErrorMessage(error, "Não foi possível salvar destino WhatsApp."));
      return false;
    }
  }

  async function saveDestinationCategories(input: DestinationInput, id: number) {
    setStatus("saving");
    setMessage("");
    try {
      const saved = await saveDestination({ chatId: input.chat_id, chatType: input.chat_type, title: input.title, platform: input.platform, enabled: input.enabled, categories: input.categories, id });
      setSavedDestinations((current) => current.map((destination) => destination.id === id ? saved : destination));
      if (savedDestination?.id === id) setSavedDestination(saved);
      setStatus("success");
      setMessage("Categorias salvas. Alterações entram em vigor em até 30 segundos.");
      router.refresh();
      return true;
    } catch (error) {
      setStatus("error");
      setMessage(getRequestErrorMessage(error, "Não foi possível salvar as categorias."));
      return false;
    }
  }

  async function handleProviderSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const missingField = provider.fields.find(
      (field) => field.required && !providerData[field.key]?.trim()
    );
    if (missingField) {
      setStatus("error");
      setMessage(`Preencha o campo “${missingField.label}” para configurar ${provider.name}.`);
      return;
    }

    setStatus("saving");
    setMessage("");

    const configData = Object.fromEntries(
      provider.fields
        .map((field) => [field.key, providerData[field.key]?.trim() ?? ""])
        .filter(([, value]) => value)
    );
    const existingConfig = getExistingConfig(savedConfigs, provider.type);

    try {
      const savedConfig = await saveUserConfig({
        configData,
        configType: provider.type,
        errorMessage: `Não foi possível salvar a configuração de ${provider.name}. Tente novamente.`,
        id: existingConfig?.id,
      });

      setSavedConfigs((current) => [
        ...current.filter((config) => config.config_type !== provider.type),
        savedConfig,
      ]);
      setConnectedProviderTypes((current) =>
        current.includes(provider.type) ? current : [...current, provider.type]
      );
      setProviderData(getProviderData(provider, [savedConfig]));
      setStatus("success");
      setMessage(`${provider.name} configurado! Você pode configurar outro programa ou escolher os grupos de origem.`);
      router.refresh();
    } catch (error) {
      setStatus("error");
      setMessage(
        getRequestErrorMessage(error, `Não foi possível salvar a configuração de ${provider.name}. Tente novamente.`)
      );
    }
  }

  function finishProviderSetup() {
    if (!canFinish) {
      setStatus("error");
      setMessage("Configure pelo menos um programa de afiliados para continuar.");
      return;
    }

    goToSources();
  }

  return (
    <>
      <div className="w-full max-w-sm space-y-3">
        <Button
          className="h-11 w-full gap-2 sm:w-auto"
          onClick={openDialog}
          type="button"
        >
          {hasStartedSetup ? "Continuar" : "Começar"} <ArrowRight className="size-4" />
        </Button>

      </div>

      {open ? (
        <div
          aria-labelledby="setup-dialog-title"
          aria-modal="true"
          className="fixed inset-0 z-60 flex items-center justify-center bg-(--overlay) p-2 sm:p-4"
          role="dialog"
        >
          <div
            className={`relative flex w-full max-w-6xl flex-col overflow-hidden rounded-xl border bg-popover text-popover-foreground ${
              screen === "sources" ? "h-[min(94dvh,880px)]" : "max-h-[min(94dvh,880px)]"
            }`}
          >
            <style>{`
              @keyframes setup-screen-slide {
                 from { opacity: 0; transform: translateX(8px); }
                to { opacity: 1; transform: translateX(0); }
              }
              .setup-screen-slide { animation: setup-screen-slide .24s ease-out both; }
              @media (prefers-reduced-motion: reduce) {
                .setup-screen-slide { animation: none; }
              }
            `}</style>
            <div className="flex items-start justify-between gap-2 p-3 pb-0 sm:gap-4 sm:p-5 sm:pb-0">
              <div className="flex min-w-0 items-start gap-3">
                {screen !== "destination" ? (
                  <Button
                    aria-label="Voltar à etapa anterior"
                    className="mt-0.5 size-10 shrink-0 rounded-full"
                    onClick={goBackToDestination}
                    size="icon"
                    type="button"
                    variant="outline"
                  >
                    <ArrowLeft className="size-4" />
                  </Button>
                ) : null}
                <div className="min-w-0">
                  {screen !== "sources" ? (
                    <div className="inline-flex items-center gap-1.5 rounded-md bg-success-soft px-2 py-1 text-xs font-medium text-primary-text">
                      {screen === "destination" ? (
                        <Send className="size-3.5" />
                      ) : (
                        <KeyRound className="size-3.5" />
                      )}
                      {headerLabel}
                    </div>
                  ) : null}
                  <h2
                    className={
                      screen === "sources"
                        ? "text-lg font-semibold tracking-tight sm:text-2xl"
                        : "mt-2 text-lg font-semibold tracking-tight sm:text-2xl"
                    }
                    id="setup-dialog-title"
                  >
                    {headerTitle}
                  </h2>
                  <p className="mt-1 max-w-2xl text-xs/relaxed text-secondary-foreground sm:text-sm">
                    {headerDescription}
                  </p>
                </div>
              </div>
              <Button
                aria-label="Fechar configuração"
                className="size-10 rounded-full"
                onClick={closeDialog}
                size="icon"
                type="button"
                variant="outline"
              >
                <X className="size-4" />
              </Button>
            </div>

            <div className="min-h-0 min-w-0 flex-1 overflow-y-auto p-3 pt-0 sm:p-5 sm:pt-0">
            {screen === "destination" ? (
              <>
                <div className="mt-5"><DestinationRouting destinations={savedDestinations} saveDestination={saveDestinationCategories} disabled={status === "saving"} /></div>
                <div className="mt-6 flex gap-3" role="group" aria-label="Plataforma de publicação">
                  <Button variant={destinationPlatform === "telegram" ? "default" : "outline"} aria-pressed={destinationPlatform === "telegram"} disabled={status === "saving"} onClick={() => { setDestinationPlatform("telegram"); setStatus("idle"); setMessage(""); }}>Telegram</Button>
                  <Button variant={destinationPlatform === "whatsapp" ? "default" : "outline"} aria-pressed={destinationPlatform === "whatsapp"} disabled={status === "saving"} onClick={() => { setDestinationPlatform("whatsapp"); setStatus("idle"); setMessage(""); }}>WhatsApp</Button>
                </div>
                {destinationPlatform === "whatsapp" ? <div className="mt-5 space-y-4 rounded-3xl border border-border p-4">
                  <h3 className="font-bold">Conectar WhatsApp e selecionar grupo ou canal</h3>
                  <ol className="list-decimal space-y-2 pl-5 text-sm/6 text-muted-foreground"><li>Clique em Conectar WhatsApp. No celular, abra Aparelhos conectados → Conectar aparelho e escaneie o QR.</li><li>Escolha um grupo onde pode enviar mensagens ou um canal que administra e adicione o destino. Não precisa copiar IDs.</li><li>Configure seus afiliados e selecione os grupos de origem do Telegram. As ofertas serão enviadas conforme as categorias escolhidas para cada destino no Telegram e no WhatsApp.</li></ol>
                  <WhatsAppConnection destinations={savedDestinations} saveDestination={saveWhatsAppDestination} busy={status === "saving"} onDisconnect={() => {
                    const remaining = savedDestinations.map((destination) => destination.platform === "whatsapp" ? { ...destination, enabled: false } : destination);
                    setSavedDestinations(remaining);
                    setSavedDestination(remaining.find((destination) => destination.enabled));
                    setStatus("idle");
                    setMessage("WhatsApp desconectado. Reconecte e habilite os destinos nas configurações para retomar os envios.");
                    router.refresh();
                  }} />
                  <ul className="space-y-1 text-sm">{savedDestinations.filter((destination) => destination.platform === "whatsapp").map((destination) => <li key={destination.id}>{destination.title || destination.chat_id} · {destination.chat_type === "channel" ? "Canal" : "Grupo"} · {destination.enabled ? "Habilitado" : "Desativado"}</li>)}</ul>
                  <WhatsAppDeliveryControls compact />
                  {message ? <p role="status" className={status === "error" ? "text-sm text-destructive" : "text-sm text-primary"}>{message}</p> : null}
                  <Button disabled={!canGoToProviders || status === "saving"} onClick={goToProviders}>Configurar afiliados <ArrowRight className="size-4" /></Button>
                </div> : <>
                <div className="setup-screen-slide mt-6 grid gap-4 lg:grid-cols-[1fr_0.95fr]" key="destination-screen">
                   <div className="min-w-0 rounded-xl border bg-card p-4">
                    <p className="text-sm font-bold">Como adicionar o bot</p>
                    <ol className="mt-4 space-y-3 text-sm/6 text-muted-foreground">
                      {setupSteps.map((step) => (
                        <li className="flex gap-3" key={step}>
                          <Check className="mt-1 size-4 shrink-0 text-primary" />
                          <span>{step}</span>
                        </li>
                      ))}
                    </ol>
                  </div>

                   <div className="min-w-0 rounded-xl border bg-card p-4">
                    <p className="text-sm font-bold">Como encontrar o ID do grupo ou canal</p>
                    <ol className="mt-4 space-y-3 text-sm/6 text-muted-foreground">
                      {chatIdSteps.map((step) => (
                        <li className="flex gap-3" key={step}>
                          <Copy className="mt-1 size-4 shrink-0 text-sky-600 dark:text-sky-300" />
                          <span>{step}</span>
                        </li>
                      ))}
                    </ol>
                  </div>
                </div>

                <form className="setup-screen-slide mt-5 rounded-3xl border border-primary/20 bg-primary/5 p-4" onSubmit={handleDestinationSubmit}>
                  <div className="mb-4 space-y-2">
                    <label className="block text-sm font-bold" htmlFor="setup-telegram-chat-type">
                      Tipo de destino Telegram
                    </label>
                    <SelectField
                      id="setup-telegram-chat-type"
                      className="h-12 rounded-2xl px-4"
                      value={telegramChatType}
                      options={[
                        { value: "group", label: "Grupo" },
                        { value: "channel", label: "Canal" },
                      ]}
                      onValueChange={setTelegramChatType}
                    />
                  </div>
                  <label className="block space-y-2">
                    <span className="text-sm font-bold text-card-foreground">
                      ID do grupo ou canal de publicação
                    </span>
                    <input
                       className="h-11 w-full min-w-0 rounded-lg border border-input bg-field px-3 text-base text-foreground sm:text-sm"
                      inputMode="text"
                      onChange={(event) => setChatId(event.target.value)}
                      placeholder="Exemplo: -1001234567890"
                      value={chatId}
                    />
                  </label>

                  {message ? (
                    <p
                      className={
                        status === "success"
                          ? "mt-3 text-sm font-semibold text-primary"
                          : "mt-3 text-sm font-semibold text-destructive"
                      }
                    >
                      {message}
                    </p>
                  ) : null}

                  <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:justify-between">
                    <Button
                      className="h-12 gap-2"
                      disabled={status === "saving"}
                      type="submit"
                      variant="outline"
                    >
                      {status === "saving" ? <Loader2 className="size-4 animate-spin" /> : null}
                      Salvar grupo ou canal
                    </Button>
                    <Button
                       className="h-11 gap-2"
                      onClick={goToProviders}
                      type="button"
                    >
                      Configurar afiliados <ArrowRight className="size-4" />
                    </Button>
                  </div>
                </form>
                </>}
              </>
            ) : screen === "providers" ? (
              <div className="setup-screen-slide mt-6 grid gap-5 lg:grid-cols-[260px_1fr]" key="providers-screen">
                <div className="space-y-3">
                   <div className="min-w-0 rounded-xl border bg-card p-4">
                    <p className="text-sm font-bold">Programas configurados</p>
                    <div className="mt-3 flex flex-wrap gap-2">
                      {connectedProviderTypes.length > 0 ? (
                        connectedProviderTypes.map((providerType) => {
                          const connectedProvider = providers.find((item) => item.type === providerType);
                          return (
                            <span
                               className="inline-flex items-center gap-1.5 rounded-md bg-success-soft px-2 py-1 text-xs font-medium text-primary-text"
                              key={providerType}
                            >
                              <Check className="size-3" /> {connectedProvider?.name ?? providerType}
                            </span>
                          );
                        })
                      ) : (
                        <p className="text-sm/6 text-muted-foreground">
                          Nenhum programa de afiliados configurado ainda. Escolha um para começar.
                        </p>
                      )}
                    </div>
                  </div>

                  <div className="grid gap-2">
                    {providers.map((item) => {
                      const isSelected = item.type === selectedProvider;
                      const isConnected = connectedProviderTypes.includes(item.type);

                      return (
                        <button
                          className={
                            isSelected
                              ? "rounded-2xl border border-primary bg-primary/10 p-3 text-left text-sm transition"
                              : "rounded-2xl border border-border bg-background p-3 text-left text-sm transition hover:border-primary/40 hover:bg-muted/50"
                          }
                          key={item.type}
                          onClick={() => selectProvider(item.type)}
                          type="button"
                        >
                          <span className="flex items-center justify-between gap-3 font-bold text-card-foreground">
                            {item.name}
                            {isConnected ? <Check className="size-4 text-primary" /> : null}
                          </span>
                          <span className="mt-1 block text-xs/5 text-muted-foreground">
                            {item.description}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="space-y-4">
                   <form className="min-w-0 rounded-xl border bg-card p-4" onSubmit={handleProviderSubmit}>
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                      <div>
                        <p className="text-lg font-black tracking-tight">{provider.name}</p>
                        <p className="mt-1 text-sm/6 text-muted-foreground">
                          {provider.description}
                        </p>
                      </div>
                      {connectedProviderTypes.includes(provider.type) ? (
                         <span className="w-fit rounded-md bg-success-soft px-2 py-1 text-xs font-medium text-primary-text">
                          Configurado
                        </span>
                      ) : null}
                    </div>

                    <div className="mt-4 grid gap-3">
                      {provider.fields.map((field) => (
                        <label className="block space-y-2" key={field.key}>
                          <span className="text-sm font-bold text-card-foreground">
                            {field.label}{field.required ? " *" : ""}
                          </span>
                          <input
                             className="h-11 w-full min-w-0 rounded-lg border border-input bg-field px-3 text-base text-foreground sm:text-sm"
                            onChange={(event) =>
                              setProviderData((current) => ({
                                ...current,
                                [field.key]: event.target.value,
                              }))
                            }
                            placeholder={field.placeholder}
                            type={field.key.includes("secret") || field.key.includes("cookie") || field.key.includes("token") ? "password" : "text"}
                            value={providerData[field.key] ?? ""}
                          />
                        </label>
                      ))}
                    </div>

                    {message ? (
                      <p
                        className={
                          status === "success"
                            ? "mt-3 text-sm font-semibold text-primary"
                            : "mt-3 text-sm font-semibold text-destructive"
                        }
                      >
                        {message}
                      </p>
                    ) : null}

                    <div className="mt-5 flex justify-start">
                      <Button
                        className="h-12 gap-2"
                        disabled={status === "saving"}
                        type="submit"
                        variant="outline"
                      >
                        {status === "saving" ? <Loader2 className="size-4 animate-spin" /> : null}
                        Salvar {provider.name}
                      </Button>
                    </div>
                  </form>

                  <CredentialValidation key={provider.type} provider={provider.type} credentials={providerData} disabled={status === "saving"} />
                  <div className="flex flex-col gap-3 rounded-3xl border border-primary/15 bg-primary/5 p-4 sm:flex-row sm:items-center sm:justify-between">
                    <p className="text-sm/6 text-muted-foreground">
                      {canFinish
                        ? "Você já configurou um programa de afiliados. Agora escolha os grupos de origem das ofertas."
                        : "Configure pelo menos um programa de afiliados para continuar."}
                    </p>
                    <Button
                       className="h-11 gap-2"
                      onClick={finishProviderSetup}
                      type="button"
                    >
                      Escolher grupos de origem <ArrowRight className="size-4" />
                    </Button>
                  </div>
                </div>
              </div>
            ) : null}
            {hasEnteredSourceGroups ? (
              <div
                className="setup-screen-slide mt-6 space-y-4"
                hidden={screen !== "sources"}
                inert={screen !== "sources"}
                key="sources-screen"
              >
                  <SourceGroups
                    selectedSources={selectedSourceChats}
                    onSelectionChange={setSelectedSourceChats}
                    onCatalogLoad={(sourceIds) => {
                      setSelectedSourceChats((current) => current.filter((id) => sourceIds.includes(id)));
                      setHasLoadedSourceGroups(true);
                    }}
                    disabled={status === "saving" || isCompleting}
                  />
                   <div className="flex flex-col gap-3 border-t p-4 sm:flex-row sm:items-center sm:justify-between">
                    {message ? (
                      <p
                        className={
                          status === "success"
                            ? "text-sm font-semibold text-primary"
                            : "text-sm font-semibold text-destructive"
                        }
                      >
                        {message}
                      </p>
                    ) : (
                      <p className="text-sm/6 text-muted-foreground">
                        O bot vai publicar as ofertas dos grupos selecionados usando seus links de afiliado.
                      </p>
                    )}
                    <Button
                       className="h-11 gap-2"
                      disabled={status === "saving" || !canSaveSources || isCompleting}
                      onClick={saveSourceGroups}
                      type="button"
                    >
                      {status === "saving" ? <Loader2 className="size-4 animate-spin" /> : null}
                       Salvar grupos de origem
                     </Button>
                   </div>
               </div>
            ) : null}
            </div>
            {isCompleting ? (
               <div className="absolute inset-0 z-10 flex items-center justify-center bg-popover p-6 text-center">
                <div className="max-w-md space-y-4">
                   <span className="mx-auto flex size-12 items-center justify-center rounded-xl bg-success-soft text-primary-text">
                    <Check className="size-8" />
                  </span>
                  <div>
                    <p className="text-2xl font-black tracking-tight">Tudo pronto!</p>
                    <p className="mt-2 text-sm/6 text-muted-foreground">
                      Seu bot está configurado para copiar as ofertas dos grupos selecionados.
                    </p>
                  </div>
                  <p className="text-xs font-semibold text-primary">Abrindo seu painel…</p>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </>
  );
}
