import { NextResponse } from "next/server";

import { getAppUser } from "@/lib/auth";
import { callBackend } from "@/lib/backend";

// GET /api/me → FastAPI GET /v1/me → { user_id, email, states } for the banner.
export async function GET() {
  const user = await getAppUser();
  if (!user) return NextResponse.json({ error: "Not signed in" }, { status: 401 });
  try {
    const r = await callBackend("/v1/me", user.email);
    if (!r.ok) return NextResponse.json({ error: "Backend error" }, { status: 502 });
    return NextResponse.json(await r.json());
  } catch {
    return NextResponse.json({ error: "Backend unreachable" }, { status: 502 });
  }
}