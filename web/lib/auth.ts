import "server-only";

import { betterAuth } from "better-auth";
import { nextCookies } from "better-auth/next-js";
import { headers } from "next/headers";

// Stateless Better Auth: no database. The session lives in an encrypted cookie (JWE).
// Sign-up = first Google login. No passwords anywhere.
export const auth = betterAuth({
  baseURL: process.env.BETTER_AUTH_URL,          // http://localhost:3000 or the Vercel URL
  secret: process.env.BETTER_AUTH_SECRET,        // 32+ random chars; NOT the same as AUTH_JWT_SECRET
  socialProviders: {
    google: {
      clientId: process.env.GOOGLE_CLIENT_ID as string,
      clientSecret: process.env.GOOGLE_CLIENT_SECRET as string,
      prompt: "select_account",                  // always show the account picker
    },
  },
  session: {
    expiresIn: 60 * 60 * 24,                     // signed in for 1 day, then log in again
  },
  plugins: [nextCookies()],                      // must be the last plugin
});

export type AppUser = { email: string; name: string };

/** The signed-in user, or null. Only Google accounts with a VERIFIED email count. */
export async function getAppUser(): Promise<AppUser | null> {
  const session = await auth.api.getSession({ headers: await headers() });
  const user = session?.user;
  if (!user?.email || user.emailVerified !== true) return null;
  return { email: user.email.toLowerCase(), name: user.name ?? user.email };
}