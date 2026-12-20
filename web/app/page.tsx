import { redirect } from "next/navigation";

import { getAppUser } from "@/lib/auth";

import { Chat } from "./chat";

// Checks the session cookie on every request → no static shell, render per request
export const instant = false;

export default async function Home() {
  const user = await getAppUser();                // real check on the server, every load
  if (!user) redirect("/login");
  return <Chat name={user.name} />;
}