"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { api, ApiError, COOKIE, request } from "./api";
import type { RunSummary } from "./types";

export interface FormState {
  error: string | null;
}

export async function signIn(_: FormState, form: FormData): Promise<FormState> {
  const token = String(form.get("token") ?? "").trim();
  if (!/^epf_[\w-]{20,100}$/.test(token)) return { error: "That is not an access token. Tokens start with epf_." };
  let response: Response;
  try {
    response = await request("/api/v1/me", token);
  } catch (error) {
    return { error: error instanceof ApiError ? error.message : "Sign-in failed. Try again." };
  }
  if (response.status === 401) return { error: "This token is unknown or was revoked. Ask an admin for a new one." };
  if (!response.ok) return { error: `The API answered with status ${response.status}. Try again shortly.` };
  (await cookies()).set(COOKIE, token, {
    httpOnly: true,
    sameSite: "strict",
    secure: process.env.ENVPROOF_INSECURE_COOKIES !== "true",
    path: "/",
    maxAge: 60 * 60 * 12,
  });
  redirect("/");
}

export async function signOut(): Promise<void> {
  (await cookies()).delete(COOKIE);
  redirect("/login");
}

export async function checkRepository(_: FormState, form: FormData): Promise<FormState> {
  const repository = String(form.get("repository") ?? "")
    .trim()
    .replace(/^https:\/\/github\.com\//, "")
    .replace(/(\.git)?\/?$/, "");
  const ref = String(form.get("ref") ?? "").trim() || "HEAD";
  if (!/^[\w.-]+\/[\w.-]+$/.test(repository)) return { error: "Enter a repository as owner/name." };
  let run: RunSummary;
  try {
    run = await api<RunSummary>("/api/v1/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ repository, ref }),
    });
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    return { error: error.status === 422 ? "Check the repository and branch names." : error.message };
  }
  redirect(`/runs/${run.id}`);
}

export async function checkAgain(_: FormState, form: FormData): Promise<FormState> {
  let run: RunSummary;
  try {
    run = await api<RunSummary>(`/api/v1/runs/${encodeURIComponent(String(form.get("id")))}/retry`, { method: "POST" });
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    return { error: error.message };
  }
  redirect(`/runs/${run.id}`);
}
