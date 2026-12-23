import { NextResponse } from "next/server";

import { getAppUser } from "@/lib/auth";
import { callBackend } from "@/lib/backend";
import { isOwnOrigin } from "@/lib/origin";

export const maxDuration = 120;    // the agent can take ~10–50 s on a hard question

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;   // chat id from the UI

// POST /api/query {question} → FastAPI POST /v1/query/stream, passed through as SSE.
export async function POST(req: Request) {
  if (!isOwnOrigin(req)) return NextResponse.json({ error: "Bad origin" }, { status: 403 });

  const user = await getAppUser();
  if (!user) return NextResponse.json({ error: "Not signed in" }, { status: 401 });

  let question: unknown;
  let conversationId: unknown;
  try {
    const body = await req.json();
    question = body?.question;
    conversationId = body?.conversation_id;
  } catch {
    return NextResponse.json({ error: "Bad JSON" }, { status: 400 });
  }
  if (typeof question !== "string" || !question.trim() || question.length > 500) {
    return NextResponse.json({ error: "Question must be 1–500 characters" }, { status: 422 });
  }
  if (conversationId !== undefined && (typeof conversationId !== "string" || !UUID.test(conversationId))) {
    return NextResponse.json({ error: "Bad conversation id" }, { status: 422 });
  }

  let upstream: Response;
  try {
    upstream = await callBackend("/v1/query/stream", user.email, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      // only the question + chat id: the user comes from the token, never from the browser
      body: JSON.stringify({ question: question.trim(), conversation_id: conversationId ?? null }),
      signal: req.signal,                                   // user closed the tab → stop the backend call
      timeoutMs: 120_000,
    });
  } catch {
    return NextResponse.json({ error: "Backend unreachable" }, { status: 502 });
  }
  if (upstream.status === 429 || upstream.status === 503) {     // a limit: tell the user why
    const detail = (await upstream.json().catch(() => null))?.detail;
    const headers: Record<string, string> = {};
    const retry = upstream.headers.get("Retry-After");
    if (retry) headers["Retry-After"] = retry;
    return NextResponse.json(
      { error: "Limit reached", message: typeof detail?.message === "string" ? detail.message : undefined },
      { status: upstream.status, headers },
    );
  }
  if (!upstream.ok || !upstream.body) {
    return NextResponse.json({ error: "Backend error" }, { status: 502 });
  }
  return new Response(upstream.body, {
    headers: {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
}
