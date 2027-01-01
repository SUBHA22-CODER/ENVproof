"use client";

export default function Problem({ reset }: { error: Error; reset: () => void }) {
  return (
    <main className="signin stack">
      <h1>This page could not load</h1>
      <p>The ENVPROOF API did not answer as expected. Your runs are not affected.</p>
      <button onClick={reset}>Try again</button>
    </main>
  );
}
