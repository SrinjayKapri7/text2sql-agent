"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { authClient } from "@/lib/auth-client";
import { formatValue, planChart } from "@/lib/chart";
import { readSse } from "@/lib/sse";

import { Feedback } from "./feedback";
import { ResultChart } from "./result-chart";

type Me = { user_id: string | null; email: string | null; states: string[] };
type Money = { left_usd: number; limit_usd: number; used_up: boolean };
type Usage = { you: Money; app: Money };      // today's credit in dollars
type Step = { node: string; label: string };
type Result = { trace_id?: string | null } & (   // null when tracing is off → no 👍/👎
  | {
      status: "ok";
      sql: string;
      columns: string[];
      rows: unknown[][];
      route: string | null;
      attempts: number;
      truncated: boolean;
      redactions: number;
      understood_as: string | null;   // follow-up rewritten with chat memory
      cached: boolean;                // served from the semantic cache
    }
  | { status: "blocked" | "off_topic" | "failed" | "error"; message: string }
);
type Turn = { id: number; question: string; steps: Step[]; result?: Result };

const EXAMPLES = [
  "How many orders were delivered per state?",
  "Top 5 product categories by revenue",
  "Average review score per month in 2018",
];

function accessText(me: Me): string {
  if (me.states.includes("*")) return "Full access: all states";
  if (me.states.length === 0) return "No data access";
  return `Demo access: ${me.states.join(", ")} only (row-level security)`;
}

// one question costs about $0.0003 → 4 decimals, or the number would hardly move
const moneyText = (m: Money) => `$${m.left_usd.toFixed(4)} of $${m.limit_usd.toFixed(2)} left`;

function creditText(u: Usage): string {
  const both = `Your free credit today: ${moneyText(u.you)} · Whole app: ${moneyText(u.app)}`;
  if (u.app.used_up) return `${both}. The app's budget for all visitors is used up, it resets at midnight UTC.`;
  if (u.you.used_up) return `${both}. Your credit is used up, it resets at midnight UTC.`;
  return both;
}

// The chat on screen survives a reload. sessionStorage = only this browser tab, gone when it closes.
const STORE_KEY = "t2s-chat";
const STORE_TURNS = 20;
type Saved = { email: string; conversationId: string; turns: Turn[] };

function loadChat(email: string): Saved | null {
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORE_KEY) ?? "null") as Saved | null;
    return saved?.email === email && saved.turns.length > 0 ? saved : null;   // never another person's chat
  } catch {
    return null;
  }
}

function saveChat(chat: Saved) {
  try {
    sessionStorage.setItem(STORE_KEY, JSON.stringify({ ...chat, turns: chat.turns.slice(-STORE_TURNS) }));
  } catch {
    /* storage full or blocked: the chat still works, it just won't survive a reload */
  }
}

function forgetChat() {
  try {
    sessionStorage.removeItem(STORE_KEY);
  } catch {
    /* nothing saved */
  }
}

export function Chat({ name }: { name: string }) {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [usage, setUsage] = useState<Usage | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const nextId = useRef(1);
  // one id per chat: the backend keys chat memory by (your user, this id)
  const [conversationId, setConversationId] = useState(() => crypto.randomUUID());

  useEffect(() => {
    fetch("/api/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((who: Me | null) => {
        const saved = who?.email ? loadChat(who.email) : null;
        if (saved && nextId.current === 1) {            // nothing asked yet since the reload
          nextId.current = Math.max(...saved.turns.map((t) => t.id)) + 1;
          setTurns(saved.turns);
          setConversationId(saved.conversationId);      // same chat → follow-ups still work
        }
        setMe(who);
      })
      .catch(() => setMe(null));
  }, []);

  useEffect(() => {
    if (busy) return;                       // on page load, and again after every answer
    fetch("/api/usage")
      .then((r) => (r.ok ? r.json() : null))
      .then(setUsage)
      .catch(() => setUsage(null));         // unknown → show nothing
  }, [busy]);

  useEffect(() => {
    if (busy || !me?.email) return;         // only finished answers
    saveChat({ email: me.email, conversationId, turns });
  }, [busy, me, conversationId, turns]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });   // braces: return nothing to React
  }, [turns]);

  function update(id: number, change: (t: Turn) => Turn) {
    setTurns((all) => all.map((t) => (t.id === id ? change(t) : t)));
  }

  async function ask(question: string) {
    const q = question.trim();
    if (!q || busy) return;
    const id = nextId.current++;
    setTurns((all) => [...all, { id, question: q, steps: [] }]);
    setInput("");
    setBusy(true);
    try {
      const r = await fetch("/api/query", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, conversation_id: conversationId }),
      });
      if (r.status === 401) {
        router.push("/login");
        return;
      }
      if (r.status === 429 || r.status === 503) {              // too fast, or today's limit is used up
        const message = (await r.json().catch(() => null))?.message;
        if (typeof message === "string") {
          update(id, (t) => ({ ...t, result: { status: "error", message } }));
          return;
        }
      }
      if (!r.ok || !r.body) throw new Error();
      for await (const ev of readSse(r.body)) {
        if (ev.event === "step") update(id, (t) => ({ ...t, steps: [...t.steps, ev.data as Step] }));
        if (ev.event === "result") update(id, (t) => ({ ...t, result: ev.data as Result }));
      }
    } catch {
      update(id, (t) => ({
        ...t,
        result: { status: "error", message: "Something went wrong. Please try again." },
      }));
    } finally {
      update(id, (t) =>
        t.result ? t : { ...t, result: { status: "error", message: "No answer received." } },
      );
      setBusy(false);
    }
  }

  function newChat() {
    if (busy) return;
    setTurns([]);
    setConversationId(crypto.randomUUID());     // fresh memory
  }

  async function signOut() {
    forgetChat();
    await authClient.signOut();
    router.push("/login");
    router.refresh();
  }

  return (
    <div className="mx-auto flex h-dvh w-full max-w-4xl flex-col">
      <header className="flex items-center justify-between border-b border-zinc-200 px-4 py-3">
        <div>
          <h1 className="font-semibold text-zinc-900">Text-to-SQL agent</h1>
          <p className="text-xs text-zinc-600">
            Signed in as {me?.email ?? name}
            {me && <> · {accessText(me)}</>}
          </p>
          {usage && (
            <p className={`text-xs ${usage.you.used_up || usage.app.used_up ? "text-amber-700" : "text-zinc-600"}`}>
              {creditText(usage)}
            </p>
          )}
        </div>
        <div className="flex items-center gap-4">
          <button
            onClick={newChat}
            disabled={busy || turns.length === 0}
            className="text-sm text-zinc-600 hover:text-zinc-900 disabled:opacity-40"
          >
            New chat
          </button>
          <button onClick={signOut} className="text-sm text-zinc-600 hover:text-zinc-900">
            Sign out
          </button>
        </div>
      </header>

      <main className="flex-1 space-y-6 overflow-y-auto px-4 py-6">
        {turns.length === 0 && (
          <div className="space-y-2">
            <p className="text-sm text-zinc-600">Try one of these:</p>
            {EXAMPLES.map((e) => (
              <button
                key={e}
                onClick={() => ask(e)}
                className="block rounded-lg border border-zinc-200 px-3 py-2 text-left text-sm hover:bg-zinc-50"
              >
                {e}
              </button>
            ))}
          </div>
        )}
        {turns.map((t) => (
          <TurnView key={t.id} turn={t} />
        ))}
        <div ref={bottom} />
      </main>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          ask(input);
        }}
        className="flex gap-2 border-t border-zinc-200 p-4"
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          maxLength={500}
          placeholder="Ask a question about the shop data…"
          className="flex-1 rounded-lg border border-zinc-300 px-3 py-2 text-sm outline-none focus:border-zinc-500"
        />
        <button
          disabled={busy || !input.trim()}
          className="rounded-lg bg-zinc-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          {busy ? "Working…" : "Ask"}
        </button>
      </form>
    </div>
  );
}

function TurnView({ turn }: { turn: Turn }) {
  const r = turn.result;
  return (
    <div className="space-y-2">
      <p className="ml-auto w-fit max-w-[80%] rounded-2xl bg-zinc-900 px-4 py-2 text-sm text-white">
        {turn.question}
      </p>
      {!r && (
        <ul className="space-y-1 text-xs text-zinc-500">
          {turn.steps.map((s, i) => (
            <li key={i}>✓ {s.label}</li>
          ))}
          <li className="animate-pulse">…</li>
        </ul>
      )}
      {r && r.status !== "ok" && (
        <p className="w-fit rounded-2xl bg-zinc-100 px-4 py-2 text-sm text-zinc-800">{r.message}</p>
      )}
      {r && r.status === "ok" && <ResultView r={r} />}
      {r?.trace_id && r.status !== "error" && <Feedback traceId={r.trace_id} />}
    </div>
  );
}

const humanize = (c: string) => c.replace(/_/g, " ");

function ResultView({ r }: { r: Extract<Result, { status: "ok" }> }) {
  const plan = useMemo(() => planChart(r.columns, r.rows), [r.columns, r.rows]);
  const canChart = plan.kind === "line" || plan.kind === "bar";
  const [view, setView] = useState<"chart" | "table">(canChart ? "chart" : "table");
  const [copied, setCopied] = useState(false);

  async function copySql() {
    try {
      await navigator.clipboard.writeText(r.sql);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard blocked: user can still select the text */
    }
  }

  return (
    <div className="space-y-3 rounded-2xl border border-zinc-200 bg-white p-4">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs text-zinc-500">
          {r.cached && "Saved answer · "}
          {r.rows.length} row{r.rows.length === 1 ? "" : "s"}
          {r.truncated && " (capped at 100)"}
          {r.redactions > 0 && ` · ${r.redactions} value(s) hidden for privacy`}
          {r.route && ` · ${r.route} question`}
          {r.attempts > 1 && ` · SQL fixed after ${r.attempts - 1} retry`}
        </p>
        {canChart && (
          <div className="flex rounded-lg border border-zinc-200 p-0.5 text-xs" role="group" aria-label="Result view">
            {(["chart", "table"] as const).map((v) => (
              <button
                key={v}
                onClick={() => setView(v)}
                aria-pressed={view === v}
                className={`rounded-md px-2.5 py-1 capitalize ${
                  view === v ? "bg-zinc-900 text-white" : "text-zinc-600 hover:text-zinc-900"
                }`}
              >
                {v}
              </button>
            ))}
          </div>
        )}
      </div>

      {r.understood_as && (
        <p className="text-xs text-zinc-600">
          Understood as: <span className="italic">{r.understood_as}</span>
        </p>
      )}

      {r.rows.length === 0 && <p className="text-sm text-zinc-600">No rows matched.</p>}

      {plan.kind === "stat" && (
        <div>
          <p className="text-xs text-zinc-500">{humanize(plan.label)}</p>
          <p className="text-4xl font-semibold tabular-nums text-zinc-900">{formatValue(plan.value)}</p>
        </div>
      )}

      {canChart && view === "chart" && <ResultChart plan={plan} />}

      {plan.kind !== "stat" && r.rows.length > 0 && (view === "table" || !canChart) && (
        <div className="max-h-96 overflow-auto">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 bg-white">
              <tr>
                {r.columns.map((c, j) => (
                  <th
                    key={c}
                    className={`border-b border-zinc-200 px-2 py-1 font-medium text-zinc-700 ${
                      typeof r.rows[0]?.[j] === "number" ? "text-right" : ""
                    }`}
                  >
                    {humanize(c)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {r.rows.map((row, i) => (
                <tr key={i} className="odd:bg-zinc-50">
                  {row.map((v, j) => (
                    <td
                      key={j}
                      className={`px-2 py-1 tabular-nums text-zinc-800 ${typeof v === "number" ? "text-right" : ""}`}
                    >
                      {formatValue(v)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <details className="text-xs">
        <summary className="cursor-pointer text-zinc-500">Show SQL</summary>
        <div className="relative mt-2">
          <pre className="overflow-x-auto rounded-lg bg-zinc-50 p-3 pr-16 text-zinc-800">{r.sql}</pre>
          <button
            onClick={copySql}
            className="absolute right-2 top-2 rounded-md border border-zinc-200 bg-white px-2 py-0.5 text-zinc-600 hover:text-zinc-900"
          >
            {copied ? "Copied" : "Copy"}
          </button>
        </div>
      </details>
    </div>
  );
}
