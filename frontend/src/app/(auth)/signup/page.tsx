"use client";

// /signup - create a new company and its first Admin in one step (POST /auth/signup/).

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Alert, Button, Field } from "@/components/ui";
import { ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function SignupPage() {
  const { signup, user } = useAuth();
  const router = useRouter();
  const [form, setForm] = useState({
    company_name: "",
    first_name: "",
    last_name: "",
    email: "",
    password: "",
  });
  const [error, setError] = useState<ApiError | string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (user) router.replace("/dashboard");
  }, [user, router]);

  // set("email") returns an onChange handler that updates just that field.
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm({ ...form, [k]: e.target.value });
  // Error for one field from the API's validation details (shown under the input).
  const fieldErr = (k: string) => (error instanceof ApiError ? error.field(k) : undefined);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signup(form);
    } catch (err) {
      setError(err instanceof ApiError ? err : errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <h1 className="text-lg font-semibold">Create your company</h1>
      <p className="text-sm text-gray-500">You’ll be the company’s first admin.</p>
      {error && <Alert>{typeof error === "string" ? error : error.message}</Alert>}
      <Field label="Company name" error={fieldErr("company_name")}>
        <input className="input" required value={form.company_name} onChange={set("company_name")} />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="First name">
          <input className="input" value={form.first_name} onChange={set("first_name")} />
        </Field>
        <Field label="Last name">
          <input className="input" value={form.last_name} onChange={set("last_name")} />
        </Field>
      </div>
      <Field label="Email" error={fieldErr("email")}>
        <input className="input" type="email" required value={form.email} onChange={set("email")} />
      </Field>
      <Field label="Password" error={fieldErr("password")} hint="At least 8 characters, not too common.">
        <input
          className="input"
          type="password"
          required
          autoComplete="new-password"
          value={form.password}
          onChange={set("password")}
        />
      </Field>
      <Button type="submit" loading={busy} className="w-full">
        Create company
      </Button>
      <p className="text-center text-sm text-gray-600">
        Already have an account?{" "}
        <Link href="/login" className="font-medium text-indigo-700 hover:underline">
          Sign in
        </Link>
      </p>
    </form>
  );
}
