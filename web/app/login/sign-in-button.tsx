"use client";

import { useState } from "react";

import { authClient } from "@/lib/auth-client";

export function SignInButton() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function signIn() {
    setBusy(true);
    setError(null);
    const { error } = await authClient.signIn.social({ provider: "google", callbackURL: "/" });
    if (error) {                                  // on success the browser has already left for Google
      setError("Sign-in failed. Please try again.");
      setBusy(false);
    }
  }

  return (
    <>
      <button
        onClick={signIn}
        disabled={busy}
        className="w-full rounded-lg bg-zinc-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-zinc-700 disabled:opacity-60"
      >
        {busy ? "Redirecting to Google…" : "Sign in with Google"}
      </button>
      {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
    </>
  );
}