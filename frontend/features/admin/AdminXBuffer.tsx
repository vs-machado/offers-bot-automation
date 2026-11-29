import { PlatformLogo } from "@/components/PlatformLogo";
import { getAdminBufferState } from "./api/admin-server";
import { BufferSettingsForm } from "./components/BufferSettingsForm";

export async function AdminXBuffer() {
  const initial = await getAdminBufferState();
  return (
    <>
      <header className="flex items-start gap-4">
        <span className="grid size-10 shrink-0 place-items-center rounded-lg border bg-card">
          <PlatformLogo platform="x" className="size-4" />
        </span>
        <div>
          <h1 className="text-2xl font-semibold tracking-tight sm:text-[28px]">Publicação no X</h1>
          <p className="mt-1 text-[13px]/relaxed text-secondary-foreground">Conecte o Buffer e publique as melhores ofertas da VSM.</p>
        </div>
      </header>
      <BufferSettingsForm initial={initial} />
    </>
  );
}
