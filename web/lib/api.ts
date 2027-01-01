import "server-only";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";

import type { Identity } from "./types";

export const COOKIE = "envproof_session";
const base = () => process.env.ENVPROOF_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function request(path: string, token: string, init: RequestInit = {}): Promise<Response> {
  try {
    return await fetch(base() + path, {
      ...init,
      headers: { ...init.headers, Authorization: `Bearer ${token}` },
      cache: "no-store",
      signal: AbortSignal.timeout(15_000),
    });
  } catch {
    throw new ApiError(503, "The ENVPROOF API is not reachable.");
  }
}

export async function session(): Promise<string> {
  const token = (await cookies()).get(COOKIE)?.value;
  if (!token) redirect("/login");
  return token;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, await session(), init);
  if (response.status === 401) redirect("/login?expired=1");
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const detail = body && typeof body === "object" && "detail" in body ? body.detail : null;
    throw new ApiError(response.status, typeof detail === "string" ? detail : "The request was not accepted.");
  }
  return (await response.json()) as T;
}

export const identity = cache(() => api<Identity>("/api/v1/me"));
