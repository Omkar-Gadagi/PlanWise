import { getApiKey } from "./session";
import type { ExplainRequest, Health, PlanAnalysis, Session } from "./types";

// Same origin by default: Vite's dev proxy (and nginx in Docker) forward /api to FastAPI.
// VITE_API_URL can point the UI at another server (that server must allow CORS).
const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";

/** An error the API returned: {"detail": "...", "code": "..."} or a validation list. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const key = getApiKey();
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(key ? { Authorization: `Bearer ${key}` } : {}),
        ...init?.headers,
      },
    });
  } catch {
    if (init?.signal?.aborted) throw new ApiError("Cancelled", 0, "cancelled");
    throw new ApiError("Cannot reach the PlanWise API. Is the server running?", 0, "network");
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(errorMessage(body, response.status), response.status, errorCode(body));
  }
  return body as T;
}

export function errorMessage(body: unknown, status: number): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    // FastAPI validation errors: [{"loc": [...], "msg": "..."}]
    if (Array.isArray(detail) && detail.length > 0) {
      return detail
        .map((d: { loc?: unknown[]; msg?: string }) => {
          const where = (d.loc ?? []).filter((p) => p !== "body").join(".");
          return where ? `${where}: ${d.msg}` : String(d.msg);
        })
        .join("; ");
    }
  }
  return `Request failed (HTTP ${status})`;
}

function errorCode(body: unknown): string | undefined {
  if (body && typeof body === "object" && "code" in body) {
    return String((body as { code: unknown }).code);
  }
  return undefined;
}

export const api = {
  health: () => request<Health>("/health"),
  session: () => request<Session>("/api/v1/session"),
  explain: (body: ExplainRequest, signal?: AbortSignal) =>
    request<PlanAnalysis>("/api/v1/explain", { method: "POST", body: JSON.stringify(body), signal }),
  analyzePlan: (plan: unknown, ai: boolean, signal?: AbortSignal) =>
    request<PlanAnalysis>("/api/v1/analyze-plan", {
      method: "POST",
      signal,
      body: JSON.stringify({ plan, ai }),
    }),
};
