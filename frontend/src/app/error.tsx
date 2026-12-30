"use client";

export default function ErrorPage({ reset }: { error: Error; reset: () => void }) {
  return (
    <div role="alert" style={{ display: "grid", gap: "0.75rem", maxWidth: "36rem" }}>
      <h1 style={{ fontFamily: "var(--serif)", fontSize: "var(--t-2xl)" }}>This page did not load</h1>
      <p>The FirstSeen server did not answer. It sleeps when idle and takes up to a minute to wake.</p>
      <button type="button" className="btn" onClick={reset} style={{ justifySelf: "start" }}>
        Try again
      </button>
    </div>
  );
}
