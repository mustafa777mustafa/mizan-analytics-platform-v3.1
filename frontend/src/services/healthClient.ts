export type ServiceStatus = "ok" | "degraded" | "not_configured" | "unavailable";

export interface DependencyCheck {
  status: ServiceStatus;
  detail: string;
}

export interface ReadinessPayload {
  status: "ok" | "degraded" | "unavailable";
  service: string;
  environment: string;
  version: string;
  timestamp: string;
  checks: Record<string, DependencyCheck>;
}

import { DEFAULT_API_BASE } from "./authClient";

export async function fetchReadiness(
  signal?: AbortSignal,
  baseUrl: string = DEFAULT_API_BASE,
): Promise<ReadinessPayload> {
  const response = await fetch(`${baseUrl}/api/v1/ready`, {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });

  if (!response.ok) {
    throw new Error(`Readiness check failed with HTTP ${response.status}`);
  }

  return (await response.json()) as ReadinessPayload;
}
