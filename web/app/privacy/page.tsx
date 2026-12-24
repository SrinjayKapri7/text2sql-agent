import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Privacy policy · Text-to-SQL agent",
  description: "What this demo app stores, why, and how to have it deleted",
};

const CONTACT = "srinjayayan1262000@gmail.com";

// Keep this page true: if the code starts to store or send something new, change it here too.
const SECTIONS: { title: string; items: string[] }[] = [
  {
    title: "What we get from Google",
    items: [
      "Your name, email address and profile picture link, when you sign in. We never see your Google password.",
      "We ask for no access to your Gmail, Drive, contacts or anything else.",
    ],
  },
  {
    title: "What we store",
    items: [
      "Your email address, your access level, and the time of your first and last sign-in.",
      "The questions you ask and the SQL written for them, in a security log. The log holds your access level, not your email address.",
      "Your last 5 questions in a chat, for 2 hours, so follow-up questions work.",
      "Answers, for up to 1 hour, so repeated questions are fast.",
      "How much of the free daily credit you used, for 2 days, and your 👍 or 👎 if you give one.",
    ],
  },
  {
    title: "Cookies and browser storage",
    items: [
      "One encrypted sign-in cookie that lasts 1 day. No advertising or tracking cookies.",
      "The chat on your screen is kept in your browser tab until you close it, sign out or start a new chat.",
    ],
  },
  {
    title: "Who else processes data",
    items: [
      "OpenAI receives your question to write the SQL.",
      "Langfuse receives technical logs of each answer. Email addresses, phone numbers and card numbers are removed first, and query results are never sent.",
      "Vercel hosts the website and Amazon Web Services (Mumbai, India) hosts the server and database.",
      "We don't sell your data and don't use it for advertising.",
    ],
  },
  {
    title: "About the shop data",
    items: [
      "The app answers questions about a public Brazilian e-commerce dataset (Olist). The customer emails and phone numbers in the database are made up, and the app does not show them.",
    ],
  },
];

export default function PrivacyPage() {
  return (
    <main className="mx-auto w-full max-w-2xl px-6 py-10 text-sm leading-6 text-zinc-700">
      <h1 className="text-2xl font-semibold text-zinc-900">Privacy policy</h1>
      <p className="mt-2 text-zinc-600">Last updated: 25 December 2026</p>
      <p className="mt-4">
        Text-to-SQL agent is a personal portfolio project by Srinjay Kapri. Please don&apos;t type
        personal or secret information into the question box.
      </p>
      {SECTIONS.map((s) => (
        <section key={s.title} className="mt-6">
          <h2 className="text-base font-semibold text-zinc-900">{s.title}</h2>
          <ul className="mt-2 list-disc space-y-1 pl-5">
            {s.items.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </section>
      ))}
      <section className="mt-6">
        <h2 className="text-base font-semibold text-zinc-900">Delete your data or ask a question</h2>
        <p className="mt-2">
          Write to{" "}
          <a className="underline" href={`mailto:${CONTACT}`}>
            {CONTACT}
          </a>{" "}
          from the email address you signed in with, and your account entry will be deleted. You can also
          remove the app&apos;s access in your Google account settings at any time.
        </p>
      </section>
      <p className="mt-8">
        <Link className="underline" href="/login">
          Back to the app
        </Link>
      </p>
    </main>
  );
}
