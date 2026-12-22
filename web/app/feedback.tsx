"use client";

import { useState } from "react";

type Rating = "up" | "down";

/** 👍/👎 for one answer. The trace id tells the backend which answer it is. */
export function Feedback({ traceId }: { traceId: string }) {
  const [rating, setRating] = useState<Rating | null>(null);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);

  async function send(next: Rating) {
    if (saving || next === rating) return;
    const before = rating;
    setRating(next);                              // show it at once, undo if saving fails
    setNote("");
    setSaving(true);
    try {
      const r = await fetch("/api/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ trace_id: traceId, rating: next }),
      });
      if (!r.ok) throw new Error();
      setNote("Thanks for the feedback");
    } catch {
      setRating(before);
      setNote("Could not save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="flex items-center gap-1 text-sm">
      {(["up", "down"] as const).map((v) => (
        <button
          key={v}
          onClick={() => send(v)}
          disabled={saving}
          aria-pressed={rating === v}
          aria-label={v === "up" ? "Good answer" : "Bad answer"}
          title={v === "up" ? "Good answer" : "Bad answer"}
          className={`rounded-md border px-2 py-0.5 ${
            rating === v ? "border-zinc-900 bg-zinc-100" : "border-transparent hover:bg-zinc-100"
          }`}
        >
          {v === "up" ? "👍" : "👎"}
        </button>
      ))}
      <span role="status" className="ml-1 text-xs text-zinc-600">{note}</span>
    </div>
  );
}
