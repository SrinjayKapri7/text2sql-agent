import "server-only";

/** CSRF: only our own page may call our POST routes (the session cookie alone is not enough). */
export function isOwnOrigin(req: Request): boolean {
  const appOrigin = new URL(process.env.BETTER_AUTH_URL ?? "http://localhost:3000").origin;
  return req.headers.get("origin") === appOrigin;
}
