import type { Metadata } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "Text-to-SQL agent",
  description: "Ask the shop data questions in plain English",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="flex min-h-full flex-col bg-zinc-50">{children}</body>
    </html>
  );
}