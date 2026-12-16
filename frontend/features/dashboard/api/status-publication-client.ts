type StatusPreview = {
  image: string;
  fingerprint: string;
  account: string;
  audience_count: number;
};

type StatusOutcome = {
  status: "sent" | "failed" | "uncertain" | "expired";
  reason: string | null;
};

async function statusRequest<T>(id: string, suffix: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/backend/users/me/whatsapp/status-publications/${encodeURIComponent(id)}${suffix}`, {
    cache: "no-store",
    ...init,
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(typeof data?.detail === "string" ? data.detail : "Não foi possível concluir a ação no Status.");
  }
  return response.json();
}

export function getStatusPreview(id: string) {
  return statusRequest<StatusPreview>(id, "/preview", {method:"POST", headers:{"Content-Type":"application/json"}, body:"{}"});
}

export function publishStatus(id: string, fingerprint: string) {
  return statusRequest<StatusOutcome>(id, "", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fingerprint }),
  });
}
