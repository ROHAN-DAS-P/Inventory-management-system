"use client";

// /login - email + password sign-in.
//
// On success AuthProvider stores the tokens and the user; the effect below then sends
// the user to ?next= (the page they were trying to open) or to the dashboard.

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Alert, Button, Field } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";

function LoginForm() {
  const { login, user } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const next = params.get("next") || "/dashboard";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    // Only follow ?next= values that look like in-app paths (start with "/").
    // Note: "//other.site" also starts with "/"; a stricter check would reject it too.
    if (user) router.replace(next.startsWith("/") ? next : "/dashboard");
  }, [user, next, router]);

  // preventDefault stops the browser's own form submit (a full page reload).
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <h1 className="text-lg font-semibold">Sign in</h1>
      {error && <Alert>{error}</Alert>}
      <Field label="Email">
        <input
          className="input"
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
      </Field>
      <Field label="Password">
        <input
          className="input"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
      </Field>
      <Button type="submit" loading={busy} className="w-full">
        Sign in
      </Button>
      <p className="text-center text-sm text-gray-600">
        New company?{" "}
        <Link href="/signup" className="font-medium text-indigo-700 hover:underline">
          Create an account
        </Link>
      </p>
      <div className="rounded-md bg-gray-50 p-3 text-xs text-gray-600">
        Demo: <code>admin@acme.test</code> / <code>manager@acme.test</code> /{" "}
        <code>staff@acme.test</code> — password <code>Demo@12345</code>
      </div>
    </form>
  );
}

// useSearchParams() must sit inside <Suspense> in the Next.js App Router.
export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}
