import { Check, Link2, Radio, Settings2, UsersRound } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Card, CardContent } from "@/components/ui/card";
import { getSession } from "@/lib/auth-session";
import {
  getDeliveryHistory,
  getDestinations,
  getLiveWhatsAppSources,
  getUserConfigs,
} from "@/features/dashboard/api/dashboard-server";
import { PublicationHistory } from "@/features/dashboard/components/PublicationHistory";
import { IntegrationAlerts } from "@/features/dashboard/components/IntegrationAlerts";
import { SetupDialog } from "@/features/setup/SetupDialog";

export async function Dashboard() {
  const session = await getSession();
  if (!session) redirect("/");

  const [destinations, configs, deliveryHistory, whatsappSourceCount] = await Promise.all([
    getDestinations(session.sessionToken),
    getUserConfigs(session.sessionToken),
    getDeliveryHistory(session.sessionToken),
    getLiveWhatsAppSources(session.sessionToken),
  ]);
  const enabledDestinations = destinations.filter(
    (destination) => destination.enabled,
  );
  const hasEnabledDestination = enabledDestinations.length > 0;
  const hasAffiliateConfig = configs.some((config) =>
    ["amazon", "shopee", "mercado_livre", "aliexpress", "awin", "magalu"].includes(
      config.config_type,
    ),
  );
  const sourceConfig = configs.find(
    (config) => config.config_type === "source_chats",
  );
  const sourceChats = sourceConfig?.config_data?.source_chats;
  const hasShopeeSource = configs.some(
    (config) => config.config_type === "shopee_source" && config.config_data?.enabled === true && config.config_data.debug_mode !== true,
  ) && configs.some((config) => config.config_type === "shopee");
  const sourceCount = (Array.isArray(sourceChats) ? sourceChats.length : 0) + Number(hasShopeeSource) + whatsappSourceCount;
  const setupSteps = [
    {
      title: "Escolha onde publicar",
      description:
        "Conecte Telegram ou WhatsApp e habilite um grupo ou canal de destino.",
      complete: hasEnabledDestination,
      icon: UsersRound,
    },
    {
      title: "Configure seus afiliados",
      description:
        "Cadastre suas credenciais para publicar com seus próprios links.",
      complete: hasAffiliateConfig,
      icon: Link2,
    },
    {
      title: "Selecione as origens",
      description:
        "Escolha grupos do Telegram ou WhatsApp, ou ative a fonte oficial da Shopee.",
      complete: sourceCount > 0,
      icon: Radio,
    },
  ];
  const completedCount = setupSteps.filter((step) => step.complete).length;
  const isConfigured = completedCount === setupSteps.length;
  const showHistory = isConfigured || Boolean(deliveryHistory?.items.length);

  return (
    <>
      <div className={`mb-4 shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 ${showHistory ? "hidden lg:flex" : "flex"}`}>
        <div>
          <h1 className="text-2xl font-semibold tracking-tight sm:text-[28px]">
            {showHistory ? "Visão geral" : "Configure sua automação"}
          </h1>
          <p className="mt-1 max-w-prose text-[13px]/relaxed text-secondary-foreground">
            {showHistory
              ? "Suas ofertas, destinos e publicações em um só lugar."
              : "Três passos para começar a publicar ofertas com seus links de afiliado."}
          </p>
        </div>
        {isConfigured ? (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-secondary-foreground tabular-nums">
            <Link
              href="/settings/destinations"
              className="inline-flex min-h-8 items-center gap-1.5 rounded-md border bg-card px-2.5 hover:bg-hover hover:text-foreground"
            >
              <UsersRound aria-hidden="true" className="size-4" />
              {enabledDestinations.length}{" "}
              {enabledDestinations.length === 1
                ? "destino ativo"
                : "destinos ativos"}
            </Link>
            <span className="inline-flex items-center gap-2">
              <Radio aria-hidden="true" className="size-4" />
              {sourceCount} {sourceCount === 1 ? "origem" : "origens"}
            </span>
          </div>
        ) : null}
      </div>
      <IntegrationAlerts />
      {showHistory ? (
        <PublicationHistory
          initialData={deliveryHistory}
          destinations={destinations}
        />
      ) : (
        <Card className="max-w-3xl gap-0 overflow-y-auto py-0 shadow-none ring-1 ring-border">
          <CardContent className="p-5 sm:p-6">
            <div className="flex items-center gap-3">
              <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-muted">
                <Settings2 aria-hidden="true" className="size-5" />
              </span>
              <div>
                <h2 className="text-lg font-semibold">
                  Vamos configurar seu bot
                </h2>
                <p className="mt-1 text-sm text-muted-foreground">
                  {completedCount} de {setupSteps.length} etapas concluídas
                </p>
              </div>
            </div>
            <div
              className="mt-5 flex gap-2"
              aria-label={`${completedCount} de ${setupSteps.length} etapas concluídas`}
            >
              {setupSteps.map((step) => (
                <span
                  key={step.title}
                  className={`h-1.5 flex-1 rounded-full ${step.complete ? "bg-primary" : "bg-muted"}`}
                />
              ))}
            </div>
            <ol className="my-6 divide-y">
              {setupSteps.map(({ icon: Icon, ...step }, index) => (
                <li key={step.title} className="flex items-start gap-4 py-5">
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-full border bg-background text-sm font-medium">
                    {step.complete ? (
                      <Check aria-hidden="true" className="size-4" />
                    ) : (
                      index + 1
                    )}
                  </span>
                  <div className="min-w-0 flex-1">
                    <h3 className="flex items-center gap-2 font-medium">
                      {step.title}
                      <Icon
                        aria-hidden="true"
                        className="size-4 text-muted-foreground"
                      />
                    </h3>
                    <p className="mt-1 text-sm/relaxed text-muted-foreground">
                      {step.description}
                    </p>
                    <p className="mt-2 text-xs font-medium text-muted-foreground">
                      {step.complete ? "Concluído" : "Pendente"}
                    </p>
                  </div>
                </li>
              ))}
            </ol>
            <SetupDialog
              configs={configs}
              destinations={destinations}
              hasEnabledDestination={hasEnabledDestination}
            />
          </CardContent>
        </Card>
      )}
    </>
  );
}
