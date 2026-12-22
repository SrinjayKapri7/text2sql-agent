import { NextResponse } from "next/server";

import { getAppUser } from "@/lib/auth";
import { callBackend } from "@/lib/backend";
import { isOwnOrigin } from "@/lib/origin";

const TRACE_ID = /^[0-9a-f]{32}$/;

// POST /api/feedback {trace_id, rating: "up" | "down"} → FastAPI POST /v1/feedback
export async function POST(req: Request) {
  if (!isOwnOrigin(req)) return NextResponse.json({ error: "Bad origin" }, { status: 403 });

  const user = await getAppUser();
  if (!user) return NextResponse.json({ error: "Not signed in" }, { status: 401 });

  const body = await req.json().catch(() => null);
  const traceId = body?.trace_id;
  const rating = body?.rating;
  if (typeof traceId !== "string" || !TRACE_ID.test(traceId) || (rating !== "up" && rating !== "down")) {
    return NextResponse.json({ error: "Bad feedback" }, { status: 422 });
  }

  try {
    const r = await callBackend("/v1/feedback", user.email, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ trace_id: traceId, rating }),
    });
    if (!r.ok) return NextResponse.json({ error: "Not saved" }, { status: r.status === 404 ? 404 : 502 });
    return new Response(null, { status: 204 });
  } catch {
    return NextResponse.json({ error: "Backend unreachable" }, { status: 502 });
  }
}
