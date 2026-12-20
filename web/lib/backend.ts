import "server-only";

import { SignJWT } from "jose";

// Talks to FastAPI. Runs ONLY on the Next.js server: the browser never sees
// AUTH_JWT_SECRET, the token, or the backend URL.
const ISSUER = "text2sql-ui";      // must match JWT_ISSUER in app/core/security.py
const AUDIENCE = "text2sql-api";   // must match JWT_AUDIENCE
const TOKEN_LIFETIME = "5m";       // backend refuses anything living > 10 min

function apiUrl(): string {
  const url = process.env.API_URL;
  if (!url) throw new Error("API_URL is not set");
  return url.replace(/\/+$/, "");
}

/** A fresh short-lived token per backend call: "this request is from <email>". */
export async function tokenFor(email: string): Promise<string> {
  const secret = process.env.AUTH_JWT_SECRET;
  if (!secret || secret.length < 32) throw new Error("AUTH_JWT_SECRET must be 32+ chars");
  return new SignJWT({})
    .setProtectedHeader({ alg: "HS256" })
    .setSubject(email)
    .setIssuer(ISSUER)
    .setAudience(AUDIENCE)
    .setIssuedAt()
    .setExpirationTime(TOKEN_LIFETIME)
    .sign(new TextEncoder().encode(secret));
}

export async function callBackend(
  path: string,
  email: string,
  init: RequestInit & { timeoutMs?: number } = {},
): Promise<Response> {
  const { timeoutMs = 15_000, signal, ...rest } = init;
  const timeout = AbortSignal.timeout(timeoutMs);
  return fetch(`${apiUrl()}${path}`, {
    ...rest,
    headers: {
      ...(rest.headers ?? {}),
      Authorization: `Bearer ${await tokenFor(email)}`,
    },
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    cache: "no-store",
  });
}