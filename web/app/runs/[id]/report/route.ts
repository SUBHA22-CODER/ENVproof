import type { NextRequest } from "next/server";

import { request as call, session } from "@/lib/api";

const FORMATS = ["json", "markdown", "html"];

export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const format = request.nextUrl.searchParams.get("format") ?? "json";
  if (!FORMATS.includes(format)) return new Response("Unknown format", { status: 400 });
  const { id } = await params;
  const response = await call(`/api/v1/runs/${encodeURIComponent(id)}/report?format=${format}`, await session());
  const headers = new Headers({ "Cache-Control": "no-store" });
  for (const name of ["content-type", "content-disposition"]) {
    const value = response.headers.get(name);
    if (value) headers.set(name, value);
  }
  return new Response(response.body, { status: response.status, headers });
}
