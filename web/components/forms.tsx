"use client";

import { useActionState } from "react";

import { checkAgain, checkRepository, type FormState, signIn } from "@/lib/actions";

const start: FormState = { error: null };

function Problem({ state }: { state: FormState }) {
  return (
    <p className="problem" role="alert">
      {state.error}
    </p>
  );
}

export function SignInForm() {
  const [state, action, pending] = useActionState(signIn, start);
  return (
    <form action={action} className="stack">
      <label>
        Access token
        <input name="token" type="password" autoComplete="current-password" required aria-describedby="token-help" />
      </label>
      <p id="token-help" className="soft">
        An admin creates one with <code>envproof-server create-token</code>.
      </p>
      <button disabled={pending}>{pending ? "Signing in" : "Sign in"}</button>
      <Problem state={state} />
    </form>
  );
}

export function CheckForm() {
  const [state, action, pending] = useActionState(checkRepository, start);
  return (
    <form action={action} className="stack">
      <div className="fields">
        <label>
          GitHub repository
          <input name="repository" placeholder="owner/name" required autoCapitalize="none" spellCheck={false} />
        </label>
        <label className="short">
          Branch (optional)
          <input name="ref" autoCapitalize="none" spellCheck={false} />
        </label>
        <button disabled={pending}>{pending ? "Starting" : "Check repository"}</button>
      </div>
      <Problem state={state} />
    </form>
  );
}

export function CheckAgain({ id }: { id: string }) {
  const [state, action, pending] = useActionState(checkAgain, start);
  return (
    <form action={action}>
      <input type="hidden" name="id" value={id} />
      <button className="quiet" disabled={pending}>
        {pending ? "Starting" : "Check again"}
      </button>
      <Problem state={state} />
    </form>
  );
}
