"use client";

import { Eye, EyeOff } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAuthForm, type AuthMode } from "@/features/auth/hooks/use-auth-form";

function GoogleMark() {
  return (
    <svg aria-hidden="true" viewBox="0 0 48 48" className="size-4.5">
      <path fill="#4285f4" d="M43.61 24.46c0-1.36-.12-2.66-.34-3.91H24v7.4h11.02a9.42 9.42 0 0 1-4.09 6.18v5.14h6.62c3.87-3.57 6.06-8.82 6.06-14.81z" />
      <path fill="#34a853" d="M24 44c5.51 0 10.13-1.83 13.51-4.96l-6.62-5.14c-1.83 1.23-4.18 1.97-6.89 1.97-5.32 0-9.84-3.59-11.46-8.43H5.72v5.29A20 20 0 0 0 24 44z" />
      <path fill="#fbbc05" d="M12.54 27.44a12.02 12.02 0 0 1 0-6.88v-5.29H5.72a20 20 0 0 0 0 17.46z" />
      <path fill="#ea4335" d="M24 12.13c3.01 0 5.69 1.04 7.82 3.06l5.86-5.86C34.13 6.01 29.51 4 24 4A20 20 0 0 0 5.72 15.27l6.82 5.29c1.62-4.84 6.14-8.43 11.46-8.43z" />
    </svg>
  );
}

export function Login({ errorCode, initialMode, registrationDisabled }: { errorCode?: string; initialMode?: AuthMode; registrationDisabled: boolean }) {
  const { authMode, formState, handleGoogleSignIn, handleSubmit, message, setShowPassword, showPassword, switchAuthMode } = useAuthForm(errorCode, initialMode);
  const isRegistering = authMode === "register";
  const isSubmitting = formState === "submitting";

  return (
    <main className="flex min-h-dvh flex-col bg-background text-foreground">
      <header className="border-b bg-sidebar">
        <div className="mx-auto flex h-14 w-full max-w-280 items-center justify-between gap-3 px-4 sm:px-6">
          <span className="flex items-center gap-2.5 text-sm font-semibold"><Image src="/vsm_ofertas.jpeg" alt="" width={28} height={28} className="size-7 rounded-md" />Offers Bot</span>
          <ThemeToggle />
        </div>
      </header>

      <div className="grid flex-1 place-items-center px-4 py-8 sm:py-12">
        <section aria-labelledby="auth-title" className="w-full max-w-sm">
          <header className="mb-6 text-center">
            <h1 id="auth-title" className="text-2xl font-semibold tracking-tight sm:text-[28px]">{isRegistering ? "Crie sua conta" : "Entre no Offers Bot"}</h1>
            <p className="mt-2 text-sm/relaxed text-secondary-foreground">{isRegistering ? "Configure e acompanhe suas publicações em um só lugar." : "Acesse seu painel de ofertas e publicações."}</p>
          </header>

          <div className="rounded-xl border bg-card p-4 sm:p-6">
            <Button className="h-11 w-full gap-2" disabled={isSubmitting} onClick={handleGoogleSignIn} type="button" variant="outline">
              <GoogleMark /> Continuar com o Google
            </Button>
            <div className="my-4 flex items-center gap-3 text-xs text-muted-foreground">
              <span className="h-px flex-1 bg-border" aria-hidden="true" />ou use seu e-mail<span className="h-px flex-1 bg-border" aria-hidden="true" />
            </div>

            <form className="space-y-4" noValidate onSubmit={handleSubmit}>
              {isRegistering && <div className="space-y-1.5">
                <label htmlFor="auth-name" className="text-[13px] font-medium">Nome completo</label>
                <Input id="auth-name" name="fullName" autoComplete="name" placeholder="Seu nome" maxLength={255} />
              </div>}
              <div className="space-y-1.5">
                <label htmlFor="auth-email" className="text-[13px] font-medium">E-mail</label>
                <Input id="auth-email" name="email" type="email" autoComplete="email" placeholder="voce@exemplo.com.br" required />
              </div>
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 text-[13px] font-medium">
                  <label htmlFor="auth-password">Senha</label>
                  {!isRegistering && <Link href="/forgot-password" className="text-primary-text underline-offset-4 hover:underline">Esqueci minha senha</Link>}
                </div>
                <div className="relative">
                  <Input id="auth-password" name="password" autoComplete={isRegistering ? "new-password" : "current-password"} aria-describedby={isRegistering ? "auth-password-hint" : undefined} type={showPassword ? "text" : "password"} className="pr-11" />
                  <Button variant="ghost" size="icon-sm" className="absolute top-1/2 right-1 -translate-y-1/2 text-muted-foreground" aria-label={showPassword ? "Ocultar senha" : "Mostrar senha"} type="button" onClick={() => setShowPassword((value) => !value)}>
                    {showPassword ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
                  </Button>
                </div>
                {isRegistering && <p id="auth-password-hint" className="text-xs/relaxed text-muted-foreground">Use pelo menos 8 caracteres, uma letra maiúscula e um número ou símbolo.</p>}
              </div>

              <Button type="submit" className="h-11 w-full" disabled={isSubmitting}>
                {isSubmitting ? (isRegistering ? "Criando sua conta…" : "Entrando…") : (isRegistering ? "Criar conta" : "Entrar")}
              </Button>
            </form>
            {message && <p role={formState === "success" ? "status" : "alert"} className={`${formState === "success" ? "tone-success" : "tone-error"} mt-4 wrap-anywhere rounded-lg border border-(--tone-border) bg-(--tone-soft) px-3 py-2 text-sm text-(--tone)`}>{message}</p>}
          </div>

          {registrationDisabled ? <p className="mt-5 text-center text-xs text-secondary-foreground">Cadastros temporariamente indisponíveis. Acesso apenas para contas existentes.</p> : (
            <p className="mt-5 text-center text-[13px] text-secondary-foreground">
              {isRegistering ? "Já tem uma conta?" : "Ainda não tem conta?"}{" "}
              <Button variant="link" type="button" className="h-auto p-0 font-semibold" onClick={() => switchAuthMode(isRegistering ? "signin" : "register")}>
                {isRegistering ? "Entrar" : "Criar conta"}
              </Button>
            </p>
          )}
        </section>
      </div>
    </main>
  );
}
