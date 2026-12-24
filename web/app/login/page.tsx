import Link from "next/link";
import { redirect } from "next/navigation";

import { getAppUser } from "@/lib/auth";

import { SignInButton } from "./sign-in-button";

// Checks the session cookie on every request → no static shell, render per request
export const instant = false;

export default async function LoginPage() {
  if (await getAppUser()) redirect("/");          // already signed in
  return (
    <main className="flex flex-1 items-center justify-center p-6">
      <div className="w-full max-w-sm rounded-2xl border border-zinc-200 bg-white p-8 shadow-sm">
        <h1 className="text-xl font-semibold text-zinc-900">Text-to-SQL analytics agent</h1>
        <p className="mt-2 text-sm text-zinc-600">
          Ask questions about a Brazilian e-commerce dataset in plain English. Sign in with Google to
          try it. No password is stored.
        </p>
        <div className="mt-6">
          <SignInButton />
        </div>
        <p className="mt-4 text-xs text-zinc-500">
          <Link href="/privacy" className="underline hover:text-zinc-900">
            Privacy policy
          </Link>
        </p>
      </div>
    </main>
  );
}