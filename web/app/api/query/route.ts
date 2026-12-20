import { NextResponse } from "next/server";

import { getAppUser } from "@/lib/auth";
import { callBackend } from "@/lib/backend";

export const maxDuration = 120;    // the agent can take ~10–50 s on a hard question

// POST /api/query {question} → FastAPI POST /v1/query/stream, passed through as SSE.
export async function POST(req: Request) {
  // CSRF: only our own page may call this (the session cookie alone is not enough)
  const origin = req.headers.get("origin");
  const appOrigin = new URL(process.env.BETTER_AUTH_URL ?? "http://localhost:3000").origin;
  if (origin !== appOrigin) return NextResponse.json({ error: "Bad origin" }, { status: 403 });

  const user = await getAppUser();
  if (!user) return NextResponse.json({ error: "Not signed in" }, { status: 401 });

  let question: unknown;
  try {
    question = (await req.json())?.question;
  } catch {
    return NextResponse.json({ error: "Bad JSON" }, { status: 400 });
  }
  if (typeof question !== "string" || !question.trim() || question.length > 500) {
    return NextResponse.json({ error: "Question must be 1–500 characters" }, { status: 422 });
  }

  let upstream: Response;
  try {
    upstream = await callBackend("/v1/query/stream", user.email, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ question: question.trim() }),   // only the question: user comes from the token
      signal: req.signal,                                   // user closed the tab → stop the backend call
      timeoutMs: 120_000,
    });
  } catch {
    return NextResponse.json({ error: "Backend unreachable" }, { status: 502 });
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