import Link from "next/link";

export default function NotFound() {
  return (
    <main className="signin stack">
      <h1>There is nothing here</h1>
      <p>The run may have been deleted, or the address is wrong.</p>
      <p>
        <Link href="/">Go to runs</Link>
      </p>
    </main>
  );
}
