import { NextResponse } from "next/server";

import { getAppUser } from "@/lib/auth";
import { callBackend } from "@/lib/backend";

// GET /api/usage → FastAPI GET /v1/usage → { you, app } in dollars for the header.
export async function GET() {
  const user = await getAppUser();
  if (!user) return NextResponse.json({ error: "Not signed in" }, { status: 401 });
  try {
    const r = await callBackend("/v1/usage", user.email);
    if (!r.ok) return NextResponse.json({ error: "Not available" }, { status: 502 });
    return NextResponse.json(await r.json());
  } catch {
    return NextResponse.json({ error: "Backend unreachable" }, { status: 502 });
  }
}
