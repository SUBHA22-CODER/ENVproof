import type { Metadata } from "next";

import { SignInForm } from "@/components/forms";

export const metadata: Metadata = { title: "Sign in" };

export default async function Login({ searchParams }: { searchParams: Promise<{ expired?: string }> }) {
  const { expired } = await searchParams;
  return (
    <main className="signin">
      <h1>Does it work on a clean machine?</h1>
      <p className="soft">Sign in to ENVPROOF to see what was checked and what is missing.</p>
      {expired && <p>Your session ended. Sign in again.</p>}
      <SignInForm />
    </main>
  );
}
