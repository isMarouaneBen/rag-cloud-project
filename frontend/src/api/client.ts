import type { Answer, ErrorResponse, HealthResponse, TokenResponse } from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly error: string;
  readonly detail: string;
  readonly traceId: string;

  constructor(status: number, body: Partial<ErrorResponse>, traceId: string) {
    super(body.detail ?? `Erreur HTTP ${status}`);
    this.status = status;
    this.error = body.error ?? "http_error";
    this.detail = body.detail ?? `Erreur HTTP ${status}`;
    this.traceId = body.trace_id ?? traceId;
  }
}

async function request<T>(path: string, init: RequestInit, token?: string): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  let response: Response;
  try {
    // Empty by default (same origin); set VITE_API_ORIGIN when the API is served elsewhere.
    response = await fetch((import.meta.env.VITE_API_ORIGIN ?? "") + path, { ...init, headers });
  } catch {
    throw new ApiError(0, { error: "network", detail: "Serveur injoignable." }, "-");
  }
  const traceId = response.headers.get("X-Trace-Id") ?? "-";
  if (!response.ok) {
    let body: Partial<ErrorResponse> = {};
    try {
      body = (await response.json()) as Partial<ErrorResponse>;
    } catch {
      /* non-JSON error body: keep the generic message */
    }
    throw new ApiError(response.status, body, traceId);
  }
  return (await response.json()) as T;
}

export function login(username: string, password: string): Promise<TokenResponse> {
  return request<TokenResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export function query(token: string, question: string): Promise<Answer> {
  // The body carries only the question: the role comes from the verified token, server-side.
  return request<Answer>("/api/query", { method: "POST", body: JSON.stringify({ question }) }, token);
}

export function health(): Promise<HealthResponse> {
  return request<HealthResponse>("/health", { method: "GET" });
}
