"use client";

import {
  CheckCircle2,
  Eye,
  EyeOff,
  Link2,
  Lock,
  Mail,
  Send,
  Shield,
  User,
  UserRoundPlus,
  UsersRound,
  Zap,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { InputHTMLAttributes, ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { useAuthForm, type AuthMode } from "@/features/auth/hooks/use-auth-form";
import Link from "next/link";
import Image from "next/image";
import { ThemeToggle } from "@/components/theme-toggle";

const benefits = [
  {
    icon: UsersRound,
    title: "Sua conta, suas configurações",
    text: "Suas configurações e seus dados ficam separados dos de outras contas.",
  },
  {
    icon: Send,
    title: "Publicação automática",
    text: "Publique ofertas em vários grupos e canais do Telegram.",
  },
  {
    icon: Link2,
    title: "Links de afiliado",
    text: "Use seus links de afiliado nas principais lojas.",
  },
];

const trustItems = [
  { icon: Lock, text: "Acesso protegido" },
  { icon: Shield, text: "Seus dados são privados" },
  { icon: Zap, text: "Mais agilidade no dia a dia" },
];

function Field({
  icon: Icon,
  label,
  action,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & {
  icon: LucideIcon;
  label: string;
  action?: ReactNode;
}) {
  return (
    <label className="block space-y-2">
      <span className="text-[13px] font-medium text-foreground">{label}</span>
      <span className="relative block">
        <Icon
          className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
          strokeWidth={1.8}
        />
        <input
          className="h-11 w-full min-w-0 rounded-lg border border-input bg-field pr-11 pl-9 text-base text-foreground sm:text-sm"
          {...props}
        />
        {action}
      </span>
    </label>
  );
}

export function Login({ errorCode, initialMode, registrationDisabled }: { errorCode?: string; initialMode?: AuthMode; registrationDisabled: boolean }) {
  const {
    authMode,
    formState,
    handleGoogleSignIn,
    handleSubmit,
    message,
    setShowPassword,
    showPassword,
    switchAuthMode,
  } = useAuthForm(errorCode, initialMode);

  return (
    <main className="min-h-dvh bg-background text-foreground">
      <header className="border-b bg-sidebar">
        <div className="mx-auto flex h-13 w-full max-w-280 items-center justify-between gap-3 px-4 sm:px-6">
          <span className="flex items-center gap-2.5 text-sm font-semibold tracking-tight"><Image src="/vsm_ofertas.jpeg" alt="" width={28} height={28} className="size-7 rounded-md" />Offers Bot</span>
          <ThemeToggle />
        </div>
      </header>

      <section className="mx-auto grid min-h-[calc(100dvh-3.25rem)] w-full max-w-280 gap-8 p-4 sm:px-6 sm:py-8 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)] lg:items-center lg:gap-12 lg:py-12">
        <div className="order-2 mx-auto w-full min-w-0 max-w-125 lg:order-1 lg:mx-0">
          <div className="w-fit rounded-md border border-(--success-border) bg-success-soft px-2.5 py-1 text-xs font-medium text-primary-text">
            Ofertas automáticas no Telegram
          </div>

          <h1 className="mt-4 text-3xl/tight font-semibold tracking-tight sm:text-4xl">
            Publique ofertas automaticamente. <span className="text-primary-text">Amplie seus ganhos.</span>
          </h1>

          <p className="mt-3 max-w-prose text-sm/relaxed text-secondary-foreground">
            {registrationDisabled ? "Entre na sua conta, escolha onde publicar e deixe o bot compartilhar as ofertas no Telegram." : "Crie sua conta, escolha onde publicar e deixe o bot compartilhar as ofertas no Telegram."}
          </p>

          <div className="mt-5 divide-y rounded-xl border bg-card">
            {benefits.map((benefit) => {
              const Icon = benefit.icon;
              return (
                <div
                  className="flex items-center gap-3 p-3"
                  key={benefit.title}
                >
                  <div className="flex size-8 shrink-0 items-center justify-center rounded-md bg-success-soft text-primary-text">
                    <Icon className="size-4" strokeWidth={1.8} />
                  </div>
                  <div>
                    <h2 className="text-[13px] font-semibold">{benefit.title}</h2>
                    <p className="text-xs text-secondary-foreground">{benefit.text}</p>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="mt-4 flex flex-wrap gap-3 text-xs text-secondary-foreground">
            {trustItems.map((item) => {
              const Icon = item.icon;
              return (
                <div className="flex items-center gap-2" key={item.text}>
                  <Icon className="size-3.5 text-primary-text" strokeWidth={1.8} />
                  <span>{item.text}</span>
                </div>
              );
            })}
          </div>
        </div>

        <div className="order-1 mx-auto flex w-full min-w-0 max-w-md items-center lg:order-2">
          <div className="w-full rounded-xl border bg-card p-4 sm:p-7">
          <div className="mb-5">
            <div className="mb-3 hidden size-9 items-center justify-center rounded-lg bg-success-soft text-primary-text sm:flex">
              <UserRoundPlus className="size-5" strokeWidth={1.8} />
            </div>
            <p className="text-xs font-medium text-primary-text">
              {authMode === "register" ? "Cadastro" : "Entrar"}
            </p>
            <h2 className="mt-1 text-2xl font-semibold tracking-tight">
              {authMode === "register" ? "Crie sua conta" : "Que bom ter você de volta!"}
            </h2>
            <p className="mt-1 text-sm text-secondary-foreground">
              {authMode === "register"
                ? "Cadastre seu e-mail e uma senha para começar."
                : "Entre com seu e-mail e sua senha."}
            </p>
          </div>

          <form className="space-y-4" noValidate onSubmit={handleSubmit}>
            {authMode === "register" ? (
              <Field icon={User} label="Nome completo" name="fullName" placeholder="Seu nome completo" type="text" maxLength={255} />
            ) : null}

            <Field
              icon={Mail}
              label="E-mail"
              name="email"
              placeholder="voce@exemplo.com.br"
              required
              type="email"
            />

            <Field
              action={
                <button
                  aria-label={showPassword ? "Ocultar senha" : "Mostrar senha"}
                   className="absolute top-1/2 right-1 flex size-9 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground hover:bg-hover"
                  onClick={() => setShowPassword((value) => !value)}
                  type="button"
                >
                  {showPassword ? (
                    <EyeOff className="size-4 shrink-0" />
                  ) : (
                    <Eye className="size-4 shrink-0" />
                  )}
                </button>
              }
              icon={Lock}
              label="Senha"
              name="password"
              placeholder="No mínimo 8 caracteres"
              type={showPassword ? "text" : "password"}
            />

             {authMode === "signin" ? <Link href="/forgot-password" className="block text-right text-[13px] font-medium text-primary-text hover:underline">Esqueci minha senha</Link> : null}

            {authMode === "register" ? (
             <div className="rounded-lg border bg-background px-3 py-2 text-xs text-secondary-foreground">
               <p className="font-medium text-foreground">Sua senha precisa ter:</p>
               <div className="mt-1.5 space-y-1">
                {[
                  "No mínimo 8 caracteres",
                  "Uma letra maiúscula",
                  "Um número ou símbolo",
                ].map((rule) => (
                  <div className="flex items-center gap-2" key={rule}>
                     <CheckCircle2 className="size-3.5 text-primary-text" strokeWidth={2} />
                    <span>{rule}</span>
                  </div>
                ))}
              </div>
            </div>
            ) : null}

            <Button
               className="h-11 w-full"
              disabled={formState === "submitting"}
              size="lg"
              type="submit"
            >
              {formState === "submitting"
                ? authMode === "register"
                  ? "Criando sua conta…"
                  : "Entrando…"
                : authMode === "register"
                  ? "Criar conta"
                  : "Entrar"}
            </Button>

            {message ? (
              <p
                className={
                  formState === "success"
                     ? "tone-success wrap-anywhere rounded-lg border border-(--tone-border) bg-(--tone-soft) px-3 py-2 text-sm text-(--tone)"
                     : "tone-error wrap-anywhere rounded-lg border border-(--tone-border) bg-(--tone-soft) px-3 py-2 text-sm text-(--tone)"
                }
              >
                {message}
              </p>
            ) : null}
          </form>

           <div className="my-4 grid grid-cols-[1fr_auto_1fr] items-center gap-3 text-xs text-muted-foreground">
             <div className="h-px bg-border" />
            <span>OU</span>
             <div className="h-px bg-border" />
          </div>

          <Button
             className="h-11 w-full gap-2"
            disabled={formState === "submitting"}
            onClick={handleGoogleSignIn}
            size="lg"
            type="button"
            variant="outline"
          >
             <span aria-hidden="true" className="text-base font-semibold text-primary-text">G</span>
            Continuar com o Google
          </Button>

           {registrationDisabled ? <p className="mt-4 text-center text-xs text-secondary-foreground">Cadastros temporariamente indisponíveis. Acesso apenas para contas existentes.</p> : <p className="mt-4 text-center text-[13px] text-secondary-foreground">
            {authMode === "register" ? "Já tem uma conta?" : "Ainda não tem conta?"}{" "}
            <Button
               className="h-auto p-0 font-semibold"
              onClick={() => switchAuthMode(authMode === "register" ? "signin" : "register")}
              type="button"
              variant="link"
            >
              {authMode === "register" ? "Entrar" : "Criar conta"}
            </Button>
          </p>}
          </div>
        </div>
      </section>
    </main>
  );
}
